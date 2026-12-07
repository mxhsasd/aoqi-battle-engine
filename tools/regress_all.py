"""一键全量回归：293 场官方战报 vs 引擎胜负比对。

用法：
    python -B tools/regress_all.py                  # 跑全部 293 场，打印一致率
    python -B tools/regress_all.py --json out.json  # 附带把逐场结果写盘
    python -B tools/regress_all.py --quiet          # 只打印汇总行

基线（HEAD bd3b7dc，tag baseline-279-of-293）：
    279/293 = 95.2%  零回归
    剔除 战斗回放24.json 缺六维的 6 场后 279/287 = 97.2%

退出码：一致率低于 --min-ratio（默认 0.95）时返回 1，可直接进 CI。
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import random
import sys
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from engine.data_loader import load_battle_from_replay  # noqa: E402
from engine.replay_compare import compare_bundle  # noqa: E402

SEED = 42
DEFAULT_MIN_RATIO = 0.95
# 已知数据缺失、不可修的场次（缺精灵六维），用于计算「有效一致率」。
KNOWN_MISSING = {"战斗回放24.json"}
# 独立盲测集：不进主基线统计，单独一行输出结果，保持主基线 293 场口径可比。
BLIND_REPLAYS = {"战斗回放34.json", "战斗回放1.json", "战斗回放2.json"}
DEFAULT_PATTERNS = (
    "F:/奥奇传说/replays/战斗回放*.json",
    "F:/奥奇传说/战斗回放*.json",
    "C:/keqi/config64/brush/战斗回放*.json",
)


def _pick_glob(explicit):
    """优先命令行显式给的 pattern，其次退到默认位置里真实存在的那个。"""
    cands = list(explicit) if explicit else list(DEFAULT_PATTERNS)
    merged, seen_paths = [], set()
    for pattern in cands:
        for hit in sorted(glob.glob(pattern)):
            if hit in seen_paths:
                continue
            seen_paths.add(hit)
            merged.append(hit)
    if merged:
        return (explicit[0] if explicit else " + ".join(DEFAULT_PATTERNS)), merged
    return None, []


def _report_count(path):
    """数出一个战报文件里有多少个 report（rec[i].reports[j]）。"""
    try:
        raw = json.load(io.open(path, encoding="utf-8"))
    except Exception:
        return 0
    recs = raw.get("records")
    if not isinstance(recs, list):
        return 1 if isinstance(raw.get("reports"), list) else 0
    total = 0
    for rec in recs:
        reps = rec.get("reports") if isinstance(rec, dict) else None
        if isinstance(reps, list):
            total += len(reps)
        else:
            total += 1
    return total


def run(pattern=None, quiet=False):
    pattern, paths = _pick_glob([pattern] if pattern else None)
    if not paths:
        print(f"[FAIL] 找不到战报。试过：{list(DEFAULT_PATTERNS)}")
        return {"ok": False, "reason": "no_replay_files"}

    # 盲测集单列，不进主基线统计。
    # 主基线统计：归档副本与原件按文件内容去重，避免 duplicates 翻倍分母。
    def _fp(p):
        try:
            return (os.path.basename(p), os.path.getsize(p), os.path.getmtime(p))
        except OSError:
            return (os.path.basename(p), None, None)

    main_paths, _seen_main = [], {}
    for p in paths:
        if os.path.basename(p) in BLIND_REPLAYS:
            continue
        key = _fp(p)
        if key in _seen_main:
            continue
        _seen_main[key] = p
        main_paths.append(p)
    blind_paths = [p for p in paths if os.path.basename(p) in BLIND_REPLAYS]

    results, errors = [], []
    for path in main_paths:
        name = os.path.basename(path)
        for idx in range(_report_count(path)):
            label = f"{name}#{idx}"
            try:
                bundle = load_battle_from_replay(path, idx)
                out = compare_bundle(bundle, SEED, None)
            except Exception as exc:  # noqa: BLE001 - 逐场容错，不能因单场炸掉全量
                errors.append({"battle": label, "error": f"{type(exc).__name__}: {exc}",
                               "trace": traceback.format_exc(limit=3)})
                continue
            fd = out.get("first_divergence")
            results.append({
                "battle": label,
                "winner_matches": bool(out.get("winner_matches")),
                "official_winner": out.get("official_winner"),
                "engine_winner": out.get("engine_winner"),
                "first_divergence": fd,
            })
            if not quiet and not out.get("winner_matches"):
                field = (fd or {}).get("field")
                print(f"  [x] {label:28s} {field}")

    # 盲测集单独跑，单独统计。
    blind_total = 0
    blind_matches = 0
    blind_errors = []
    for path in blind_paths:
        name = os.path.basename(path)
        for idx in range(_report_count(path)):
            label = f"{name}#{idx}"
            blind_total += 1
            try:
                bundle = load_battle_from_replay(path, idx)
                out = compare_bundle(bundle, SEED, None)
            except Exception as exc:  # noqa: BLE001
                blind_errors.append({"battle": label, "error": f"{type(exc).__name__}: {exc}",
                                     "trace": traceback.format_exc(limit=3)})
                continue
            if out.get("winner_matches"):
                blind_matches += 1
            elif not quiet:
                fd = out.get("first_divergence")
                field = (fd or {}).get("field")
                print(f"  [x] {label:28s} {field}")

    total = len(results)
    matches = sum(1 for r in results if r["winner_matches"])
    ratio = (matches / total) if total else 0.0
    missing = [r for r in results if os.path.basename(r["battle"].split("#")[0]) in KNOWN_MISSING]
    valid_total = total - len(missing)
    valid_matches = sum(1 for r in results if r["winner_matches"] and r not in missing)
    valid_ratio = (valid_matches / valid_total) if valid_total else 0.0

    summary = {
        "pattern": pattern,
        "files": len(main_paths),
        "total": total,
        "matches": matches,
        "ratio": round(ratio, 4),
        "valid_total": valid_total,
        "valid_matches": valid_matches,
        "valid_ratio": round(valid_ratio, 4),
        "errors": errors,
        "wrong": [r for r in results if not r["winner_matches"]],
        "blind_total": blind_total,
        "blind_matches": blind_matches,
        "blind_errors": blind_errors,
    }

    print("-" * 68)
    print(f"胜负比对：{matches}/{total} = {ratio:.1%}")
    print(f"剔除缺数据场次：{valid_matches}/{valid_total} = {valid_ratio:.1%}")
    if errors:
        print(f"[WARN] {len(errors)} 场执行异常，见 --json 输出")
    print("-" * 68)
    blind_name = "、".join(sorted(BLIND_REPLAYS)) if BLIND_REPLAYS else "（空）"
    print(f"盲测集（{blind_name}）：{blind_matches}/{blind_total}")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="293 场全量胜负回归")
    ap.add_argument("--glob", dest="pattern", help="战报 glob，默认自动探测 F:/C: 两处")
    ap.add_argument("--json", dest="json_out", help="把逐场结果写盘")
    ap.add_argument("--quiet", action="store_true", help="只打印汇总")
    ap.add_argument("--min-ratio", type=float, default=DEFAULT_MIN_RATIO,
                    help=f"低于此一致率返回非 0（默认 {DEFAULT_MIN_RATIO}）")
    args = ap.parse_args(argv)

    summary = run(pattern=args.pattern, quiet=args.quiet)
    if args.json_out:
        with io.open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
    if not summary.get("ok", True):
        return 1
    if summary.get("errors"):
        return 1
    return 0 if summary["ratio"] >= args.min_ratio else 1


if __name__ == "__main__":
    raise SystemExit(main())
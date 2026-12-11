"""一键全量回归：全部可选官方战报 vs 引擎胜负比对（全集口径 v3）。

用法：
    python -B tools/regress_all.py                  # 跑全部可选战报，打印一致率
    python -B tools/regress_all.py --json out.json  # 附带把逐场结果写盘
    python -B tools/regress_all.py --quiet          # 只打印汇总行

口径（v3，2026-12 返工 307605 时重定）：
    * 主基线 = 全部可选战报（DEFAULT_PATTERNS 里所有真实存在、按文件名合并去重后的
      全部 report），**不再把盲测集从分母里抽走**。历史上的「293 场」其中 293 是
      F:/奥奇传说 全量战报的场地数；磁盘现有文件按名去重后为 35 个文件、265 场。
    * 盲测集（战斗回放34/1/2）**仍计入上方全集分母**，只是额外单列一行结果，
      方便看「从未参与过调参的场次」有没有被带坏。绝不重复计数，绝不缩分母。
    * 为什么改：旧版把 战斗回放1/2 抽进盲测集单独统计，主基线分母 265→255，
      正好把坏场挤出主基线，用分母缩水掩盖回归。

基线数字（全集口径，父提交 252c165 实测）：248/265 = 93.6%。
    父代码 known wrong（17 条，含回放1 全 4 场与回放2#0）：
        战斗回放1.json#0-3、战斗回放2.json#0、
        战斗回放21.json#4/#5/#7、战斗回放24.json#0-6、
        战斗回放3.json#1/#67
    战斗回放24.json 为缺精灵六维的已知缺失，只从「有效一致率」里剔除。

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
# 允许按实际面板缺失情况从「有效一致率」中排除的历史回放文件。
KNOWN_MISSING = {"战斗回放24.json"}
# 独立盲测集：**仍计入全集分母**（不再从主基线抽走），只是额外单列一行输出。
BLIND_REPLAYS = {
    "战斗回放34.json",
    "战斗回放1.json",
    "战斗回放2.json",
    "战斗回放35.json",
    "战斗回放36.json",
}
# 35/36 为「精灵试用」模式采集的盲测战报，全量回归时需按 trial=True 面板加载。
TRIAL_REPLAYS = {
    "战斗回放35.json",
    "战斗回放36.json",
}
DEFAULT_PATTERNS = (
    "F:/奥奇传说/replays/战斗回放*.json",
    "F:/奥奇传说/战斗回放*.json",
    "C:/keqi/config64/brush/战斗回放*.json",
)


def _pick_glob(explicit):
    """合并所有 pattern 命中的战报，按文件名去重（同名的 root/replays 两份只留第一份）。"""
    cands = list(explicit) if explicit else list(DEFAULT_PATTERNS)
    merged, seen = [], set()
    for pattern in cands:
        for hit in sorted(glob.glob(pattern)):
            name = os.path.basename(hit)
            if name in seen:
                continue
            seen.add(name)
            merged.append(hit)
    return (cands[0] if cands else None), merged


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

    # 全集口径：盲测集也在里面，不缩分母。
    main_paths = list(paths)

    results, errors = [], []
    for path in main_paths:
        name = os.path.basename(path)
        for idx in range(_report_count(path)):
            label = f"{name}#{idx}"
            try:
                bundle = load_battle_from_replay(path, idx, trial=(name in TRIAL_REPLAYS))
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
                "missing_stats": out.get("missing_stats", []),
            })
            if not quiet and not out.get("winner_matches"):
                field = (fd or {}).get("field")
                print(f"  [x] {label:28s} {field}")

    total = len(results)
    matches = sum(1 for r in results if r["winner_matches"])
    ratio = (matches / total) if total else 0.0
    missing = [
        r for r in results
        if (os.path.basename(r["battle"].split("#")[0]) in KNOWN_MISSING
            and r["missing_stats"])
    ]
    valid_total = total - len(missing)
    valid_matches = sum(1 for r in results if r["winner_matches"] and r not in missing)
    valid_ratio = (valid_matches / valid_total) if valid_total else 0.0

    # 盲测集只做统计切片，不重跑、不重复计数。
    blind_rows = [r for r in results if os.path.basename(r["battle"].rsplit("#", 1)[0]) in BLIND_REPLAYS]
    blind_total = len(blind_rows)
    blind_matches = sum(1 for r in blind_rows if r["winner_matches"])
    blind_errors = [e for e in errors
                    if os.path.basename(e["battle"].rsplit("#", 1)[0]) in BLIND_REPLAYS]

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
        "blind": blind_rows,
    }

    print("-" * 68)
    print(f"全集口径（全部可选战报，含盲测集）：{matches}/{total} = {ratio:.1%}")
    print(f"剔除缺数据场次：{valid_matches}/{valid_total} = {valid_ratio:.1%}")
    if errors:
        print(f"[WARN] {len(errors)} 场执行异常，见 --json 输出")
    print("-" * 68)
    blind_name = "、".join(sorted(BLIND_REPLAYS)) if BLIND_REPLAYS else "（空）"
    print(f"盲测集（{blind_name}，已计入上方全集）：{blind_matches}/{blind_total}")
    for r in blind_rows:
        mark = "ok" if r["winner_matches"] else "WRONG"
        print(f"    {r['battle']:24s} {mark}")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="全量胜负回归（全集口径 v3）")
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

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
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from engine.config import data_path  # noqa: E402
from tools.compare_suite import (DEFAULT_MIN_RATIO, TRIAL_REPLAYS, collect,  # noqa: E402
                                 manifest_sha, make_payload)

SEED = 42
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


def _pick_glob(explicit):
    """合并所有 pattern 命中的战报，按文件名去重（同名的 root/replays 两份只留第一份）。"""
    cands = list(explicit) if explicit else [str(data_path("compare_dir", "data/replays") / "战斗回放*.json")]
    merged, seen = [], set()
    for pattern in cands:
        for hit in sorted(glob.glob(pattern)):
            name = os.path.basename(hit)
            if name in seen:
                continue
            seen.add(name)
            merged.append(hit)
    return (cands[0] if cands else None), merged


def run(pattern=None, quiet=False, *, seed=SEED, results=None, errors=None):
    pattern, paths = _pick_glob([pattern] if pattern else None)
    if not paths:
        print(f"[FAIL] 找不到战报。配置：{pattern}")
        if results is not None:
            results.clear()
        return {"ok": False, "reason": "no_replay_files", "total": 0, "ratio": 0.0}

    # 全集口径：盲测集也在里面，不缩分母。
    if results is None and errors is None:
        results, errors = collect(paths, seed=seed)
    elif results is None or errors is None:
        raise ValueError("共享结果与异常列表必须成对传入")
    # 全集口径：盲测集、异常、缺数据都在分母，不重复运行或缩分母。
    main_paths = list(paths)
    for row in results:
        row["battle"] = f"{os.path.basename(row['path'])}#{row['report_index']}"
        row.setdefault("trial", os.path.basename(row["path"]) in TRIAL_REPLAYS)
        if not row["winner_matches"]:
            print(f"  [x] {row['battle']:28s} {row['first_divergence']['field']}")
    for error in errors:
        print(f"  [ERROR] {os.path.basename(error['path'])}#{error.get('report_index')}: {error['error']}")

    total = len(results) + len(errors)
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
        "manifest_sha256": manifest_sha(paths),
        "seed": seed,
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
        "error_total": len(errors),
    }
    summary["errors"] += [{"battle": f"{os.path.basename(e['path'])}#{e.get('report_index')}",
                           "error": e["error"]} for e in errors if e not in summary["errors"]]

    print("-" * 68)
    print(f"全集口径（含盲测、读取异常）：{matches}/{total} = {ratio:.1%}")
    print(f"缺数据对照（不计入主门禁）：{valid_matches}/{valid_total} = {valid_ratio:.1%}")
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
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--min-ratio", type=float, default=DEFAULT_MIN_RATIO,
                    help=f"低于此一致率返回非 0（默认 {DEFAULT_MIN_RATIO}）")
    args = ap.parse_args(argv)

    _, paths = _pick_glob([args.pattern] if args.pattern else None)
    results, errors = collect(paths, seed=args.seed) if paths else ([], [])
    meta = {"pattern": args.pattern, "files": len(paths), "manifest_sha256": manifest_sha(paths)}
    summary = run(pattern=args.pattern, quiet=args.quiet, seed=args.seed, results=results, errors=errors)
    if args.json_out:
        with io.open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
        details = os.path.splitext(args.json_out)[0] + ".details.json"
        with io.open(details, "w", encoding="utf-8") as fh:
            json.dump(make_payload(results, errors, seed=args.seed, meta=meta), fh, ensure_ascii=False)
    if not summary.get("ok", True):
        return 1
    if summary.get("errors"):
        return 1
    return 0 if summary["ratio"] >= args.min_ratio else 1


if __name__ == "__main__":
    raise SystemExit(main())

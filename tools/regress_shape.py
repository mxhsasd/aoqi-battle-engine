"""Shape 回归：用血量走势相关性(r)当验收口径，替代 bit-exact。

用法：
  python tools/regress_shape.py                 # 重跑 engine(--all) 后比对
  python tools/regress_shape.py --json <cmp.json>   # 复用已有 compare json，只算不跑
  python tools/regress_shape.py --tol 0.03 --tol_unit 0.05

判定：
  - 全量 r 均值 >= 基线均值 - tol
  - 全量 r>=0.8 占比 >= 基线占比 - tol
  - 41 场高保真守护集：每场 r 不低于自身基线 - tol_unit
  任一不满足 -> FAIL，返回码 1。
"""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.compare_suite import check_guard_baseline, fingerprint, summary_value
from tools.regress_all import BLIND_REPLAYS, _pick_glob

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "work" / "guard_shape.json"


def unit_series(trace):
    seq = {}
    for act in trace:
        for k, v in (act.get("state_after") or {}).items():
            seq.setdefault(k, []).append(float(v.get("hp") or 0))
    out = {}
    for k, arr in seq.items():
        mx = max(arr)
        if mx > 0:
            out[k] = [h / mx for h in arr]
    return out


def pearson(x, y):
    n = min(len(x), len(y))
    if n < 3:
        return None
    x, y = x[:n], y[:n]
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if sx < 1e-9 or sy < 1e-9:
        return None
    r = sum((x[i] - mx) * (y[i] - my) for i in range(n)) / (sx * sy)
    # 归一化只改变绝对血量的尺度，不能放松比较范围的校验。
    if not all(math.isfinite(v) and v >= 0 for v in x + y) or max(x) < 1e-9 or max(y) < 1e-9:
        return None
    return max(-1.0, min(1.0, r))


def battle_r(r):
    os_ = unit_series(r.get("official_trace") or [])
    es = unit_series(r.get("engine_trace") or [])
    rs = [pearson(os_[k], es[k]) for k in (set(os_) & set(es))]
    rs = [v for v in rs if v is not None]
    return sum(rs) / len(rs) if rs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, help="复用已有 compare json")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tol", type=float, default=0.03)
    ap.add_argument("--tol_unit", type=float, default=0.05)
    ap.add_argument("--min-ratio", type=float, default=0.90)
    ap.add_argument("--min-wins", type=int, default=289)
    ap.add_argument("--min-blind-wins", type=int, default=24)
    ap.add_argument("--write-json", action="store_true", help="新跑全部用例并同时写完整明细")
    args = ap.parse_args()

    try:
        for name in ("tol", "tol_unit", "min_ratio"):
            if not 0 <= getattr(args, name) <= 1:
                ap.error(f"{name} 须在 [0,1] 内")
        for name in ("min_wins", "min_blind_wins"):
            if getattr(args, name) < 0:
                ap.error(f"{name} 须非负")
        if args.json and args.write_json:
            ap.error("--json 与 --write-json 不能同时使用")
        raw_guard = json.loads(GUARD.read_text(encoding="utf-8"))
        # 逐场身份/胜负和形状共用同一次留痕；不把历史记录重新标成新版结果。
        baseline = ROOT / "work" / "gate_unified.json"
        if baseline.exists():
            reference = json.loads(baseline.read_text(encoding="utf-8"))
            guard = raw_guard | reference
            observation = reference["observation"]
            guard["basis"] = observation["basis"] | {"seed": observation["basis"]["seed"]}
            guard["global"] = reference["historical_shape"]
        else:
            guard = raw_guard
        if args.json:
            D = json.loads(args.json.read_text(encoding="utf-8"))
        else:
            from tools.compare_suite import collect, load_payload, make_payload, manifest_sha
            _, paths = _pick_glob(None)
            if not paths:
                raise ValueError("找不到战报")
            results, errors = collect(paths, seed=args.seed)
            meta = {"pattern": None, "files": len(paths), "manifest_sha256": manifest_sha(paths)}
            D = make_payload(results, errors, seed=args.seed, meta=meta)
            if args.write_json:
                (ROOT / "work" / f"regression_{args.seed}.details.json").write_text(
                    json.dumps(D, ensure_ascii=False), encoding="utf-8")
        if D.get("schema") != 1:
            raise ValueError("不支持的回归明细版本；请用新版全量回归导出")
        if D.get("errors"):
            raise ValueError(f"读取或执行异常 {len(D['errors'])} 项")
        if D.get("seed") != args.seed:
            raise ValueError("明细的 seed 与 --seed 不同")
        res = check_guard_baseline(D, guard)
        # 共享分母：缺失相关性不能从均值中剔除，失败的场次必须在总门槛里显现。
        rlist = [battle_r(row) for row in res]
        guard['r_by_index'] = {str(row['report_index']): value for row, value in zip(res, rlist)}
        rs = [v for v in rlist if v is not None]
        if len(rs) != guard["basis"]["valid_reports"]:
            raise ValueError(f"有效血量序列 {len(rs)}/{len(res)}，历史形状基线 {guard['basis']['valid_reports']}")
        mean = sum(rs) / len(rs)
        ge08 = sum(v >= 0.8 for v in rs) / len(rs)
        g = guard["global"]
        print("=== Shape / 胜负联合回归 ===")
        n = len(res) + len(D["errors"])
        valid_base = guard.get("basis", {}).get("valid_reports", g.get("n"))
        valid_case = sum(v is not None for v in rlist)
        print(f"有效场次 {valid_case}/{n}  r均值 {mean:.6f} (基线 {g['mean']:.6f}) "
              f" r>=0.8占比 {ge08:.2%} (基线 {g['ge08_ratio']:.2%})")
        fails = []
        if mean < g["mean"] - args.tol:
            fails.append(f"r均值低于容差范围 {args.tol}")
        if ge08 < g["ge08_ratio"] - args.tol:
            fails.append(f"r>=0.8占比低于容差范围 {args.tol}")
        case_fails = []
        if baseline.exists():
            by_fingerprint = {fingerprint(c): c for c in reference["observation"]["cases"]}
            guarded = [(row, r, by_fingerprint[fingerprint(row)]) for row, r in zip(res, rlist)
                       if isinstance(r, (int, float)) and by_fingerprint.get(fingerprint(row), {}).get("independent") is False]
        else:
            guarded = [(row, r, {}) for row, r in zip(res, rlist) if (row.get("report_index"), row.get("seed")) in {
                (i, guard["basis"]["seed"]) for i in guard["highfid_indices"]}]
        baseline_by_index = {str(index): value for index, value in zip(
            guard["highfid_indices"], guard["highfid_r"])}
        for row, v, expected in guarded:
            base_r = row.get("baseline_r") if row.get("baseline_r") is not None else expected.get("baseline_r", expected.get("highfid_r")) if baseline.exists() else baseline_by_index.get(str(row["report_index"]))
            if base_r is None:
                raise ValueError("形状守护缺少逐场基线")
            if v is None or v < base_r - args.tol_unit:
                case_fails.append((fingerprint(row), base_r, v))
        if case_fails:
            fails.append(f"高保真守护 {len(case_fails)} 场掉线")
        else:
            print(f"[OK] 高保真守护 {len(guarded)} 场均达标")
        wins = sum(bool(r["winner_matches"]) for r in res)
        blind_names = set(BLIND_REPLAYS)
        blind_rows = [r for r in res if Path(r["path"]).name in blind_names]
        blind_ok = sum(bool(r["winner_matches"]) for r in blind_rows)
        print(f"胜负：{wins}/{n} = {wins/n:.2%}（门槛 {args.min_ratio:.2%}，{args.min_wins} 胜）"
              f"；盲测 {blind_ok}/{len(blind_rows)}（门槛 {args.min_blind_wins} 胜）")
        if wins / n < args.min_ratio or wins < args.min_wins:
            fails.append("全量胜负不达标")
        if blind_ok < args.min_blind_wins or len(blind_rows) != 24:
            fails.append("盲测胜负不达标或场数改变")
        for name, minimum in guard.get("global_ratios", {}).items():
            actual = summary_value(D, name, blind_names)
            if actual < minimum:
                fails.append(f"{name} {actual}<{minimum} 零回归门槛")
        for msg in fails:
            print(f"[FAIL] {msg}")
        for key, br, now in case_fails[:8]:
            print(f"   {key} 基线r={br:.3f} 现在={now}")
        print("结果:", "FAIL" if fails else "PASS")
        return 1 if fails else 0
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

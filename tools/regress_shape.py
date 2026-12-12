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
import argparse, json, math, subprocess, sys
from pathlib import Path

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
    return sum((x[i] - mx) * (y[i] - my) for i in range(n)) / (sx * sy)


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
    args = ap.parse_args()

    guard = json.load(open(GUARD, encoding="utf-8"))

    if args.json:
        path = args.json
    else:
        path = ROOT / "work" / "_regress_tmp.json"
        cmd = [sys.executable, str(ROOT / "tools" / "replay_diff.py"),
               "--all", "--json-out", str(path), "--seed", str(args.seed)]
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
        rc = proc.returncode
        if rc != 0:
            print(proc.stdout[-1000:])
            print(proc.stderr[-1000:])
            sys.exit(rc)

    D = json.load(open(path, encoding="utf-8"))
    res = D.get("results") or []
    rlist = [battle_r(r) for r in res]
    rs = [v for v in rlist if v is not None]
    if not rs:
        print("无有效相关性")
        sys.exit(2)

    mean = sum(rs) / len(rs)
    ge08 = sum(1 for v in rs if v >= 0.8) / len(rs)
    g = guard["global"]
    print("=== Shape 回归 ===")
    print(f"场次 {len(rs)}  r均值 {mean:.4f} (基线 {g['mean']:.4f}) "
          f" r>=0.8占比 {ge08:.1%} (基线 {g['ge08_ratio']:.1%})")
    ok = True
    if mean < g["mean"] - args.tol:
        print(f"[FAIL] r均值下降超过 {args.tol}")
        ok = False
    if ge08 < g["ge08_ratio"] - args.tol:
        print(f"[FAIL] r>=0.8占比下降超过 {args.tol}")
        ok = False

    fails = []
    for idx, br in zip(guard["highfid_indices"], guard["highfid_r"]):
        v = rlist[idx] if idx < len(rlist) else None
        if v is None or v < br - args.tol_unit:
            fails.append((idx, br, v))
    if fails:
        ok = False
        print(f"[FAIL] {len(fails)} 场高保真守护掉线，例：")
        for idx, br, v in fails[:8]:
            print(f"   idx={idx} 基线r={br:.3f} 现在={('None' if v is None else format(v, '.3f'))}")
    else:
        print(f"[PASS] 高保真守护集 {len(guard['highfid_indices'])} 场全部达标")

    print("结果:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

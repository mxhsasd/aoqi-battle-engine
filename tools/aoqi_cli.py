# -*- coding: utf-8 -*-
"""奥奇传说战斗引擎 · 统一 CLI。

子命令：
    serve     启动本地可视化工作台
    compare   官方战报 vs 引擎逐行动对比（打印首差）
    sim       九宫格摆阵多 seed 胜率模拟
    solve     一键自动破阵（后台搜索 + 实时 Top-5）

示例：
    python tools/aoqi_cli.py serve --port 8765 --open
    python tools/aoqi_cli.py compare --replay "F:/奥奇传说/战斗回放1.json" --index 0
    python tools/aoqi_cli.py sim --lineup "恒规秩序·龙尊@1,1" "万灵神冕·究@1,0" --seeds 10
    python tools/aoqi_cli.py solve --enemy-replay "F:/奥奇传说/战斗回放17.json" --iterations 40
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _parse_lineup(items):
    """把 "名字@x,y" 或 "名字:x,y" 解析成 [{'name','x','y'}]。"""
    out = []
    for raw in items or []:
        text = str(raw).strip()
        if not text:
            continue
        sep = "@" if "@" in text else (":" if ":" in text else None)
        if sep is None:
            continue
        name, slot = text.rsplit(sep, 1)
        parts = slot.replace(" ", "").split(",")
        if len(parts) != 2:
            continue
        try:
            out.append({"name": name.strip(), "x": int(parts[0]), "y": int(parts[1])})
        except ValueError:
            continue
    return out


def _fmt_grid(units, *, mirror_x=False):
    grid = [[None] * 3 for _ in range(3)]
    for u in units:
        x, y = int(u["x"]), int(u["y"])
        uid = u.get("uid")
        label = f"{u['name'][:8]}({int(uid)})" if uid is not None else u['name'][:10]
        if 0 <= x < 3 and 0 <= y < 3:
            grid[y][x] = label
    x_order = range(2, -1, -1) if mirror_x else range(3)
    x_names = {0: "前排", 1: "中排", 2: "后排"}
    lines = ["  " + " | ".join(f"{x_names[x]}(x={x})" for x in x_order)]
    for y in range(3):
        cells = [grid[y][x] or "·" for x in x_order]
        y_name = ("上", "中", "下")[y]
        lines.append(f"y={y}({y_name})  " + " | ".join(cells))
    return "\n".join(lines)


def cmd_serve(args) -> int:
    from workbench.server import main as server_main

    argv = ["--host", args.host, "--port", str(args.port)]
    if args.open:
        argv.append("--open")
    return server_main(argv)


def cmd_compare(args) -> int:
    from workbench import service

    res = service.compare_replay(args.replay, args.index, args.seed, trial=args.trial)
    print(f"战报: {res['path']}  report_index={res['report_index']}  seed={res['seed']}")
    print(f"面板: {'官方试用' if res.get('trial') else '普通满配'}")
    print(f"官方胜方: {res['official_winner']}   引擎胜方: {res['engine_winner']}   "
          f"一致: {'是' if res['winner_matches'] else '否'}")
    print("己方(team0):")
    print(_fmt_grid(res["team0"], mirror_x=True))
    print("敌方(team1):")
    print(_fmt_grid(res["team1"]))
    fd = res.get("first_divergence")
    if fd:
        print(f"首个分叉: {json.dumps(fd, ensure_ascii=False, default=str)}")
    else:
        print("首个分叉: 无（逐行动完全一致）")
    print(f"时间轴步数: 官方 {len(res['timeline'])} 行")
    for row in res["timeline"][: args.head]:
        off, eng = row["official"], row["engine"]
        mark = "≠" if row["divergent"] else "="
        def brief(t):
            if not t:
                return "-"
            tgt = t.get("targets") or []
            keys = ",".join(str(x.get("key", x)) for x in tgt) if isinstance(tgt, list) else str(tgt)
            return f"si={t.get('skill_id')} tgt={keys}"
        print(f"  {mark} #{row['index']:<3} 官方 {brief(off)}   |  引擎 {brief(eng)}")
    return 0


def cmd_sim(args) -> int:
    from workbench import service

    lineup = _parse_lineup(args.lineup)
    if not lineup:
        print("错误：--lineup 为空或格式不对，示例 \"恒规秩序·龙尊@1,1\"", file=sys.stderr)
        return 2
    enemy_lineup = _parse_lineup(args.enemy)
    t0 = time.time()
    res = service.simulate(
        lineup,
        seeds=args.seeds,
        base_seed=args.seed,
        enemy_lineup=enemy_lineup,
        enemy_replay=args.enemy_replay,
        enemy_report_index=args.enemy_index,
        trial=args.trial,
    )
    print(f"己方阵容 {len(lineup)} 人:")
    print(_fmt_grid(res["player_lineup"], mirror_x=True))
    print(f"敌方来源: {res['enemy_source']}")
    print(f"面板: {'官方试用' if res.get('trial') else '普通满配'}")
    print(f"seed: {res['seeds'][0]}..{res['seeds'][-1]}  局数: {len(res['games'])}")
    print(f"胜率: {res['win_rate']*100:.1f}%  ({res['wins']}胜 {res['losses']}负)  "
          f"平均回合: {res['avg_rounds']}")
    print(f"耗时: {time.time()-t0:.2f}s")
    for g in res["games"]:
        print(f"  seed={g['seed']:<4} winner={g['winner']} rounds={g['rounds']:<3} "
              f"team0_hp={g['team0_hp_left']:<12} team1_hp={g['team1_hp_left']}")
    detail = res.get("detail")
    if detail and args.verbose:
        print(f"--- seed={detail['seed']} 逐行动日志（前 {args.head} 步）---")
        for st in (detail.get("log") or [])[: args.head]:
            hits = "; ".join(
                f"{h['target_name']} -{h['to_hp']}"
                + ("(暴击)" if h.get("crit") else "")
                + ("(格挡)" if h.get("block") else "")
                for h in st.get("hits") or []
            )
            print(f"  R{st['big_round']} T{st['team_id']} {st['actor_name']} "
                  f"si={st['skill_id']} {'超杀' if st['is_super'] else '普攻'} → {hits}")
    return 0


def cmd_solve(args) -> int:
    from workbench import service

    enemy_lineup = _parse_lineup(args.enemy)
    pool = [p.strip() for p in (args.pool or "").split(",") if p.strip()]
    exclude = [p.strip() for p in (args.exclude or "").split(",") if p.strip()]
    start = service.solve_start(
        enemy_lineup=enemy_lineup,
        enemy_replay=args.enemy_replay or None,
        enemy_report_index=args.enemy_index,
        pool=pool,
        exclude=exclude,
        iterations=args.iterations,
        time_limit=args.time_limit,
        verify_seeds=args.verify_seeds,
        search_seeds=args.search_seeds,
        base_seed=args.seed,
        trial=args.trial,
    )
    job_id = start["job_id"]
    print(f"已启动作业 {job_id}（iterations={args.iterations} time_limit={args.time_limit}s）")
    print(f"面板: {'官方试用' if args.trial else '普通满配'}")
    last_progress = -1.0
    while True:
        st = service.solve_status(job_id)
        if not st.get("ok"):
            print(f"作业查询失败: {st}", file=sys.stderr)
            return 3
        p = st.get("progress") or 0.0
        if p - last_progress >= 0.2 or st["status"] in ("done", "error", "cancelled"):
            last_progress = p
            print(f"  状态={st['status']} 进度={p*100:.0f}% 已评估={st['evaluated']} "
                  f"耗时={st['elapsed']}s")
        if st["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(0.4)
    if st["status"] == "error":
        print(f"作业失败: {st.get('error')}", file=sys.stderr)
        return 4
    top = st.get("top") or []
    print(f"\nTop-{len(top)} 破阵方案：")
    for i, cand in enumerate(top, 1):
        print(f"#{i} 验证胜率 {cand.get('verify_win_rate', 0)*100:.0f}% "
              f"(搜索 {cand.get('search_win_rate', 0)*100:.0f}%) "
              f"敌方残留 {cand.get('enemy_hp_left')}"
              f" verify_seeds={cand.get('verify_games')}")
        print(_fmt_grid(cand["lineup"], mirror_x=True))
    if args.json:
        print(json.dumps({"job_id": job_id, "top": top}, ensure_ascii=False, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="aoqi_cli",
        description="奥奇传说战斗引擎 · 统一命令行（serve / compare / sim / solve）",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", help="启动本地可视化工作台")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="自动打开浏览器")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("compare", help="官方 vs 引擎逐行动对比")
    p.add_argument("--replay", required=True, help="战报路径")
    p.add_argument("--index", type=int, default=0, help="report_index，默认 0")
    p.add_argument("--seed", type=int, default=None, help="引擎 RNG seed，默认 42")
    p.add_argument("--trial", action="store_true", help="双方使用官方试用面板 trial=True")
    p.add_argument("--head", type=int, default=12, help="打印前 N 条时间轴")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("sim", help="九宫格摆阵多 seed 胜率模拟")
    p.add_argument("--lineup", nargs="+", metavar="名字@x,y", help="己方站位，如 \"恒规秩序·龙尊@1,1\"")
    p.add_argument("--enemy", nargs="*", metavar="名字@x,y", help="敌方站位（留空则用官方 PVP 满配敌阵）")
    p.add_argument("--enemy-replay", default=None, help="从战报导入敌方阵容")
    p.add_argument("--enemy-index", type=int, default=0, help="敌方战报 report_index")
    p.add_argument("--seeds", type=int, default=1, help="对局数，默认 1")
    p.add_argument("--seed", type=int, default=42, help="基准 seed，默认 42")
    p.add_argument("--head", type=int, default=15, help="verbose 时打印前 N 步")
    p.add_argument("--verbose", action="store_true", help="打印逐行动日志")
    p.add_argument("--trial", action="store_true", help="双方使用官方试用面板 trial=True")
    p.set_defaults(func=cmd_sim)

    p = sub.add_parser("solve", help="一键自动破阵")
    p.add_argument("--enemy", nargs="*", metavar="名字@x,y", help="敌方站位（留空则用官方 PVP 满配敌阵）")
    p.add_argument("--enemy-replay", default=None, help="从战报导入敌方阵容")
    p.add_argument("--enemy-index", type=int, default=0)
    p.add_argument("--pool", default="", help="可选精灵池，逗号分隔；默认常用高战池")
    p.add_argument("--exclude", default="", help="排除精灵，逗号分隔")
    p.add_argument("--iterations", type=int, default=60)
    p.add_argument("--time-limit", type=float, default=120.0)
    p.add_argument("--verify-seeds", type=int, default=5)
    p.add_argument("--search-seeds", type=int, default=2)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--trial", action="store_true", help="双方使用官方试用面板 trial=True")
    p.add_argument("--json", action="store_true", help="额外输出机器可读 JSON")
    p.set_defaults(func=cmd_solve)

    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())

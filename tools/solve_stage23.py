from __future__ import annotations

import copy
import argparse
import json
import os
import random
import sys
import time
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.data_loader import load_battle_from_replay, load_pet_stats
from engine.runner import BattleEngine
from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit
from tools import solve_challenge as base

REPLAYS = {
    2: (r"F:\奥奇传说\战斗回放2.json", 1),
    3: (r"F:\奥奇传说\战斗回放3.json", 0),
}
PREFERRED = [
    "万灵神冕·究", "恒规秩序·龙尊", "时朔天神·诺亚", "万始归终·极",
    "神剑重锋·龙神", "终愿希望·夏因", "壮志承运·青云", "神预天命·女帝",
    "以撒", "乾坤", "噩礼丝", "帝一鸣", "光龙", "大天使",
]


def load_stage(stage: int):
    path, report_index = REPLAYS[stage]
    replay = load_battle_from_replay(path, report_index=report_index)
    if replay.challenge is None:
        raise RuntimeError(f"第{stage}关回放未提供挑战规则")
    return replay


def evaluate(lineup, pets, cname_to_rid, replay, seeds):
    wins = 0
    enemy_hp = alive = rounds = 0.0
    for seed in seeds:
        team0, soul0 = base.build_player_side(lineup, pets, cname_to_rid)
        # 每局单独复制回放单位、魂状态和规则关联对象，避免状态污染。
        team1 = copy.deepcopy(replay.team1_units)
        soul1 = copy.deepcopy(replay.soul1)
        engine = BattleEngine(
            team0, team1, soul0, soul1,
            team0_speed=sum(u.speed for u in team0 if not u.is_contract and not u.is_envoy),
            team1_speed=replay.team1_speed,
            rng=random.Random(seed),
            challenge=copy.deepcopy(replay.challenge),
            hero_skills={1: replay.hero_skills[1]} if 1 in replay.hero_skills else {},
        )
        result = engine.run()
        wins += result.winner == 0
        enemy_hp += sum(max(0.0, u.hp) for u in engine.sides[1].units if u.alive)
        alive += len(engine.sides[0].alive_units())
        rounds += result.big_rounds_played
    n = len(seeds)
    return (wins / n, enemy_hp / n, alive / n, rounds / n)


def metrics_key(m):
    return (m[0], -m[1], m[2], -m[3])


def generate_candidates(pets, pool, contracts, rng, count=800):
    pool_set = set(pool)
    soul_pool = [name for name in pool if name in base.SOUL_NAME_TO_PBID]
    non_souls = [name for name in pool if name not in base.ALL_LINGCHU_RESONATORS]
    heroes = [name for name in pool if "超级英雄" in pets[name].get("role", "") or "元素英雄" in pets[name].get("role", "")]
    priority = [name for name in PREFERRED if name in pool_set]
    candidates = []
    seen = set()
    attempts = 0
    while len(candidates) < count and attempts < count * 200:
        attempts += 1
        soul = rng.choice(soul_pool)
        hero_pool = [h for h in heroes if h not in base.ALL_LINGCHU_RESONATORS]
        hero = rng.choice(hero_pool)
        chosen = [soul, hero]
        preferred = [x for x in priority if x not in chosen]
        ordinary = [x for x in non_souls if x not in chosen]
        rng.shuffle(preferred)
        rng.shuffle(ordinary)
        for name in preferred[:rng.randint(0, min(4, len(preferred)))]:
            if len(chosen) < 6 and name not in chosen:
                chosen.append(name)
        rng.shuffle(ordinary)
        for name in ordinary:
            if len(chosen) == 6:
                break
            if name not in chosen:
                chosen.append(name)
        slots = rng.sample(base.SLOTS_9, 6)
        lineup = list(zip(chosen, slots))
        contract_options = [c for s in chosen for c in contracts.get(s, []) if c not in chosen and c not in base.ALL_LINGCHU_RESONATORS]
        if contract_options and rng.random() < 0.15:
            available = [s for s in base.SLOTS_9 if s not in slots]
            if available:
                lineup.append((rng.choice(contract_options), rng.choice(available)))
        if base.is_strictly_valid_lineup(lineup, pets, contracts):
            key = tuple(sorted((name, pos) for name, pos in lineup))
            if key not in seen:
                seen.add(key)
                candidates.append(lineup)
    if len(candidates) < count:
        raise RuntimeError(f"只生成 {len(candidates)} 组合法候选，目标 {count}")
    return candidates


def serialize_lineup(lineup, pets):
    hero = base.check_hero_skill_condition(lineup, pets)
    soul = next((name for name, _ in lineup if name in base.SOUL_NAME_TO_PBID), None)
    contract = next((name for name, _ in lineup[6:]), None)
    return {
        "units": [{"name": name, "position": list(pos), "contract": name == contract} for name, pos in sorted(lineup, key=lambda item: (item[1][1], item[1][0]))],
        "soul": soul,
        "hero_skill": hero,
        "hero_skill_threshold_satisfied": hero is not None,
        "grid": base.format_grid(lineup, pets),
    }


def action_order(lineup, pets, cname_to_rid, replay):
    team0, soul0 = base.build_player_side(lineup, pets, cname_to_rid)
    engine = BattleEngine(
        team0, copy.deepcopy(replay.team1_units), soul0, copy.deepcopy(replay.soul1),
        team1_speed=replay.team1_speed,
        rng=random.Random(200),
        challenge=copy.deepcopy(replay.challenge),
        hero_skills={1: replay.hero_skills[1]} if 1 in replay.hero_skills else {},
    )
    engine.run()
    first_seen = []
    known = set()
    for step in engine.log.steps:
        if step.team_id == 0 and step.actor_uid in range(101, 101 + len(lineup)) and step.actor_uid not in known:
            known.add(step.actor_uid)
            first_seen.append(step.actor_uid - 101)
    return {index: order + 1 for order, index in enumerate(first_seen)}


def format_ordered_grid(lineup, pets, order_by_index, contract_names=None):
    contract_names = set(contract_names or ())
    grid = {(x, y): "—" for x, y in base.SLOTS_9}
    for index, (name, (x, y)) in enumerate(lineup):
        short = name.split("·")[-1]
        role = next((r[1] for r in ("神攻", "神盾", "神速", "神平衡") if r in pets[name].get("role", "")), "")
        mark = "契" if name in contract_names else ""
        order = order_by_index.get(index, "未出手")
        grid[(x, y)] = f"{order}.{short}{mark}({role})"
    return "\n".join("    " + " | ".join(f"{grid[(x, y)]:^18s}" for x in range(3)) for y in range(3))


def solve(stage: int, pets, cname_to_rid, pool, contracts, candidate_count=800):
    started = time.time()
    replay = load_stage(stage)
    rng = random.Random(20261202 + stage)
    candidates = generate_candidates(pets, pool, contracts, rng, count=candidate_count)
    quick = []
    for lineup in candidates:
        m = evaluate(lineup, pets, cname_to_rid, replay, [42, 7])
        quick.append((metrics_key(m), lineup, m))
    quick.sort(key=lambda row: row[0], reverse=True)

    retested = []
    for _, lineup, _ in quick[:25]:
        m = evaluate(lineup, pets, cname_to_rid, replay, list(range(100, 120)))
        retested.append((metrics_key(m), lineup, m))
    retested.sort(key=lambda row: row[0], reverse=True)

    # Top3 iterative hill-climb, retaining strict legality after every move.
    refinement_pool = list(dict.fromkeys(
        [n for n in PREFERRED if n in pool]
        + [n for n in base.CORE_SYNERGY_NAMES + base.CONTROL_SOUL_NAMES if n in pool]
    ))
    refined = []
    for _, original, _ in retested[:3]:
        best = list(original)
        best_m = evaluate(best, pets, cname_to_rid, replay, list(range(100, 120)))
        for i in range(len(best)):
            for j in range(i + 1, len(best)):
                trial = list(best)
                trial[i] = (best[i][0], best[j][1])
                trial[j] = (best[j][0], best[i][1])
                m = evaluate(trial, pets, cname_to_rid, replay, list(range(100, 120)))
                if metrics_key(m) > metrics_key(best_m):
                    best, best_m = trial, m
        for i in range(min(6, len(best))):
            used = {name for j, (name, _) in enumerate(best) if j != i}
            for name in refinement_pool:
                if name in used:
                    continue
                trial = list(best)
                trial[i] = (name, best[i][1])
                if not base.is_strictly_valid_lineup(trial, pets, contracts):
                    continue
                m = evaluate(trial, pets, cname_to_rid, replay, list(range(100, 120)))
                if metrics_key(m) > metrics_key(best_m):
                    best, best_m = trial, m
        refined.append((metrics_key(best_m), best, best_m))
    refined.sort(key=lambda row: row[0], reverse=True)

    finals = []
    for _, lineup, _ in refined:
        m = evaluate(lineup, pets, cname_to_rid, replay, list(range(200, 250)))
        orders = action_order(lineup, pets, cname_to_rid, replay)
        lineup_data = serialize_lineup(lineup, pets)
        lineup_data["action_order"] = [
            {"order": orders.get(index), "name": name, "position": list(pos), "contract": index >= 6}
            for index, (name, pos) in enumerate(lineup)
        ]
        lineup_data["ordered_grid"] = format_ordered_grid(
            lineup, pets, orders,
            contract_names={name for index, (name, _) in enumerate(lineup) if index >= 6},
        )
        finals.append({"metrics_50": {"win_rate": m[0], "enemy_average_remaining_hp": m[1], "player_average_alive": m[2], "average_big_rounds": m[3]}, "lineup": lineup_data})
    finals.sort(key=lambda row: (row["metrics_50"]["win_rate"], -row["metrics_50"]["enemy_average_remaining_hp"], row["metrics_50"]["player_average_alive"], -row["metrics_50"]["average_big_rounds"]), reverse=True)
    result = {
        "stage": stage,
        "replay": replay.path,
        "report_index": REPLAYS[stage][1],
        "enemy_units": [{"name": u.name, "race_id": u.race_id, "uid": u.uid, "position": [u.x, u.y], "hp_max": u.hp_max} for u in replay.team1_units],
        "enemy_speed": replay.team1_speed,
        "enemy_hero_skill": replay.hero_skills.get(1),
        "challenge": replay.challenge.__dict__,
        "candidate_count": len(candidates),
        "quick_seed_metrics": [[{"win_rate": m[0], "enemy_average_remaining_hp": m[1], "player_average_alive": m[2], "average_big_rounds": m[3]} for _, _, m in quick[:25]]],
        "retest_seed_range": [100, 119],
        "final_seed_range": [200, 249],
        "top3": finals,
        "elapsed_seconds": time.time() - started,
    }
    output = os.path.join(ROOT, "work", f"solve_stage{stage}_result.json")
    with open(output, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=lambda value: value.__dict__)
    print(f"Stage {stage}: {len(candidates)} 初筛, 回放 {replay.path} report_index={REPLAYS[stage][1]}, 结果 {output}")
    for rank, item in enumerate(finals, 1):
        m = item["metrics_50"]
        lu = [(unit["name"], tuple(unit["position"])) for unit in item["lineup"]["units"]]
        print(f"Top {rank}: 胜率={m['win_rate']:.1%} 敌剩血={m['enemy_average_remaining_hp']:,.0f} 存活={m['player_average_alive']:.2f} 回合={m['average_big_rounds']:.2f}")
        print(f"通灵师={item['lineup']['soul']} 英雄技={item['lineup']['hero_skill']} 门槛={item['lineup']['hero_skill_threshold_satisfied']}")
        print(item["lineup"]["ordered_grid"])
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", type=int, choices=(2, 3), action="append")
    parser.add_argument("--samples", type=int, default=800)
    args = parser.parse_args()
    db = load_pet_stats()
    pets = db["pets"]
    cname_to_rid = base.resolve_race_map(pets, db["by_race_id"])
    pool = [name for name, stats in pets.items() if not stats.get("is_low_build") and get_handler_for_unit(0, name) is not DEFAULT_HANDLER]
    pool_set = set(pool)
    contract_path = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")
    contracts_raw = json.load(open(contract_path, encoding="utf-8")).get("lingchu_contracts", {}) if os.path.exists(contract_path) else {}
    contracts_raw.setdefault("断界终湮·路因加德", []).append("终湮魔誓·路因加德")
    contracts = {summoner: [c for c in summons if c in pool_set] for summoner, summons in contracts_raw.items() if summoner in pool_set and any(c in pool_set for c in summons)}
    for stage in (args.stage or [2, 3]):
        solve(stage, pets, cname_to_rid, pool, contracts, candidate_count=args.samples)


if __name__ == "__main__":
    main()

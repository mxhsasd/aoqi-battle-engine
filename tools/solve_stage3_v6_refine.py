from __future__ import annotations

"""定向精调 v5 Top 1 的真实练度阵容。

本脚本只调用 solve_stage3_targeted 的真实面板构造器和引擎接口，
不修改 engine，也不启用 SWF/full_stars 覆盖。
"""

import copy
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine
from tools import solve_stage3_targeted as base


REPLAY_PATH = r"F:\奥奇传说\战斗回放3.json"
V5_RESULT_PATH = os.path.join(ROOT, "work", "solve_stage3_v5_real_result.json")
OUT_PATH = os.path.join(ROOT, "work", "solve_stage3_v6_refine.json")
STAGE1_SEEDS = list(range(0, 10))
STAGE2_SEEDS = list(range(100, 120))
FINAL_SEEDS = list(range(200, 300))
MIN_SPEED = base.MIN_SPEED

FIXED_NAMES = {
    "万灵神冕·究",
    "天鹰守域·阿瑞斯",
    "万始归终·极",
    "时朔天神·诺亚",
    "恒规秩序·龙尊",
    "终愿希望·夏因",
}
FOCUS_REPLACEMENTS = [
    "造赋王者·以撒", "壮志承运·青云", "虚构神权·奈非利塔",
    "终骸噬神·薄伽丘", "神剑重锋·龙神", "五行御玄·乾坤",
    "鸣戾惊雷·噩礼丝", "终答学神·帝一鸣", "神预天命·女帝",
    "无终轮回·正理",
]


def engine_hashes():
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(ROOT, "engine").rglob("*.py"))
    }


def lineup_from_v5(v5):
    top = v5["top3"][0]
    lineup = [
        (member["name"], tuple(member["position"]))
        for member in top["members"]
    ]
    return lineup, top.get("hero_skill_id")


def total_enemy_remaining(engine):
    # Dead units contribute zero; this is the total remaining HP visible at the
    # end of each combat and is therefore also zero on a complete victory.
    return sum(max(0.0, float(unit.hp)) for unit in engine.sides[1].units)


def evaluate_refine(lineup, skill_id, pets, cname_to_rid, replay, seeds, cache):
    key = (tuple((name, tuple(pos)) for name, pos in lineup), skill_id, tuple(seeds))
    if key in cache:
        return cache[key]
    wins = 0
    enemy_remaining = []
    player_alive = []
    rounds = []
    for seed in seeds:
        team0, soul0, _companion = base.build_player_team(lineup, pets, cname_to_rid)
        team1 = copy.deepcopy(replay.team1_units)
        soul1 = copy.deepcopy(replay.soul1)
        skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
        if skill_id is not None:
            skills[0] = skill_id
        engine = BattleEngine(
            team0,
            team1,
            soul0,
            soul1,
            team0_speed=base.lineup_speed(lineup, pets),
            team1_speed=replay.team1_speed,
            rng=random.Random(seed),
            challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills,
        )
        result = engine.run()
        wins += int(result.winner == 0)
        enemy_remaining.append(total_enemy_remaining(engine))
        player_alive.append(sum(unit.alive for unit in engine.sides[0].units
                                if 101 <= unit.uid <= 107))
        rounds.append(float(result.big_rounds_played))
    n = float(len(seeds))
    metrics = {
        "wins": wins,
        "battles": len(seeds),
        "win_rate": wins / n,
        "enemy_average_remaining_hp": sum(enemy_remaining) / n,
        "enemy_minimum_remaining_hp": min(enemy_remaining),
        "player_average_alive": sum(player_alive) / n,
        "average_big_rounds": sum(rounds) / n,
    }
    cache[key] = metrics
    return metrics


def score(metrics):
    return (
        metrics["win_rate"],
        -metrics["enemy_average_remaining_hp"],
        metrics["player_average_alive"],
        -metrics["average_big_rounds"],
    )


def evaluate_all_skills(lineup, seeds, pets, cname_to_rid, replay, cache):
    options = base.hero_skill_options(lineup, pets)
    return [
        (evaluate_refine(lineup, skill_id, pets, cname_to_rid, replay, seeds, cache),
         skill_id)
        for skill_id, _owner in options
    ]


def best_for_lineup(lineup, seeds, pets, cname_to_rid, replay, cache, fallback_skill=None):
    trials = evaluate_all_skills(lineup, seeds, pets, cname_to_rid, replay, cache)
    if not trials:
        return None
    return max(trials, key=lambda row: score(row[0]))


def fixed_skeleton_candidates(pets, owned, contracts, top_lineup):
    positions = {name: pos for name, pos in top_lineup}
    seventh_position = positions["造物铸生·以撒"]
    # Keep the six v5 core positions and only replace the seventh main unit.
    fixed_order = [
        ("万始归终·极", positions["万始归终·极"]),
        ("万灵神冕·究", positions["万灵神冕·究"]),
        ("天鹰守域·阿瑞斯", positions["天鹰守域·阿瑞斯"]),
        ("恒规秩序·龙尊", positions["恒规秩序·龙尊"]),
        ("终愿希望·夏因", positions["终愿希望·夏因"]),
    ]
    contract = ("时朔天神·诺亚", positions["时朔天神·诺亚"])
    candidates = []
    skipped = []
    for name in sorted(owned):
        if name in FIXED_NAMES or name not in pets:
            continue
        lineup = fixed_order + [(name, seventh_position), contract]
        if not base.is_targeted_valid(lineup, pets, contracts):
            skipped.append({"name": name, "reason": "strict_validity_or_speed_or_skill"})
            continue
        candidates.append(lineup)

    # Ensure the named focus pool is considered explicitly when owned. This is
    # diagnostic only; account ownership remains a hard condition.
    focus_status = {
        name: {
            "owned": name in owned,
            "included": any(name in {n for n, _ in lineup} for lineup in candidates),
        }
        for name in FOCUS_REPLACEMENTS
    }
    return candidates, skipped, focus_status


def positional_hill(start, pets, owned, contracts, cname_to_rid, replay, cache):
    lineup, skill_id, metrics = start
    current = list(lineup)
    current_skill = skill_id
    # Re-score the stage-1 survivor on the exact stage-2 seed window before
    # comparing neighbors; otherwise a lucky 10-seed score could dominate a
    # genuine 20-seed improvement.
    current_metrics = evaluate_refine(
        current, current_skill, pets, cname_to_rid, replay, STAGE2_SEEDS, cache
    )
    passes = 0
    while passes < 4:
        passes += 1
        improved = False
        trials = base.nearby_layouts(current)
        for trial in trials:
            if not base.is_targeted_valid(trial, pets, contracts):
                continue
            best = best_for_lineup(trial, STAGE2_SEEDS, pets, cname_to_rid, replay, cache)
            if best is None:
                continue
            trial_metrics, trial_skill = best
            if score(trial_metrics) > score(current_metrics):
                current, current_skill, current_metrics = list(trial), trial_skill, trial_metrics
                improved = True
        if not improved:
            break
    return {
        "lineup": current,
        "skill_id": current_skill,
        "metrics_20": current_metrics,
        "passes": passes,
    }


def replacement_neighbors(state, pets, owned, contracts, cname_to_rid, replay, cache):
    lineup = state["lineup"]
    # Only 夏因 and the original seventh slot are replaceable in this phase.
    replace_indices = [
        index for index, (name, _pos) in enumerate(lineup[:6])
        if name == "终愿希望·夏因"
    ]
    seventh_index = next((index for index, (name, _pos) in enumerate(lineup[:6])
                          if name not in FIXED_NAMES), None)
    if seventh_index is not None:
        replace_indices.append(seventh_index)
    pool = sorted(set(owned) & set(pets))
    out = [state]
    for index in sorted(set(replace_indices)):
        old_name, position = lineup[index]
        for replacement in pool:
            if replacement == old_name:
                continue
            if replacement in {name for i, (name, _pos) in enumerate(lineup) if i != index}:
                continue
            trial = list(lineup)
            trial[index] = (replacement, position)
            if not base.is_targeted_valid(trial, pets, contracts):
                continue
            best = best_for_lineup(trial, STAGE2_SEEDS, pets, cname_to_rid, replay, cache)
            if best is None:
                continue
            metrics, skill = best
            out.append({"lineup": trial, "skill_id": skill, "metrics_20": metrics,
                        "passes": state.get("passes", 0),
                        "replacement": {"index": index, "from": old_name, "to": replacement}})
    return max(out, key=lambda row: score(row["metrics_20"]))


def action_order(lineup, skill_id, pets, cname_to_rid, replay):
    team0, soul0, companion = base.build_player_team(lineup, pets, cname_to_rid)
    skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
    if skill_id is not None:
        skills[0] = skill_id
    engine = BattleEngine(
        team0,
        copy.deepcopy(replay.team1_units),
        soul0,
        copy.deepcopy(replay.soul1),
        team0_speed=base.lineup_speed(lineup, pets),
        team1_speed=replay.team1_speed,
        rng=random.Random(200),
        challenge=copy.deepcopy(replay.challenge),
        hero_skills=skills,
    )
    engine.run()
    order = {}
    for event in engine.log.steps:
        if event.team_id != 0:
            continue
        if event.actor_uid in range(101, 108):
            order.setdefault(event.actor_uid - 101, len(order) + 1)
        elif companion and event.actor_uid == companion["uid"]:
            order.setdefault("companion", len(order) + 1)
    return order, companion


def serialize_final(state, metrics, pets, cname_to_rid, replay, contracts):
    lineup = state["lineup"]
    skill_id = state["skill_id"]
    orders, companion = action_order(lineup, skill_id, pets, cname_to_rid, replay)
    grid = {(x, y): "—" for x, y in base.base.SLOTS_9}
    for index, (name, (x, y)) in enumerate(lineup):
        role = next((r[1] for r in ("神攻", "神盾", "神速", "神平衡")
                     if r in pets[name].get("role", "")), "")
        mark = "契" if index == 6 else ""
        order = orders.get(index, "未出手")
        grid[(x, y)] = f"{order}.{name}{mark}({role})"
    if companion:
        x, y = companion["position"]
        grid[(x, y)] = f"{orders.get('companion', '未出手')}.终湮魔誓·路因加德（伴生）"
    skill_options = base.hero_skill_options(lineup, pets)
    owner = next((owner for sid, owner in skill_options if sid == skill_id), None)
    soul = next((name for name, _ in lineup if name in base.base.SOUL_NAME_TO_PBID), "无")
    _owner_index, contract_owner = base.find_contract_owner(lineup, contracts)
    return {
        "metrics_100": metrics,
        "speed": base.lineup_speed(lineup, pets),
        "soul": soul,
        "hero_skill_id": skill_id,
        "hero_skill_owner": owner,
        "hero_skill_threshold_satisfied": any(sid == skill_id for sid, _ in skill_options),
        "contract_summoner": contract_owner,
        "contract_pet": lineup[6][0],
        "members": [
            {"name": name, "position": list(pos), "contract": index == 6,
             "action_order": orders.get(index)}
            for index, (name, pos) in enumerate(lineup)
        ],
        "auto_companion": companion,
        "ordered_grid": "\n".join(
            "    " + " | ".join(f"{grid[(x, y)]:^22s}" for x in (2, 1, 0))
            for y in range(3)
        ),
    }


def main():
    started = time.time()
    original_hashes = engine_hashes()
    Path(ROOT, "work").mkdir(parents=True, exist_ok=True)
    with open(V5_RESULT_PATH, encoding="utf-8") as handle:
        v5 = json.load(handle)
    if v5.get("status") != "complete" or not v5.get("top3"):
        raise RuntimeError("v5 结果不存在或未完成，拒绝在未通过门禁的状态下精调")

    db = base.load_real_pet_stats()
    pets = db["pets"]
    owned = base.load_owned_pet_names(db)
    cname_to_rid = base.resolve_real_race_map(db)
    replay = load_battle_from_replay(REPLAY_PATH, report_index=0)
    contracts_path = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")
    with open(contracts_path, encoding="utf-8") as handle:
        contracts = json.load(handle).get("lingchu_contracts", {})

    top_lineup, top_skill = lineup_from_v5(v5)
    candidates, skipped, focus_status = fixed_skeleton_candidates(
        pets, owned, contracts, top_lineup
    )
    if not candidates:
        raise RuntimeError("固定 Top1 骨架没有合法第七人候选")
    print(f"第一阶段候选={len(candidates)}，跳过={len(skipped)}", flush=True)
    cache = {}
    stage1 = []
    for index, lineup in enumerate(candidates, 1):
        best = best_for_lineup(lineup, STAGE1_SEEDS, pets, cname_to_rid, replay, cache, top_skill)
        if best is None:
            continue
        metrics, skill = best
        stage1.append({"lineup": lineup, "skill_id": skill, "metrics_10": metrics})
        if index % 20 == 0 or index == len(candidates):
            print(f"第七人初筛 {index}/{len(candidates)}", flush=True)
    stage1.sort(key=lambda row: score(row["metrics_10"]), reverse=True)
    top15 = stage1[:15]
    print("第一阶段 Top15：", flush=True)
    for row in top15:
        names = ",".join(name for name, _ in row["lineup"][:6])
        print(f"  {names} + {row['lineup'][5][0]}  {row['metrics_10']}", flush=True)

    refined = []
    for rank, row in enumerate(top15, 1):
        print(f"第二阶段站位爬山 Top{rank}/15", flush=True)
        refined.append(positional_hill(
            (row["lineup"], row["skill_id"], row["metrics_10"]),
            pets, owned, contracts, cname_to_rid, replay, cache,
        ))
    refined.sort(key=lambda row: score(row["metrics_20"]), reverse=True)

    replaced = []
    for rank, state in enumerate(refined[:5], 1):
        print(f"第二阶段单人替换 Top{rank}/5", flush=True)
        replaced.append(replacement_neighbors(
            state, pets, owned, contracts, cname_to_rid, replay, cache
        ))
    candidates2 = refined + replaced
    unique = {}
    for state in candidates2:
        key = (tuple(sorted(state["lineup"])), state["skill_id"])
        if key not in unique or score(state["metrics_20"]) > score(unique[key]["metrics_20"]):
            unique[key] = state
    finalists = sorted(unique.values(), key=lambda row: score(row["metrics_20"]), reverse=True)[:3]

    final_records = []
    for rank, state in enumerate(finalists, 1):
        print(f"第三阶段 100种子终检 Top{rank}/3", flush=True)
        metrics = evaluate_refine(
            state["lineup"], state["skill_id"], pets, cname_to_rid,
            replay, FINAL_SEEDS, cache,
        )
        record = serialize_final(state, metrics, pets, cname_to_rid, replay, contracts)
        record["stage2_metrics_20"] = state["metrics_20"]
        record["stage2_passes"] = state.get("passes")
        if "replacement" in state:
            record["replacement"] = state["replacement"]
        final_records.append(record)

    final_records.sort(key=lambda row: (
        row["metrics_100"]["win_rate"],
        -row["metrics_100"]["enemy_average_remaining_hp"],
        row["metrics_100"]["player_average_alive"],
        -row["metrics_100"]["average_big_rounds"],
    ), reverse=True)
    result = {
        "stage": 3,
        "status": "complete",
        "search": "v6_refine_v5_top1_real_account",
        "replay": REPLAY_PATH,
        "report_index": 0,
        "fixed_top1_skeleton": [
            {"name": name, "position": list(pos)} for name, pos in top_lineup
        ],
        "fixed_core_names": sorted(FIXED_NAMES),
        "v5_result": V5_RESULT_PATH,
        "stats_source": base.REAL_STATS_PATH,
        "owned_roster_source": r"C:\Users\666\.gemini\antigravity\scratch\aoqi-capture\captures\lingchu_sprites.csv",
        "owned_pet_count": len(owned),
        "candidate_count_stage1": len(candidates),
        "skipped_stage1": skipped,
        "focus_replacement_status": focus_status,
        "stage1_seed_range": [0, 9],
        "stage1_top15": [
            {"metrics_10": row["metrics_10"], "hero_skill_id": row["skill_id"],
             "lineup": [{"name": name, "position": list(pos)} for name, pos in row["lineup"]]}
            for row in top15
        ],
        "stage2_seed_range": [100, 119],
        "stage2_refined_top15": [
            {"metrics_20": row["metrics_20"], "hero_skill_id": row["skill_id"],
             "passes": row.get("passes"),
             "lineup": [{"name": name, "position": list(pos)} for name, pos in row["lineup"]]}
            for row in refined
        ],
        "final_seed_range": [200, 299],
        "top3": final_records,
        "evaluation_count": len(cache),
        "simulated_battles": sum(len(key[2]) for key in cache),
        "engine_unchanged": original_hashes == engine_hashes(),
        "engine_sha256": original_hashes,
        "elapsed_seconds": time.time() - started,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    print(f"结果已保存 {OUT_PATH}", flush=True)
    print(f"engine_unchanged={result['engine_unchanged']} evaluations={len(cache)}", flush=True)
    for rank, record in enumerate(final_records, 1):
        print(f"Top {rank}: {record['metrics_100']} speed={record['speed']:.0f} "
              f"soul={record['soul']} hero={record['hero_skill_id']} {record['hero_skill_owner']}", flush=True)
        print(record["ordered_grid"], flush=True)


if __name__ == "__main__":
    main()

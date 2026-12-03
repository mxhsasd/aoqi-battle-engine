from __future__ import annotations

"""Local refinement of the v7 Stage 3 best lineups on real account panels."""

import hashlib
import json
import os
import random
import sys
import time
import copy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import solve_stage3_targeted as base


V7_RESULT = ROOT / "work" / "solve_stage3_v7_new_lineups.json"
V7_GATE = ROOT / "work" / "solve_stage3_v7_new_lineups_gate.json"
V6_RESULT = ROOT / "work" / "solve_stage3_v6_refine.json"
OUT_PATH = ROOT / "work" / "solve_stage3_v8_refine.json"
REPLAY_PATH = r"F:\奥奇传说\战斗回放3.json"
COARSE_SEEDS = list(range(300, 330))
FINE_SEEDS = list(range(400, 500))
MAX_CANDIDATES = 900
RNG_SEED = 20261202


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def engine_hashes():
    return {
        str(path.relative_to(ROOT)): sha256(path)
        for path in sorted((ROOT / "engine").rglob("*.py"))
    }


def gate_from_v7(v7):
    gate = v7.get("real_panel_gate")
    if not isinstance(gate, dict):
        raise RuntimeError("v7 JSON 缺少真实门禁对象 real_panel_gate")
    if not (gate.get("passed") and gate.get("panel_passed") and gate.get("outcome_passed")):
        raise RuntimeError("v7 真实面板门禁或战果门禁未通过，拒绝搜索")
    rows = gate.get("rows")
    if not isinstance(rows, list) or not rows or not all(row.get("passed") for row in rows):
        raise RuntimeError("v7 门禁缺少完整逐行 passed 证据，拒绝搜索")
    return gate


def lineup_from_record(record):
    return [(member["name"], tuple(member["position"])) for member in record["members"]]


def v7_stats_hash(v7):
    return v7.get("source_sha256", {}).get("data/pet_stats_lingchu169.json")


def add_candidate(candidates, lineup, source, pets, contracts):
    lineup = [(name, tuple(pos)) for name, pos in lineup]
    key = tuple(lineup)
    if key not in candidates and base.is_targeted_valid(lineup, pets, contracts):
        candidates[key] = {"lineup": lineup, "sources": [source]}
    elif key in candidates and source not in candidates[key]["sources"]:
        candidates[key]["sources"].append(source)


def nearby_layouts(lineup):
    occupied = [pos for _, pos in lineup]
    empty = [pos for pos in base.base.SLOTS_9 if pos not in occupied]
    trials = []
    for i in range(7):
        for j in range(i + 1, 7):
            trial = list(lineup)
            trial[i] = (trial[i][0], occupied[j])
            trial[j] = (trial[j][0], occupied[i])
            trials.append(trial)
    for i in range(7):
        for position in empty:
            trial = list(lineup)
            trial[i] = (trial[i][0], position)
            trials.append(trial)
    return trials


def create_candidates(v7, v6, pets, owned, contracts):
    candidates = {}
    starts = []
    for label, result in (("v7", v7), ("v6", v6)):
        for rank, record in enumerate(result.get("top3", []), 1):
            lineup = lineup_from_record(record)
            starts.append((f"{label}_top{rank}", lineup))
            add_candidate(candidates, lineup, f"{label}_top{rank}", pets, contracts)

    replacement_pool = sorted((set(owned) & set(pets)) - set(base.base.ALL_LINGCHU_RESONATORS))
    rng = random.Random(RNG_SEED)
    generated = []
    for source, lineup in starts:
        for layout in nearby_layouts(lineup):
            generated.append((layout, f"{source}:position"))
        generated.extend((layout, f"{source}:replacement") for layout in
                         base.replacement_layouts(lineup, pets, owned, contracts, replacement_pool))

    accepted = 0
    for lineup, source in generated:
        before = len(candidates)
        add_candidate(candidates, lineup, source, pets, contracts)
        accepted += len(candidates) - before

    if len(candidates) < MAX_CANDIDATES:
        remaining = MAX_CANDIDATES - len(candidates)
        attempts = 0
        while remaining and attempts < MAX_CANDIDATES * 150:
            attempts += 1
            source, template = rng.choice(starts)
            trial = list(template)
            mode = rng.choice(("position", "replace", "contract"))
            if mode == "position":
                i, j = rng.sample(range(7), 2)
                trial[i] = (trial[i][0], trial[j][1])
                trial[j] = (trial[j][0], template[i][1])
            elif mode == "replace":
                i = rng.randrange(6)
                used = {name for index, (name, _) in enumerate(trial) if index != i}
                choices = [name for name in replacement_pool if name not in used]
                if not choices:
                    continue
                trial[i] = (rng.choice(choices), trial[i][1])
            else:
                summoner_index, summoner = base.find_contract_owner(trial, contracts)
                if summoner_index is None:
                    continue
                choices = [name for name in contracts.get(summoner, [])
                           if name in owned and name in pets
                           and name not in {member for member, _ in trial[:6]}]
                if not choices:
                    continue
                trial[6] = (rng.choice(choices), trial[6][1])
            before = len(candidates)
            add_candidate(candidates, trial, f"{source}:seeded_{mode}", pets, contracts)
            if len(candidates) > before:
                remaining -= 1

    ordered = list(candidates.values())
    truncated = len(ordered) > MAX_CANDIDATES
    if truncated:
        protected = ordered[:len(starts)]
        remainder = ordered[len(starts):]
        rng.shuffle(remainder)
        ordered = protected + remainder[:MAX_CANDIDATES - len(protected)]
    return ordered, len(generated), accepted, truncated


def score(metrics):
    return (metrics["win_rate"], -metrics["enemy_average_remaining_hp"],
            metrics["player_average_alive"], -metrics["average_big_rounds"])


def eval_record(lineup, skill_id, pets, race_map, replay, seeds, cache):
    key = (tuple((name, tuple(pos)) for name, pos in lineup), skill_id, tuple(seeds))
    if key in cache:
        return cache[key]
    wins = 0
    enemy_hp = alive = rounds = combat_alive = 0.0
    for seed in seeds:
        team0, soul0, _companion = base.build_player_team(lineup, pets, race_map)
        team1 = copy.deepcopy(replay.team1_units)
        soul1 = copy.deepcopy(replay.soul1)
        skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
        if skill_id is not None:
            skills[0] = skill_id
        from engine.runner import BattleEngine
        engine = BattleEngine(
            team0, team1, soul0, soul1,
            team0_speed=base.lineup_speed(lineup, pets),
            team1_speed=replay.team1_speed,
            rng=random.Random(seed),
            challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills,
        )
        result = engine.run()
        wins += int(result.winner == 0)
        enemy_hp += sum(max(0.0, unit.hp) for unit in engine.sides[1].units if unit.alive)
        alive += sum(unit.alive for unit in engine.sides[0].units if 101 <= unit.uid <= 107)
        combat_alive += len(engine.sides[0].alive_units())
        rounds += result.big_rounds_played
    n = float(len(seeds))
    metrics = {
        "wins": wins,
        "battles": len(seeds),
        "win_rate": wins / n,
        "enemy_average_remaining_hp": enemy_hp / n,
        "player_average_alive": alive / n,
        "player_combat_average_alive_including_companion": combat_alive / n,
        "average_big_rounds": rounds / n,
    }
    cache[key] = metrics
    return metrics


def serialize(lineup, skill, metrics, pets, contracts, replay, race_map):
    options = base.hero_skill_options(lineup, pets)
    owner = next((name for sid, name in options if sid == skill), None)
    team, soul, companion = base.build_player_team(lineup, pets, race_map)
    from engine.runner import BattleEngine
    import copy
    engine = BattleEngine(team, copy.deepcopy(replay.team1_units), soul,
                          copy.deepcopy(replay.soul1),
                          team0_speed=base.lineup_speed(lineup, pets),
                          team1_speed=replay.team1_speed,
                          rng=random.Random(200), challenge=copy.deepcopy(replay.challenge),
                          hero_skills={**({1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}), 0: skill})
    engine.run()
    orders = {}
    for event in engine.log.steps:
        if event.team_id == 0:
            if event.actor_uid in range(101, 108):
                orders.setdefault(event.actor_uid - 101, len(orders) + 1)
            elif companion and event.actor_uid == companion["uid"]:
                orders.setdefault("companion", len(orders) + 1)
    _idx, contract_owner = base.find_contract_owner(lineup, contracts)
    grid = {(x, y): "—" for x, y in base.base.SLOTS_9}
    members = []
    for index, (name, pos) in enumerate(lineup):
        role = next((r[1] for r in ("神攻", "神盾", "神速", "神平衡") if r in pets[name].get("role", "")), "")
        order = orders.get(index)
        grid[pos] = f"{order if order is not None else '未出手'}.{name}{'契' if index == 6 else ''}({role})"
        members.append({"name": name, "position": list(pos), "contract": index == 6, "action_order": order})
    if companion:
        grid[companion["position"]] = f"{orders.get('companion', '未出手')}.{companion['name']}（伴生）"
    return {
        "metrics_100": metrics,
        "speed": base.lineup_speed(lineup, pets),
        "soul": next((name for name, _ in lineup if name in base.base.SOUL_NAME_TO_PBID), "无"),
        "hero_skill_id": skill,
        "hero_skill_owner": owner,
        "hero_skill_threshold_satisfied": any(sid == skill for sid, _ in options),
        "contract_summoner": contract_owner,
        "contract_pet": lineup[6][0],
        "members": members,
        "auto_companion": companion,
        "ordered_grid": "\n".join("    " + " | ".join(f"{grid[(x,y)]:^22s}" for x in (2,1,0)) for y in range(3)),
    }


def main():
    started = time.time()
    initial_engine_hashes = engine_hashes()
    v7 = json.loads(V7_RESULT.read_text(encoding="utf-8"))
    v6 = json.loads(V6_RESULT.read_text(encoding="utf-8"))
    separate_gate = json.loads(V7_GATE.read_text(encoding="utf-8"))
    gate = gate_from_v7(v7)
    if not separate_gate.get("passed") or separate_gate.get("rows") != gate.get("rows"):
        raise RuntimeError("v7 独立门禁文件与结果内 real_panel_gate 不一致")
    db = base.load_real_pet_stats()
    panel_hash = sha256(Path(base.REAL_STATS_PATH))
    if v7_stats_hash(v7) != panel_hash:
        raise RuntimeError("当前同步面板 SHA 与 v7 门禁结果记录不一致")
    pets = db["pets"]
    owned = base.load_owned_pet_names(db)
    race_map = base.resolve_real_race_map(db)
    contracts_path = ROOT / "data" / "bwiki_summon_contracts.json"
    contracts = json.loads(contracts_path.read_text(encoding="utf-8")).get("lingchu_contracts", {})
    from engine.data_loader import load_battle_from_replay
    replay = load_battle_from_replay(REPLAY_PATH, report_index=0)
    candidates, generated_count, accepted_count, truncated = create_candidates(v7, v6, pets, owned, contracts)
    if not candidates:
        raise RuntimeError("v7/v6 周边没有找到满足账号拥有、同步面板和严格合法性的阵容")

    cache = {}
    coarse = []
    for idx, candidate in enumerate(candidates, 1):
        lineup = candidate["lineup"]
        for skill, owner in base.hero_skill_options(lineup, pets):
            metrics = eval_record(lineup, skill, pets, race_map, replay, COARSE_SEEDS, cache)
            coarse.append({"lineup": lineup, "skill": skill, "skill_owner": owner,
                           "metrics_30": metrics, "sources": candidate["sources"]})
        if idx % 100 == 0 or idx == len(candidates):
            print(f"30局粗筛 {idx}/{len(candidates)}", flush=True)
    coarse.sort(key=lambda row: score(row["metrics_30"]), reverse=True)

    fine = []
    seen = set()
    for row in coarse:
        key = (tuple(row["lineup"]), row["skill"])
        if key in seen:
            continue
        seen.add(key)
        metrics = eval_record(row["lineup"], row["skill"], pets, race_map, replay, FINE_SEEDS, cache)
        fine.append({**row, "metrics_100": metrics})
        if len(fine) == 20:
            break
    fine.sort(key=lambda row: score(row["metrics_100"]), reverse=True)
    top5 = [serialize(row["lineup"], row["skill"], row["metrics_100"], pets, contracts, replay, race_map)
            for row in fine[:5]]
    unchanged = initial_engine_hashes == engine_hashes()
    result = {
        "stage": 3,
        "status": "complete",
        "search": "v8_local_refine_from_v7_best_real_account",
        "v7_result": str(V7_RESULT),
        "v7_gate_file": str(V7_GATE),
        "v7_gate_evidence": gate,
        "stats_source": str(Path(base.REAL_STATS_PATH)),
        "stats_sha256": panel_hash,
        "owned_roster_source": r"C:\Users\666\.gemini\antigravity\scratch\aoqi-capture\captures\lingchu_sprites.csv",
        "owned_pet_count": len(owned),
        "replay": REPLAY_PATH,
        "report_index": 0,
        "candidate_count": len(candidates),
        "neighbor_layouts_generated": generated_count,
        "neighbor_layouts_accepted_before_sampling": accepted_count,
        "candidate_pool_truncated": truncated,
        "max_candidates": MAX_CANDIDATES,
        "coarse_seed_range": [COARSE_SEEDS[0], COARSE_SEEDS[-1]],
        "coarse_evaluations": len(coarse),
        "coarse_top20": [
            {"metrics_30": row["metrics_30"], "hero_skill_id": row["skill"],
             "hero_skill_owner": row["skill_owner"], "sources": row["sources"],
             "lineup": [{"name": name, "position": list(pos)} for name, pos in row["lineup"]]}
            for row in coarse[:20]
        ],
        "fine_seed_range": [FINE_SEEDS[0], FINE_SEEDS[-1]],
        "fine_top20": [
            {"metrics_30": row["metrics_30"], "metrics_100": row["metrics_100"],
             "hero_skill_id": row["skill"], "hero_skill_owner": row["skill_owner"],
             "sources": row["sources"],
             "lineup": [{"name": name, "position": list(pos)} for name, pos in row["lineup"]]}
            for row in fine
        ],
        "top5": top5,
        "evaluation_count": len(cache),
        "cached_evaluation_battles": sum(len(key[2]) for key in cache),
        "serialization_action_order_battles": len(top5),
        "simulated_battles": sum(len(key[2]) for key in cache) + len(top5),
        "engine_unchanged": unchanged,
        "engine_sha256_before": initial_engine_hashes,
        "engine_sha256_after": engine_hashes(),
        "search_limits": ["Local one-move neighborhoods and seeded mixed mutations only; not exhaustive over all 9P7 formations or all 138 owned roster combinations."],
        "elapsed_seconds": time.time() - started,
    }
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"结果已保存 {OUT_PATH}", flush=True)
    print(f"gate={gate['passed']} candidates={len(candidates)} evals={len(cache)} battles={result['simulated_battles']} engine_unchanged={unchanged}", flush=True)
    for rank, record in enumerate(top5, 1):
        print(f"Top{rank} {record['metrics_100']} skill={record['hero_skill_id']} {record['hero_skill_owner']}", flush=True)
        print(record["ordered_grid"], flush=True)


if __name__ == "__main__":
    main()

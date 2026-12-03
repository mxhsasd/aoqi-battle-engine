from __future__ import annotations

"""Local position and one-slot refinement for validated v9 Stage 3 candidates."""

import copy
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine
from tools import solve_stage3_targeted as base

INPUTS = [
    ROOT / "work" / "v9_agent2_candidates.json",
    ROOT / "work" / "solve_stage3_v8_final_gate.json",
    ROOT / "work" / "solve_stage3_v8_explore.json",
    ROOT / "work" / "solve_stage3_v7_new_lineups.json",
]
OUT = ROOT / "work" / "v9_agent3_refined.json"
REPLAY = ROOT.parent / "战斗回放3.json"
COARSE_SEEDS = tuple(range(1300, 1325))
FINE_SEEDS = tuple(range(1400, 1470))
MAX_STARTS = 24
MAX_CANDIDATES = 260
MAX_FINE = 20
RNG_SEED = 20261203


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def engine_hashes() -> dict[str, str]:
    return {
        str(path.relative_to(ROOT)): sha256(path)
        for path in sorted((ROOT / "engine").rglob("*.py"))
    }


def unpack_lineup(record: dict) -> list[tuple[str, tuple[int, int]]]:
    raw = record.get("lineup") or record.get("members")
    if not raw:
        return []
    if isinstance(raw[0], dict):
        return [(row["name"], tuple(row["position"])) for row in raw]
    return [(row[0], tuple(row[1])) for row in raw]


def record_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if "candidates" in data:
        return list(data["candidates"])
    if "top15" in data:
        return list(data["top15"])
    if "top5" in data:
        return list(data["top5"])
    if "top3" in data:
        return list(data["top3"])
    return []


def source_skill(record: dict) -> int | None:
    value = record.get("hero_skill_id", record.get("skill"))
    return int(value) if value is not None else None


def candidate_key(lineup):
    return tuple((name, tuple(pos)) for name, pos in lineup)


def nearby_layouts(lineup):
    occupied = [pos for _, pos in lineup]
    free = [pos for pos in base.base.SLOTS_9 if pos not in occupied]
    for i in range(len(lineup)):
        for j in range(i + 1, len(lineup)):
            trial = list(lineup)
            trial[i] = (trial[i][0], occupied[j])
            trial[j] = (trial[j][0], occupied[i])
            yield trial, "position_swap"
        for pos in free:
            trial = list(lineup)
            trial[i] = (trial[i][0], pos)
            yield trial, "position_move"


def build_context():
    db = base.load_real_pet_stats()
    pets = db["pets"]
    owned = base.load_owned_pet_names(db)
    race_map = base.resolve_real_race_map(db)
    contracts = json.loads((ROOT / "data" / "bwiki_summon_contracts.json")
                           .read_text(encoding="utf-8-sig")).get("lingchu_contracts", {})
    replay = load_battle_from_replay(str(REPLAY), report_index=0)
    return db, pets, owned, race_map, contracts, replay


def evaluate(lineup, skill, context, seeds, cache):
    db, pets, owned, race_map, contracts, replay = context
    key = (candidate_key(lineup), skill, tuple(seeds))
    if key in cache:
        return cache[key]
    missing = [name for name, _ in lineup if name not in owned or name not in pets]
    if missing or not base.is_targeted_valid(lineup, pets, contracts):
        return None
    hero_options = dict(base.hero_skill_options(lineup, pets))
    if skill not in hero_options:
        return None
    wins = 0
    loss_hp = 0.0
    losing = 0
    for seed in seeds:
        team0, soul0, _companion = base.build_player_team(lineup, pets, race_map)
        team1 = copy.deepcopy(replay.team1_units)
        skills = {0: skill}
        if 1 in replay.hero_skills:
            skills[1] = replay.hero_skills[1]
        engine = BattleEngine(
            team0, team1, soul0, copy.deepcopy(replay.soul1),
            team0_speed=base.lineup_speed(lineup, pets),
            team1_speed=replay.team1_speed,
            rng=random.Random(seed),
            challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills,
        )
        result = engine.run()
        win = result.winner == 0
        wins += int(win)
        if not win:
            losing += 1
            boss = next((unit for unit in engine.sides[1].units if unit.is_elite), None)
            loss_hp += max(0.0, boss.hp) if boss else 0.0
    count = len(seeds)
    metrics = {
        "wins": wins,
        "battles": count,
        "win_rate": wins / count,
        "losses": count - wins,
        "losing_elite_average_hp": loss_hp / losing if losing else 0.0,
        "losing_elite_hp_sum": loss_hp,
        "average_elite_remaining_hp_all_battles": (
            loss_hp / count if count else 0.0
        ),
    }
    cache[key] = metrics
    return metrics


def validate_and_describe(lineup, skill, context, seeds, metrics):
    _db, pets, owned, race_map, contracts, replay = context
    team, _soul, _companion = base.build_player_team(lineup, pets, race_map)
    units = []
    for unit in team:
        role = ("contract" if unit.is_contract else
                "envoy" if unit.is_envoy else
                "phantom" if unit.is_phantom else
                "companion" if unit.race_id == 7356 else "auto_companion" if unit.uid >= 1100 else "main")
        owner = next((u.name for u in team if u.uid == unit.envoy_owner_uid), None)
        units.append({
            "name": unit.name,
            "race_id": unit.race_id,
            "role": role,
            "uid": unit.uid,
            "owner": owner,
            "position": [unit.x, unit.y],
            "panel_source": "data/pet_stats_lingchu169.json",
            "panel_present": unit.name.split("]", 1)[-1].strip() in pets,
            "panel_flag": "stats_real_account" in unit.flags,
        })
    options = dict(base.hero_skill_options(lineup, pets))
    owner = options[skill]
    contract_index, summoner = base.find_contract_owner(lineup, contracts)
    grid = {(x, y): "—" for x, y in base.base.SLOTS_9}
    for index, (name, pos) in enumerate(lineup):
        grid[pos] = name + (" [契约]" if index == 6 else "")
    auto = [row for row in units if row["role"] in ("envoy", "companion", "auto_companion")]
    return {
        "lineup": [
            {"name": name, "position": list(pos), "contract": index == 6}
            for index, (name, pos) in enumerate(lineup)
        ],
        "grid": [[grid[(x, y)] for x in (0, 1, 2)] for y in (0, 1, 2)],
        "hero_skill_id": skill,
        "hero_skill_owner": owner,
        "hero_skill_condition_satisfied": skill in options,
        "contract_summoner": summoner,
        "contract_pet": lineup[6][0],
        "contract_owner_index": contract_index,
        "all_automatic_summons": auto,
        "all_battle_units": units,
        "panels_valid": all(row["panel_present"] and row["panel_flag"] for row in units),
        "owned_and_unique": len({name for name, _ in lineup}) == len(lineup)
                             and all(name in owned for name, _ in lineup),
        "positions_valid": len({pos for _, pos in lineup}) == len(lineup)
                           and all(pos in base.base.SLOTS_9 for _, pos in lineup),
        "strict_lineup_valid": base.is_targeted_valid(lineup, pets, contracts),
        "speed": base.lineup_speed(lineup, pets),
        "coarse": metrics,
        "validation_seeds": list(seeds),
    }


def main():
    started = time.time()
    hashes_before = engine_hashes()
    context = build_context()
    db, pets, owned, _race_map, contracts, replay = context
    source_replay_hash = sha256(REPLAY)
    source_stats_hash = sha256(ROOT / "data" / "pet_stats_lingchu169.json")
    starts = []
    for path in INPUTS:
        for index, record in enumerate(record_rows(path)):
            lineup = unpack_lineup(record)
            skill = source_skill(record)
            if lineup and skill is not None:
                starts.append({
                    "lineup": lineup,
                    "skill": skill,
                    "source": f"{path.name}#{index + 1}",
                    "system": record.get("system", record.get("source", "historical")),
                })
    dedup = {}
    for row in starts:
        dedup[(candidate_key(row["lineup"]), row["skill"])] = row
    starts = list(dedup.values())[:MAX_STARTS]
    if not starts:
        raise RuntimeError("No v9 broad candidates or historical seeds are available")

    pool = set()
    for row in starts:
        pool.add((candidate_key(row["lineup"]), row["skill"]))

    generated = []
    replacement_pool = sorted((set(owned) & set(pets)) - set(base.base.ALL_LINGCHU_RESONATORS))
    for row in starts:
        for index, (old_name, position) in enumerate(row["lineup"][:6]):
            remaining = {name for j, (name, _) in enumerate(row["lineup"][:6]) if j != index}
            for replacement in replacement_pool:
                if replacement == old_name or replacement in remaining:
                    continue
                trial = list(row["lineup"])
                trial[index] = (replacement, position)
                if base.is_targeted_valid(trial, pets, contracts):
                    for skill, _owner in base.hero_skill_options(trial, pets):
                        generated.append((candidate_key(trial), skill))
        owner_index, owner = base.find_contract_owner(row["lineup"], contracts)
        if owner_index is not None:
            for contract_name in contracts.get(owner, []):
                if contract_name not in owned or contract_name not in pets:
                    continue
                if contract_name in {name for name, _ in row["lineup"][:6]}:
                    continue
                trial = list(row["lineup"])
                trial[6] = (contract_name, trial[6][1])
                if base.is_targeted_valid(trial, pets, contracts):
                    for skill, _hero_owner in base.hero_skill_options(trial, pets):
                        generated.append((candidate_key(trial), skill))

    for row in starts:
        for layout, op in nearby_layouts(row["lineup"]):
            if base.is_targeted_valid(layout, pets, contracts):
                for skill, _owner in base.hero_skill_options(layout, pets):
                    generated.append((candidate_key(layout), skill))
    rng = random.Random(RNG_SEED)
    generated = list(dict.fromkeys(generated))
    rng.shuffle(generated)
    pool.update(generated[:max(0, MAX_CANDIDATES - len(pool))])

    lineups_by_key = {}
    for row in starts:
        lineups_by_key[candidate_key(row["lineup"])] = row["lineup"]
    for key, skill in pool:
        lineups_by_key[key] = [(name, pos) for name, pos in key]

    cache = {}
    coarse = []
    for index, (key, skill) in enumerate(pool, 1):
        lineup = lineups_by_key[key]
        metric = evaluate(lineup, skill, context, COARSE_SEEDS, cache)
        if metric:
            coarse.append({"lineup": lineup, "skill": skill, "metrics": metric})
        if index % 50 == 0 or index == len(pool):
            print(f"局部粗筛 {index}/{len(pool)}", flush=True)
    coarse.sort(key=lambda row: (
        row["metrics"]["win_rate"],
        -row["metrics"]["average_elite_remaining_hp_all_battles"],
        row["metrics"]["losing_elite_average_hp"],
    ), reverse=True)

    fine = []
    fine_seen = set()
    for row in coarse:
        key = (candidate_key(row["lineup"]), row["skill"])
        if key in fine_seen:
            continue
        fine_seen.add(key)
        metrics = evaluate(row["lineup"], row["skill"], context, FINE_SEEDS, cache)
        if metrics:
            fine.append({**row, "fine_metrics": metrics})
        if len(fine) >= MAX_FINE:
            break
    fine.sort(key=lambda row: (
        row["fine_metrics"]["win_rate"],
        -row["fine_metrics"]["average_elite_remaining_hp_all_battles"],
        row["fine_metrics"]["losing_elite_average_hp"],
    ), reverse=True)
    top = [
        validate_and_describe(row["lineup"], row["skill"], context, FINE_SEEDS,
                              row["fine_metrics"])
        for row in fine[:10]
    ]
    hashes_after = engine_hashes()
    replay_hash_after = sha256(REPLAY)
    stats_hash_after = sha256(ROOT / "data" / "pet_stats_lingchu169.json")
    result = {
        "stage": 3,
        "version": "v9_local_station_refine",
        "status": "complete",
        "source_candidates": [{"source": r["source"], "system": r["system"],
                               "lineup": [{"name": n, "position": list(p)} for n, p in r["lineup"]],
                               "hero_skill_id": r["skill"]} for r in starts],
        "coarse_seed_range": [COARSE_SEEDS[0], COARSE_SEEDS[-1]],
        "coarse_battles_per_candidate": len(COARSE_SEEDS),
        "fine_seed_range": [FINE_SEEDS[0], FINE_SEEDS[-1]],
        "fine_battles_per_candidate": len(FINE_SEEDS),
        "candidate_count": len(pool),
        "coarse_valid_count": len(coarse),
        "fine_candidates": len(fine),
        "top10": top,
        "stats_source": str(ROOT / "data" / "pet_stats_lingchu169.json"),
        "stats_sha256_before": source_stats_hash,
        "stats_sha256_after": stats_hash_after,
        "stats_unchanged": source_stats_hash == stats_hash_after,
        "replay": str(REPLAY),
        "replay_sha256_before": source_replay_hash,
        "replay_sha256_after": replay_hash_after,
        "replay_unchanged": source_replay_hash == replay_hash_after,
        "engine_hashes_before": hashes_before,
        "engine_hashes_after": hashes_after,
        "engine_unchanged": hashes_before == hashes_after,
        "automatic_summon_note": (
            "Uses the existing targeted builder; 7580 companion and 7356 Longzun spirit, "
            "Xiayin envoy, and Bogachiu envoy are listed from the actual built combat team."
        ),
        "evaluation_count": len(cache),
        "simulated_battles": sum(len(key[2]) for key in cache),
        "elapsed_seconds": time.time() - started,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {OUT}", flush=True)
    print(f"engine_unchanged={result['engine_unchanged']} top={len(top)}", flush=True)
    for rank, row in enumerate(top, 1):
        metric = row["coarse"]
        print(f"Top{rank} win={metric['wins']}/{metric['battles']} "
              f"rate={metric['win_rate']:.3f} losing_hp={metric['losing_elite_average_hp']:.0f} "
              f"hero={row['hero_skill_id']} {row['hero_skill_owner']}", flush=True)


if __name__ == "__main__":
    main()

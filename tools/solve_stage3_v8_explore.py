from __future__ import annotations

import copy
import hashlib
import json
import os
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


REPLAY_PATH = r"F:\奥奇传说\战斗回放3.json"
OUT_PATH = ROOT / "work" / "solve_stage3_v8_explore.json"
COARSE_SEEDS = list(range(300, 325))
FINAL_SEEDS = list(range(400, 500))
SYSTEMS = {
    "速杀爆发": [
        "神剑重锋·龙神", "壮志承运·青云", "造赋王者·以撒", "造物铸生·以撒",
        "天鹰守域·阿瑞斯", "万始归终·极", "万灵神冕·究", "恒规秩序·龙尊",
        "终愿希望·夏因", "断界终湮·路因加德",
    ],
    "强控压制": [
        "恒规秩序·龙尊", "终愿希望·夏因", "虚构神权·奈非利塔", "终骸噬神·薄伽丘",
        "天鹰守域·阿瑞斯", "神剑重锋·龙神", "壮志承运·青云", "万灵神冕·究",
        "造赋王者·以撒", "万始归终·极",
    ],
    "复活容错": [
        "终愿希望·夏因", "无终轮回·正理", "万灵神冕·究", "万始归终·极",
        "恒规秩序·龙尊", "天鹰守域·阿瑞斯", "壮志承运·青云", "造赋王者·以撒",
        "虚构神权·奈非利塔", "断界终湮·路因加德",
    ],
}


def source_hashes():
    paths = [
        ROOT / "data" / "pet_stats_lingchu169.json",
        ROOT / "data" / "bwiki_summon_contracts.json",
        ROOT / "tools" / "solve_stage3_targeted.py",
    ]
    paths.extend(sorted((ROOT / "engine").rglob("*.py")))
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }


def metric_dict(values, battles):
    return {
        "wins": round(values[0] * battles),
        "battles": battles,
        "win_rate": values[0],
        "enemy_average_remaining_hp": values[1],
        "player_average_alive": values[2],
        "average_big_rounds": values[3],
        "player_combat_average_alive_including_companion": values[4],
    }


def score(values):
    return base.score_key(values)


def candidate_key(lineup, skill_id):
    return (tuple((name, tuple(pos)) for name, pos in lineup), skill_id)


def make_candidates(pets, owned, contracts):
    rng = random.Random(20261202)
    pool = sorted(set(owned) & set(pets))
    pairs = [
        (summoner, contract)
        for summoner, contract in base.SUMMON_PAIRS
        if summoner in owned and contract in owned and contract in contracts.get(summoner, [])
    ]
    if not pairs:
        raise RuntimeError("账号没有可用的合法契约组合")
    candidates = []
    for system, preferred in SYSTEMS.items():
        found = {}
        attempts = 0
        while len(found) < 10 and attempts < 50000:
            attempts += 1
            summoner, contract = rng.choice(pairs)
            hero_names = [name for name in base.HERO_SKILLS if name in owned]
            if not hero_names:
                break
            hero = rng.choice(hero_names)
            soul_pool = [name for name in base.SOUL_PICKS if name in owned and name in base.base.SOUL_NAME_TO_PBID]
            if not soul_pool:
                break
            soul = rng.choice(soul_pool)
            chosen = [summoner, hero, soul]
            eligible = [name for name in preferred if name in pool]
            eligible += [name for name in pool if name in base.base.CORE_SYNERGY_NAMES]
            eligible = list(dict.fromkeys(eligible))
            rng.shuffle(eligible)
            for name in eligible:
                if len(chosen) == 6:
                    break
                if name not in chosen and name != contract:
                    chosen.append(name)
            if len(chosen) != 6:
                continue
            slots = rng.sample(base.base.SLOTS_9, 7)
            lineup = list(zip(chosen, slots[:6])) + [(contract, slots[6])]
            if not base.is_targeted_valid(lineup, pets, contracts):
                continue
            options = base.hero_skill_options(lineup, pets)
            if not options:
                continue
            skill_id = next((sid for sid, owner in options if owner == hero), options[0][0])
            key = candidate_key(lineup, skill_id)
            if key not in found:
                found[key] = {
                    "system": system,
                    "lineup": lineup,
                    "hero_skill_id": skill_id,
                    "hero_skill_owner": next(owner for sid, owner in options if sid == skill_id),
                    "soul": next((name for name, _ in lineup if name in base.base.SOUL_NAME_TO_PBID), None),
                }
        if len(found) < 8:
            raise RuntimeError(f"体系 {system} 仅构造出 {len(found)} 组合法候选")
        candidates.extend(list(found.values())[:10])
    return candidates


def finalize_candidate(candidate, metrics, pets, cname_to_rid, replay, contracts):
    lineup = candidate["lineup"]
    record = base.serialize_candidate(
        lineup, candidate["hero_skill_id"], pets, cname_to_rid, replay,
        metrics, contracts,
    )
    record["system"] = candidate["system"]
    record.pop("metrics_50")
    record["metrics_100"] = metric_dict(metrics, len(FINAL_SEEDS))
    record["hero_skill_owner"] = candidate["hero_skill_owner"]
    return record


def main():
    started = time.time()
    hashes_before = source_hashes()
    replay_hash_before = hashlib.sha256(Path(REPLAY_PATH).read_bytes()).hexdigest()
    db = base.load_real_pet_stats()
    pets = db["pets"]
    owned = base.load_owned_pet_names(db)
    cname_to_rid = base.resolve_real_race_map(db)
    contracts_path = ROOT / "data" / "bwiki_summon_contracts.json"
    with contracts_path.open(encoding="utf-8") as handle:
        contracts = json.load(handle).get("lingchu_contracts", {})
    replay = load_battle_from_replay(REPLAY_PATH, report_index=0)
    if replay.challenge is None:
        raise RuntimeError("回放3 #0 缺少挑战规则，停止探索")

    candidates = make_candidates(pets, owned, contracts)
    cache = {}
    for index, candidate in enumerate(candidates, 1):
        values = base.evaluate(
            candidate["lineup"], candidate["hero_skill_id"], pets,
            cname_to_rid, replay, COARSE_SEEDS, cache,
        )
        candidate["metrics_25"] = metric_dict(values, len(COARSE_SEEDS))
        if index % 5 == 0:
            print(f"25局粗筛 {index}/{len(candidates)}", flush=True)

    finalists = []
    for system in SYSTEMS:
        group = [row for row in candidates if row["system"] == system]
        group.sort(key=lambda row: score(tuple(
            row["metrics_25"][key] for key in (
                "win_rate", "enemy_average_remaining_hp", "player_average_alive",
                "average_big_rounds", "player_combat_average_alive_including_companion",
            )
        )), reverse=True)
        finalists.extend(group[:2])

    for index, candidate in enumerate(finalists, 1):
        values = base.evaluate(
            candidate["lineup"], candidate["hero_skill_id"], pets,
            cname_to_rid, replay, FINAL_SEEDS, cache,
        )
        candidate["metrics_100"] = metric_dict(values, len(FINAL_SEEDS))
        print(f"100局体系精筛 {index}/{len(finalists)} ({candidate['system']})", flush=True)

    finalists.sort(key=lambda row: score(tuple(
        row["metrics_100"][key] for key in (
            "win_rate", "enemy_average_remaining_hp", "player_average_alive",
            "average_big_rounds", "player_combat_average_alive_including_companion",
        )
    )), reverse=True)
    top5 = [finalize_candidate(row, tuple(
        row["metrics_100"][key] for key in (
            "win_rate", "enemy_average_remaining_hp", "player_average_alive",
            "average_big_rounds", "player_combat_average_alive_including_companion",
        )
    ), pets, cname_to_rid, replay, contracts) for row in finalists[:5]]

    hashes_after = source_hashes()
    replay_hash_after = hashlib.sha256(Path(REPLAY_PATH).read_bytes()).hexdigest()
    actual_simulated_battles = sum(len(key[2]) for key in cache)
    result = {
        "stage": 3,
        "version": "v8_new_systems_exploration",
        "status": "complete",
        "replay": REPLAY_PATH,
        "report_index": 0,
        "stats_source": str(base.REAL_STATS_PATH),
        "stats_sha256": hashes_before[str(Path(base.REAL_STATS_PATH).relative_to(ROOT))],
        "owned_roster_source": r"C:\Users\666\.gemini\antigravity\scratch\aoqi-capture\captures\lingchu_sprites.csv",
        "owned_pet_count": len(owned),
        "candidate_count": len(candidates),
        "systems": list(SYSTEMS),
        "coarse_seed_range": [COARSE_SEEDS[0], COARSE_SEEDS[-1]],
        "coarse_battles_per_candidate": len(COARSE_SEEDS),
        "fine_seed_range": [FINAL_SEEDS[0], FINAL_SEEDS[-1]],
        "fine_battles_per_candidate": len(FINAL_SEEDS),
        "fine_candidates_per_system": 2,
        "validity": "Each lineup uses owned names in the synchronized real panel; strict speed, one legal summoner-contract pair, unique units and positions, and hero-skill threshold are checked by the existing targeted solver.",
        "coarse_results": [
            {
                "system": row["system"],
                "metrics_25": row["metrics_25"],
                "hero_skill_id": row["hero_skill_id"],
                "hero_skill_owner": row["hero_skill_owner"],
                "lineup": [
                    {"name": name, "position": list(pos), "contract": index == 6}
                    for index, (name, pos) in enumerate(row["lineup"])
                ],
            }
            for row in candidates
        ],
        "fine_results_count": len(finalists),
        "top5": top5,
        "evaluation_count": len(cache),
        "simulated_battles": actual_simulated_battles,
        "source_hashes_before": hashes_before,
        "source_hashes_after": hashes_after,
        "inputs_unchanged": hashes_before == hashes_after,
        "replay_sha256_before": replay_hash_before,
        "replay_sha256_after": replay_hash_after,
        "replay_unchanged": replay_hash_before == replay_hash_after,
        "elapsed_seconds": time.time() - started,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    print(f"结果已保存 {OUT_PATH}", flush=True)
    for rank, row in enumerate(top5, 1):
        metrics = row["metrics_100"]
        print(f"Top{rank} {row['system']}: {metrics['wins']}/{metrics['battles']} "
              f"胜率={metrics['win_rate']:.1%} 敌剩血={metrics['enemy_average_remaining_hp']:,.0f} "
              f"存活={metrics['player_average_alive']:.2f} 回合={metrics['average_big_rounds']:.2f} "
              f"hero={row['hero_skill_id']} {row['hero_skill_owner']}", flush=True)


if __name__ == "__main__":
    main()

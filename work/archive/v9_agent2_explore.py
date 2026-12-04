from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine
from tools import solve_stage3_targeted as base

REPLAY = Path(r"F:\奥奇传说\战斗回放3.json")
COARSE_SEEDS = range(300, 325)
MEDIUM_SEEDS = range(330, 400)
SYSTEM_LABELS = {
    "ares": "阿瑞斯_307616",
    "xiaoyin": "夏因_正理",
    "bogachiu": "薄伽丘_塔梨",
    "noah": "诺亚_日月_双生",
}
FIXED_PLUGINS = {
    "ares": ("天鹰守域·阿瑞斯",),
    "xiaoyin": ("终愿希望·夏因",),
    "bogachiu": ("终骸噬神·薄伽丘",),
    "noah": ("擎穹凰临·诺亚",),
}
HERO_FOR_SYSTEM = {
    "ares": ("天鹰守域·阿瑞斯", 307616),
    "xiaoyin": ("天鹰守域·阿瑞斯", 307616),
    "bogachiu": ("天鹰守域·阿瑞斯", 307616),
    "noah": ("擎穹凰临·诺亚", 307517),
}


def get_data():
    db = base.load_real_pet_stats()
    pets = db["pets"]
    owned = base.load_owned_pet_names(db)
    race_ids = base.resolve_real_race_map(db)
    contracts = json.loads((ROOT / "data/bwiki_summon_contracts.json").read_text(
        encoding="utf-8"))["lingchu_contracts"]
    return pets, owned, race_ids, contracts


def candidate_pool(system_key, pets, owned):
    primary, _hero = HERO_FOR_SYSTEM[system_key]
    anchor = FIXED_PLUGINS[system_key][0]
    pairs = [
        (summoner, contract)
        for summoner, contract in base.SUMMON_PAIRS
        if summoner in owned and contract in owned
        and contract in base_contracts.get(summoner, [])
        and summoner not in {primary, anchor}
    ]
    if not pairs:
        return []
    souls = [name for name in base.SOUL_PICKS if name in owned]
    plugins = list(dict.fromkeys(
        [name for name in base.PLUGINS if name in owned and name in pets]
        + [name for name in base.base.CORE_SYNERGY_NAMES
           if name in owned and name in pets and name != "终湮魔誓·路因加德"]
    ))
    out = []
    rng = random.Random(20261203 + list(FIXED_PLUGINS).index(system_key))
    attempts = 0
    while len(out) < 6 and attempts < 5000:
        attempts += 1
        summoner, contract = pairs[(attempts - 1) % len(pairs)]
        soul = souls[(attempts - 1) % len(souls)]
        required = [summoner, soul, primary]
        if anchor not in required:
            required.append(anchor)
        fill = [name for name in plugins if name not in required and name != contract]
        rng.shuffle(fill)
        chosen = required + fill[:6 - len(required)]
        if len(chosen) != 6 or len(set(chosen)) != 6:
            continue
        names = chosen + [contract]
        slots = rng.sample(base.base.SLOTS_9, 7)
        lineup = list(zip(names, slots))
        if not base.is_targeted_valid(lineup, pets, base_contracts):
            continue
        hero_name, skill_id = HERO_FOR_SYSTEM[system_key]
        options = base.hero_skill_options(lineup, pets)
        if (skill_id, hero_name) not in options:
            continue
        signature = tuple(sorted((name, pos) for name, pos in lineup)) + (skill_id,)
        if any(row["signature"] == signature for row in out):
            continue
        out.append({
            "system": SYSTEM_LABELS[system_key],
            "system_key": system_key,
            "lineup": lineup,
            "hero_skill_id": skill_id,
            "hero_skill_owner": hero_name,
            "contract_summoner": summoner,
            "contract_pet": contract,
            "signature": signature,
        })
    return out


def simulate(candidate, pets, race_ids, replay, seeds):
    wins = 0
    losses = []
    elite_hps = []
    envoy_evidence = None
    for seed in seeds:
        team, soul, large_companion = base.build_player_team(
            candidate["lineup"], pets, race_ids)
        team1 = copy.deepcopy(replay.team1_units)
        soul1 = copy.deepcopy(replay.soul1)
        skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
        skills[0] = candidate["hero_skill_id"]
        engine = BattleEngine(
            team, team1, soul, soul1,
            team0_speed=base.lineup_speed(candidate["lineup"], pets),
            team1_speed=replay.team1_speed,
            challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills,
            rng=random.Random(seed),
        )
        result = engine.run()
        elite = next(unit for unit in engine.sides[1].units if unit.uid == 1)
        elite_hp = max(0.0, elite.hp)
        elite_hps.append(elite_hp)
        if result.winner == 0:
            wins += 1
        else:
            losses.append(elite_hp)
        if envoy_evidence is None:
            envoy_evidence = [
                {
                    "name": unit.name,
                    "race_id": unit.race_id,
                    "owner_uid": unit.envoy_owner_uid,
                    "position": [unit.x, unit.y],
                    "is_envoy": unit.is_envoy,
                    "is_contract": unit.is_contract,
                    "summoned_entered": unit.summoned_entered,
                }
                for unit in team
                if unit.is_envoy or unit.race_id in (7356, 7573)
            ]
    n = len(elite_hps)
    return {
        "wins": wins,
        "battles": n,
        "win_rate": wins / n,
        "elite_hp_mean_all": sum(elite_hps) / n,
        "elite_hp_mean_losses": sum(losses) / len(losses) if losses else 0.0,
        "loss_count": len(losses),
        "envoy_inventory": envoy_evidence or [],
    }


def serialize(row, pets, contracts, race_ids):
    lineage = row["lineup"]
    visual = base.serialize_candidate(
        lineage, row["hero_skill_id"], pets, race_ids, replay_bundle,
        (row["medium"]["win_rate"], row["medium"]["elite_hp_mean_all"],
         0.0, 0.0, 0.0), contracts,
    )
    visual["system"] = row["system"]
    visual["hero_skill_id"] = row["hero_skill_id"]
    visual["hero_skill_owner"] = row["hero_skill_owner"]
    visual["contract_summoner"] = row["contract_summoner"]
    visual["contract_pet"] = row["contract_pet"]
    automatic_units = row["medium"]["envoy_inventory"]
    visual["auto_envoys"] = [unit for unit in automatic_units if unit["is_envoy"]]
    visual["auto_companions"] = [
        unit for unit in automatic_units
        if not unit["is_envoy"] and unit["race_id"] in (7356, 7573)
    ]
    visual["coarse"] = row["coarse"]
    visual["medium"] = row["medium"]
    return visual


if __name__ == "__main__":
    pets, owned, race_ids, base_contracts = get_data()
    replay_bundle = load_battle_from_replay(str(REPLAY), report_index=0)
    candidate_rows = []
    for system_key in FIXED_PLUGINS:
        candidates = candidate_pool(system_key, pets, owned)
        if len(candidates) < 6:
            raise RuntimeError(f"{system_key}: only {len(candidates)} valid candidates")
        for item in candidates:
            item["coarse"] = simulate(item, pets, race_ids, replay_bundle, COARSE_SEEDS)
            candidate_rows.append(item)
        print(f"coarse {system_key}: {len(candidates)} candidates", flush=True)

    selected = []
    for system_key in FIXED_PLUGINS:
        group = [row for row in candidate_rows if row["system_key"] == system_key]
        group.sort(key=lambda row: (
            row["coarse"]["win_rate"],
            -row["coarse"]["elite_hp_mean_losses"],
        ), reverse=True)
        selected.extend(group[:3])
    selected_signatures = {row["signature"] for row in selected}
    remaining_coarse = [row for row in candidate_rows
                        if row["signature"] not in selected_signatures]
    remaining_coarse.sort(key=lambda row: (
        row["coarse"]["win_rate"],
        -row["coarse"]["elite_hp_mean_losses"],
    ), reverse=True)
    selected.extend(remaining_coarse[:3])
    for index, row in enumerate(selected, 1):
        row["medium"] = simulate(row, pets, race_ids, replay_bundle, MEDIUM_SEEDS)
        print(f"medium {index}/{len(selected)} {row['system']}: "
              f"{row['medium']['wins']}/{row['medium']['battles']} "
              f"loss hp={row['medium']['elite_hp_mean_losses']:,.0f}", flush=True)

    selected.sort(key=lambda row: (
        row["medium"]["win_rate"],
        -row["medium"]["elite_hp_mean_losses"],
    ), reverse=True)
    report = {
        "version": "v9_agent2_broad_search",
        "stats_source": str(base.REAL_STATS_PATH),
        "stats_sha256": __import__("hashlib").sha256(
            Path(base.REAL_STATS_PATH).read_bytes()).hexdigest(),
        "coarse_seed_range": [min(COARSE_SEEDS), max(COARSE_SEEDS)],
        "coarse_battles_per_candidate": len(COARSE_SEEDS),
        "medium_seed_range": [min(MEDIUM_SEEDS), max(MEDIUM_SEEDS)],
        "medium_battles_per_candidate": len(MEDIUM_SEEDS),
        "system_candidate_counts": {
            system_key: sum(row["system_key"] == system_key for row in candidate_rows)
            for system_key in FIXED_PLUGINS
        },
        "coarse_top_per_system": [
            {
                "system": key,
                "results": [
                    {
                        "lineup": [{"name": name, "position": list(pos)}
                                   for name, pos in row["lineup"]],
                        "hero_skill_id": row["hero_skill_id"],
                        "hero_skill_owner": row["hero_skill_owner"],
                        "contract_summoner": row["contract_summoner"],
                        "contract_pet": row["contract_pet"],
                        "metrics": row["coarse"],
                    }
                    for row in sorted(
                        (item for item in candidate_rows if item["system_key"] == key),
                        key=lambda item: (item["coarse"]["win_rate"],
                                         -item["coarse"]["elite_hp_mean_losses"]),
                        reverse=True,
                    )[:3]
                ],
            }
            for key in FIXED_PLUGINS
        ],
        "top15": [serialize(row, pets, base_contracts, race_ids) for row in selected[:15]],
        "candidate_records": [
            {
                "system": row["system"],
                "lineup": [{"name": name, "position": list(pos),
                            "contract": index == 6}
                           for index, (name, pos) in enumerate(row["lineup"])],
                "hero_skill_id": row["hero_skill_id"],
                "hero_skill_owner": row["hero_skill_owner"],
                "contract_summoner": row["contract_summoner"],
                "contract_pet": row["contract_pet"],
                "coarse": row["coarse"],
                **({"medium": row["medium"]} if "medium" in row else {}),
            }
            for row in candidate_rows
        ],
    }
    output = ROOT / "work/v9_agent2_candidates.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved {output}", flush=True)

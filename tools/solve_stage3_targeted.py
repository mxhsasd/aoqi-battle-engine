from __future__ import annotations

import copy
import csv
import json
import hashlib
import os
import random
import sys
import time
from pathlib import Path
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine, LONGZUN_AWAKENING_FP, _get_longzun_awakening_fp
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule
from tools import solve_challenge as base

REPLAY_PATH = r"F:\奥奇传说\战斗回放3.json"
REPORT_INDEX = int(os.environ.get("AOQI_STAGE3_REPORT_INDEX", "0"))
RESULT_PATH = os.environ.get("AOQI_STAGE3_RESULT_PATH")
MIN_SPEED = 8232.0
QUICK_SEEDS = [0, 1, 2, 3, 4]
RETEST_SEEDS = list(range(100, 120))
FINAL_SEEDS = list(range(200, 250))
NEAR_ZERO_WIN_RATE = 0.05
SOUL_PICKS = ["万灵神冕·究", "神预天命·女帝", "创始开初·昆吾", "造化凝时·弥娅", "危情时刻·昆仑"]
REAL_STATS_PATH = os.path.join(ROOT, "data", "pet_stats_lingchu169.json")
PREFERRED_RACE_IDS = {
    "万灵神冕·究": 7319, "万始归终·极": 7532,
    "断界终湮·路因加德": 7580, "终湮魔誓·路因加德": 7573,
    "天鹰守域·阿瑞斯": 7616, "恒规秩序·龙尊": 7355,
    "时朔天神·诺亚": 6874, "壮志承运·青云": 7094,
    "终愿希望·夏因": 7078,
}


def load_real_pet_stats():
    # Do not use the configurable loader: it can merge unrelated overrides.
    with open(REAL_STATS_PATH, encoding="utf-8-sig") as handle:
        return json.load(handle)


def resolve_real_race_map(db):
    result = {}
    for name in db["pets"]:
        candidates = sorted(int(rid) for rid, cname in db["by_race_id"].items() if cname == name)
        if not candidates:
            continue
        manual = [rid for rid in candidates if rid in REGISTRY]
        result[name] = PREFERRED_RACE_IDS.get(name, (manual or candidates)[0])
    return result


def normalize_name(name, db):
    name = name.split("]", 1)[-1].strip()
    # Several spreadsheet aliases collide with real canonical names (notably
    # 万灵神冕·究 -> 万灵圣冕·究). A canonical name always wins over an alias.
    if name in db["pets"]:
        return name
    return db.get("alias_to_canonical", {}).get(name, name)


SUMMON_PAIRS = [
    ("万始归终·极", "时朔天神·诺亚"),
    ("创界神玄·昆仑", "恒规秩序·龙尊"),
    ("澄辉龙魂·光明王", "曜冥圣魔·大天使"),
    ("终答学神·帝一鸣", "造赋王者·以撒"),
]
PLUGINS = [
    "天鹰守域·阿瑞斯", "神剑重锋·龙神",
    "终愿希望·夏因", "壮志承运·青云", "恒规秩序·龙尊",
    "虚构神权·奈非利塔", "五行御玄·乾坤", "鸣戾惊雷·噩礼丝",
    "万灵神冕·究", "神预天命·女帝", "断界终湮·路因加德",
    "造赋王者·以撒", "造物铸生·以撒", "终骸噬神·薄伽丘", "煌耀璨金·龙尊",
]
HERO_SKILLS = {
    "天鹰守域·阿瑞斯": 307616,
    "神剑重锋·龙神": 307434,
    "擎穹凰临·诺亚": 307517,
}


def canonical_name(unit) -> str:
    return unit.name.split("]", 1)[-1].strip()


def load_owned_pet_names(db):
    capture_path = r"C:\Users\666\.gemini\antigravity\scratch\aoqi-capture\captures\lingchu_sprites.csv"
    if not os.path.exists(capture_path):
        raise FileNotFoundError(f"缺少背包拥有精灵清单 {capture_path}")
    owned = set()
    with open(capture_path, encoding="utf-8-sig", newline="") as csv_file:
        for row in csv.DictReader(csv_file):
            if not any(source in str(row.get("来源", "")) for source in ("背包", "仓库")):
                continue
            race_id = str(row.get("图鉴ID", "")).strip()
            name = db["by_race_id"].get(race_id)
            if not name:
                name = str(row.get("精灵名称", "")).split("]", 1)[-1].strip()
            name = normalize_name(name, db)
            if name in db["pets"]:
                owned.add(name)
    return owned


def replay_lineup(bundle):
    """Extract six main units and the actual cts[].ics contract from a replay team."""
    actual = [
        unit for unit in bundle.team0_units
        if not unit.is_envoy and not unit.is_phantom and unit.race_id not in (7356, 7573)
    ]
    db = load_real_pet_stats()
    main = [(normalize_name(unit.name, db), (unit.x, unit.y)) for unit in actual if not unit.is_contract]
    contract = [(normalize_name(unit.name, db), (unit.x, unit.y)) for unit in actual if unit.is_contract]
    if len(main) != 6 or len(contract) != 1:
        raise ValueError(f"无法从回放中提取6主阵+1契约兽，得到主阵{len(main)}、契约{len(contract)}")
    return main + contract


def find_reference_lineups(contracts, pets, owned):
    seeds = []
    # #39 uses unverified skin identities; explicitly excluded by the account owner.
    for label, index in (("#1", 1), ("#67", 67)):
        bundle = load_battle_from_replay(REPLAY_PATH, report_index=index)
        lineup = replay_lineup(bundle)
        missing = [name for name, _ in lineup if name not in owned]
        seeds.append({"label": label, "report_index": index, "lineup": lineup,
                      "hero_skill": bundle.hero_skills.get(0), "missing_owned_members": missing,
                      "eligible": not missing and is_targeted_valid(lineup, pets, contracts)})
    return seeds


def lineup_speed(lineup, pets):
    contract_name = lineup[6][0]
    return sum(float(pets[name]["speed"]) for name, _ in lineup if name != contract_name)


def find_contract_owner(lineup, contracts):
    return next(
        ((index, name) for index, (name, _) in enumerate(lineup[:6]) if lineup[6][0] in contracts.get(name, [])),
        (None, None),
    )


def is_targeted_valid(lineup, pets, contracts):
    owner_index, _owner_name = find_contract_owner(lineup, contracts) if len(lineup) == 7 else (None, None)
    declared_summoners = {summoner for summoner, _contract in SUMMON_PAIRS}
    selected_summoners = [name for name, _ in lineup[:6] if name in declared_summoners]
    return (
        len(lineup) == 7
        and len({name for name, _ in lineup}) == 7
        and len({pos for _, pos in lineup}) == 7
        and owner_index is not None
        and len(selected_summoners) == 1
        and selected_summoners[0] == lineup[owner_index][0]
        # A large Luyin must receive dragon authority to summon its companion.
        # Exclude teams that would silently have only seven combat pets.
        and (not any(name == "断界终湮·路因加德" for name, _ in lineup)
             or sum(LONGZUN_AWAKENING_FP.get(name, 0) > LONGZUN_AWAKENING_FP["断界终湮·路因加德"]
                    for name, _ in lineup) < 2)
        and lineup_speed(lineup, pets) > MIN_SPEED
        and base.is_strictly_valid_lineup(lineup, pets, contracts)
        and bool(hero_skill_options(lineup, pets))
    )


def hero_skill_options(lineup, pets):
    choices = []
    # Validate each owner's condition separately; an earlier hero must not hide
    # later choices. Contracts are excluded by the engine's actual hero rules.
    main = lineup[:6]
    for name, skill in HERO_SKILLS.items():
        if not any(cname == name for cname, _ in main):
            continue
        if name == "天鹰守域·阿瑞斯":
            attrs = [pets[n].get("attr") for n, _ in main]
            eligible = [a for a in attrs if a in {"神草", "神水", "神火", "神无极"}]
            valid = len(eligible) >= 4 and len(set(eligible)) >= 3
        else:
            reordered = sorted(main, key=lambda row: row[0] != name)
            valid = base.check_hero_skill_condition(reordered, pets) == name
        if valid:
            choices.append((skill, name))
    return list(OrderedDict((skill, owner) for skill, owner in choices).items())


def build_real_unit(name, stats, **kwargs):
    # These switches are explicit for every unit, including envoys/companions.
    unit = base.build_unit(name, stats, use_swf_trial=False, full_stars=False, **kwargs)
    unit.vigour = 50 if "神通灵师" in unit.role else 130
    unit.flags.add("stats_real_account")
    return unit


def apply_account_hp_auras(team, lineup, pets):
    # Account-owner confirmed entry effects, independent of SWF equipment.
    hero_hp = 50_000 if any("英雄" in pets[name].get("role", "")
                            for name, _ in lineup[:6]) else 0
    luyin_hp = 50_000 if any(u.race_id == 7580 for u in team) else 0
    for unit in team:
        bonus = hero_hp + luyin_hp
        unit.base_hp_max += bonus
        unit.hp_max += bonus
        unit.hp += bonus


def build_player_team(lineup, pets, cname_to_rid):
    has_hero = any("英雄" in pets[name].get("role", "") for name, _ in lineup[:6])
    team, soul = [], None
    for index, (name, (x, y)) in enumerate(lineup):
        unit = build_real_unit(name, pets[name], uid=101 + index, team_id=0,
                               x=x, y=y, race_id=cname_to_rid[name], hero_boost=has_hero)
        unit.is_contract = index == 6
        team.append(unit)
        if name in base.SOUL_NAME_TO_PBID:
            soul = SoulState(0, get_resonance_rule(base.SOUL_NAME_TO_PBID[name]), owner_uid=unit.uid)
        envoy = {"终愿希望·夏因": ("无终轮回·正理", 6862),
                 "终骸噬神·薄伽丘": ("万界寻观·塔梨", 7346)}.get(name)
        if envoy and envoy[0] in pets:
            comp = build_real_unit(envoy[0], pets[envoy[0]], uid=190 + index,
                                   team_id=0, x=x, y=y, race_id=envoy[1], hero_boost=has_hero)
            comp.is_envoy, comp.envoy_owner_uid = True, unit.uid
            team.append(comp)
        if name == "恒规秩序·龙尊":
            comp = build_real_unit(name, pets[name], uid=210 + index, team_id=0,
                                   x=x, y=y, race_id=7356, hero_boost=has_hero)
            comp.role = ""
            comp.vigour = 0
            team.append(comp)
    large_luyin = next((unit for unit in team if unit.race_id in (7580, 7581)), None)
    if large_luyin is None:
        apply_account_hp_auras(team, lineup, pets)
        return team, soul, None

    empowered = [unit for unit in team if _get_longzun_awakening_fp(unit) > 0]
    empowered.sort(key=lambda unit: (_get_longzun_awakening_fp(unit), -unit.y, -unit.x), reverse=True)
    if large_luyin not in empowered[:2]:
        raise ValueError("大路因未获得龙尊权能，不能生成合法伴生小路因")

    occupied = {position for _name, position in lineup}
    free_positions = [position for position in base.SLOTS_9 if position not in occupied]
    if not free_positions:
        raise ValueError("7人阵没有空位，无法放置断界终湮·路因加德的伴生小路因")
    companion_name = "终湮魔誓·路因加德"
    if companion_name not in pets:
        raise KeyError(f"背包面板中缺少伴生精灵 {companion_name}")
    x, y = free_positions[-1]
    has_hero = any(
        "超级英雄" in pets[name].get("role", "") or "元素英雄" in pets[name].get("role", "")
        for name, _ in lineup
    )
    uid = max((unit.uid for unit in team), default=107) + 1000
    companion = build_real_unit(
        companion_name,
        pets[companion_name],
        uid=uid,
        team_id=0,
        x=x,
        y=y,
        race_id=cname_to_rid.get(companion_name, 7573),
        hero_boost=has_hero,
    )
    team.append(companion)
    apply_account_hp_auras(team, lineup, pets)
    return team, soul, {"name": companion_name, "uid": uid, "position": (x, y)}


def evaluate(lineup, skill_id, pets, cname_to_rid, replay, seeds, cache):
    key = (tuple((name, pos) for name, pos in lineup), skill_id, tuple(seeds))
    if key in cache:
        return cache[key]
    wins = 0
    enemy_hp = alive = rounds = combat_alive = 0.0
    for seed in seeds:
        team0, soul0, _companion = build_player_team(lineup, pets, cname_to_rid)
        team1 = copy.deepcopy(replay.team1_units)
        soul1 = copy.deepcopy(replay.soul1)
        skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
        if skill_id is not None:
            skills[0] = skill_id
        engine = BattleEngine(
            team0, team1, soul0, soul1,
            team0_speed=lineup_speed(lineup, pets),
            team1_speed=replay.team1_speed,
            rng=random.Random(seed),
            challenge=copy.deepcopy(replay.challenge),
            hero_skills=skills,
        )
        result = engine.run()
        wins += result.winner == 0
        enemy_hp += sum(max(0.0, unit.hp) for unit in engine.sides[1].units if unit.alive)
        alive += sum(unit.alive for unit in engine.sides[0].units if 101 <= unit.uid <= 107)
        combat_alive += len(engine.sides[0].alive_units())
        rounds += result.big_rounds_played
    count = float(len(seeds))
    metrics = (wins / count, enemy_hp / count, alive / count, rounds / count, combat_alive / count)
    cache[key] = metrics
    return metrics


def score_key(metrics):
    return (metrics[0], -metrics[1], metrics[2], -metrics[3])


def generate_candidates(pets, owned, contracts, reference_seeds, count=2500):
    rng = random.Random(20261203)
    soul_pool = [name for name in SOUL_PICKS if name in owned and name in base.SOUL_NAME_TO_PBID]
    pairs = [(summoner, contract) for summoner, contract in SUMMON_PAIRS if summoner in owned and contract in owned and contract in contracts.get(summoner, [])]
    plugin_pool = [name for name in PLUGINS if name in owned]
    plugin_pool = list(dict.fromkeys(
        plugin_pool
        + [name for name in sorted(owned) if name in base.CORE_SYNERGY_NAMES and name != "终湮魔誓·路因加德"]
    ))
    candidate_map = {}

    def insert(lineup, source):
        key = tuple(sorted((name, pos) for name, pos in lineup))
        if key not in candidate_map and is_targeted_valid(lineup, pets, contracts):
            candidate_map[key] = {"lineup": lineup, "sources": [source]}
        elif key in candidate_map and source not in candidate_map[key]["sources"]:
            candidate_map[key]["sources"].append(source)

    for seed in reference_seeds:
        if seed["eligible"] and seed["report_index"] != REPORT_INDEX:
            insert(seed["lineup"], seed["label"])

    attempts = 0
    while len(candidate_map) < count and attempts < count * 400:
        attempts += 1
        summoner, contract = rng.choice(pairs)
        soul = rng.choice(soul_pool)
        core_options = [name for name in plugin_pool if name not in {summoner, contract, soul}]
        # Keep the tested survival/burst heroes prominent while exploring both
        # Ares 307616 and Longshen 307434 hero-skill paths.
        hero = rng.choice([name for name in HERO_SKILLS if name in core_options])
        remaining = [name for name in core_options if name != hero]
        rng.shuffle(remaining)
        chosen = [summoner, soul, hero]
        for name in remaining:
            if len(chosen) == 6:
                break
            chosen.append(name)
        if len(chosen) != 6:
            continue
        slots = rng.sample(base.SLOTS_9, 7)
        lineup = list(zip(chosen, slots[:6])) + [(contract, slots[6])]
        if not is_targeted_valid(lineup, pets, contracts):
            continue
        insert(lineup, f"summon:{summoner}+{contract}")

    if len(candidate_map) < count:
        raise RuntimeError(f"定向变异仅生成{len(candidate_map)}组严格合法阵容，目标{count}")
    return list(candidate_map.values())[:count]


def nearby_layouts(lineup):
    occupied = [pos for _, pos in lineup]
    empty = [pos for pos in base.SLOTS_9 if pos not in occupied]
    out = []
    # All pairwise occupied-slot exchanges.
    for i in range(7):
        for j in range(i + 1, 7):
            trial = list(lineup)
            trial[i] = (trial[i][0], trial[j][1])
            trial[j] = (trial[j][0], occupied[i])
            out.append(trial)
    # Move each unit into either of the two empty cells.
    for i in range(7):
        for pos in empty:
            trial = list(lineup)
            trial[i] = (trial[i][0], pos)
            out.append(trial)
    return out


def replacement_layouts(lineup, pets, owned, contracts, replacement_pool):
    out = []
    summoner_index, summoner = find_contract_owner(lineup, contracts)
    if summoner_index is None:
        return out
    summoner_pos = lineup[summoner_index][1]
    # Switch among the four requested summoner-contract systems atomically.
    for new_summoner, new_contract in SUMMON_PAIRS:
        if new_summoner not in owned or new_contract not in owned or new_contract not in contracts.get(new_summoner, []):
            continue
        if new_summoner == summoner:
            continue
        trial = list(lineup)
        used = {name for index, (name, _) in enumerate(lineup[:6]) if index != summoner_index}
        if new_summoner in used or new_contract in used:
            continue
        trial[summoner_index] = (new_summoner, summoner_pos)
        trial[6] = (new_contract, lineup[6][1])
        out.append(trial)
    # Replace each other main unit while preserving the summoner's legal contract.
    for index in range(6):
        if index == summoner_index:
            continue
        used = {name for i, (name, _) in enumerate(lineup) if i != index}
        for replacement in replacement_pool:
            if replacement in used:
                continue
            trial = list(lineup)
            trial[index] = (replacement, lineup[index][1])
            out.append(trial)
    # Contract replacement stays within the current summoner's legal bindings.
    for replacement in contracts.get(summoner, []):
        if replacement not in owned:
            continue
        used = {name for name, _ in lineup[:6]}
        if replacement in used or replacement == lineup[6][0]:
            continue
        trial = list(lineup)
        trial[6] = (replacement, lineup[6][1])
        out.append(trial)
    return out


def hill_climb(top_five, pets, owned, cname_to_rid, contracts, replay, cache):
    replacement_pool = list(dict.fromkeys(
        [name for name in PLUGINS + SOUL_PICKS if name in owned]
        + [name for name, _ in SUMMON_PAIRS if name in owned]
        + [name for _, name in SUMMON_PAIRS if name in owned]
    ))
    refined = []
    for rank, (lineup, skill_id, metrics) in enumerate(top_five, 1):
        best_lineup, best_skill, best_metrics = list(lineup), skill_id, metrics
        # Four full neighborhood passes allow placement, member, contract and
        # hero-skill changes to combine without an unbounded search loop.
        for _pass in range(4):
            print(f"爬山 Top{rank}/5 第{_pass + 1}/4轮，当前20种子胜率={best_metrics[0]:.1%}", flush=True)
            trials = nearby_layouts(best_lineup)
            trials.extend(replacement_layouts(best_lineup, pets, owned, contracts, replacement_pool))
            for trial in trials:
                if not is_targeted_valid(trial, pets, contracts):
                    continue
                options = hero_skill_options(trial, pets)
                for candidate_skill, _owner in options:
                    m = evaluate(trial, candidate_skill, pets, cname_to_rid, replay, RETEST_SEEDS, cache)
                    if score_key(m) > score_key(best_metrics):
                        best_lineup, best_skill, best_metrics = list(trial), candidate_skill, m
            for candidate_skill, _owner in hero_skill_options(best_lineup, pets):
                m = evaluate(best_lineup, candidate_skill, pets, cname_to_rid, replay, RETEST_SEEDS, cache)
                if score_key(m) > score_key(best_metrics):
                    best_skill, best_metrics = candidate_skill, m
        refined.append((best_lineup, best_skill, best_metrics, rank))
    refined.sort(key=lambda row: score_key(row[2]), reverse=True)
    return refined


def action_order(lineup, skill_id, pets, cname_to_rid, replay):
    team0, soul0, companion = build_player_team(lineup, pets, cname_to_rid)
    skills = {1: replay.hero_skills[1]} if 1 in replay.hero_skills else {}
    if skill_id is not None:
        skills[0] = skill_id
    engine = BattleEngine(
        team0, copy.deepcopy(replay.team1_units), soul0, copy.deepcopy(replay.soul1),
        team0_speed=lineup_speed(lineup, pets), team1_speed=replay.team1_speed,
        rng=random.Random(200), challenge=copy.deepcopy(replay.challenge), hero_skills=skills,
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


def serialize_candidate(lineup, skill_id, pets, cname_to_rid, replay, metrics, contracts):
    skill_options = hero_skill_options(lineup, pets)
    owner = next((owner for sid, owner in skill_options if sid == skill_id), base.check_hero_skill_condition(lineup, pets))
    orders, companion = action_order(lineup, skill_id, pets, cname_to_rid, replay)
    grid = {(x, y): "—" for x, y in base.SLOTS_9}
    for index, (name, (x, y)) in enumerate(lineup):
        role = next((r[1] for r in ("神攻", "神盾", "神速", "神平衡") if r in pets[name].get("role", "")), "")
        mark = "契" if index == 6 else ""
        order = orders.get(index, "未出手")
        grid[(x, y)] = f"{order}.{name}{mark}({role})"
    if companion:
        x, y = companion["position"]
        order = orders.get("companion", "未出手")
        grid[(x, y)] = f"{order}.终湮魔誓·路因加德（伴生）"
    soul = next((name for name, _ in lineup if name in base.SOUL_NAME_TO_PBID), "无")
    _owner_index, owner_name = find_contract_owner(lineup, contracts)
    return {
        "metrics_50": {
            "wins": round(metrics[0] * len(FINAL_SEEDS)),
            "battles": len(FINAL_SEEDS),
            "win_rate": metrics[0],
            "enemy_average_remaining_hp": metrics[1],
            "player_average_alive": metrics[2],
            "player_combat_average_alive_including_companion": metrics[4],
            "average_big_rounds": metrics[3],
        },
        "soul": soul,
        "hero_skill_id": skill_id,
        "hero_skill_owner": owner,
        "hero_skill_threshold_satisfied": any(sid == skill_id for sid, _ in skill_options),
        "hero_skill_attribute_evidence": {
            "member_attributes": {name: pets[name].get("attr", "") for name, _ in lineup[:6]},
            "eligible_count": sum(pets[name].get("attr") in {"神草", "神水", "神火", "神无极"} for name, _ in lineup[:6]) if skill_id == 307616 else None,
            "eligible_attribute_kinds": sorted({pets[name].get("attr") for name, _ in lineup[:6] if pets[name].get("attr") in {"神草", "神水", "神火", "神无极"}}) if skill_id == 307616 else None,
        },
        "action_order_basis": "seed=200，模拟首次实际出手顺序，含抢占先机；未出手者单独标记",
        "speed": lineup_speed(lineup, pets),
        "contract_summoner": owner_name,
        "contract_pet": lineup[6][0],
        "members": [
            {"name": name, "position": list(pos), "contract": index == 6, "action_order": orders.get(index)}
            for index, (name, pos) in enumerate(lineup)
        ],
        "auto_companion": companion,
        "ordered_grid": "\n".join(
            "    " + " | ".join(f"{grid[(x, y)]:^20s}" for x in (2, 1, 0))
            for y in range(3)
        ),
    }


def engine_hashes():
    return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path(ROOT, "engine").rglob("*.py"))}


def real_panel_gate(pets, cname_to_rid):
    path = r"F:\奥奇传说\战斗回放13.json"
    reference = load_battle_from_replay(path, 0)
    lineup = replay_lineup(reference)
    team, soul, companion = build_player_team(lineup, pets, cname_to_rid)
    initial = {unit.race_id: copy.deepcopy(unit) for unit in team}
    engine = BattleEngine(team, copy.deepcopy(reference.team1_units), soul,
                          copy.deepcopy(reference.soul1),
                          team0_speed=lineup_speed(lineup, pets), team1_speed=reference.team1_speed,
                          challenge=copy.deepcopy(reference.challenge),
                          hero_skills=dict(reference.hero_skills), rng=random.Random(200))
    # Compare equivalent entry HP: existing core applies legal 1.25x/2x entry
    # effects here; never copy replay HP into the candidate or change the DB.
    engine._phase_battle_enter()
    rows = []
    fields = ("hp_max", "atk", "def_val", "crit_rate", "block_rate")
    for expected in reference.team0_units:
        actual = next((u for u in team if u.race_id == expected.race_id), None)
        if actual is None:
            rows.append({"race_id": expected.race_id, "name": expected.name, "passed": False,
                         "error": "constructed unit missing"})
            print(f"门禁 {expected.name} rid={expected.race_id}: constructed unit missing", flush=True)
            continue
        constructed = {field: getattr(initial[actual.race_id], field) for field in fields}
        # Only HP entry effects are relevant to this panel comparison. Avoid
        # folding handler attack buffs into the raw account panel.
        constructed["hp_max"] = actual.hp_max
        replay_panel = {field: getattr(expected, field) for field in fields}
        delta = {field: constructed[field] - replay_panel[field] for field in fields}
        passed = all(abs(delta[field]) <= (50_000 if field in ("hp_max", "atk", "def_val") else 1e-9)
                     for field in fields)
        row = {"name": canonical_name(expected), "race_id": actual.race_id,
               "constructed_before_entry": {field: getattr(initial[actual.race_id], field) for field in fields},
               "constructed": constructed, "replay": replay_panel, "delta": delta, "passed": passed,
               "position": [actual.x, actual.y], "replay_position": [expected.x, expected.y],
               "initial_vigour": initial[actual.race_id].vigour, "replay_initial_vigour": expected.vigour}
        rows.append(row)
        print(f"门禁 {row['name']} rid={actual.race_id}: solver={constructed} replay={replay_panel} delta={delta} pass={passed}", flush=True)
    metrics = evaluate(lineup, reference.hero_skills.get(0), pets, cname_to_rid, reference, FINAL_SEEDS, {})
    result = {"replay": path, "report_index": 0, "lineup": lineup, "companion": companion,
              "comparison": "raw account atk/def/rates; HP after core entry effects; absolute tolerance 50000",
              "rows": rows, "panel_passed": all(row["passed"] for row in rows),
              "final_seeds": FINAL_SEEDS, "wins": round(metrics[0] * 50), "battles": 50,
              "win_rate": metrics[0], "near_zero_win_rate_threshold": NEAR_ZERO_WIN_RATE,
              "outcome_passed": metrics[0] <= NEAR_ZERO_WIN_RATE,
              "enemy_average_remaining_hp": metrics[1], "player_average_alive": metrics[2]}
    result["passed"] = result["panel_passed"] and result["outcome_passed"]
    print(f"回放13门禁: panel={result['panel_passed']} wins={result['wins']}/50 passed={result['passed']}", flush=True)
    return result


def main():
    started = time.time()
    original_engine_hashes = engine_hashes()
    Path(ROOT, "work").mkdir(parents=True, exist_ok=True)
    db = load_real_pet_stats()
    pets = db["pets"]
    owned = load_owned_pet_names(db)
    cname_to_rid = resolve_real_race_map(db)
    gate = real_panel_gate(pets, cname_to_rid)
    gate_path = (
        str(Path(RESULT_PATH).with_name(Path(RESULT_PATH).stem + "_gate.json"))
        if RESULT_PATH else os.path.join(ROOT, "work", "solve_stage3_v5_real_gate.json")
    )
    with open(gate_path, "w", encoding="utf-8") as handle:
        json.dump(gate, handle, ensure_ascii=False, indent=2)
    if not gate["passed"]:
        with open(os.path.join(ROOT, "data", "bwiki_summon_contracts.json"), encoding="utf-8") as handle:
            contracts = json.load(handle).get("lingchu_contracts", {})
        references = find_reference_lineups(contracts, pets, owned)
        blocked = {"status": "blocked_by_real_panel_gate", "gate": gate,
                   "candidate_count": 0, "top3": [], "engine_unchanged": original_engine_hashes == engine_hashes(),
                   "stats_source": REAL_STATS_PATH, "stats_sha256": hashlib.sha256(Path(REAL_STATS_PATH).read_bytes()).hexdigest(),
                   "reference_lineups": references, "owned_pet_names": sorted(owned),
                   "engine_sha256": original_engine_hashes,
                   "elapsed_seconds": time.time() - started,
                   "reason": "Raw account panels exceed the 50000 tolerance against replay13; search was not started. No replay HP or trial stats were copied into candidates."}
        result_path = RESULT_PATH or os.path.join(ROOT, "work", "solve_stage3_v5_real_result.json")
        with open(result_path, "w", encoding="utf-8") as handle:
            json.dump(blocked, handle, ensure_ascii=False, indent=2)
        raise RuntimeError("真实面板硬门禁未通过；已保存差异证据，按要求禁止开始搜索")
    replay = load_battle_from_replay(REPLAY_PATH, report_index=REPORT_INDEX)
    if replay.challenge is None:
        raise RuntimeError("第3关真实回放未提供挑战规则")
    contracts_file = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")
    contract_data = json.load(open(contracts_file, encoding="utf-8"))
    contracts = {name: list(bound) for name, bound in contract_data.get("lingchu_contracts", {}).items()}
    reference_seeds = find_reference_lineups(contracts, pets, owned)
    candidates = generate_candidates(pets, owned, contracts, reference_seeds, count=2500)
    cache = {}

    # Verify and preserve the documented #67 reference on common 20- and 50-seed sets.
    seed67 = next(seed for seed in reference_seeds if seed["label"] == "#67")
    baseline_skill = seed67["hero_skill"]
    if baseline_skill not in (307616, 307434, 307517):
        baseline_skill = 307616
    baseline_20 = evaluate(seed67["lineup"], baseline_skill, pets, cname_to_rid, replay, RETEST_SEEDS, cache)
    baseline_50 = evaluate(seed67["lineup"], baseline_skill, pets, cname_to_rid, replay, FINAL_SEEDS, cache)

    quick = []
    for index, candidate in enumerate(candidates, 1):
        lineup = candidate["lineup"]
        options = hero_skill_options(lineup, pets)
        for skill_id, owner in options:
            metrics = evaluate(lineup, skill_id, pets, cname_to_rid, replay, QUICK_SEEDS, cache)
            quick.append((lineup, skill_id, metrics, candidate["sources"]))
        if index % 250 == 0:
            print(f"初筛 {index}/{len(candidates)} 阵容完成", flush=True)
    quick.sort(key=lambda row: score_key(row[2]), reverse=True)
    # Retain a template seed even if five-seed screening ranks it below noisy variants.
    for seed in reference_seeds:
        if not seed["eligible"] or seed["report_index"] == REPORT_INDEX:
            continue
        skill_id = seed["hero_skill"] if seed["hero_skill"] in (307616, 307434, 307517) else 307616
        m = evaluate(seed["lineup"], skill_id, pets, cname_to_rid, replay, QUICK_SEEDS, cache)
        quick.append((seed["lineup"], skill_id, m, [seed["label"]]))
    quick.sort(key=lambda row: score_key(row[2]), reverse=True)

    retested = []
    unique = set()
    for lineup, skill_id, _quick_metrics, sources in quick:
        key = (tuple(lineup), skill_id)
        if key in unique:
            continue
        unique.add(key)
        m = evaluate(lineup, skill_id, pets, cname_to_rid, replay, RETEST_SEEDS, cache)
        retested.append((lineup, skill_id, m, sources))
        if len(retested) == 35:
            break
    retested.sort(key=lambda row: score_key(row[2]), reverse=True)
    top_five = [(lineup, skill_id, metrics) for lineup, skill_id, metrics, _sources in retested[:5]]
    refined = hill_climb(top_five, pets, owned, cname_to_rid, contracts, replay, cache)

    final = []
    # Distinct final formations: two hills can converge to the same optimum.
    final_seen = set()
    finalists = refined + [(lu, skill, metrics, None) for lu, skill, metrics, _sources in retested]
    for lineup, skill_id, _metrics20, origin_rank in finalists:
        key = (tuple(sorted(lineup)), skill_id)
        if key in final_seen:
            continue
        final_seen.add(key)
        metrics50 = evaluate(lineup, skill_id, pets, cname_to_rid, replay, FINAL_SEEDS, cache)
        record = serialize_candidate(lineup, skill_id, pets, cname_to_rid, replay, metrics50, contracts)
        record["derived_from_top5_rank"] = origin_rank
        record["uplift_vs_real_67_percentage_points"] = round((metrics50[0] - baseline_50[0]) * 100.0, 1)
        final.append(record)
        if len(final) == 3:
            break
    final.sort(key=lambda row: (row["metrics_50"]["win_rate"], -row["metrics_50"]["enemy_average_remaining_hp"], row["metrics_50"]["player_average_alive"], -row["metrics_50"]["average_big_rounds"]), reverse=True)

    result = {
        "stage": 3,
        "status": "complete",
        "real_panel_gate": gate,
        "stats_source": REAL_STATS_PATH,
        "engine_unchanged": original_engine_hashes == engine_hashes(),
        "replay": REPLAY_PATH,
        "report_index": REPORT_INDEX,
        "enemy_units": [
            {"name": unit.name, "race_id": unit.race_id, "uid": unit.uid, "position": [unit.x, unit.y], "hp_max": unit.hp_max}
            for unit in replay.team1_units
        ],
        "enemy_speed": replay.team1_speed,
        "enemy_hero_skill": replay.hero_skills.get(1),
        "challenge": replay.challenge.__dict__,
        "owned_roster_source": r"C:\Users\666\.gemini\antigravity\scratch\aoqi-capture\captures\lingchu_sprites.csv",
        "owned_pet_count": len(owned),
        "owned_pet_names": sorted(owned),
        "candidate_count": len(candidates),
        "candidates_without_large_luyin": sum(all(name != "断界终湮·路因加德" for name, _ in c['lineup']) for c in candidates),
        "grid_columns_left_to_right": [2, 1, 0],
        "speed_threshold": MIN_SPEED,
        "quick_seed_range": QUICK_SEEDS,
        "retest_seed_range": [100, 119],
        "final_seed_range": [200, 249],
        "reference_lineups": [
            {"label": seed["label"], "report_index": seed["report_index"], "hero_skill": seed["hero_skill"],
             "eligible": seed["eligible"], "missing_owned_members": seed["missing_owned_members"],
             "lineup": [{"name": name, "position": list(pos)} for name, pos in seed["lineup"]]}
            for seed in reference_seeds
        ],
        "skipped_reference_lineups": [{"label": "#39", "reason": "账号所有者指定跳过未核验皮肤名种子"}],
        "engine_sha256": original_engine_hashes,
        "baseline_67": {
            "metrics_20_range_100_119": {"win_rate": baseline_20[0], "enemy_average_remaining_hp": baseline_20[1], "player_average_alive": baseline_20[2], "average_big_rounds": baseline_20[3], "combat_average_alive_including_companion": baseline_20[4]},
            "metrics_50_range_200_249": {"win_rate": baseline_50[0], "enemy_average_remaining_hp": baseline_50[1], "player_average_alive": baseline_50[2], "average_big_rounds": baseline_50[3], "combat_average_alive_including_companion": baseline_50[4]},
            "hero_skill_id": baseline_skill,
            "speed": lineup_speed(seed67["lineup"], pets),
        },
        "top35_retest": [
            {"metrics_20": {"win_rate": m[0], "enemy_average_remaining_hp": m[1], "player_average_alive": m[2], "average_big_rounds": m[3], "combat_average_alive_including_companion": m[4]}, "hero_skill_id": skill, "sources": sources, "lineup": [{"name": name, "position": list(pos)} for name, pos in lu]}
            for lu, skill, m, sources in retested
        ],
        "top3": final,
        "evaluation_count": len(cache),
        "simulated_battles": sum(len(key[2]) for key in cache),
        "source_sha256": {
            path: hashlib.sha256(open(os.path.join(ROOT, path), 'rb').read()).hexdigest()
            for path in ('engine/runner.py', 'engine/challenge.py', 'engine/data_loader.py',
                         'engine/skills/core_pets.py', 'data/pet_stats_lingchu169.json',
                         'tools/solve_stage3_targeted.py')
        },
        "elapsed_seconds": time.time() - started,
    }
    out = RESULT_PATH or os.path.join(ROOT, "work", "solve_stage3_v5_real_result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=lambda value: value.__dict__)
    print(f"结果已保存 {out}")
    print(f"#67 基准：20 seeds={baseline_20[0]:.1%}，50 seeds={baseline_50[0]:.1%}，速度={lineup_speed(seed67['lineup'], pets):.0f}")
    for rank, record in enumerate(final, 1):
        metrics = record["metrics_50"]
        print(f"Top {rank}：胜率={metrics['win_rate']:.1%} 敌剩血={metrics['enemy_average_remaining_hp']:,.0f} 己方存活={metrics['player_average_alive']:.2f} 回合={metrics['average_big_rounds']:.2f} 通灵师={record['soul']} 英雄技={record['hero_skill_id']} {record['hero_skill_owner']}")
        print(record["ordered_grid"])


if __name__ == "__main__":
    main()

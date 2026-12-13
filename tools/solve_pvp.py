from __future__ import annotations

import argparse
import copy
import json
import os
import random
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.data_loader import load_battle_from_replay, load_pet_stats
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit
from engine.soul import SoulState
from tools.solve_challenge import (
    ALL_LINGCHU_RESONATORS,
    CONTROL_SOUL_NAMES,
    CORE_HEROES,
    CORE_RESONATORS,
    CORE_SYNERGY_NAMES,
    FOCUS_GUARD_NAMES,
    SLOTS_9,
    SOUL_NAME_TO_PBID,
    TANK_GUARD_NAMES,
    _get_swf_trial_builds,
    assign_heuristic_slots,
    build_player_side,
    check_hero_skill_condition,
    format_grid,
    is_strictly_valid_lineup,
    resolve_race_map,
)

# 敌阵默认回退阵容；可用时由固定实战夹具覆盖。
DEFAULT_PVP_ENEMY_REPLAY = os.path.join(
    ROOT, "data", "pvp_enemy", "real_pvp_enemy_20261212.json"
)
PVP_ENEMY_LINEUP: List[Tuple[str, Tuple[int, int]]] = [
    ("万血之冠·薇斯佩拉", (0, 0)),
    ("至元御寰·极", (0, 1)),
    ("厨魂激燃·诺亚", (0, 2)),
    ("恒规秩序·龙尊", (1, 0)),
    ("万灵神冕·究", (1, 1)),
    ("至高王者·龙尊", (1, 2)),
    ("万始归终·极", (2, 2)),
]

if os.path.exists(DEFAULT_PVP_ENEMY_REPLAY):
    _fixture = load_battle_from_replay(DEFAULT_PVP_ENEMY_REPLAY)
    _seen = set()
    PVP_ENEMY_LINEUP = []
    for _unit in _fixture.team1_units:
        _name = _unit.name.split("]")[-1].strip()
        if _unit.is_phantom or _unit.race_id == 7355 or _name in _seen:
            continue
        _seen.add(_name)
        PVP_ENEMY_LINEUP.append((_name, (_unit.x, _unit.y)))
    del _fixture, _seen, _name, _unit


def _apply_verified_multipliers(units: List[Unit]) -> None:
    swf = _get_swf_trial_builds()
    for u in units:
        rec = swf.get(str(u.race_id))
        if rec is not None:
            u.star_shilu_boost = 0.12 if "弑戮无赦" in str(rec) else 0.0
            u.star_guard_rate = 0.18 if "守护" in str(rec) else 0.0
        u.star_guard_mode = "settled_before_shield"
        u.badge_experiment_mode = "body"


def build_pvp_enemy_side(
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    *,
    use_swf_trial: bool = True,
) -> Tuple[List[Unit], Optional[SoulState]]:
    fallback_lineup = [(cn, pos) for cn, pos in PVP_ENEMY_LINEUP if cn in pets]
    units, soul = build_player_side(
        fallback_lineup,
        pets,
        cname_to_rid,
        full_stars=True,
        bogaqiu_book=None,
        use_swf_trial=use_swf_trial,
    )
    for idx, u in enumerate(units):
        u.uid += 100
        if u.envoy_owner_uid is not None:
            u.envoy_owner_uid += 100
        u.team_id = 1
        # trial 面板自带起始气势；普通面板沿用当前满配设定。
        if u.race_id == 7356:
            u.vigour = 0
        elif not use_swf_trial:
            u.vigour = 50 if "万灵神冕·究" in u.name else 130
    _apply_verified_multipliers(units)
    if soul is not None:
        soul.team_id = 1
        soul.owner_uid += 100
    return units, soul


_REAL_ENEMY_TEMPLATES: Dict[
    Tuple[bool, str],
    Tuple[List[Unit], Optional[SoulState], float, Dict[int, int]],
] = {}


def load_real_pvp_enemy(
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    replay_path: Optional[str] = None,
    *,
    trial: bool = False,
) -> Tuple[List[Unit], Optional[SoulState], Optional[float]]:
    return load_real_pvp_enemy_data(
        pets, cname_to_rid, replay_path, trial=trial
    )[:3]


def load_real_pvp_enemy_data(
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    replay_path: Optional[str] = None,
    *,
    trial: bool = False,
) -> Tuple[List[Unit], Optional[SoulState], Optional[float], Dict[int, int]]:
    replay_path = replay_path or DEFAULT_PVP_ENEMY_REPLAY
    cache_key = (bool(trial), os.path.abspath(replay_path))
    if cache_key not in _REAL_ENEMY_TEMPLATES and os.path.exists(replay_path):
        b = load_battle_from_replay(replay_path, trial=trial)
        _apply_verified_multipliers(b.team1_units)
        enemy_hero_skills = (
            {1: int(b.hero_skills[1])} if 1 in b.hero_skills else {}
        )
        _REAL_ENEMY_TEMPLATES[cache_key] = (
            b.team1_units,
            b.soul1,
            float(b.team1_speed),
            enemy_hero_skills,
        )
    if cache_key in _REAL_ENEMY_TEMPLATES:
        u1, s1, spd1, hero_skills = _REAL_ENEMY_TEMPLATES[cache_key]
        return copy.deepcopy(u1), copy.deepcopy(s1), spd1, dict(hero_skills)
    u1, s1 = build_pvp_enemy_side(pets, cname_to_rid, use_swf_trial=trial)
    fallback_lineup = [(cn, pos) for cn, pos in PVP_ENEMY_LINEUP if cn in pets]
    hero_cn = check_hero_skill_condition(fallback_lineup, pets)
    if not hero_cn:
        hero_cn = next(
            (
                cn
                for cn, _ in fallback_lineup
                if cn in pets
                and (
                    "超级英雄" in str(pets[cn].get("role", ""))
                    or "元素英雄" in str(pets[cn].get("role", ""))
                )
            ),
            None,
        )
    skill_id = int(cname_to_rid.get(hero_cn, 0) or 0) + 300000 if hero_cn else 0
    hero_skills = {1: skill_id} if skill_id else {}
    return u1, s1, None, hero_skills


def evaluate_pvp_lineup(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    seeds: List[int],
    *,
    trial: bool = False,
) -> Tuple[float, float, float, float, float]:
    wins = 0
    first_strikes = 0
    rem_enemy_hp = 0.0
    alive_p = 0
    rounds_sum = 0
    for sd in seeds:
        u0, s0 = build_player_side(
            lineup,
            pets,
            cname_to_rid,
            full_stars=True,
            bogaqiu_book="书灵:阿特拉斯",
            use_swf_trial=trial,
        )
        if not trial:
            for u in u0:
                u.vigour = 0 if u.race_id == 7356 else 50 if "万灵神冕·究" in u.name else 130
        _apply_verified_multipliers(u0)
        u1, s1, spd1, hero_skills = load_real_pvp_enemy_data(
            pets, cname_to_rid, trial=trial
        )
        eng = BattleEngine(
            u0,
            u1,
            s0,
            s1,
            team1_speed=spd1,
            challenge=None,
            hero_skills=hero_skills,
            rng=random.Random(sd),
            duola_rules="local_legacy",
        )
        log = eng.run()
        if log.winner == 0:
            wins += 1
        if log.steps and log.steps[0].team_id == 0:
            first_strikes += 1
        rem_enemy_hp += sum(max(0.0, u.hp) for u in eng.sides[1].units)
        alive_p += len(eng.sides[0].alive_units())
        rounds_sum += log.big_rounds_played
    n = max(1, len(seeds))
    return wins / n, first_strikes / n, rem_enemy_hp / n, alive_p / n, rounds_sum / n


def print_pvp_debug(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    seed: int = 100,
    *,
    trial: bool = False,
) -> None:
    u0, s0 = build_player_side(
        lineup,
        pets,
        cname_to_rid,
        full_stars=True,
        bogaqiu_book="书灵:阿特拉斯",
        use_swf_trial=trial,
    )
    if not trial:
        for u in u0:
            u.vigour = 0 if u.race_id == 7356 else 50 if "万灵神冕·究" in u.name else 130
    _apply_verified_multipliers(u0)
    u1, s1, spd1, hero_skills = load_real_pvp_enemy_data(
        pets, cname_to_rid, trial=trial
    )
    eng = BattleEngine(
        u0,
        u1,
        s0,
        s1,
        team1_speed=spd1,
        challenge=None,
        hero_skills=hero_skills,
        rng=random.Random(seed),
        duola_rules="local_legacy",
    )
    log = eng.run()

    spd0 = sum(
        u.speed for u in eng.sides[0].units
        if not u.is_contract and not u.is_envoy and "wangzhe_clone" not in u.flags and u.race_id != 7356
    )
    spd1_disp = spd1 if spd1 is not None else sum(
        u.speed for u in eng.sides[1].units
        if not u.is_contract and not u.is_envoy and "wangzhe_clone" not in u.flags and u.race_id != 7356
    )
    res_str = "己方胜" if log.winner == 0 else "敌方胜"
    print(f"=== 战局诊断 (seed={seed}) ===")
    print(
        f"结果: {res_str} | 总速度: 己方={int(spd0)} vs 敌方={int(spd1_disp)} | "
        f"实际大回合={log.big_rounds_played} | 总步数={len(log.steps)}"
    )
    print(
        f"终局存活: 己方={len(eng.sides[0].alive_units())}/{len(eng.sides[0].units)} | "
        f"敌方={len(eng.sides[1].alive_units())}/{len(eng.sides[1].units)}"
    )
    for br in range(1, log.big_rounds_played + 1):
        br_steps = [st for st in log.steps if st.big_round == br]
        p_acts = sum(1 for st in br_steps if st.team_id == 0)
        e_acts = sum(1 for st in br_steps if st.team_id == 1)
        p_res = sum(1 for st in br_steps if st.team_id == 0 and st.is_resonance)
        e_res = sum(1 for st in br_steps if st.team_id == 1 and st.is_resonance)
        print(f"  [大回合 {br}] 己方出手={p_acts}次(通灵={p_res}) | 敌方出手={e_acts}次(通灵={e_res})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=1200, help="随机采样阵容数")
    ap.add_argument("--trial", action="store_true", help="双方使用官方试用面板 trial=True")
    args = ap.parse_args()
    trial_mode = args.trial

    t0 = time.time()
    db = load_pet_stats()
    pets = db["pets"]
    cname_to_rid = resolve_race_map(pets, db["by_race_id"])
    swf = _get_swf_trial_builds()
    for rid_s, rec in swf.items():
        nm = rec.get("name", "").replace("[灵初]", "")
        if nm and (nm not in cname_to_rid or str(cname_to_rid[nm]) not in swf):
            cname_to_rid[nm] = int(rid_s)

    pool = [
        cn for cn, st in pets.items()
        if not st.get("is_low_build") and get_handler_for_unit(0, cn) is not DEFAULT_HANDLER
    ]
    pool_set = set(pool)
    summon_path = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")
    raw_contracts: Dict[str, List[str]] = {}
    if os.path.exists(summon_path):
        with open(summon_path, "r", encoding="utf-8") as sf:
            raw_contracts = json.load(sf).get("lingchu_contracts", {})
    raw_contracts.setdefault("断界终湮·路因加德", []).append("终湮魔誓·路因加德")
    lingchu_contracts: Dict[str, List[str]] = {
        s: [c for c in cs if c in pool_set]
        for s, cs in raw_contracts.items()
        if s in pool_set and any(c in pool_set for c in cs)
    }
    summoners_avail = list(lingchu_contracts.keys())

    resonators = [cn for cn in pool if cn in SOUL_NAME_TO_PBID]
    non_resonators = [cn for cn in pool if cn not in ALL_LINGCHU_RESONATORS]
    heroes = [
        cn for cn in pool
        if "超级英雄" in pets[cn].get("role", "") or "元素英雄" in pets[cn].get("role", "")
    ]
    tanks_avail = [cn for cn in TANK_GUARD_NAMES if cn in non_resonators]
    focus_avail = [cn for cn in FOCUS_GUARD_NAMES if cn in non_resonators]
    fast_pool = [cn for cn in sorted(non_resonators, key=lambda c: -pets[c]["speed"])[:18]]
    burst_dps = [cn for cn in sorted(non_resonators, key=lambda c: -pets[c]["atk"])[:14]]

    core_res_avail = [cn for cn in CORE_RESONATORS if cn in resonators] or resonators
    core_hero_avail = [cn for cn in CORE_HEROES if cn in heroes and cn not in ALL_LINGCHU_RESONATORS]
    ctrl_avail = [cn for cn in CONTROL_SOUL_NAMES if cn in non_resonators]
    synergy_avail = [cn for cn in CORE_SYNERGY_NAMES if cn in non_resonators]

    rng = random.Random(20261129)
    candidates: List[List[Tuple[str, Tuple[int, int]]]] = []

    def build_valid_candidate(idx_sample: int) -> Optional[List[Tuple[str, Tuple[int, int]]]]:
        for _retry in range(12):
            chosen: List[str] = []
            mode = idx_sample % 4

            def add_unique(c: str) -> None:
                if c not in chosen and len(chosen) < 6:
                    if c in ALL_LINGCHU_RESONATORS and any(x in ALL_LINGCHU_RESONATORS for x in chosen):
                        return
                    chosen.append(c)

            if rng.random() < 0.75 and core_res_avail:
                res_pick = rng.choice(core_res_avail)
            else:
                res_pick = rng.choice(resonators)
            add_unique(res_pick)

            hero_candidates = [h for h in heroes if h not in ALL_LINGCHU_RESONATORS] or heroes
            if rng.random() < 0.75 and core_hero_avail:
                hero_pick = rng.choice(core_hero_avail)
            else:
                hero_pick = rng.choice(hero_candidates)
            add_unique(hero_pick)

            if summoners_avail and idx_sample % 2 == 0:
                s_cands = [s for s in summoners_avail if s not in ALL_LINGCHU_RESONATORS or s == res_pick]
                if s_cands:
                    add_unique(rng.choice(s_cands))

            if hero_pick == "御命龙皇·梵天":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神幻", "神无极"}]
            elif hero_pick == "湮星天翼·碎空":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神幻", "神无极"}]
            elif hero_pick == "天鹰守域·阿瑞斯":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神草", "神水", "神火", "神无极"}]
            elif hero_pick == "玄冕圣璨·无烬":
                pref_pool = [c for c in non_resonators if "神平衡" in pets[c].get("role", "")]
            else:
                pref_pool = non_resonators

            pref_set = set(pref_pool)
            pref_synergy = [c for c in synergy_avail if c in pref_set]
            pref_fast = [c for c in fast_pool if c in pref_set]

            if mode == 0:
                # 高速先手控魂阵
                if ctrl_avail:
                    for ct in rng.sample(ctrl_avail, rng.randint(1, min(2, len(ctrl_avail)))):
                        add_unique(ct)
                mix = list(dict.fromkeys(pref_fast + pref_synergy)) or pref_pool
                for d in rng.sample(mix, min(4, len(mix))):
                    add_unique(d)
            elif mode == 1:
                # 控魂 + 保命集中反打阵
                if ctrl_avail:
                    add_unique(rng.choice(ctrl_avail))
                guard = list(dict.fromkeys(focus_avail + tanks_avail))
                if guard:
                    add_unique(rng.choice(guard))
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)
            elif mode == 2:
                # 双坦高防消耗阵
                if tanks_avail:
                    for t in rng.sample(tanks_avail, min(2, len(tanks_avail))):
                        add_unique(t)
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)
            else:
                # 全量 171 灵初自由探索
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)

            while len(chosen) < 6 and pref_pool:
                add_unique(rng.choice(pref_pool))
            while len(chosen) < 6:
                add_unique(rng.choice(non_resonators))

            lu = assign_heuristic_slots(
                chosen,
                pets,
                rng,
                last_actor_speed_bias=False,
                elite_row_bias=(mode in (0, 1)),
            )
            contract_opts = [
                c for s in chosen if s in lingchu_contracts
                for c in lingchu_contracts[s]
                if c not in chosen and c not in ALL_LINGCHU_RESONATORS
            ]
            if contract_opts:
                used_slots = {xy for _, xy in lu}
                free_slots = [xy for xy in SLOTS_9 if xy not in used_slots]
                if free_slots:
                    lu.append((rng.choice(contract_opts), rng.choice(free_slots)))

            if is_strictly_valid_lineup(lu, pets, lingchu_contracts):
                return lu
        return None

    for i in range(args.samples):
        cand = build_valid_candidate(i)
        if cand is not None:
            candidates.append(cand)

    # 第一阶段：2 种子快筛
    scored: List[Tuple[Tuple[float, float, float], List[Tuple[str, Tuple[int, int]]]]] = []
    for lu in candidates:
        wr, fs, rem_hp, a0, _ = evaluate_pvp_lineup(lu, pets, cname_to_rid, [42, 43], trial=trial_mode)
        scored.append(((wr, a0, -rem_hp), lu))

    scored.sort(key=lambda x: x[0], reverse=True)
    top20 = [lu for _, lu in scored[:20]]

    # 第二阶段：20 种子蒙特卡洛复测
    mc_seeds = list(range(100, 120))
    final_list = []
    for lu in top20:
        wr, fs, rem_hp, a0, rds = evaluate_pvp_lineup(lu, pets, cname_to_rid, mc_seeds, trial=trial_mode)
        final_list.append(((wr, a0, -rem_hp), wr, fs, rem_hp, a0, rds, lu))

    final_list.sort(key=lambda x: x[0], reverse=True)

    # 第三阶段：Top 3 爬山精调
    core_refine = [cn for cn in (CONTROL_SOUL_NAMES + CORE_SYNERGY_NAMES) if cn in pool_set]
    refine_pool = list(dict.fromkeys(core_refine + fast_pool + tanks_avail + burst_dps + resonators + heroes + summoners_avail))
    for idx in range(min(3, len(final_list))):
        best_key, best_wr, best_fs, best_hp, best_a0, best_rds, best_lu = final_list[idx]
        best_lu = list(best_lu)
        n_units = len(best_lu)

        for i in range(n_units):
            for j in range(i + 1, n_units):
                trial = list(best_lu)
                trial[i] = (best_lu[i][0], best_lu[j][1])
                trial[j] = (best_lu[j][0], best_lu[i][1])
                wr, fs, rem_hp, a0, rds = evaluate_pvp_lineup(trial, pets, cname_to_rid, mc_seeds, trial=trial_mode)
                k = (wr, a0, -rem_hp)
                if k > best_key:
                    best_key, best_wr, best_fs, best_hp, best_a0, best_rds, best_lu = k, wr, fs, rem_hp, a0, rds, trial

        for pos in range(min(6, n_units)):
            used = {cn for k_i, (cn, _) in enumerate(best_lu) if k_i != pos}
            slot_xy = best_lu[pos][1]
            for cand_cn in refine_pool:
                if cand_cn in used:
                    continue
                trial = list(best_lu)
                trial[pos] = (cand_cn, slot_xy)
                if not is_strictly_valid_lineup(trial, pets, lingchu_contracts):
                    continue
                wr, fs, rem_hp, a0, rds = evaluate_pvp_lineup(trial, pets, cname_to_rid, mc_seeds, trial=trial_mode)
                k = (wr, a0, -rem_hp)
                if k > best_key:
                    best_key, best_wr, best_fs, best_hp, best_a0, best_rds, best_lu = k, wr, fs, rem_hp, a0, rds, trial

        final_list[idx] = (best_key, best_wr, best_fs, best_hp, best_a0, best_rds, best_lu)

    final_list.sort(key=lambda x: x[0], reverse=True)

    elapsed = time.time() - t0
    enemy_spd = sum(
        pets[cn]["speed"]
        for cn, _ in PVP_ENEMY_LINEUP[:6]
        if cn in pets
    )
    print(f"=== 普通 PVP 自动破阵完成 (耗时 {elapsed:.2f}s | 严格合法样本 {len(candidates)} 组 + Top20×20局复测 + Top3爬山精调) ===")
    print(f"敌阵 6 人主阵速度={int(enemy_spd)} | 通灵师=万灵神冕·究 | 英雄=万血之冠·薇斯佩拉\n")

    for rank, (_k, wr, fs, rem_hp, a0, rds, lu) in enumerate(final_list[:3], 1):
        contract_cn = lu[6][0] if len(lu) == 7 else None
        res_cn = next((cn for cn, _ in lu if cn in SOUL_NAME_TO_PBID), "无")
        hero_cn = check_hero_skill_condition(lu, pets) or "未激活"
        ordered_lu = sorted(lu, key=lambda kv: (kv[1][1], kv[1][0]))
        my_spd = sum(pets[cn]["speed"] for cn, _ in lu[:6])
        line_names = " -> ".join(
            f"{cn}(契约召唤)" if cn == contract_cn else cn for cn, _ in ordered_lu
        )
        print(
            f"【推荐破阵 #{rank}】({len(lu)}人出战 | 主阵6人速度={int(my_spd)}) "
            f"20局胜率={wr*100:.1f}% | 先手率={fs*100:.1f}% | 己方平均存活={a0:.1f}只 | 平均大回合={rds:.2f}"
        )
        print(f"  激活通灵师: {res_cn} | 激活英雄技: {hero_cn}")
        print(f"  成员(按行动序): {line_names}")
        print("  九宫格站位([后排] | [中排] | [前排(靠中间)]，左阵面向右):")
        print(format_grid(lu, pets, mirror_left=True))
        print()

    if final_list:
        print_pvp_debug(final_list[0][6], pets, cname_to_rid, seed=100, trial=trial_mode)


if __name__ == "__main__":
    main()

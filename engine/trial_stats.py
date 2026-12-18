"""Client PetBuild arithmetic, separate from battle-entry effects.
Inputs are extracted component contributions; never calibrated from battle damage.
Only the two documented default set3 builds are currently supported.
"""
from collections import defaultdict
import csv
from functools import lru_cache
import json
import math
from pathlib import Path
import re


def load_trial_builds(all_lingchu=False):
    filename = 'trial_all_lingchu_components.json' if all_lingchu else 'trial_set3_components.json'
    return json.loads((Path(__file__).resolve().parent.parent / 'data' / filename).read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def _trial_defense_sources():
    root = Path(__file__).resolve().parent.parent
    star_rates = {}
    with (root / 'data/client_tables/10_星神配置表.csv').open(encoding='utf-8-sig', newline='') as fh:
        for row in csv.DictReader(fh):
            match = re.search(r'\{([\d.]+)%\}', row.get('desc', ''))
            if row.get('parent_defineId') == '73' and match:
                star_rates[int(row['level'])] = float(match.group(1)) / 100.0
    badge_effects = json.loads(
        (root / 'data/badge_damage_effects.json').read_text(encoding='utf-8')
    )['effects']
    return star_rates, badge_effects


def trial_damage_reduction(record):
    """Return deterministic configured trial reduction from Star 73 and active badges."""
    raw = record.get('raw_preset') or []
    if len(raw) < 11:
        return 0.0
    star_rates, badge_effects = _trial_defense_sources()
    star_ids = set(str(raw[7]).split(','))
    rate = star_rates.get(int(record.get('star_level') or 0), 0.0) if '73' in star_ids else 0.0
    for slot in str(raw[10]).split('|'):
        if '#' not in slot:
            continue
        badge = slot.split('#', 1)[1]
        if ':' not in badge:
            continue
        badge_id, active = badge.split(':', 1)
        if active == '1':
            rate += float((badge_effects.get(badge_id) or {}).get('defense_rate', 0.0))
    return rate


def calculate_trial_build(record):
    p=defaultdict(float)
    for component in record['components'].values():
        for key,value in component.items():p[key]+=value
    length=record['level']*record['growth']
    values={}
    for key in ('生命','速度','超物攻','超魔攻','超物防','超魔防'):
        if key=='速度':
            v=((.06*length*p[key+'种族']+.18*length*p[key+'个体']+20*length+p[key])/20+p[key+'装备'])*(1+p[key+'率'])*(1+p['速度装备率'])
        else:
            coef=.06 if key=='生命' else .12
            constant=20*length if key in ('生命','超物攻','超魔攻') else 0
            flat=p[key]+(0 if key=='生命' else p['全属性'])
            v=(coef*length*p[key+'种族']+.18*length*p[key+'个体']+constant+p[key+'装备']+flat)*(1+p[key+'率']+p['全属性率'])
        values[key]=math.floor(v)
    for key in ('命中率','闪避率','破击率','格挡率','暴击率','防暴率'):
        values[key]=math.floor(p[key]*100+0.5)/100
    values['气势']=50+p['起始气势']
    for key in ('强化之力', '抵抗之力'):
        values[key]=math.floor(p[key]+p[key+'装备'])
    return values


def apply_trial_build(unit, record):
    s=calculate_trial_build(record)
    unit.flags.discard("trial_hero_306486_applied")
    unit.flags.discard("trial_hero_aura_applied")
    # 试用面板「生命」= 基础生命上限（不含英雄光环等入场加成），映射到 base_hp_max；
    # 真实战斗血量 hp_max 仍取战报 cts.maxHp（权威观测值，见 data_loader 战前快照跳过）。
    mapping={'生命':'base_hp_max','超物攻':'patk','超魔攻':'matk','超物防':'pdef','超魔防':'mdef','速度':'speed',
             '命中率':'hit_rate','闪避率':'dodge_rate','破击率':'pierce_rate','格挡率':'block_rate','暴击率':'crit_rate','防暴率':'anti_crit_rate','强化之力':'enhance_point','抵抗之力':'resist_point'}
    for key,field in mapping.items():setattr(unit,field,s[key])
    unit.atk=max(unit.patk,unit.matk);unit.def_val=max(unit.pdef,unit.mdef)
    unit.base_crit_rate=unit.crit_rate;unit.base_anti_crit_rate=unit.anti_crit_rate;unit.base_block_rate=unit.block_rate
    unit.resist_base=unit.resist_point
    unit.qiguan_level=record['qiguan_level']
    unit.flags.discard('stats_missing');unit.flags.add('stats_swf_trial')
    # Existing replay hp/maxHp/vigour are authoritative observations, not rebuilt.
    return s


def apply_trial_team_auras(bundle):
    """Base trial stats exclude in-battle hero additions.
    All lingchu hero skills (300000 <= hid < 400000) grant +50000 to four combat stats
    plus hero_atk_boost/hero_dmg_red. HP stays the observed replay value.
    """
    roster = {0: bundle.team0_units, 1: bundle.team1_units}
    for team in bundle.raw_br.get('or', {}).get('team', []):
        selected = [int(p.get('hs') or 0) for p in team.get('players', []) if int(p.get('hs') or 0) > 0]
        if not selected:
            continue
        if not all(300000 <= hid < 400000 for hid in selected):
            raise ValueError('试用团队英雄属性尚未还原: ' + str(selected))
        for u in roster[int(team['id'])]:
            if 'trial_hero_aura_applied' in u.flags or 'trial_hero_306486_applied' in u.flags:
                continue
            for field in ('patk', 'matk', 'pdef', 'mdef'):
                setattr(u, field, getattr(u, field) + 50000)
            u.atk=max(u.patk,u.matk)
            u.def_val=max(u.pdef,u.mdef)
            u.hero_atk_boost=True
            u.hero_dmg_red=True
            u.flags.add('trial_hero_aura_applied')


@lru_cache(maxsize=1)
def _replay_build_signatures():
    """Calculate the static opening signatures once, without reading replay traces."""
    try:
        builds = load_trial_builds(all_lingchu=True)
    except FileNotFoundError:
        return {}
    return {race_id: (record, calculate_trial_build(record)) for race_id, record in builds.items()}


def apply_matching_replay_defaults(bundle, lookup_cached_panel):
    """Infer set3 panels only when both sides independently match the preset.

    Require at least two distinct non-summoned base units on each side to
    match level, full opening HP with the recorded hero aura, and vigour
    exactly. A matching cached HP is ambiguous and supplies no evidence.
    Unmatched units retain their cached panels. Never inspect the result,
    action trace or file name, and do not turn on the trial damage pipeline.
    """
    report = bundle.raw_br
    if bundle.scene != "default" or report.get("pve"):
        return
    signatures = _replay_build_signatures()
    units = {(u.team_id, u.uid): u for u in bundle.team0_units + bundle.team1_units}
    matched_teams = {}
    for team in report["or"]["team"]:
        tid = int(team["id"])
        player = team["players"][0]
        hero = int(player.get("hs") or 0)
        if hero and not 300000 <= hero < 400000:
            continue
        aura = 50_000 if hero else 0
        anchors = set()
        matched = []
        for entry in player.get("cts", ()):
            if entry.get("ics") or entry.get("ias"):
                continue
            unit = units.get((tid, int(entry["id"])))
            if unit is None:
                continue
            # The order spirit inherits the body's preset, as in profiles.py.
            race_id = str(7355 if unit.race_id == 7356 else unit.race_id)
            signature = signatures.get(race_id)
            if signature is None:
                continue
            record, stats = signature
            hp = entry.get("maxHp")
            if (
                int(entry.get("lvl") or -1) != int(record["level"])
                or hp != stats["生命"] + aura
                or entry.get("hp") != hp
                or entry.get("vigour") != stats["气势"]
            ):
                continue
            cached = lookup_cached_panel(unit.race_id, entry.get("name", "")) or {}
            if int(cached.get("hp") or 0) + aura == hp:
                continue
            matched.append((unit, record))
            if unit.race_id != 7356 and not entry.get("icr"):
                anchors.add(race_id)
        if len(anchors) >= 2:
            matched_teams[tid] = (aura, matched)

    if set(matched_teams) != {0, 1}:
        return

    for aura, matched in matched_teams.values():
        for unit, record in matched:
            apply_trial_build(unit, record)
            if aura:
                for field in ("patk", "matk", "pdef", "mdef"):
                    setattr(unit, field, getattr(unit, field) + aura)
                unit.atk = max(unit.patk, unit.matk)
                unit.def_val = max(unit.pdef, unit.mdef)
            unit.flags.add("stats_swf_replay_match")


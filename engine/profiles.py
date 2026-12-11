"""Explicit diagnostic assumptions, never inferred from replay outcomes."""
import copy
import math
import json
import re
from pathlib import Path


def validate_profile(profile):
    p = copy.deepcopy(profile)
    if not isinstance(p, dict) or set(p) - {'label', 'duola_rules', 'equipment', 'stats_source', 'star_experiment', 'badge_experiment', 'resist_overrides', 'target_rule', 'longzun_aux_experiment', 'trial_damage_pool'}:
        raise ValueError('profile 仅支持 label、duola_rules、equipment、stats_source、star_experiment、badge_experiment、resist_overrides、target_rule、longzun_aux_experiment、trial_damage_pool')
    if not isinstance(p.get('label'), str) or not p['label'].strip():
        raise ValueError('profile 需要非空 label，说明配置依据或假设')
    if p.get('duola_rules', 'june_2026') not in ('bwiki', 'local_legacy', 'june_2026'):
        raise ValueError('未知哆啦规则版本')
    if p.get('stats_source') not in (None, 'swf_trial_set3', 'swf_lingchu_set3'):
        raise ValueError('未知面板来源')
    if p.get('target_rule', 'front_row') not in ('front_row', 'mirror_column'):
        raise ValueError('target_rule 必须为 front_row 或 mirror_column')
    if type(p.get('longzun_aux_experiment', False)) is not bool:
        raise ValueError('longzun_aux_experiment 必须为布尔值；默认关闭')
    if type(p.get('trial_damage_pool', False)) is not bool:
        raise ValueError('trial_damage_pool 必须为布尔值')
    if p.get('trial_damage_pool') and p.get('stats_source') != 'swf_lingchu_set3':
        raise ValueError('trial_damage_pool 仅支持 swf_lingchu_set3')
    experiment = p.get('star_experiment')
    if experiment is not None:
        if p.get('stats_source') not in ('swf_trial_set3', 'swf_lingchu_set3'):
            raise ValueError('星神实验必须显式使用SWF试用配装')
        required = {'shilu_fixed', 'guard_mode'}
        optional = {'shilu_excluded_units'}
        if not isinstance(experiment, dict) or not required <= set(experiment) or set(experiment) - required - optional:
            raise ValueError('星神实验需要 shilu_fixed、guard_mode；可选 shilu_excluded_units')
        boost = experiment['shilu_fixed']
        if type(boost) not in (int, float) or not math.isfinite(boost) or not 0.12 <= boost <= 0.30:
            raise ValueError('shilu_fixed 必须在0.12至0.30之间，且仅为固定诊断值')
        if experiment['guard_mode'] not in ('hp_only', 'pre_shield', 'settled_before_shield'):
            raise ValueError('guard_mode 必须为 hp_only、pre_shield 或 settled_before_shield')
        excluded = experiment.get('shilu_excluded_units', [])
        if not isinstance(excluded, list) or any(not isinstance(key, str) or not re.fullmatch(r'\d+:\d+', key) for key in excluded):
            raise ValueError('shilu_excluded_units 必须为 team:uid 字符串列表')
        if len(excluded) != len(set(excluded)):
            raise ValueError('shilu_excluded_units 不能重复')
    badge = p.get('badge_experiment', 'off')
    if badge not in ('off', 'body', 'total'):
        raise ValueError('badge_experiment 必须为 off、body 或 total')
    if badge != 'off' and (not experiment or experiment['guard_mode'] != 'settled_before_shield'):
        raise ValueError('元魂乘区实验仅支持显式settled_before_shield星神实验')
    equipment = p.get('equipment', {})
    if not isinstance(equipment, dict):
        raise ValueError('equipment 必须按 team:uid 映射')
    for key, value in equipment.items():
        if not isinstance(key, str) or len(key.split(':')) != 2 or not all(x.isdigit() for x in key.split(':')):
            raise ValueError('equipment 键必须为 team:uid')
        if not isinstance(value, dict) or set(value) != {'qiguan_level'}:
            raise ValueError('equipment 条目仅支持 qiguan_level')
        level = value['qiguan_level']
        if type(level) is not int or not 0 <= level <= 8:
            raise ValueError('气贯星河等级必须为0至8的整数')
    resist_overrides = p.get('resist_overrides', {})
    if not isinstance(resist_overrides, dict):
        raise ValueError('resist_overrides 必须按 team:uid 映射')
    for key, value in resist_overrides.items():
        if not isinstance(key, str) or not re.fullmatch(r'\d+:\d+', key):
            raise ValueError('resist_overrides 键必须为 team:uid')
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError('resist_overrides 值必须为有限的非负数')
    return p


def _build_race_id(unit, builds):
    # Race 7356 is an extra attack that uses Longzun's offensive build.
    if unit.race_id == 7356 and '7355' in builds:
        return '7355'
    return str(unit.race_id)


def _apply_build(unit, record):
    from .trial_stats import apply_trial_build
    apply_trial_build(unit, record)
    if unit.race_id == 7356:
        unit.role = ""


def apply_profile(bundle, profile):
    p = validate_profile(profile)
    roster = {f'{u.team_id}:{u.uid}': u for u in bundle.team0_units + bundle.team1_units}
    challenge = getattr(bundle, 'challenge', None)
    profile_roster = [
        u for u in roster.values()
        if not (
            challenge is not None
            and u.team_id == 1
            and u.uid == challenge.elite_uid
        )
    ]
    for key in p.get('equipment', {}):
        if key not in roster:
            raise ValueError(f'配装单位不存在于本战报: {key}')
    for key in p.get('resist_overrides', {}):
        if key not in roster:
            raise ValueError(f'抵抗覆盖单位不存在于本战报: {key}')
    experiment = p.get('star_experiment')
    if experiment:
        for key in experiment.get('shilu_excluded_units', []):
            if key not in roster:
                raise ValueError(f'弑戮排除单位不存在于本战报: {key}')
    if p.get('stats_source') in ('swf_trial_set3', 'swf_lingchu_set3'):
        from .trial_stats import load_trial_builds, apply_trial_team_auras
        builds = load_trial_builds(all_lingchu=p.get('stats_source') == 'swf_lingchu_set3')
        missing = [_build_race_id(u, builds) for u in profile_roster if _build_race_id(u, builds) not in builds]
        if missing:
            raise ValueError('未还原的试用精灵ID: ' + ','.join(missing))
        for u in profile_roster:_apply_build(u, builds[_build_race_id(u, builds)])
        apply_trial_team_auras(bundle)
    # Reapplying a profile resets only experiment-owned effects.
    for u in roster.values():
        u.flags.discard('longzun_aux_experiment')
        if p.get('longzun_aux_experiment', False) and u.race_id == 7238:
            u.flags.add('longzun_aux_experiment')
        u.star_shilu_boost = 0.0
        u.star_guard_rate = 0.0
        u.star_guard_mode = 'off'
        u.badge_experiment_mode = 'off'
        u.badge_attack_rate = u.badge_defense_rate = 0.0
        u.trial_damage_red = 0.0
        u.flags.discard('trial_damage_pool')
    if p.get('trial_damage_pool'):
        from .trial_stats import trial_damage_reduction
        for u in profile_roster:
            u.trial_damage_red = trial_damage_reduction(builds[_build_race_id(u, builds)])
            u.flags.add('trial_damage_pool')
    experiment = p.get('star_experiment')
    if experiment:
        excluded_shilu = set(experiment.get('shilu_excluded_units', []))
        for u in profile_roster:
            record = builds[_build_race_id(u, builds)]
            # Extended library records exact preset. Legacy two-pet dataset retains component labels.
            if 'raw_preset' in record:
                star_ids = set(record['raw_preset'][7].split(','))
                level = record['star_level']
            else:
                star_ids = {key.split(':star:')[1].split(':')[0] for key in record['components'] if ':star:' in key}
                level = 8
            if star_ids & {'73', '77'} and level != 8:
                raise ValueError('星神乘区实验目前仅验证8级，不能自动套用其他等级')
            if experiment['guard_mode'] == 'settled_before_shield':
                u.star_guard_mode = 'settled_before_shield'
            if '77' in star_ids and f'{u.team_id}:{u.uid}' not in excluded_shilu:
                u.star_shilu_boost = experiment['shilu_fixed']
            if '73' in star_ids and u.race_id != 7356:
                u.star_guard_rate = 0.18
                u.star_guard_mode = experiment['guard_mode']
    badge = p.get('badge_experiment', 'off')
    if badge != 'off':
        effects = json.loads((Path(__file__).resolve().parent.parent/'data/badge_damage_effects.json').read_text(encoding='utf-8'))['effects']
        for u in profile_roster:
            u.badge_experiment_mode = badge
            record = builds[_build_race_id(u, builds)]
            if 'raw_preset' in record:
                slots = record['raw_preset'][10].split('|')
            else:
                slots = [key.split(':badge:')[1] for key in record['components'] if ':badge:' in key]
            for slot in slots:
                if '#' not in slot:
                    continue
                bid, active = slot.split('#')[1].split(':')
                if int(active) and bid in effects:
                    u.badge_attack_rate += effects[bid]['attack_rate']
                    if u.race_id != 7356:
                        u.badge_defense_rate += effects[bid]['defense_rate']
    for key, equipment in p.get('equipment', {}).items():
        roster[key].qiguan_level = equipment['qiguan_level']
    # This is a labelled replay-diagnosis assumption. Sync the base as well so
    # the override remains stable when resistance resets at a big-round start.
    for key, value in p.get('resist_overrides', {}).items():
        roster[key].resist_point = float(value)
        roster[key].resist_base = float(value)
    bundle.applied_profile = copy.deepcopy(p)
    return p

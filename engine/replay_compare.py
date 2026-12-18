"""Replay comparisons use client RoundResult/SkillNumResult field semantics.
Only orrt=1 records with cci/si are casts; epbi records are passive events.
First divergence is positional: no resynchronization hides earlier differences.
"""
from collections import Counter
from .runner import BattleEngine
from .skills.registry import DEFAULT_HANDLER, get_handler_for_unit


def official_actions(br):
    actions = []
    skill_modes = {}
    spirit_keys = set()
    for team in br.get("or", {}).get("team", []):
        for player in team.get("players", []):
            for c in player.get("cts", []):
                key = (team['id'], c['id'])
                skill_modes[key] = (str(c.get('nskill', '')), set(str(c.get('uskills', '')).split(',')) | {str(c.get('suskill', ''))})
                if int(c.get('raceId') or 0) == 7356:
                    spirit_keys.add(f"{team['id']}:{c['id']}")
    for fi, frame in enumerate(br.get("fr", [])):
        for ri, r in enumerate(frame.get("rl", [])):
            if r.get("orrt", 1) != 1 or "cci" not in r or "si" not in r:
                continue
            targets = []
            for t in r.get("trl", []):
                n = t.get("tn") or {}
                # Attack deltas distinguish direct targets from incidental buff recipients.
                if "tci" in t and ("att_hps" in n or "att_shps" in n or t.get("isse")):
                    targets.append({"key": f"{t['tti']}:{t['tci']}", "hp_damage":
                        -sum(float(x) for x in str(n["att_hps"]).split(",") if x) if "att_hps" in n else None,
                        "shield_damage": -sum(float(x) for x in str(n["att_shps"]).split(",") if x) if "att_shps" in n else None,
                        "crit": t.get("iscr"), "block": t.get("isbl"), "hit": t.get("ishit")})
            states = {}
            shield_fields = {}
            effect_fields = {}
            for key, n in [(f"{r['cti']}:{r['cci']}", r.get("cn") or {})] + [
                (f"{t['tti']}:{t['tci']}", t.get("tn") or {}) for t in r.get("trl", []) if "tci" in t]:
                if key in spirit_keys:
                    continue
                states[key] = {dst: n[src] for src, dst in (("ahp", "hp"), ("avg", "vigour")) if src in n}
                # ashp is zero even when the same record grants or consumes spirit shield.
                raw_shield = {field: n[field] for field in ("ashp", "ab_shps", "att_shps") if field in n}
                if raw_shield:
                    shield_fields.setdefault(key, {}).update(raw_shield)
                raw_effects = {field: n[field] for field in ("ab_hps", "bd_bfs", "ad_bfs") if field in n}
                if raw_effects:
                    effect_fields.setdefault(key, {}).update(raw_effects)
            normal, supers = skill_modes.get((r['cti'], r['cci']), ('', set()))
            mode = True if str(r['si']) in supers else False if str(r['si']) == normal else None
            actions.append({"is_super": mode, "actor": [r['cti'], r['cci']], "skill_id": r['si'],
                            "round": r.get('csn'), "pr": r.get('pr'), "targets": targets,
                            "state_after": states, "shield_fields": shield_fields,
                            "effect_fields": effect_fields,
                            "location": {"frame": fi, "record": ri}})
    return actions


def simulated_actions(log):
    actions = []
    for s in log.steps:
        if not (s.hits or s.support_only or s.action_skipped):
            continue
        merged_targets = []
        by_key = {}
        for h in s.hits:
            key = f"{h.target_team}:{h.target_uid}"
            item = by_key.get(key)
            if item is None:
                item = {
                    "key": key,
                    "hp_damage": h.to_hp,
                    "shield_damage": h.absorbed_att,
                    "effect_log": list(h.log),
                    "crit": h.is_crit,
                    "block": h.is_block,
                    "hit": not h.dodged,
                }
                by_key[key] = item
                merged_targets.append(item)
            else:
                item["hp_damage"] += h.to_hp
                item["shield_damage"] += h.absorbed_att
                item["effect_log"].extend(h.log)
                item["crit"] = bool(item["crit"] or h.is_crit)
                item["block"] = bool(item["block"] or h.is_block)
                item["hit"] = bool(item["hit"] or (not h.dodged))
        actions.append({
            "actor": [s.team_id, s.actor_uid],
            "is_super": s.is_super,
            "race_id": s.actor_race_id,
            "attack_type": s.attack_type,
            "skill_id": s.skill_id,
            "round": s.big_round,
            "pr": s.pr,
            "notes": s.notes,
            "targets": merged_targets,
            "state_after": s.state_after_full_turn if s.state_after_full_turn is not None else s.state_after,
        })
    return actions


def first_divergence(expected, actual, tolerance=1.0):
    def diff(i, field, a, b):
        return {"action": i + 1, "field": field, "official": a, "engine": b,
                "location": expected[i].get("location") if i < len(expected) else None}
    for i, (a, b) in enumerate(zip(expected, actual)):
        if a['actor'] != b['actor']:
            return diff(i, 'actor', a['actor'], b['actor'])
        if a.get('is_super') is not None and a['is_super'] != b.get('is_super'):
            return diff(i, 'is_super', a['is_super'], b.get('is_super'))
        ak, bk = [t['key'] for t in a['targets']], [t['key'] for t in b['targets']]
        if (ak[0] if ak else None) != (bk[0] if bk else None):
            return diff(i, 'primary_target', ak[0] if ak else None, bk[0] if bk else None)
        if set(ak) != set(bk) or len(ak) != len(bk):
            return diff(i, 'targets', ak, bk)
        # Multi-target trl order is not stable across capture and simulation.
        # Keep primary-target checks, then compare each remaining outcome by ID.
        simulated_by_key = {target['key']: target for target in b['targets']}
        for at in a['targets']:
            bt = simulated_by_key[at['key']]
            for field in ('crit', 'block', 'hit', 'hp_damage', 'shield_damage'):
                x, y = at.get(field), bt.get(field)
                if x is not None and (abs(x-y) > tolerance if field in ('hp_damage', 'shield_damage') else x != y):
                    return diff(i, at['key'] + '.' + field, x, y)
        for key, state in a['state_after'].items():
            observed = b['state_after'].get(key)
            if observed is None:
                return diff(i, key + '.state_missing', state, None)
            for field, x in state.items():
                y = observed.get(field)
                if y is None or abs(x-y) > tolerance:
                    return diff(i, key + '.' + field, x, y)
    if len(expected) != len(actual):
        return diff(min(len(expected), len(actual)), 'action_count', len(expected), len(actual))
    return None


def compare_bundle(bundle, seed=42, profile=None, *, buff_diagnostics=False):
    import random
    from .profiles import apply_profile
    selected_profile = profile if profile is not None else getattr(bundle, "applied_profile", None)
    if selected_profile is None:
        selected_profile = {
            "label": "哆啦采用2026年6月重做规则；未确认配装", "duola_rules": "june_2026"}
    selected = apply_profile(bundle, selected_profile)
    units = bundle.team0_units + bundle.team1_units
    coverage = Counter()
    missing = []
    for u in units:
        h = get_handler_for_unit(u.race_id, u.name)
        coverage['default' if h is DEFAULT_HANDLER else 'auto' if type(h).__name__ == 'BwikiAutoHandler' else 'manual'] += 1
        if 'stats_loaded' not in u.flags:
            missing.append({'name': u.name, 'race_id': u.race_id, 'team': u.team_id, 'uid': u.uid})
    engine_type = BattleEngine
    if buff_diagnostics:
        from .buff_diagnostics import BuffDiagnosticEngine
        engine_type = BuffDiagnosticEngine
    engine = engine_type(bundle.team0_units, bundle.team1_units, bundle.soul0, bundle.soul1,
                          team0_speed=bundle.team0_speed, team1_speed=bundle.team1_speed,
                          challenge=bundle.challenge, rng=random.Random(seed), trace_states=True,
                          duola_rules=selected.get("duola_rules", "june_2026"),
                          target_rule=selected.get("target_rule", "front_row"),
                          hero_skills=bundle.hero_skills)
    log = engine.run()
    expected, actual = official_actions(bundle.raw_br), simulated_actions(log)
    result = {'profile': selected, 'stats_provenance': ('SWF set3默认配置重建，未验证用户覆盖项' if selected.get('stats_source') else '缓存面板参考，不代表试用真实面板'), 'path': bundle.path, 'seed': seed, 'scene': bundle.scene,
            'official_winner': bundle.winner, 'engine_winner': log.winner,
            'winner_matches': bundle.winner == log.winner, 'coverage': dict(coverage),
            'missing_stats': missing, 'official_actions': len(expected), 'engine_actions': len(actual),
            'raw_records': sum(len(f.get('rl', [])) for f in bundle.raw_br.get('fr', [])),
            'first_divergence': first_divergence(expected, actual),
            'official_trace': expected, 'engine_trace': actual}
    inferred = [f"{u.team_id}:{u.uid}" for u in units if "stats_swf_replay_match" in u.flags]
    if inferred:
        result["inferred_trial_panels"] = inferred
    if buff_diagnostics:
        from .buff_diagnostics import build_buff_diagnostics
        result['buff_diagnostics'] = build_buff_diagnostics(
            bundle.raw_br, expected, actual, result['first_divergence'])
    return result

"""Opt-in Buff context; client delta tokens are not complete status snapshots."""
from .buff_catalog import describe_buff, parse_buff_changes, parse_initial_buff_ids
from .runner import BattleEngine


def engine_buff_state(unit):
    return {
        "statuses": [{"name": status.name, "stacks": status.stacks, "value": status.value,
                      "remaining_turns": status.remaining_turns, "timing_unit": status.timing_unit}
                     for status in unit.statuses],
        "flags": sorted(unit.flags), "focus": unit.focus,
        "no_damage": unit.no_damage, "immunity": unit.immunity,
        "combo_ready": len(unit.combo_ready), "combo_reserve": unit.combo_reserve,
    }


class BuffDiagnosticEngine(BattleEngine):
    def _trace_unit_states(self):
        states = super()._trace_unit_states()
        for side in self.sides.values():
            for unit in side.units:
                key = f"{unit.team_id}:{unit.uid}"
                if key in states:
                    states[key]["buffs"] = engine_buff_state(unit)
        return states


def _effect_context(fields):
    result = {}
    for key, values in fields.items():
        changes = {}
        for field in ("bd_bfs", "ad_bfs"):
            if field not in values:
                continue
            changes[field] = []
            for token in parse_buff_changes(values[field]):
                entry = dict(token)
                if entry["valid"]:
                    entry.update(describe_buff(entry["buff_id"]))
                changes[field].append(entry)
        if changes:
            result[key] = changes
    return result


def build_buff_diagnostics(raw_br, expected, actual, divergence):
    initial = {}
    for team in raw_br.get("or", {}).get("team", []):
        for player in team.get("players", []):
            for unit in player.get("cts", []):
                ids = parse_initial_buff_ids(unit.get("bfs"))
                if ids:
                    initial[f"{team['id']}:{unit['id']}"] = [describe_buff(buff_id) for buff_id in ids]

    events = []
    for frame_index, frame in enumerate(raw_br.get("fr", [])):
        for record_index, record in enumerate(frame.get("rl", [])):
            fields = {}
            if "cti" in record and "cci" in record:
                fields[f"{record['cti']}:{record['cci']}"] = dict(record.get("cn") or {})
            for target in record.get("trl", []):
                if "tti" in target and "tci" in target:
                    key = f"{target['tti']}:{target['tci']}"
                    fields.setdefault(key, {}).update(target.get("tn") or {})
            changes = _effect_context(fields)
            if changes:
                events.append({"location": {"frame": frame_index, "record": record_index},
                               "orrt": record.get("orrt", 1), "effects": changes})

    context = None
    if divergence and divergence["action"] <= len(expected):
        index = divergence["action"] - 1
        context = {"action": index + 1, "location": expected[index].get("location"),
                   "official_effects": _effect_context(expected[index].get("effect_fields", {})),
                   "engine_buffs": {key: state["buffs"] for key, state in actual[index].get("state_after", {}).items()
                                    if "buffs" in state} if index < len(actual) else {}}
    return {"comparison": "context_only", "initial": initial, "events": events,
            "first_divergence_context": context}

"""神运 P3 第 654 批：5944、5952 伏妖 / 6240、6248 吞天。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _enemies


FUYAO_FORMS = (5944, 5946, 5948, 5950, 5952, 5954, 5956, 5958)
TUNTIAN_FORMS = (6240, 6242, 6244, 6246, 6248, 6250, 6252, 6254)


@register_race(5944)
class ShenyunFuyao5944Handler(SkillHandler):
    """神运伏妖：斩鬼符、强力枷锁、天威斩鬼。"""

    CNAME = "焚焰虚无·伏妖"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫无法行动", "非直接伤害归零", "反弹伤害归零"})
        unit.skill_budgets.setdefault("p34_ghost_uses",
                                      6 if unit.race_id in (5952, 5954, 5956, 5958) else 3)
        unit.skill_budgets.setdefault("p34_ghost_first_hit", 0)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if "神运伏妖通灵" in unit.flags:
            for enemy in _enemies(engine, unit):
                _add_status(enemy, "斩鬼符", turns=99, timing="status",
                            source=unit, polarity="debuff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        uses = int(unit.skill_budgets.get("p34_ghost_uses", 0) or 0)
        if uses <= 0 or not results:
            return
        target = getattr(results[-1], "target", None)
        if target is None:
            return
        unit.skill_budgets["p34_ghost_uses"] = uses - 1
        if target.immunity > 0:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}枷锁被免疫吸魂")
        else:
            _add_status(target, "强力枷锁", turns=1, timing="big_round",
                        source=unit, polarity="debuff")
        if target.has_status("天威斩鬼"):
            _add_status(target, "毁灭伤害·Ⅱ", value=0.5, turns=1,
                        timing="big_round", source=unit, polarity="debuff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.skill_budgets.get("p34_ghost_first_hit"):
            return
        unit.skill_budgets["p34_ghost_first_hit"] = 1
        if attacker.immunity > 0:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}首次受击枷锁被免疫")
        else:
            _add_status(attacker, "强力枷锁", turns=1, timing="big_round",
                        source=unit, polarity="debuff")

    def on_resonance(self, engine, unit: Unit) -> None:
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")
        for enemy in _enemies(engine, unit):
            if enemy.has_status("斩鬼符"):
                _add_status(enemy, "天威斩鬼", turns=99, timing="status",
                            source=unit, polarity="debuff")


for _rid in FUYAO_FORMS[1:]:
    register_race(_rid)(ShenyunFuyao5944Handler)


@register_race(6240)
class ShenyunTuntian6240Handler(SkillHandler):
    """神运吞天：潮汐变身、灵盾、复生与连携。"""

    CNAME = "怒潮倾宙·兰德斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("非直接伤害归零")
        unit.add_status(StatusInstance(
            name="受伤降低", value=0.6, tier=EffectTier.LINGCHU,
            polarity="other", remaining_turns=None, source_unit_id=unit.uid,
            source_team_id=unit.team_id,
        ))
        unit.skill_budgets.setdefault("p34_tide", 1)
        unit.skill_budgets.setdefault("p34_resonance_count", 0)
        unit.skill_budgets.setdefault("p34_tide_actions", 8)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if int(unit.skill_budgets.get("p34_tide", 0) or 0) <= 0:
            return
        if target.team_id != unit.team_id or "变身" in target.flags:
            return
        unit.skill_budgets["p34_tide"] = int(unit.skill_budgets["p34_tide"]) - 1
        target.flags.add("变身")
        target.shield_att += 800000.0

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        uses = int(unit.skill_budgets.get("p34_tide_actions", 0) or 0)
        if uses <= 0:
            return
        unit.skill_budgets["p34_tide_actions"] = uses - 1
        dead = [ally for ally in engine.sides[unit.team_id].units
                if not ally.alive and ally.summoned_entered]
        if dead:
            target = sorted(dead, key=lambda u: (u.y, u.x, u.uid))[0]
            target.apply_heal(unit.base_hp_max, is_revive=True,
                              revive_tier=EffectTier.LINGCHU,
                              cleanses_no_heal=True, revive_source="复生·Ⅲ")
        transformed = [ally for ally in _allies(engine, unit)
                       if ally.alive and "变身" in ally.flags
                       and abs(ally.x - unit.x) + abs(ally.y - unit.y) == 1]
        if transformed:
            ally = transformed[0]
            if not ally.combo_ready:
                ally.combo_ready.append("p34_tide")
            if unit.race_id in (6248, 6250, 6252, 6254):
                _add_status(ally, "双攻提升", value=0.2, turns=1,
                            timing="big_round", source=unit, polarity="buff")

    def on_resonance(self, engine, unit: Unit) -> None:
        count = int(unit.skill_budgets.get("p34_resonance_count", 0)) + 1
        unit.skill_budgets["p34_resonance_count"] = count
        if count % (1 if unit.race_id in (6248, 6250, 6252, 6254) else 2) == 0:
            unit.skill_budgets["p34_tide"] = int(unit.skill_budgets.get("p34_tide", 0)) + 1
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")


for _rid in TUNTIAN_FORMS[1:]:
    register_race(_rid)(ShenyunTuntian6240Handler)

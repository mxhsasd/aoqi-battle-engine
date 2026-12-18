"""神运 P3 高条数批次：5732 神运双生白龙/黑龙。"""

from __future__ import annotations

from typing import List

from ..damage import DamageKind
from ..models import EffectTier, ReviveCharge, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p1 import _destroy_ii
from .shenyun_p5 import _add_status


WHITE_FORMS = {5732, 5734, 5736, 5738, 5740, 5742, 5746}
BLACK_FORMS = {5733, 5735, 5737, 5739, 5741, 5743, 5747}


@register_race(*WHITE_FORMS, *BLACK_FORMS)
class ShenyunTwinDragon5732Handler(SkillHandler):
    """神运双生白龙/黑龙：圣裁/罪裁资源、复生/连携、毁灭追击。"""

    CNAME = "神运双生白龙"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.update({"免疫初级负面", "非直接伤害归零"})
        unit.skill_budgets.setdefault("p29_white_revive_casts", 3)
        unit.skill_budgets.setdefault("p29_black_sin", 0)
        unit.skill_budgets.setdefault("p29_black_no_damage_left", 3)
        if unit.race_id in WHITE_FORMS:
            for _ in range(2):
                unit.death_revives.append(ReviveCharge(
                    name="死亡复生·Ⅰ", pct=0.33, effect_tier=EffectTier.LINGCHU,
                    source_base_hp=float(unit.base_hp_max), cleanses_no_heal=True,
                ))

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if unit.race_id in WHITE_FORMS:
            if big_round <= 2 and "龙尊权能" in unit.flags:
                for ally in engine.sides[unit.team_id].alive_units():
                    ally.skill_budgets["shengcai"] = ally.skill_budgets.get("shengcai", 0) + 1
                unit.skill_budgets["p29_white_bonus_round"] = big_round
        else:
            if "龙尊权能" in unit.flags:
                unit.skill_budgets["p29_black_sin"] = 3
                _add_status(unit, "抢占先机", turns=1, timing="big_round",
                            source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=300.0, secondary_mult_pct=100.0,
                             target_mode="row", target_count=3)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.race_id not in WHITE_FORMS or not is_super or "龙尊权能" not in unit.flags:
            return
        if unit.skill_budgets.get("p29_white_link_left", 3) <= 0:
            return
        candidates = [
            u for u in engine.sides[unit.team_id].alive_units()
            if u.uid != unit.uid
        ]
        if not candidates:
            return
        target = max(candidates, key=lambda u: u.fight_power)
        unit.skill_budgets["p29_white_link_left"] = unit.skill_budgets.get(
            "p29_white_link_left", 3
        ) - 1
        engine.grant_combo(target, source_id=unit.uid, generation="shenyun", mode="direct")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        if unit.race_id in WHITE_FORMS:
            self._after_white_super(engine, unit, is_super)
            return
        self._after_black(engine, unit, is_super, results)

    def _after_white_super(self, engine, unit: Unit, is_super: bool) -> None:
        if not is_super:
            return
        used = int(unit.skill_budgets.get("p29_white_revive_casts", 3))
        if used <= 0:
            return
        unit.skill_budgets["p29_white_revive_casts"] = used - 1
        dead = sorted(
            [u for u in engine.sides[unit.team_id].units
             if not u.alive and u.summoned_entered and not u.is_envoy],
            key=lambda u: u.fight_power,
            reverse=True,
        )
        revived = 0
        for target in dead[:2]:
            target.apply_heal(
                unit.base_hp_max, is_revive=True, revive_tier=EffectTier.LINGCHU,
                cleanses_no_heal=True, revive_source="复生·Ⅲ",
            )
            revived += 1
        if revived < 2:
            living = [u for u in engine.sides[unit.team_id].alive_units()
                      if u.uid != unit.uid]
            for target in living[: 2 - revived]:
                target.death_revives.append(ReviveCharge(
                    name="死亡复生·Ⅰ", pct=0.33, effect_tier=EffectTier.LINGCHU,
                    source_base_hp=float(unit.base_hp_max), cleanses_no_heal=True,
                ))

    def _after_black(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        consumed = 0
        if results and unit.skill_budgets.get("p29_black_sin", 0) > 0:
            limit = 3 if is_super else 1
            enemies = engine.sides[1 - unit.team_id].alive_units()
            hit_uids = set()
            for _ in range(min(limit, int(unit.skill_budgets["p29_black_sin"]))):
                pool = [u for u in enemies if u.uid not in hit_uids]
                if not pool:
                    break
                target = engine.rng.choice(pool)
                hit_uids.add(target.uid)
                unit.skill_budgets["p29_black_sin"] -= 1
                consumed += 1
                _destroy_ii(engine, unit, target)
                enemies = [u for u in engine.sides[1 - unit.team_id].alive_units()]
        if any(getattr(r, "died", False) for r in results):
            left = int(unit.skill_budgets.get("p29_black_no_damage_left", 3))
            if left > 0:
                unit.skill_budgets["p29_black_no_damage_left"] = left - 1
                unit.no_damage = max(unit.no_damage, 1)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool,
                           results: List) -> None:
        if unit.race_id not in WHITE_FORMS or actor.team_id != unit.team_id:
            return
        stacks = int(actor.skill_budgets.get("shengcai", 0))
        if stacks <= 0:
            return
        actor.skill_budgets["shengcai"] = 0
        engine.add_soul(unit.team_id, stacks, f"{unit.name}圣裁之力转化通灵之魂")
        if unit.skill_budgets.get("p29_white_award_round") == engine.current_big_round:
            return
        remaining = sum(
            int(u.skill_budgets.get("shengcai", 0))
            for u in engine.sides[unit.team_id].alive_units()
        )
        if remaining == 0:
            unit.skill_budgets["p29_white_award_round"] = engine.current_big_round
            unit.vigour = max(unit.vigour, 100)
            unit.death_revives.append(ReviveCharge(
                name="复生·Ⅲ", pct=1.0, effect_tier=EffectTier.LINGCHU,
                source_base_hp=float(unit.base_hp_max), cleanses_no_heal=True,
            ))

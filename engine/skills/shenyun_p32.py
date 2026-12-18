"""神运 P3 第 652 批：5773 伊桑 / 5623 超神龙。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p31 import ShenyunIsan5767Handler
from .shenyun_p5 import _add_status


ISAN_FORMS = (5773, 5774, 5775, 5776, 5777, 5778, 5877, 5878)
DRAGON_FORMS = (5623, 5625, 5627, 5629, 5632, 7179, 7180, 7181)


@register_race(5773)
class ShenyunIsan5773Handler(ShenyunIsan5767Handler):
    """神运黑金伊桑：满血额外破击，通灵档位与 5767 同构。"""

    CNAME = "奇梦筑宇·伊桑"

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        super().on_before_cast(engine, unit, is_super, targets)
        if targets and targets[0].hp >= targets[0].hp_max:
            unit.pierce_rate = min(2.2, unit.pierce_rate + 1.20)


for _rid in ISAN_FORMS[1:]:
    register_race(_rid)(ShenyunIsan5773Handler)


@register_race(5623)
class ShenyunSuperDragon5623Handler(SkillHandler):
    """神运超神龙：龙尊权能、超级龙神、超星龙息。"""

    CNAME = "星瀚超神·龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets.setdefault("p32_breath", 0)
        unit.skill_budgets.setdefault("p32_immunity", 3 if unit.race_id != 5623 else 0)
        if "龙尊权能" in unit.flags:
            unit.skill_budgets["p32_super_dragon_rounds"] = 3

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if unit.vigour >= unit.vigour_max:
            engine.add_soul(unit.team_id, 2, f"{unit.name}满气势转魂")
        else:
            unit.vigour = unit.vigour_max
        rounds = int(unit.skill_budgets.get("p32_super_dragon_rounds", 0) or 0)
        if rounds > 0:
            enemies = engine.sides[1 - unit.team_id].alive_units()
            if enemies:
                front = min(enemies, key=lambda u: (u.y, u.x, u.uid))
                _add_status(front, "超杀封印", turns=1, timing="big_round",
                            source=unit, polarity="debuff")
                row = [u for u in enemies if u.y == front.y]
                for u in row:
                    _add_status(u, "防暴率降低", value=0.8, turns=1,
                                timing="hits", source=unit, polarity="debuff")
            unit.skill_budgets["p32_super_dragon_rounds"] = rounds - 1

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and "龙尊权能" in unit.flags:
            unit.skill_budgets["p32_breath"] = int(unit.skill_budgets.get("p32_breath", 0)) + 2

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        engine.add_soul(unit.team_id, 2, f"{unit.name}超杀回魂")
        left = int(unit.skill_budgets.get("p32_immunity", 0) or 0)
        if left > 0:
            unit.skill_budgets["p32_immunity"] = left - 1
            unit.shield_att = max(unit.shield_att, 1.0)
            _add_status(unit, "免疫", turns=1, timing="hits",
                        source=unit, polarity="buff")

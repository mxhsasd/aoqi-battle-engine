"""神运 P3 第 641 批：5811/5825/6228/6320。"""

from __future__ import annotations

from typing import List

from ..damage import DamageKind, strike
from ..models import Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p10 import ShenyunAiling6330Handler


def _miya_enter(unit: Unit) -> None:
    unit.flags.update({"神运弥娅", "免疫初级负面"})
    unit.skill_budgets["p21_miya_layers"] = 0


class _MiyaBase(SkillHandler):
    CNAME = "神运弥娅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _miya_enter(unit)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0, target_mode="row", target_count=2)

    def on_big_round_start(self, engine, unit: Unit) -> None:
        alive = len([u for u in _allies(engine, unit) if u.alive])
        layers = min(4, alive)
        old = int(unit.skill_budgets.get("p21_miya_layers", 0))
        if layers > old:
            unit.dmg_amp += 0.15 * (layers - old)
            unit.dmg_red = min(0.90, unit.dmg_red + 0.15 * (layers - old))
            unit.skill_budgets["p21_miya_layers"] = layers

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res,
                     is_super: bool) -> None:
        if getattr(hit_res, "died", False):
            engine.souls[1 - unit.team_id].add(-1, "弥娅克制击杀")
            _death_revive(unit, 1.0, 3)

    def on_resonance(self, engine, unit: Unit) -> None:
        unit.hp = unit.hp_max
        for status in list(unit.statuses):
            if status.name in ("眩晕", "无法行动", "强力枷锁", "无法回血", "疗愈衰减"):
                unit.statuses.remove(status)
        unit.flags.add("通灵形态")


@register_race(5811)
class ShenyunMiya5811Handler(_MiyaBase):
    CNAME = "神运钻石弥娅"


@register_race(5825)
class ShenyunMiya5825Handler(_MiyaBase):
    CNAME = "神运黑金弥娅"


@register_race(6228)
class ShenyunWangxu6228Handler(SkillHandler):
    """神运天宪王者·秩序。"""

    CNAME = "神运天宪王者·秩序"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫无法行动", "非直接伤害归零"})
        _death_revive(unit, 0.33, 1)
        _death_revive(unit, 0.33, 1)
        unit.skill_budgets["p21_wangxu_death"] = 0
        unit.skill_budgets["p21_wangxu_combo"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not unit.skill_budgets.get("p21_wangxu_combo"):
            unit.skill_budgets["p21_wangxu_combo"] = 1
            unit.combo_ready.append("p21_wangxu")
        engine.souls[1 - unit.team_id].add(-3, "誓印罚庭")
        for ally in _allies(engine, unit):
            if ally.alive and ally.vigour < ally.vigour_max:
                ally.vigour = min(ally.vigour_max, ally.vigour + 50)

    def on_owner_death(self, engine, unit: Unit) -> None:
        if unit.skill_budgets.get("p21_wangxu_death", 0) >= 4:
            return
        unit.skill_budgets["p21_wangxu_death"] = int(
            unit.skill_budgets.get("p21_wangxu_death", 0)) + 1
        engine.souls[1 - unit.team_id].add(-3, "天宪神裁")


@register_race(6320)
class ShenyunAiling6320Handler(ShenyunAiling6330Handler):
    """神运钻石爱灵（神火/神灵形态）。"""

    CNAME = "神运钻石爱灵"

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        targets = [u for u in _enemies(engine, unit) if u.alive]
        for _ in range(2):
            if targets:
                t = engine.rng.choice(targets)
                strike(unit, t, 50.0, kind=DamageKind.DESTROY, rng=engine.rng)

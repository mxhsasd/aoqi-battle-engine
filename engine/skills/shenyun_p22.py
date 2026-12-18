"""神运 P3 第 642 批：7238/7744/5503/5993。"""

from __future__ import annotations

from typing import List

from ..damage import DamageKind, strike
from ..models import EffectTier, StatusInstance, Unit
from .lingchu_longzun_rest import DEDICATED_HANDLERS
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _next_enemy_actor
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _shield
from .shenyun_p19 import _dragon_authority


def _top_dragons(engine, unit: Unit) -> None:
    _dragon_authority(unit, _allies(engine, unit))


def _highest_vigour(engine, unit: Unit):
    targets = [u for u in _enemies(engine, unit) if u.alive]
    return max(targets, key=lambda u: (u.vigour, u.fight_power, -u.uid)) if targets else None


class _HeitianshiBase(SkillHandler):
    """灵初双生圣龙·黑：妄律罪罚 / 永夜长覆尘寰。"""

    CNAME = "天刑罪裁·龙尊"
    SUPER_TARGETS = 2

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"灵初被动", "龙尊觉醒", "免疫初级负面",
                           "免疫控制", "非直接伤害归零"})
        _top_dragons(engine, unit)
        unit.skill_budgets["p22_7238_souls"] = 0
        unit.skill_budgets["p22_7238_immune"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=400.0, target_mode="multi",
                             target_count=self.SUPER_TARGETS,
                             secondary_mult_pct=200.0)
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or "龙尊权能" not in unit.flags:
            return
        target = _highest_vigour(engine, unit)
        if target is not None:
            strike(unit, target, 300.0, kind=DamageKind.DESTROY, rng=engine.rng)
        if int(unit.skill_budgets.get("p22_7238_immune", 0)) < 3:
            unit.skill_budgets["p22_7238_immune"] = int(
                unit.skill_budgets.get("p22_7238_immune", 0)) + 1
            unit.no_damage = max(unit.no_damage, 3)

    def on_after_hit(self, engine, unit: Unit, target: Unit,
                     hit_res, is_super: bool) -> None:
        """罪裁灵力：攻击后若目标存活，消耗 1 点令目标受到自身 200% 双攻最大值
        的毁灭伤害（04_词条定义表）。每大回合开始有[龙尊权能]时获得 3 点，
        由 on_big_round_start 记入 p22_7238_souls。"""
        if (hit_res.kind != DamageKind.ATTACK or hit_res.dodged
                or not target.alive):
            return
        points = int(unit.skill_budgets.get("p22_7238_souls", 0))
        if points <= 0:
            return
        unit.skill_budgets["p22_7238_souls"] = points - 1
        hit = strike(unit, target, 200.0, kind=DamageKind.DESTROY,
                     force_block=False, rng=engine.rng,
                     defending_side=engine.sides[target.team_id],
                     direct_destroy=True)
        if hit.died:
            engine._handle_true_deaths([target])

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "龙尊权能" in unit.flags:
            _add_status(unit, "抢占先机", turns=1, timing="big_round",
                        source=unit, polarity="buff")
            unit.skill_budgets["p22_7238_souls"] = int(
                unit.skill_budgets.get("p22_7238_souls", 0)) + 3


_TIANXING_BASE = DEDICATED_HANDLERS[7238]


@register_race(7238)
class ShenyunHeitianshi7238Handler(_TIANXING_BASE):
    """天刑罪裁·龙尊：保留原 bwiki 基线，再补神运罪裁/免伤。"""

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.update({"灵初被动", "龙尊觉醒", "免疫初级负面",
                           "免疫控制", "非直接伤害归零"})
        if hasattr(engine, "sides"):
            _top_dragons(engine, unit)
        unit.skill_budgets["p22_7238_souls"] = 0
        unit.skill_budgets["p22_7238_immune"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return super().get_skill_spec(engine, unit, is_super)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        super().on_after_cast(engine, unit, is_super, results)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        super().on_big_round_start(engine, unit, big_round)
        if "龙尊权能" in unit.flags:
            _add_status(unit, "抢占先机", turns=1, timing="big_round",
                        source=unit, polarity="buff")
            unit.skill_budgets["p22_7238_souls"] = int(
                unit.skill_budgets.get("p22_7238_souls", 0)) + 3


@register_race(7240)
class ShenyunHeitianshi7240Handler(_HeitianshiBase):
    pass


@register_race(7242)
class ShenyunHeitianshi7242Handler(_HeitianshiBase):
    pass


@register_race(7244)
class ShenyunHeitianshi7244Handler(_HeitianshiBase):
    pass


@register_race(7246)
class ShenyunHeitianshi7246Handler(_HeitianshiBase):
    pass


@register_race(7248)
class ShenyunHeitianshi7248Handler(_HeitianshiBase):
    pass


@register_race(7250)
class ShenyunHeitianshi7250Handler(_HeitianshiBase):
    pass


@register_race(7252)
class ShenyunHeitianshi7252Handler(_HeitianshiBase):
    pass


@register_race(7340)
class ShenyunHeitianshi7340Handler(_HeitianshiBase):
    pass


class _AojiuBase(SkillHandler):
    """灵初敖九：离阳神羽 / 龙神破晓。"""

    CNAME = "灵初敖九"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"灵初被动", "龙尊觉醒", "免疫初级负面",
                           "免疫控制", "非直接伤害归零"})
        unit.hp_max *= 2.0
        unit.hp = min(unit.hp_max, unit.hp * 2.0)
        unit.dmg_red = min(0.90, unit.dmg_red + 0.30)
        unit.block_point += max(0.0, unit.pierce_rate) * 660.0
        _top_dragons(engine, unit)
        if "龙尊权能" in unit.flags:
            unit.dmg_red = min(0.90, unit.dmg_red + 0.30)
            _add_status(unit, "离阳龙魄", turns=None, timing="big_round",
                        source=unit, polarity="buff")
        unit.skill_budgets["p22_7744_power"] = 0
        unit.skill_budgets["p22_7744_blast"] = 0
        unit.skill_budgets["p22_7744_shield"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super and "爆破形态" in unit.flags:
            return SkillSpec(mult_pct=800.0)
        if is_super:
            return SkillSpec(mult_pct=400.0)
        if "爆破形态" in unit.flags:
            return SkillSpec(mult_pct=400.0)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool,
                       targets: List[Unit]) -> None:
        if "龙尊权能" in unit.flags and is_super:
            unit.flags.add("爆破形态")
            unit.skill_budgets["p22_7744_blast"] = int(
                unit.skill_budgets.get("p22_7744_blast", 0)) + 1
            unit.skill_budgets["p22_7744_power"] = int(
                unit.skill_budgets.get("p22_7744_power", 0)) + 8

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.skill_budgets["p22_7744_power"] = int(
            unit.skill_budgets.get("p22_7744_power", 0)) + 2
        if is_super and int(unit.skill_budgets.get("p22_7744_shield", 0)) < 3:
            unit.skill_budgets["p22_7744_shield"] = int(
                unit.skill_budgets.get("p22_7744_shield", 0)) + 1
            _shield(unit, unit, 1.5)
        if "爆破形态" in unit.flags:
            unit.skill_budgets["p22_7744_power"] = int(
                unit.skill_budgets.get("p22_7744_power", 0)) + 4
            unit.flags.discard("爆破形态")


@register_race(7744)
class ShenyunAojiu7744Handler(_AojiuBase):
    pass


@register_race(7745)
class ShenyunAojiu7745Handler(_AojiuBase):
    pass


@register_race(7746)
class ShenyunAojiu7746Handler(_AojiuBase):
    pass


@register_race(7747)
class ShenyunAojiu7747Handler(_AojiuBase):
    pass


class _GuangciBase(SkillHandler):
    """神运光次：裂次流光 / 光渊游戈。"""

    CNAME = "神运光次"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        _top_dragons(engine, unit)
        if "龙尊权能" in unit.flags:
            unit.flags.update({"无视保命", "次元之力·破空",
                               "次元之力·涅槃", "次元之力·跃影"})
            unit.pierce_rate += 1.20
            _add_status(unit, "次元之力·湮空", turns=None, timing="big_round",
                        source=unit, polarity="buff")
        unit.skill_budgets["p22_5503_yue"] = 0
        unit.skill_budgets["p22_5503_mie"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=75.0, segments=4)
        return SkillSpec(mult_pct=66.0, segments=3)

    def on_before_cast(self, engine, unit: Unit, is_super: bool,
                       targets: List[Unit]) -> None:
        if not is_super or "龙尊权能" not in unit.flags:
            return
        if targets and not unit.skill_budgets.get("p22_5503_yue"):
            unit.skill_budgets["p22_5503_yue"] = 1
            unit.dmg_amp += 1.0
            _add_status(targets[0], "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                        turns=1, timing="big_round", source=unit,
                        polarity="debuff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if unit.skill_budgets.pop("p22_5503_yue", 0):
            unit.dmg_amp = max(0.0, unit.dmg_amp - 1.0)
        if int(unit.skill_budgets.get("p22_5503_mie", 0)) < 3:
            unit.skill_budgets["p22_5503_mie"] = int(
                unit.skill_budgets.get("p22_5503_mie", 0)) + 1
            unit.no_damage = max(unit.no_damage, 2)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res,
                     is_super: bool) -> None:
        if getattr(hit_res, "died", False):
            engine.souls[1 - unit.team_id].add(-1, "光渊击杀")


@register_race(5503)
class ShenyunGuangci5503Handler(_GuangciBase):
    pass


@register_race(5506)
class ShenyunGuangci5506Handler(_GuangciBase):
    pass


@register_race(5508)
class ShenyunGuangci5508Handler(_GuangciBase):
    pass


@register_race(5510)
class ShenyunGuangci5510Handler(_GuangciBase):
    pass


@register_race(5515)
class ShenyunGuangci5515Handler(_GuangciBase):
    pass


@register_race(6374)
class ShenyunGuangci6374Handler(_GuangciBase):
    pass


@register_race(6656)
class ShenyunGuangci6656Handler(_GuangciBase):
    pass


@register_race(5993)
class ShenyunDiana5993Handler(SkillHandler):
    """神运钻石黛安娜。"""

    CNAME = "神运钻石黛安娜"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets["p22_5993_combo"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        engine.souls[1 - unit.team_id].add(-2, "绮辉摄魄")
        if not unit.combo_ready:
            unit.combo_ready.append("p22_5993")
            unit.skill_budgets["p22_5993_combo"] = 1

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4:
            speed_allies = [u for u in _allies(engine, unit)
                            if u.alive and "神速" in (u.role or "")]
            for target in sorted(speed_allies,
                                 key=lambda u: (u.vigour, u.fight_power, u.uid))[:2]:
                target.vigour = min(target.vigour_max, target.vigour + 100)
        if spent >= 8:
            spirit_masters = [u for u in _enemies(engine, unit)
                              if u.alive and "通灵师" in (u.role or "")]
            if spirit_masters:
                spirit_masters[0].add_status(StatusInstance(
                    name="强力迷惑", tier=EffectTier.HIGH,
                    polarity="high_neg", remaining_turns=1,
                    timing_unit="own_full_turn", independent=True))
        if spent >= 12:
            target = _next_enemy_actor(engine, unit.team_id)
            if target is not None:
                _add_status(target, "超杀封印", tier=EffectTier.HIGH,
                            turns=1, timing="casts", source=unit,
                            polarity="debuff")
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")


__all__ = [
    "ShenyunHeitianshi7238Handler",
    "ShenyunAojiu7744Handler",
    "ShenyunGuangci5503Handler",
    "ShenyunDiana5993Handler",
]

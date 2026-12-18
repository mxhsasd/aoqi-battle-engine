"""神运 P3 第 635 批：6020/6220/6453/5360/5545/5918/6234/5259。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p14 import _MiracleKing, _miracle_allies


def _lowest_vigour_attacker(engine, unit: Unit) -> Optional[Unit]:
    candidates = [u for u in _allies(engine, unit) if u.base_role() == "神攻"]
    if not candidates:
        candidates = _allies(engine, unit)
    return min(candidates, key=lambda u: (int(u.vigour), -u.hp, u.uid), default=None)


def _max_atk(unit: Unit) -> float:
    return max(float(unit.atk), float(unit.matk))


def _damage_status(unit: Unit, target: Unit, name: str, mult: float) -> None:
    _add_status(
        target, name, value=mult * _max_atk(unit), turns=1,
        timing="own_full_turn", source=unit, polarity="high_neg",
    )


@register_race(6020)
class ShenyunChaosStar6020Handler(SkillHandler):
    """无垠天幕·超神。"""

    CNAME = "无垠天幕·超神"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "免疫气势降低",
            "非直接伤害归零", "攻击满气势不增气势",
        })
        unit.skill_budgets["chaosstar_hero_uses"] = 0
        unit.skill_budgets["chaosstar_release_uses"] = 0
        unit.skill_budgets["chaosstar_pending"] = 0
        speedsters = [u for u in _allies(engine, unit) if u.base_role() == "神速"]
        if len(speedsters) >= 3:
            for ally in speedsters:
                _add_status(
                    ally, "闪避提升", value=2.0, turns=3,
                    timing="hits", source=unit, polarity="buff",
                )
                ally.dodge_rate = max(ally.dodge_rate, 2.0)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if int(unit.skill_budgets.get("chaosstar_hero_uses", 0)) < 3:
            unit.skill_budgets["chaosstar_hero_uses"] = int(
                unit.skill_budgets.get("chaosstar_hero_uses", 0)
            ) + 1
        if int(unit.skill_budgets.get("chaosstar_release_uses", 0)) < 3:
            unit.skill_budgets["chaosstar_release_uses"] = int(
                unit.skill_budgets.get("chaosstar_release_uses", 0)
            ) + 1
            unit.skill_budgets["chaosstar_pending"] = int(
                unit.skill_budgets.get("chaosstar_pending", 0)
            ) + 1

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if int(unit.vigour) < int(unit.vigour_max):
            unit.vigour = unit.vigour_max
        else:
            engine.add_soul(unit.team_id, 2, f"{unit.name}满气势转通灵之魂")
        pending = int(unit.skill_budgets.get("chaosstar_pending", 0))
        if pending <= 0:
            return
        unit.skill_budgets["chaosstar_pending"] = pending - 1
        if unit.hp <= 0:
            _grant_revive(engine, unit, unit, name="复生·Ⅲ", pct=1.0, effect_tier=3)
        dead = [u for u in engine.sides[unit.team_id].units if u.hp <= 0]
        if dead:
            target = engine.rng.choice(dead)
            _grant_revive(engine, unit, target, name="复生·Ⅲ", pct=1.0, effect_tier=3)


@register_race(6220)
class ShenyunWhale6220Handler(SkillHandler):
    """鲸鱼座·刻托。"""

    CNAME = "鲸鱼座·刻托"

    def _contracts(self, engine, unit: Unit) -> List[Unit]:
        return [u for u in engine.sides[unit.team_id].units
                if u.is_contract and u.uid != unit.uid]

    def _summon_contract(self, engine, unit: Unit) -> Optional[Unit]:
        contracts = self._contracts(engine, unit)
        if not contracts:
            return None
        contract = next((u for u in contracts if not u.summoned_entered), contracts[0])
        contract.summoned_entered = True
        from .registry import get_handler_for_unit
        get_handler_for_unit(contract.race_id, contract.name).on_battle_enter(engine, contract)
        return contract

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        unit.skill_budgets["whale_star_power"] = 0
        unit.skill_budgets["whale_soul_round"] = -1
        contract = self._summon_contract(engine, unit)
        if contract is not None:
            unit.flags.add("携带契约")
            unit.skill_budgets["whale_star_power"] = 2

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        stacks = int(unit.skill_budgets.get("whale_star_power", 0))
        contract = next((u for u in self._contracts(engine, unit) if u.alive), None)
        if stacks >= 2:
            charged = int(unit.skill_budgets.get("whale_revive_charges", 0))
            if charged < 4:
                _death_revive(unit, 1.0, 3)
                unit.skill_budgets["whale_revive_charges"] = charged + 1
        if contract is not None and stacks >= 3:
            engine.grant_combo(contract, source_id=unit.race_id, generation="legacy", mode="direct")
            _add_status(contract, "连携", turns=1, timing="casts", source=unit, polarity="buff")
        if contract is not None and stacks >= 4:
            if int(unit.skill_budgets.get("whale_contract_revives", 0)) < 2:
                _grant_revive(engine, unit, contract, name="复生·Ⅲ", pct=1.0, effect_tier=3)
                unit.skill_budgets["whale_contract_revives"] = int(
                    unit.skill_budgets.get("whale_contract_revives", 0)
                ) + 1
            _add_status(contract, "伤害提升", value=0.60, turns=1,
                        timing="big_round", source=unit, polarity="buff")
            _add_status(contract, "受伤降低", value=0.60, turns=1,
                        timing="big_round", source=unit, polarity="buff")
        unit.skill_budgets["whale_star_power"] = min(5, stacks + 1)
        unit.dmg_red = min(0.75, 0.15 * int(unit.skill_budgets["whale_star_power"]))

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        current_round = int(getattr(engine, "current_big_round", 0) or 0)
        if int(unit.skill_budgets.get("whale_soul_round", -1)) == current_round:
            return
        unit.skill_budgets["whale_soul_round"] = current_round
        engine.add_soul(1 - unit.team_id, -3, f"{unit.name}鲸歌降魂")

    def on_owner_death(self, engine, unit: Unit) -> None:
        contract = self._summon_contract(engine, unit)
        if contract is not None:
            unit.skill_budgets["whale_star_power"] = min(
                5, int(unit.skill_budgets.get("whale_star_power", 0)) + 2
            )


@register_race(6453)
class ShenyunMiracleLongyan6453Handler(_MiracleKing):
    """奇迹灼烬·龙炎。"""

    MIRACLE = "炎之奇迹"
    CNAME = "奇迹灼烬·龙炎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.update({"免疫控制", "非直接伤害归零"})
        _death_revive(unit, 1.0, 4)
        _death_revive(unit, 1.0, 4)
        _add_status(unit, "奇迹炎舞", turns=1, timing="big_round",
                    source=unit, polarity="buff")
        if "奇迹新星" in unit.flags:
            for ally in _miracle_allies(engine, unit):
                _add_status(ally, "奇迹炎舞", turns=1, timing="big_round",
                            source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if int(unit.skill_budgets.get("longyan_first_super", 0)) == 0:
            unit.skill_budgets["longyan_first_super"] = 1
            self._grant(engine, unit)
        target = getattr(results[0], "target", None) if results else None
        if target is not None:
            _damage_status(unit, target, "毁灭伤害·Ⅲ", 0.75)

    def on_owner_death(self, engine, unit: Unit) -> None:
        self._grant(engine, unit)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.alive or unit.shield_bb <= 0:
            return
        row = [u for u in _enemies(engine, unit) if u.y == unit.y]
        if row:
            last = max(row, key=lambda u: (u.x, u.uid))
            _damage_status(unit, last, "毁灭伤害·Ⅲ", 0.75)


@register_race(5360)
class ShenyunLongyan5360Handler(SkillHandler):
    """极炽狂神·龙炎。"""

    CNAME = "极炽狂神·龙炎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        _death_revive(unit, 1.0, 3)
        unit.skill_budgets["longyan_awaken"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, instant_kill_flat=999999.0)
        if int(unit.skill_budgets.get("longyan_awaken", 0)) >= 2:
            return SkillSpec(mult_pct=100.0, instant_kill_flat=999999.0)
        if engine.rng.random() < 0.5:
            return SkillSpec(mult_pct=100.0, instant_kill_flat=999999.0)
        return SkillSpec(mult_pct=100.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        awakened = int(unit.skill_budgets.get("longyan_awaken", 0))
        target_level = min(3, max(awakened, big_round))
        if target_level >= 1 and awakened < 1:
            unit.dmg_red = max(unit.dmg_red, 0.60)
            unit.flags.add("非直接伤害归零")
        if target_level >= 2 and awakened < 2:
            unit.skill_budgets["longyan_normal_kill"] = 1
        if target_level >= 3 and awakened < 3:
            _death_revive(unit, 1.0, 3)
        unit.skill_budgets["longyan_awaken"] = max(awakened, target_level)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not results:
            return
        target = getattr(results[0], "target", None)
        if target is None:
            return
        awakened = int(unit.skill_budgets.get("longyan_awaken", 0))
        if is_super or awakened >= 2:
            _damage_status(unit, target, "额外伤害·Ⅲ", 0.75)
            engine.enqueue_extra_hit(unit, 1)
        if is_super and awakened >= 3:
            for enemy in _enemies(engine, unit):
                if enemy.y == target.y:
                    _damage_status(unit, enemy, "额外伤害·Ⅲ", 0.75)


@register_race(5545)
class ShenyunRexue5545Handler(SkillHandler):
    """燃英炽勇·热血。"""

    CNAME = "燃英炽勇·热血"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "攻击满气势不增气势",
        })
        dream_team = [u for u in _allies(engine, unit)
                      if u is unit or "梦之队" in u.name or "梦想" in u.name]
        if len(dream_team) >= 4:
            enemy = _enemies(engine, unit)
            if enemy:
                target = min(enemy, key=lambda u: (u.y, u.x, u.uid))
                if not _add_status(target, "强力枷锁", turns=1, timing="big_round",
                                   source=unit, polarity="high_neg"):
                    engine.add_soul(1 - unit.team_id, -2, f"{unit.name}枷锁免疫补偿")
        _add_status(unit, "梦想无限·热血", turns=99, timing="big_round",
                    source=unit, polarity="buff")
        if any("暗黑" in ally.name for ally in _allies(engine, unit) if ally is not unit):
            for ally in dream_team:
                if ally is not unit:
                    _add_status(ally, "梦想无限", turns=99, timing="big_round",
                                source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        engine.enqueue_extra_hit(unit, 2)
        if int(unit.skill_budgets.get("rexue_first_super", 0)) == 0:
            unit.skill_budgets["rexue_first_super"] = 1
            target = getattr(results[0], "target", None) if results else None
            if target is not None:
                _damage_status(unit, target, "毁灭伤害·Ⅰ", 0.25)
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}热血炙魂降魂")
        for _ in range(3):
            _death_revive(unit, 1.0, 3)


@register_race(5918)
class ShenyunLuosa5918Handler(SkillHandler):
    """沙海怒涛·洛萨。"""

    CNAME = "沙海怒涛·洛萨"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "攻击满气势不增气势",
        })
        unit.skill_budgets["luosa_soul_uses"] = 0
        unit.skill_budgets["luosa_chenzhuo_layers"] = 0
        if unit.hp >= unit.hp_max:
            unit.pierce_rate = max(unit.pierce_rate, 0.60)
            unit.atk += 150000.0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if int(unit.skill_budgets.get("luosa_chenzhuo_used", 0)) < 1:
            unit.skill_budgets["luosa_chenzhuo_used"] = 1
            unit.skill_budgets["luosa_chenzhuo_layers"] = 3
            unit.dodge_rate = max(unit.dodge_rate, 2.4)
            _add_status(unit, "沉着闪避", turns=3, timing="hits",
                        source=unit, polarity="buff")
        target = getattr(results[0], "target", None) if results else None
        if target is not None:
            _damage_status(unit, target, "额外伤害·Ⅱ", 0.50)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.alive and int(unit.skill_budgets.get("luosa_soul_uses", 0)) < 3:
            unit.skill_budgets["luosa_soul_uses"] = int(
                unit.skill_budgets.get("luosa_soul_uses", 0)
            ) + 1
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受击降魂")
        layers = int(unit.skill_budgets.get("luosa_chenzhuo_layers", 0))
        if layers > 0:
            layers -= 1
            unit.skill_budgets["luosa_chenzhuo_layers"] = layers
            rate = (0.60, 1.20, 2.40, 3.00)[min(layers, 3)]
            unit.dodge_rate = max(0.0, rate)

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if target.team_id != unit.team_id or not getattr(hit_res, "dodged", False):
            return
        if int(unit.skill_budgets.get("luosa_hero_uses", 0)) >= 6:
            return
        unit.skill_budgets["luosa_hero_uses"] = int(
            unit.skill_budgets.get("luosa_hero_uses", 0)
        ) + 1
        if target.x == 0:
            _damage_status(unit, attacker, "毁灭伤害·Ⅱ", 0.50)
        else:
            _damage_status(unit, attacker, "额外伤害·Ⅱ", 0.50)


@register_race(6234)
class ShenyunGoldenAres6234Handler(SkillHandler):
    """烁金龙皇·阿瑞斯。"""

    CNAME = "烁金龙皇·阿瑞斯"

    def _shield_form(self, unit: Unit) -> bool:
        return bool(unit.skill_budgets.get("ares_shield_form", 0))

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.skill_budgets["ares_golden_changes"] = 0
        unit.skill_budgets["ares_golden_round"] = -1
        unit.skill_budgets["ares_shield_form"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if self._shield_form(unit):
            return SkillSpec(mult_pct=0.0, support_only=True)
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def _grant_shield_support(self, engine, unit: Unit, amount: int, shield_value: float = 0.0) -> None:
        target = _lowest_vigour_attacker(engine, unit)
        if target is None:
            return
        target.vigour = min(target.vigour_max, int(target.vigour) + amount)
        if shield_value:
            target.shield_bb = max(target.shield_bb, shield_value)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if self._shield_form(unit):
            self._grant_shield_support(
                engine, unit, 100 if is_super else 50, 800000.0 if is_super else 0.0
            )
            return
        if is_super and results:
            target = getattr(results[0], "target", None)
            if target is not None:
                target.vigour = max(0, int(target.vigour) - 100)
            allies = sorted(
                [u for u in _allies(engine, unit) if u.base_role() == "神攻"],
                key=lambda u: (-u.fight_power, u.uid),
            )
            if allies and int(unit.skill_budgets.get("ares_super_support_uses", 0)) < 2:
                unit.skill_budgets["ares_super_support_uses"] = int(
                    unit.skill_budgets.get("ares_super_support_uses", 0)
                ) + 1
                ally = allies[0]
                _grant_revive(engine, unit, ally, name="复生·Ⅲ", pct=1.0, effect_tier=3)
                engine.grant_combo_reserve(ally, 1)
                _add_status(ally, "连携储备", turns=99, timing="big_round",
                            source=unit, polarity="buff")
        current_round = int(getattr(engine, "current_big_round", 0) or 0)
        count = int(unit.skill_budgets.get("ares_golden_changes", 0))
        if count < 2 and current_round != int(unit.skill_budgets.get("ares_golden_round", -1)):
            unit.skill_budgets["ares_golden_changes"] = count + 1
            unit.skill_budgets["ares_golden_round"] = current_round
            unit.skill_budgets["ares_shield_form"] = 1
            engine.set_focus(unit, "集中·全体", full_turns=99)
            _add_status(unit, "集中·全体", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if not self._shield_form(unit):
            return
        unit.skill_budgets["ares_shield_form"] = 0
        unit.focus = None
        _grant_revive(engine, unit, unit, name="复生·Ⅲ", pct=1.0, effect_tier=3)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if self._shield_form(unit) and unit.hp < unit.hp_max * 0.5:
            unit.focus = None


@register_race(5259)
class ShenyunCiyuan5259Handler(SkillHandler):
    """统界次元·龙尊。"""

    CNAME = "统界次元·龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "攻击满气势不增气势",
        })
        if unit.x == 0 and unit.y == 0:
            unit.vigour = min(unit.vigour_max, int(unit.vigour) + 100)
        else:
            unit.flags.update({"免疫无法行动", "免疫气势降低", "非直接伤害归零"})
        unit.skill_budgets["ciyuan_normal_guard"] = 0
        unit.skill_budgets["ciyuan_super_guard"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            if int(unit.skill_budgets.get("ciyuan_super_guard", 0)) < 2:
                unit.skill_budgets["ciyuan_super_guard"] = int(
                    unit.skill_budgets.get("ciyuan_super_guard", 0)
                ) + 1
                uses = 4 if int(unit.skill_budgets.get("_cast_vigour_used", 0)) >= 200 else 2
                unit.taunt = True
                unit.no_damage = max(unit.no_damage, uses)
                _add_status(unit, "嘲讽", turns=1, timing="hits",
                            source=unit, polarity="buff")
                _add_status(unit, "免伤", turns=1, timing="hits",
                            source=unit, polarity="buff")
        elif int(unit.skill_budgets.get("ciyuan_normal_guard", 0)) < 2:
            unit.skill_budgets["ciyuan_normal_guard"] = int(
                unit.skill_budgets.get("ciyuan_normal_guard", 0)
            ) + 1
            unit.taunt = True
            unit.no_damage = max(unit.no_damage, 2)
            _add_status(unit, "嘲讽", turns=1, timing="hits",
                        source=unit, polarity="buff")
            _add_status(unit, "免伤", turns=1, timing="hits",
                        source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.alive:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}受击降魂")
        if unit.no_damage <= 0:
            unit.taunt = False

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        if not is_super or actor.team_id != unit.team_id:
            return
        if int(unit.skill_budgets.get("ciyuan_hero_uses", 0)) >= 4:
            return
        unit.skill_budgets["ciyuan_hero_uses"] = int(
            unit.skill_budgets.get("ciyuan_hero_uses", 0)
        ) + 1
        engine.add_soul(1 - unit.team_id, -1, f"{unit.name}英雄技降魂")
        unit.vigour = min(unit.vigour_max, int(unit.vigour) + 50)

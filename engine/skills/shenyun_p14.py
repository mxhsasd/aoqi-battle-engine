"""神运 P3 第 634 批：5350/5355/5568/6307/6372/6449/6454/6456。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, StatusInstance, Unit, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _shield


def _miracle_allies(engine, unit: Unit) -> List[Unit]:
    return [
        u for u in _allies(engine, unit)
        if u is unit or "奇迹五王" in u.flags or "神运奇迹" in u.name
    ]


def _miracle_stacks(unit: Unit) -> int:
    return int(unit.skill_budgets.get("miracle_stacks", 0))


def _add_miracle(engine, source: Unit, miracle: str) -> None:
    """给己阵神运奇迹五王添加一种奇迹，并处理 +6% 双攻双防。"""
    for ally in _miracle_allies(engine, source):
        key = f"奇迹·{miracle}"
        if key in ally.flags:
            continue
        ally.flags.add(key)
        ally.flags.add("奇迹五王")
        stacks = _miracle_stacks(ally)
        if stacks < 5:
            ally.atk = int(ally.atk * 1.06)
            ally.def_val = int(ally.def_val * 1.06)
            ally.skill_budgets["miracle_stacks"] = stacks + 1
        _add_status(
            ally, key, tier=EffectTier.LINGCHU, value=1, turns=99,
            timing="big_round", source=source, polarity="buff",
        )


class _MiracleKing(SkillHandler):
    """神运奇迹五王共用骨架。"""

    MIRACLE = ""
    CNAME = ""

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫控制", "非直接伤害归零",
            "攻击满气势不增气势", "奇迹五王",
        })

    def on_owner_death(self, engine, unit: Unit) -> None:
        if self.MIRACLE:
            _add_miracle(engine, unit, self.MIRACLE)

    def _after_miracle(self, engine, unit: Unit, ally: Unit) -> None:
        pass

    def _grant(self, engine, unit: Unit) -> None:
        before = {u.uid for u in _miracle_allies(engine, unit)
                  if f"奇迹·{self.MIRACLE}" in u.flags}
        _add_miracle(engine, unit, self.MIRACLE)
        for ally in _miracle_allies(engine, unit):
            if ally.uid not in before:
                self._after_miracle(engine, unit, ally)


@register_race(5350)
class ShenyunBojiaqiu5350Handler(SkillHandler):
    """天绝寂灭·薄伽丘。"""

    CNAME = "天绝寂灭·薄伽丘"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫无法行动", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        _death_revive(unit, 1.0, 3)
        unit.skill_budgets["bojiaqiu_transfer"] = 0
        for ally in _allies(engine, unit):
            ally.atk += 25000
            ally.hp_max += 50000
            ally.hp += 50000
            ally.atk_boost += 0.25
            ally.dmg_red = min(0.90, ally.dmg_red + 0.20)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="row", target_count=2)
        return SkillSpec(mult_pct=100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        _add_status(unit, "伤害提升", value=0.60, turns=1,
                    timing="big_round", source=unit, polarity="buff")
        _add_status(unit, "受伤降低", value=0.60, turns=1,
                    timing="big_round", source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}吸收通灵之魂")

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if target.team_id != unit.team_id or not unit.alive:
            return
        if int(unit.skill_budgets.get("bojiaqiu_transfer", 0)) >= 2:
            return
        for name in ("免疫", "免伤"):
            found = next((s for s in target.statuses if s.name == name), None)
            if found is None:
                continue
            target.statuses.remove(found)
            unit.statuses.append(found)
            unit.skill_budgets["bojiaqiu_transfer"] = int(
                unit.skill_budgets.get("bojiaqiu_transfer", 0)
            ) + 1
            engine.log.events.append(f"{unit.name}转移{name}: {target.name}")
            break


@register_race(5355)
class ShenyunWobuxiu5355Handler(SkillHandler):
    """运游神渊·我自不休。"""

    CNAME = "运游神渊·我自不休"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫控制", "非直接伤害归零",
            "免疫无法行动", "免疫气势降低", "攻击满气势不增气势",
        })
        unit.dmg_red = max(unit.dmg_red, 0.45)
        unit.skill_budgets["bubai_luck"] = 3
        dragons = [u for u in _allies(engine, unit) if "龙尊" in u.name or "龙皇" in u.name]
        for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
            ally.flags.add("龙尊权能")
        # 拥有权能时，解除己阵通灵师的命运渺远。
        if "龙尊权能" in unit.flags:
            for ally in _allies(engine, unit):
                if ally.has_status("命运渺远"):
                    if int(unit.skill_budgets.get("bubai_luck", 0)) >= 3:
                        unit.skill_budgets["bubai_luck"] -= 3
                        ally.statuses = [s for s in ally.statuses if s.name != "命运渺远"]
                        engine.log.events.append(f"{unit.name}消耗不败之运解除命运渺远")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super and "龙尊权能" in unit.flags:
            return SkillSpec(mult_pct=200.0, target_mode="col")
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and "龙尊权能" in unit.flags:
            for target in targets:
                _add_status(target, "气数已尽", value=0.30, turns=1,
                            timing="big_round", source=unit, polarity="high_neg")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            unit.skill_budgets["bubai_luck"] = min(
                5, int(unit.skill_budgets.get("bubai_luck", 0)) + 5
            )

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        # 近似处理[不败之运]：致命伤害消耗 1 层并保留 1 点生命。
        if getattr(hit_res, "died", False) and int(unit.skill_budgets.get("bubai_luck", 0)) > 0:
            unit.skill_budgets["bubai_luck"] -= 1
            unit.hp = max(1, int(unit.hp_max * 0.5))
            hit_res.died = False
            hit_res.revived = True
            engine.log.events.append(f"{unit.name}消耗不败之运免死")


@register_race(5568)
class ShenyunNuoya5568Handler(SkillHandler):
    """神运钻石诺雅。"""

    CNAME = "神运钻石诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫气势降低", "反弹伤害归零",
            "非直接伤害归零", "攻击满气势不增气势",
        })

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        unit.dmg_red = min(0.60, 0.15 * (int(unit.vigour) // 100))

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=2)

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        alive = enemy_side.alive_units()
        if len(alive) <= 1:
            return [primary]
        last = max(alive, key=lambda u: (u.y, u.x, u.uid))
        if last.uid == primary.uid:
            last = min([u for u in alive if u.uid != primary.uid], key=lambda u: (u.y, u.x, u.uid))
        return [primary, last]

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            unit.vigour = min(unit.vigour_max, int(unit.vigour) + 100)

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None,
                               *, attr: str = "神光") -> None:
        target = target or unit
        target.attr = attr
        for ally in _allies(engine, unit):
            if normalize_attr(ally.attr) == attr:
                _add_status(ally, "元素活化", tier=EffectTier.LINGCHU,
                            turns=99, timing="big_round", source=unit, polarity="buff")


@register_race(6307)
class ShenyunXiaoluyin6307Handler(SkillHandler):
    """神运小路因。"""

    CNAME = "神运小路因"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        unit.dmg_red = max(unit.dmg_red, 0.45)
        unit.skill_budgets["xiaoluyin_focus_refresh"] = 0
        if any("终湮" in u.name for u in _allies(engine, unit) if u is not unit):
            engine.set_focus(unit, "集中·全体", full_turns=99)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            for _ in range(3):
                _death_revive(unit, 1.0, 3)

    def on_heal(self, engine, unit: Unit, amount: int, *, is_revive: bool = False,
                revive_source: Optional[str] = None) -> None:
        if amount <= 0 or int(unit.skill_budgets.get("xiaoluyin_focus_refresh", 0)) >= 2:
            return
        if unit.hp >= unit.hp_max * 0.5:
            engine.set_focus(unit, "集中·全体", full_turns=99)
            unit.skill_budgets["xiaoluyin_focus_refresh"] = int(
                unit.skill_budgets.get("xiaoluyin_focus_refresh", 0)
            ) + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.hp < unit.hp_max * 0.5 and unit.focus:
            unit.focus = None


@register_race(6372)
class ShenyunQijiNuoya6372Handler(_MiracleKing):
    """神运奇迹·诺亚。"""

    MIRACLE = "光之奇迹"
    CNAME = "神运奇迹·诺亚"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        miracle_team = [u for u in _allies(engine, unit)
                        if "奇迹五王" in u.flags or "神运奇迹" in u.name]
        if len(miracle_team) >= 5:
            for ally in sorted(miracle_team, key=lambda u: (u.y, u.x, u.uid))[:2]:
                ally.flags.add("奇迹新星")
                _add_status(ally, "奇迹新星", tier=EffectTier.LINGCHU,
                            turns=99, timing="big_round", source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=300.0, total_share=True,
                             target_mode="multi", target_count=3)
        return SkillSpec(mult_pct=100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            self._grant(engine, unit)
        unit.vigour = min(unit.vigour_max, int(unit.vigour) + 100)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round == 2:
            _death_revive(unit, 1.0, 3)
            unit.vigour = min(unit.vigour_max, int(unit.vigour) + 100)
            if "奇迹新星" in unit.flags:
                for ally in _miracle_allies(engine, unit):
                    if ally is not unit:
                        _death_revive(ally, 1.0, 3)


@register_race(6449)
class ShenyunQijiAres6449Handler(_MiracleKing):
    """神运奇迹·阿瑞斯。"""

    MIRACLE = "灵之奇迹"
    CNAME = "神运奇迹·阿瑞斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.hp_max = int(unit.hp_max * 2)
        unit.hp = unit.hp_max

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        self._grant(engine, unit)
        targets = sorted(_allies(engine, unit), key=lambda u: (-u.hp, u.uid))[:2]
        for ally in targets:
            _shield(unit, ally, 400000.0 / max(1.0, float(ally.pdef) + float(ally.mdef)))

    def _after_miracle(self, engine, unit: Unit, ally: Unit) -> None:
        shield_value = 400000.0
        if "奇迹新星" in ally.flags:
            shield_value = float(ally.hp_max)
        _shield(unit, ally, shield_value / max(1.0, float(ally.pdef) + float(ally.mdef)))
        engine.set_focus(ally, "集中·全体", full_turns=99)


@register_race(6454)
class ShenyunQijiXier6454Handler(_MiracleKing):
    """神运奇迹·修尔。"""

    MIRACLE = "影之奇迹"
    CNAME = "神运奇迹·修尔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.dodge_rate = max(unit.dodge_rate, 0.60)
        enemies = _enemies(engine, unit)
        front = [u for u in enemies if u.y == unit.y]
        if front:
            first = min(front, key=lambda u: (u.x, u.uid))
            first.vigour = max(0, int(first.vigour) - 100)
        if "奇迹新星" in unit.flags:
            for target in front[:1] + [u for u in enemies if u is not front[0]][:1]:
                _add_status(target, "超杀封印", tier=EffectTier.HIGH,
                            turns=1, timing="big_round", source=unit, polarity="high_neg")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            self._grant(engine, unit)
            for result in results:
                target = getattr(result, "target", None)
                if target is not None:
                    target.vigour = max(0, int(target.vigour) - 80)

    def _after_miracle(self, engine, unit: Unit, ally: Unit) -> None:
        ally.dodge_rate = max(ally.dodge_rate, 2.0)
        _add_status(ally, "闪避提升", value=2.0, turns=2,
                    timing="hits", source=unit, polarity="buff")


@register_race(6456)
class ShenyunQijiDishitian6456Handler(_MiracleKing):
    """神运奇迹·帝释天。"""

    MIRACLE = "星之奇迹"
    CNAME = "神运奇迹·帝释天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.add("隐身")
        unit.crit_rate = max(unit.crit_rate, 1.20)
        unit.hit_rate = max(unit.hit_rate, 1.20)
        unit.block_rate = max(unit.block_rate, 1.20)
        unit.skill_budgets["xingshen_zhihui"] = 2
        if "奇迹新星" in unit.flags:
            unit.skill_budgets["xingshen_zhihui"] = 10

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            self._grant(engine, unit)
            engine.add_soul(1 - unit.team_id, -3, f"{unit.name}降低通灵之魂")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        left = int(unit.skill_budgets.get("xingshen_zhihui", 0))
        if left <= 0:
            return
        if target.shield_bb > 0:
            target.shield_bb = max(0, target.shield_bb - 400000)
        else:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}星神智慧降魂")
        unit.skill_budgets["xingshen_zhihui"] = left - 1

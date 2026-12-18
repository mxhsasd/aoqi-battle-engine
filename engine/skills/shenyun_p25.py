"""神运 P3 第 645 批：7722 龙尊、5214/5224 无敌、5267 女帝。"""

from __future__ import annotations

from typing import Iterable, List

from ..models import EffectTier, StatusInstance, Unit
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _enemies
from .shenyun_p19 import _dragon_authority


GOLD_DRAGON_IDS = (7722, 7723, 7724, 7725, 7726, 7727, 7728, 7729,
                   7736, 7737, 7738, 7739)
NVDI_IDS = tuple(range(5267, 5275)) + (5292, 5293)
NVDI_NEXT = {
    5267: 5268, 5269: 5270, 5271: 5272, 5273: 5274,
    5292: 5293,
}


def _role(unit: Unit) -> str:
    return str(getattr(unit, "base_role", "") or getattr(unit, "role", ""))


def _attack_roles(engine, unit: Unit) -> List[Unit]:
    return [
        u for u in _allies(engine, unit)
        if u.alive and "神攻" in _role(u)
    ]


def _lowest_vigour_attacker(engine, unit: Unit):
    pool = _attack_roles(engine, unit)
    return min(pool, key=lambda u: (u.vigour, u.fight_power, u.uid)) if pool else None


def _next_attacker(engine, unit: Unit):
    pool = [u for u in _attack_roles(engine, unit) if u.uid != unit.uid]
    return min(pool, key=lambda u: (u.vigour, u.fight_power, u.uid)) if pool else None


def _armor(target: Unit, layers: int, source: Unit) -> None:
    current = target.status_stacks("崩甲")
    add = min(max(0, layers), 6 - current)
    if add <= 0:
        return
    target.add_status(
        StatusInstance(
            name="崩甲",
            value=0.10,
            stacks=add,
            tier=EffectTier.HIGH,
            polarity="high_neg",
            remaining_turns=None,
            source_unit_id=source.uid,
            source_team_id=source.team_id,
            meta={"non_negative": True},
        )
    )


def _add_combo_crit(engine, unit: Unit, target: Unit) -> None:
    engine.grant_combo(target, source_id=unit.uid, generation="shenyun", mode="direct")
    _add_status(
        target, "暴击蓄力", value=0.60, turns=1, timing="casts",
        source=unit, polarity="buff",
    )


def _heal(target: Unit, amount: float, source: Unit) -> None:
    if target.alive:
        target.apply_heal(amount, revive_source=source.name)


class ShenyunWudi5214Handler(SkillHandler):
    """5214/5215 无上尘绝·无敌及 5216–5223 形态。"""

    CNAME = "无上尘绝·无敌"
    FORM_IDS = frozenset(range(5214, 5224))

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("神运无敌")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=3)
        if unit.race_id in (5214, 5215):
            return SkillSpec(mult_pct=200.0)
        return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=3)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets:
            _armor(targets[0], 4, unit)


class ShenyunWudi5224Handler(SkillHandler):
    """5224 无上今绝·无敌及 5225–5233 形态。"""

    CNAME = "无上今绝·无敌"
    FORM_IDS = frozenset(range(5224, 5234))

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"神运无敌", "no_reverse_counter_penalty"})

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=3)
        return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=4)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for target in targets:
            _armor(target, 2, unit)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        visible = [
            u for u in _enemies(engine, unit)
            if u.alive and not u.has_status("隐身")
        ]
        if visible and len(results) >= len(visible):
            _add_status(
                unit, "伤害提升", value=0.20, turns=1, timing="big_round",
                source=unit, polarity="buff",
            )
            _add_status(
                unit, "暴击率提升", value=1.00, turns=1, timing="big_round",
                source=unit, polarity="buff",
            )


class ShenyunNvdi5267Handler(SkillHandler):
    """5267 神谕命缘·女帝及通灵形态。"""

    CNAME = "神谕命缘·女帝"
    FORM_IDS = frozenset(NVDI_IDS)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = max(unit.dmg_red, 0.30)
        if unit.race_id in (5267, 5268, 5269, 5270):
            self._taunt(engine, unit, hits=2)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def _taunt(self, engine, unit: Unit, hits: int) -> None:
        _add_status(
            unit, "嘲讽", turns=hits, timing="hits",
            source=unit, polarity="buff",
        )
        engine.set_focus(unit, "集中·全体", hits_left=hits)
        unit.dmg_red = max(unit.dmg_red, 0.60)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if results:
            target = results[0]
            _add_status(
                target, "额外伤害·Ⅰ",
                value=0.25 * max(float(unit.atk), float(unit.patk), float(unit.matk)),
                turns=1, timing="hits", source=unit, polarity="high_neg",
            )
        if is_super:
            self._taunt(engine, unit, hits=3)

    def on_resonance(self, engine, unit: Unit) -> None:
        unit.statuses = [
            s for s in unit.statuses
            if s.polarity not in ("lingchu_neg", "high_neg", "neg")
        ]
        unit.hp = unit.hp_max
        unit.add_status(
            StatusInstance(
                name="免疫", tier=EffectTier.LINGCHU, polarity="buff",
                remaining_turns=1, timing_unit="hits",
                source_unit_id=unit.uid, source_team_id=unit.team_id,
            )
        )
        next_id = NVDI_NEXT.get(unit.race_id)
        if next_id is not None:
            transform_to(
                unit, next_id,
                skill_ids={
                    "normal": 100000 + next_id,
                    "super": 200000 + next_id,
                },
                name=f"通灵·{unit.name}",
                hp_max=unit.hp_max,
                inherit_hp_ratio=False,
            )
        self._taunt(engine, unit, hits=1)


class ShenyunGoldenDragon7722Handler(SkillHandler):
    """7722 圣冕黄金·龙尊及圣盾/龙盾形态。"""

    CNAME = "圣冕黄金·龙尊"
    FORM_IDS = frozenset(GOLD_DRAGON_IDS)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"灵初被动", "龙尊觉醒", "坚固防御·200"})
        _dragon_authority(unit, _allies(engine, unit))
        unit.hp_max *= 3.0
        unit.hp = min(unit.hp_max, unit.hp * 3.0)
        unit.dmg_red = min(0.90, unit.dmg_red + 0.20)
        unit.skill_budgets["p25_7722_shield"] = 0
        if unit.race_id == 7722:
            unit.flags.add("圣盾形态")
        for ally in _allies(engine, unit):
            if not ally.alive:
                continue
            for attr in ("atk", "patk", "matk", "pdef", "mdef"):
                setattr(ally, attr, float(getattr(ally, attr)) + 50_000.0)
            ally.hp_max += 50_000.0
            ally.hp = min(ally.hp_max, ally.hp + 50_000.0)
            ally.dmg_amp += 0.25
            ally.dmg_red = min(0.90, ally.dmg_red + 0.20)
            _add_status(
                ally, "龙盾鎏辉", turns=None, timing="big_round",
                source=unit, polarity="buff",
            )
        if "龙尊权能" in unit.flags:
            _add_status(
                unit, "龙盾鎏辉", turns=None, timing="big_round",
                source=unit, polarity="buff",
            )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round > 3 or "龙尊权能" not in unit.flags:
            return
        allies = [u for u in _allies(engine, unit) if u.alive]
        if not allies:
            return
        each = 3.50 * unit.base_hp_max / len(allies)
        for ally in allies:
            ally.shield_att += each
            ally.anti_crit_rate = max(ally.anti_crit_rate, 1.20)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            if "圣盾形态" in unit.flags:
                target = _lowest_vigour_attacker(engine, unit)
                if target is not None:
                    _heal(target, 0.50 * unit.base_hp_max, unit)
            return

        engine.set_focus(unit, "集中·全体", enemy_pr_turns=3)
        if int(unit.skill_budgets.get("p25_7722_shield", 0)) < 3:
            unit.skill_budgets["p25_7722_shield"] = int(
                unit.skill_budgets.get("p25_7722_shield", 0)
            ) + 1
            unit.shield_att += 0.50 * unit.base_hp_max
        if "龙尊权能" in unit.flags:
            target = _next_attacker(engine, unit)
            if target is not None:
                _add_combo_crit(engine, unit, target)

        if "圣盾形态" in unit.flags:
            target = _lowest_vigour_attacker(engine, unit)
            if target is not None:
                _heal(target, 0.50 * unit.base_hp_max, unit)


for _rid in range(5214, 5224):
    register_race(_rid)(ShenyunWudi5214Handler)
for _rid in range(5224, 5234):
    register_race(_rid)(ShenyunWudi5224Handler)
for _rid in NVDI_IDS:
    register_race(_rid)(ShenyunNvdi5267Handler)
for _rid in GOLD_DRAGON_IDS:
    register_race(_rid)(ShenyunGoldenDragon7722Handler)

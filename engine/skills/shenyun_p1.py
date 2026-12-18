"""神运 P1 专属技能。

当前落地验收包中 5590/5315/5842/5659/6050 的缺失语义：
925590:3 免疫初级负面/反弹伤害归零/攻击满气势目标不增其气势、
925590:4 免疫气势降低/非直接伤害归零/按气势获得受伤降低与[护盾·Ⅲ]，
505590 元素技：改一名友方属性为神光，并令全阵神光获得[元素活化]。

元素技是战斗前的编队选择，引擎没有自动选择入口；这里暴露
``activate_element_skill`` 供战斗初始化/挑战工具显式调用。
"""

from __future__ import annotations

from typing import List, Optional

from ..damage import strike
from ..models import (
    DamageKind,
    EffectTier,
    StatusInstance,
    Unit,
    check_attr_relation,
    normalize_attr,
)
from .registry import SkillHandler, SkillSpec, register_race


GUARD_STATUS = "受伤降低"
GUARD_META_KEY = "shenyun_5590_guard"
SHIELD_LAYERS = "shenyun_5590_shield_layers"
ELEMENT_ATTR = "25"  # 神光


def _refresh_guard(unit: Unit) -> None:
    """按当前气势刷新 15%/100 点的受伤降低；每跨过一个 100 点门槛补一层护盾。"""
    layers = min(4, max(0, int(unit.vigour) // 100))

    unit.statuses = [
        status for status in unit.statuses
        if not (status.name == GUARD_STATUS and status.meta.get(GUARD_META_KEY))
    ]
    if layers:
        unit.add_status(
            StatusInstance(
                name=GUARD_STATUS,
                value=0.15 * layers,
                tier=EffectTier.LINGCHU,
                polarity="other",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                remaining_turns=None,
                independent=True,
                meta={GUARD_META_KEY: True},
            )
        )

    applied = int(unit.skill_budgets.get(SHIELD_LAYERS, 0))
    if layers > applied:
        # [护盾·Ⅲ] 吸伤值按效果来源（诺雅）的 90% 双防之和计算。
        per_layer = 0.9 * (unit.pdef + unit.mdef)
        unit.shield_att += per_layer * (layers - applied)
        unit.skill_budgets[SHIELD_LAYERS] = layers


@register_race(5590)
class ShenyunNoah5590Handler(SkillHandler):
    """日月圣辉·诺雅（神运）。"""

    CNAME = "日月圣辉·诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("immune_vigour_down")
        unit.flags.add("反弹伤害归零")
        unit.flags.add("非直接伤害归零")
        unit.flags.add("攻击满气势不增气势")
        _refresh_guard(unit)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        _refresh_guard(unit)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        _refresh_guard(unit)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=2)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)

        primary = enemy_side.default_primary_target(unit)
        alive = [u for u in enemy_side.alive_units() if not u.has_status("隐身")]
        if not alive:
            alive = list(enemy_side.alive_units())
        if not alive:
            return []
        last = max(alive, key=lambda u: (u.x, u.y, u.uid))
        if primary is None:
            return [last]
        return [primary] if primary.uid == last.uid else [primary, last]

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            # 205590：攻击目标与敌阵最后 1 位，造成 100% 伤害；出手后获得 100 点气势。
            unit.vigour = min(130, unit.vigour + 100)
        _refresh_guard(unit)

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        _refresh_guard(unit)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        # 受击回气在 on_being_hit 之前结算。气势跨过（或回落跨过）100 点档位时，
        # 必须立刻同步减伤与护盾；只等完整回合结束会令同一回合后续的
        # 连击/连携仍按旧档位结算。闪避不改变气势，但同步一次也无副作用。
        _refresh_guard(unit)

    def activate_element_skill(
        self,
        engine,
        unit: Unit,
        target: Optional[Unit] = None,
        *,
        attr: str = ELEMENT_ATTR,
    ) -> None:
        """显式施放 505590 元素技。

        目标缺省为自身；将目标属性改为神光，并令己阵所有神光精灵获得
        [元素活化]。引擎没有战斗前元素技选择入口，因此由编队/测试显式调用。
        """
        target = target or unit
        target.attr = attr
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) != "神光":
                continue
            if ally.has_status("元素活化"):
                continue
            ally.add_status(
                StatusInstance(
                    name="元素活化",
                    tier=EffectTier.LINGCHU,
                    polarity="other",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=None,
                    independent=True,
                )
            )


@register_race(5315)
class QiankunShenyunHandler(SkillHandler):
    """五行道主·乾坤（神运）。

    925315:3 的免疫/克制降魂，以及 505315 元素技的
    改属性/全阵神灵[元素活化]/神灵击杀克制目标吸魂。
    """

    CNAME = "五行道主·乾坤"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        unit.flags.add("攻击满气势不增气势")
        unit.immunity = max(unit.immunity, 1)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        absorb = 100 if is_super else 50
        countered_hit = False
        for result in results:
            if result.dodged or result.target_team == unit.team_id:
                continue
            target = next(
                (
                    candidate
                    for candidate in engine.sides[result.target_team].units
                    if candidate.uid == result.target_uid
                ),
                None,
            )
            if target is None:
                continue
            if check_attr_relation(unit.attr, target.attr)[0]:
                countered_hit = True
            if target.alive and not ({"免疫气势降低", "immune_vigour_down"} & target.flags):
                taken = min(target.vigour, absorb)
                target.vigour -= taken
                unit.vigour = min(130, unit.vigour + taken)

        if countered_hit:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降敌魂")
        if is_super and unit.alive and results:
            engine.enqueue_extra_hit(unit, count=1)  # [连击]

    def activate_element_skill(
        self,
        engine,
        unit: Unit,
        target: Optional[Unit] = None,
        *,
        attr: str = "26",
    ) -> None:
        """显式施放 505315 元素技：目标改神灵，神灵友方获得[元素活化]。"""
        target = target or unit
        target.attr = attr
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) != "神灵":
                continue
            if not ally.has_status("元素活化"):
                ally.add_status(
                    StatusInstance(
                        name="元素活化",
                        tier=EffectTier.LINGCHU,
                        polarity="other",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        remaining_turns=None,
                        independent=True,
                    )
                )
            # 505315:3 的范围是“全阵神灵精灵”，包括被元素技变成神灵的乾坤自己。
            # 925315:2 的“攻击克制目标后降魂”和这里的“击杀克制目标后吸魂”
            # 是两条独立效果；一次反击击杀可以同时满足两者，不能因乾坤自带
            # 第一条就把它排除在元素技的全阵增益之外。
            ally.flags.add("shenyun_5315_element_soul")


@register_race(5842)
class ShenyunYudieHandler(SkillHandler):
    """曼欲魅魇·欲蝶（神运）。

    925842:5-7/9 的[欲望障目]分支：入场/超杀给同横排神攻或下一位
    敌阵精灵挂标记；命中率不足120%改挂[强力混乱]，否则获得
    45%伤害降低并在出手后吃[额外伤害·Ⅳ]。
    """

    CNAME = "曼欲魅魇·欲蝶"

    def _mark_desire(self, unit: Unit, target: Unit) -> None:
        target.add_status(
            StatusInstance(
                name="欲望障目",
                tier=EffectTier.HIGH,
                polarity="other",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                remaining_turns=1,
                timing_unit="own_full_turn",
                independent=True,
                # 入场横排与超杀点名可能落在同一目标：刷新同源标记，
                # 不能叠成两枚后在出手结算时只消耗一枚、留下幽灵标记。
                refresh_on_reapply=True,
            )
        )

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        # 925842:5：自身作为神使时，入场横排效果不触发。
        if unit.is_envoy:
            return
        for enemy in engine.sides[1 - unit.team_id].alive_units():
            if enemy.y == unit.y and enemy.base_role() == "神攻":
                self._mark_desire(unit, enemy)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        # 925842:3：出手后获得2点通灵之魂，最多3次。
        uses = unit.skill_budgets.get("shenyun_5842_soul_uses", 0)
        if uses < 3:
            engine.add_soul(unit.team_id, 2, f"{unit.name}出手加魂")
            unit.skill_budgets["shenyun_5842_soul_uses"] = uses + 1

        # 205842:2：超杀后令敌阵下一位出手者获得[欲望障目]。
        # 「神使不触发」只写在 925842 的入场效果括号内；神使施放超杀
        # 205842 仍须挂标（官方描述没有给超杀追加神使豁免）。
        if is_super:
            enemies = [
                e for e in engine.sides[1 - unit.team_id].alive_units()
                if not e.is_envoy
            ]
            if enemies:
                next_enemy = min(
                    enemies,
                    key=lambda e: (e.full_turn_casts, -e.speed, e.slot_order),
                )
                self._mark_desire(unit, next_enemy)


def _destroy_ii(engine, source: Unit, target: Unit) -> None:
    """[毁灭伤害·Ⅱ]：来源50%双攻最大值的毁灭伤害，穿透减伤与保命。"""
    if target is None or not target.alive:
        return
    hr = strike(source, target, 50.0, kind=DamageKind.DESTROY, rng=engine.rng)
    if hr.died:
        engine._handle_true_deaths([target])


@register_race(5659)
class ShenyunWeileitaHandler(SkillHandler):
    """咒梦迷魇·维蕾塔（神运）。"""

    CNAME = "咒梦迷魇·维蕾塔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "免疫无法行动",
                "非直接伤害归零",
            }
        )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="row")
        return SkillSpec(mult_pct=200.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        # 205659:2/3：“无法被变身精灵使用”。借用5659技能的变身形态只保留
        # 超杀本身，不取得首次出手的侵蚀，也不触发250气势的闪避/群体毁灭。
        if unit.has_status("变身") or "变身" in unit.flags:
            return

        # 205659:2 首次出手后获得[迷魇侵蚀]（持续1次攻击）。
        if not unit.skill_budgets.get("shenyun_5659_first_cast"):
            unit.skill_budgets["shenyun_5659_first_cast"] = 1
            unit.add_status(
                StatusInstance(
                    name="迷魇侵蚀",
                    tier=EffectTier.LINGCHU,
                    polarity="other",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=None,
                    independent=True,
                )
            )

        # 205659:3 消耗250气势：闪避率+200%（持续2次攻击）并令敌方全体获得毁灭伤害·Ⅱ。
        if int(unit.skill_budgets.get("_cast_vigour_used", 0)) >= 250:
            if not unit.skill_budgets.get("shenyun_5659_dodge_bonus"):
                unit.dodge_rate += 2.0
                unit.skill_budgets["shenyun_5659_dodge_bonus"] = 1
            # 每次达到250气势都重新赋予2次受击闪避额度。此前只剩1次时
            # 再次超杀被旧守卫漏掉，额度没有刷新；已有加成本身不重复叠加。
            unit.skill_budgets["shenyun_5659_dodge_hits"] = 2
            for enemy in list(engine.sides[1 - unit.team_id].alive_units()):
                _destroy_ii(engine, unit, enemy)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        # 925659:4 被攻击后令攻击者获得毁灭伤害·Ⅱ，并降低敌阵2魂。
        if attacker is not None and attacker.alive:
            _destroy_ii(engine, unit, attacker)
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受击降魂")

        # 925659:5 [迷魇侵蚀]：受到攻击后令敌方全体获得[毁灭伤害·Ⅱ]。
        if (unit.has_status("迷魇侵蚀")
                and not (unit.has_status("变身") or "变身" in unit.flags)):
            unit.statuses = [s for s in unit.statuses if s.name != "迷魇侵蚀"]
            for enemy in list(engine.sides[1 - unit.team_id].alive_units()):
                _destroy_ii(engine, unit, enemy)

        # 205659:3 的两次受击闪避加成按受击次数消耗。
        left = int(unit.skill_budgets.get("shenyun_5659_dodge_hits", 0))
        if left > 0:
            left -= 1
            unit.skill_budgets["shenyun_5659_dodge_hits"] = left
            if left <= 0 and unit.skill_budgets.pop("shenyun_5659_dodge_bonus", 0):
                unit.dodge_rate = max(0.0, unit.dodge_rate - 2.0)


def _is_female(unit: Unit) -> bool:
    gender = str(getattr(unit, "gender", "") or "").strip().lower()
    return gender in {"female", "f", "女", "女性"} or "female" in unit.flags


def _front_female(engine, unit: Unit) -> Optional[Unit]:
    """返回与自身同横排、位于身前的最近一位女性友方。"""
    candidates = [
        ally
        for ally in engine.sides[unit.team_id].alive_units()
        if ally.uid != unit.uid
        and ally.y == unit.y
        and ally.x < unit.x
        and _is_female(ally)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda ally: (ally.x, -ally.uid))


def _grant_undying(target: Unit) -> None:
    """[不灭]：下次受到致命攻击伤害时保留1点生命值。"""
    # 不复用死亡复生储备：保留1点生命不是治疗/复活，不能受疗愈衰减或无法复活影响。
    target.undying_charges += 1


@register_race(6050)
class ShenyunDaqiaoHandler(SkillHandler):
    """花影芙蓉·大乔（神运）。

    206050:1 身前有女性时获得2回合100%伤害提升；206050:2 超杀攻击2位；
    206050:3 超杀后[连击]；926050:1 免疫初级负面/反弹归零/满气势不增气；
    926050:3 克制目标后降敌1魂；926050:4 自身与身前一位女性获[不灭]
    且非直接伤害归零。
    """

    CNAME = "花影芙蓉·大乔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        if unit.skill_budgets.get("shenyun_6050_undying_granted"):
            return
        unit.skill_budgets["shenyun_6050_undying_granted"] = 1
        _grant_undying(unit)
        front = _front_female(engine, unit)
        if front is not None:
            _grant_undying(front)
            front.flags.add("非直接伤害归零")
        unit.flags.add("非直接伤害归零")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=2)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or _front_female(engine, unit) is None:
            return
        unit.add_status(
            StatusInstance(
                name="伤害提升",
                value=1.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                remaining_turns=2,
                timing_unit="own_full_turn",
                refresh_on_reapply=True,
            )
        )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        countered = False
        for result in results:
            if result.dodged or result.target_team == unit.team_id:
                continue
            target = next(
                (
                    candidate
                    for candidate in engine.sides[result.target_team].units
                    if candidate.uid == result.target_uid
                ),
                None,
            )
            if target is not None and check_attr_relation(unit.attr, target.attr)[0]:
                countered = True
                break
        if countered:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降敌魂")
        if is_super and unit.alive and results:
            engine.enqueue_extra_hit(unit, count=1)

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any, List, Optional

from ..models import DamageKind, EffectTier, ReviveCharge, StatusInstance, Unit, check_attr_relation
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race

SUPERDRAGON_RACE_IDS = frozenset({7170, 7171, 7173, 7175, 7177, 7256})

if TYPE_CHECKING:
    from ..damage import HitResult
    from ..runner import BattleEngine


def _add_death_revive(unit: Unit, pct: float, name: str = "死亡复生") -> None:
    unit.death_revives.append(
        ReviveCharge(
            name=name,
            pct=pct,
            source_base_hp=unit.base_hp_max,
            tier=EffectTier.HIGH,
            cleanses_no_heal=True,
            is_death_revive=True,
        )
    )


def _grant_lingdun(unit: Unit, pct_of_base: float) -> float:
    val = float(round(unit.base_hp_max * pct_of_base))
    unit.shield_att += val
    return val


def _gain_jieshen_lingli(unit: Unit, points: int) -> None:
    unit.skill_budgets["jieshen_lingli"] = unit.skill_budgets.get("jieshen_lingli", 0) + points


def jieshen_before_marked_super(engine: "BattleEngine", attacker: Unit) -> None:
    """A marked super grants its linked controller one revive and one Lingli."""
    granted: set[int] = set()
    for mark in attacker.statuses:
        if mark.name != JIESHEN_MARK or mark.source_unit_id is None:
            continue
        owner = next((u for u in engine.sides[1 - attacker.team_id].alive_units()
                      if u.uid == mark.source_unit_id and any(
                          s.name == JIESHEN_CONTROL and s.source_unit_id == mark.source_unit_id
                          for s in u.statuses)), None)
        if owner is not None and owner.uid not in granted:
            _add_death_revive(owner, 1.0, "死亡复生·100%")
            _gain_jieshen_lingli(owner, 1)
            granted.add(owner.uid)


def jieshen_on_marked_kill(attacker: Unit, marked: Unit) -> None:
    if attacker.team_id == marked.team_id or not attacker.alive:
        return
    if (any(status.name == JIESHEN_CONTROL and status.source_unit_id == attacker.uid
            for status in attacker.statuses)
            and any(status.name == JIESHEN_MARK and status.source_unit_id == attacker.uid
                    for status in marked.statuses)):
        _add_death_revive(attacker, 1.0, "死亡复生·100%")
        _gain_jieshen_lingli(attacker, 2)


@register_race(5992)
class HuguangHandler(SkillHandler):
    def get_skill_spec(self, engine, unit, is_super):
        if is_super:
            return SkillSpec(mult_pct=200.0, vigour_absorb=100)
        return super().get_skill_spec(engine, unit, is_super)

    def on_after_cast(self, engine, unit, is_super, results):
        if is_super:
            engine.add_soul(unit.team_id, 2, f"{unit.name}超杀+2魂")


@register_race(6236)
class TulusHandler(SkillHandler):
    CNAME = "真理刻识·图鲁斯"

    def on_battle_enter(self, engine, unit):
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "免疫无法行动",
                "免疫气势降低",
                "immune_vigour_down",
                "非直接伤害归零",
            }
        )
        self._apply_truth_inscription(engine, unit)

    def _truth_binding(self, unit: Unit) -> bool:
        return "真理铭刻·绑定" in unit.flags or unit.skill_budgets.get("truth_binding") == 1

    def _apply_truth_inscription(self, engine, unit: Unit) -> None:
        """926236:6/7 的[真理铭刻]：2 名最低血友军获得复生·Ⅲ，4 名最低血敌军获得毁灭伤害·Ⅱ。"""
        side = engine.sides[unit.team_id]
        allies = sorted(
            (ally for ally in side.alive_units() if ally.summoned_entered),
            key=lambda ally: (ally.hp, ally.uid),
        )
        for ally in allies[:2]:
            ally.death_revives.append(
                ReviveCharge(
                    name="复生·Ⅲ",
                    pct=1.0,
                    source_base_hp=unit.base_hp_max,
                    tier=EffectTier.HIGH,
                    cleanses_no_heal=True,
                    is_death_revive=True,
                )
            )
        enemies = sorted(
            (
                enemy for enemy in engine.sides[1 - unit.team_id].alive_units()
                if enemy.summoned_entered and not enemy.is_envoy
            ),
            key=lambda enemy: (enemy.hp, enemy.uid),
        )
        for enemy in enemies[:4]:
            enemy.add_status(
                StatusInstance(
                    name="毁灭伤害·Ⅱ",
                    value=0.50,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=1,
                    timing_unit="own_full_turn",
                    independent=True,
                    meta={"pct": 0.50, "source_uid": unit.uid, "tulus_truth_inscription": True},
                )
            )
        unit.skill_budgets["truth_rounds"] = 1 if not self._truth_binding(unit) else 3

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if self._truth_binding(unit) and 1 < big_round <= 3:
            self._apply_truth_inscription(engine, unit)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if attacker is not None and attacker.alive:
            # 同一位图鲁斯的真理铭刻与受击标记重合时，以受击标记续挂，
            # 不能在这次出手里多结算一层；其他施加者与独立受击标记不受影响。
            attacker.statuses = [
                status for status in attacker.statuses
                if not (
                    status.name == "毁灭伤害·Ⅱ"
                    and status.meta.get("tulus_truth_inscription")
                    and status.source_unit_id == unit.uid
                    and status.source_team_id == unit.team_id
                )
            ]
            # 926236:3 被攻击后令目标获得[毁灭伤害·Ⅱ]（来源50%双攻最大值，
            # 无视减伤与保命），由攻击者出手后统一结算，而非受击即时伤害。
            attacker.add_status(
                StatusInstance(
                    name="毁灭伤害·Ⅱ",
                    value=0.50 * max(float(unit.atk), float(unit.patk), float(unit.matk)),
                    tier=EffectTier.HIGH,
                    polarity="high_neg",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=1,
                    timing_unit="hits",
                    independent=True,
                )
            )
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受击降魂")

    def get_skill_spec(self, engine, unit, is_super):
        return SkillSpec(mult_pct=0.0, support_only=True)

    def on_after_cast(self, engine, unit, is_super, results):
        side = engine.sides[unit.team_id]
        shield = 0
        if is_super and unit.skill_budgets.get("tulus_shield", 0) < 3:
            unit.skill_budgets["tulus_shield"] = unit.skill_budgets.get("tulus_shield", 0) + 1
            magic_atk = unit.matk if unit.patk or unit.matk else unit.atk
            shield = round((unit.hp_max + magic_atk) * 0.50)
        for row in range(3):
            ally = side.front_alive_in_row(row, exclude_hidden=False)
            if ally is not None:
                ally.vigour = min(130, ally.vigour + (50 if is_super else 30))
                ally.shield_att += shield


@register_race(5412)
class ZhuqueHandler(SkillHandler):
    """[神运]火羽仙姬·朱雀：技能表明确记载的普攻/超杀倍率。"""

    def get_skill_spec(self, engine, unit, is_super):
        return SkillSpec(mult_pct=300.0 if is_super else 200.0)


@register_race(5307)
class ShikongLongzunHandler(SkillHandler):
    """[神运]绝域时空·龙尊：基础倍率与普攻/超杀前的三层崩甲。"""

    def get_skill_spec(self, engine, unit, is_super):
        return SkillSpec(mult_pct=300.0 if is_super else 200.0)

    def on_before_cast(self, engine, unit, is_super, targets):
        for target in targets:
            stacks = min(3, 6 - target.status_stacks("崩甲"))
            if stacks > 0:
                target.add_status(
                    StatusInstance(
                        "崩甲",
                        stacks=stacks,
                        tier=EffectTier.HIGH,
                        polarity="other",
                        independent=False,
                    )
                )


@register_race(5517)
class SenSuiAresHandler(SkillHandler):
    """[神运]森邃灵王·阿瑞斯：免控免降气、两次复生、超杀减伤与[森邃灵茂]受击序列。"""

    _RED_STATUS = "受伤降低"
    _RED_USE_KEY = "sen_sui_damage_red_uses"
    _LM_STATUS = "森邃灵茂"
    _LM_META_KEY = "sen_sui_ares"
    _LM_TRIGGERS = 4
    # 925517:1/2/3：免疫初级负面与无法行动/气势降低；反弹、非直接伤害降为0；
    # 攻击满气势目标不给其回气。与图鲁斯（TulusHandler）等神运天命技同一套 flag。
    _IMMUNITY_FLAGS = frozenset(
        {
            "免疫初级负面",
            "反弹伤害归零",
            "攻击满气势不增气势",
            "免疫无法行动",
            "免疫气势降低",
            "immune_vigour_down",
            "非直接伤害归零",
        }
    )

    @staticmethod
    def _drop_status(unit: Unit, name: str, meta_key: str) -> None:
        unit.statuses = [
            status for status in unit.statuses
            if not (status.name == name and status.meta.get(meta_key))
        ]

    @staticmethod
    def _grant_death_revive3(ally: Unit) -> None:
        """[死亡复生·Ⅲ]：下次死亡后解除无法回血，并按自身100%基础生命值上限复活。"""
        ally.death_revives.append(
            ReviveCharge(
                name="死亡复生·Ⅲ",
                pct=1.0,
                effect_tier=3,
                source_base_hp=ally.base_hp_max,
                tier=EffectTier.HIGH,
                cleanses_no_heal=True,
                is_death_revive=True,
            )
        )

    def on_battle_enter(self, engine, unit):
        unit.flags.update(self._IMMUNITY_FLAGS)
        if "sen_sui_revives_initialized" in unit.flags:
            return
        unit.flags.add("sen_sui_revives_initialized")
        for _ in range(2):
            self._grant_death_revive3(unit)

    def get_skill_spec(self, engine, unit, is_super):
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        unit.skill_budgets[self._RED_USE_KEY] = 0
        self._drop_status(unit, self._RED_STATUS, self._LM_META_KEY)
        unit.add_status(
            StatusInstance(
                self._RED_STATUS,
                value=0.60,
                tier=EffectTier.HIGH,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="big_round",
                meta={"sen_sui_ares": True},
            )
        )
        # 205517:2 / 925517:5：[森邃灵茂] 仅在超杀后获得；每次获得沿用同一份
        # 状态，4 次受击依次结算后消耗。重复超杀刷新而非叠加（解释性假设）。
        self._drop_status(unit, self._LM_STATUS, self._LM_META_KEY)
        unit.add_status(
            StatusInstance(
                self._LM_STATUS,
                tier=EffectTier.HIGH,
                polarity="other",
                remaining_turns=None,
                timing_unit="big_round",
                independent=True,
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                meta={self._LM_META_KEY: True, "triggers": 0},
            )
        )

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        # "受到攻击后"：闪避不算受击；被护盾/减伤完全吸收仍算一次受击。
        self._advance_lingmao(engine, unit, hit_res)
        if hit_res.to_hp <= 0 and hit_res.absorbed_att <= 0 and hit_res.absorbed_bb <= 0:
            return
        if not any(status.name == self._RED_STATUS and status.meta.get(self._LM_META_KEY)
                   for status in unit.statuses):
            return
        uses = unit.skill_budgets.get(self._RED_USE_KEY, 0)
        if uses >= 3:
            return
        uses += 1
        unit.skill_budgets[self._RED_USE_KEY] = uses
        if uses >= 3:
            self._drop_status(unit, self._RED_STATUS, self._LM_META_KEY)

    def _advance_lingmao(self, engine, unit, hit_res) -> None:
        """925517:5~9：每次受击按序执行第 N 段效果，不跳过；无身后友军时该段友军效果落空。"""
        if getattr(hit_res, "dodged", False):
            return
        status = next(
            (s for s in unit.statuses
             if s.name == self._LM_STATUS and s.meta.get(self._LM_META_KEY)),
            None,
        )
        if status is None:
            return
        step = int(status.meta.get("triggers", 0)) + 1
        if step > self._LM_TRIGGERS:
            return
        status.meta["triggers"] = step
        behind = [
            ally for ally in engine.sides[unit.team_id].alive_units()
            if ally.slot_order > unit.slot_order
        ]
        ally = engine.rng.choice(behind) if behind else None
        if step == 1:
            if ally is not None:
                self._grant_death_revive3(ally)
        elif step == 2:
            if ally is not None:
                ally.vigour = min(ally.vigour_max, ally.vigour + 100)
        elif step == 3:
            if ally is not None:
                # 神运连携不占灵初每回合 4 次上限；同时挂可见的[连携]标记。
                engine.grant_combo(ally, source_id=unit.uid, generation="legacy",
                                   mode="conditional")
                ally.add_status(
                    StatusInstance(
                        "连携",
                        tier=EffectTier.HIGH,
                        polarity="buff",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        remaining_turns=1,
                        timing_unit="casts",
                        independent=True,
                    )
                )
        else:
            if ally is not None:
                ally.vigour = min(ally.vigour_max, ally.vigour + 100)
            if unit.alive:
                # 已在本次致命受击后阵亡的精灵不再获得复生（复生发放发生在死亡结算之后）。
                self._grant_death_revive3(unit)
            self._drop_status(unit, self._LM_STATUS, self._LM_META_KEY)


@register_race(7517, 7518, 7519, 7520, 7521, 7522)
class HuanglinNoahHandler(SkillHandler):
    """擎穹凰临及皮肤：双目标、固伤1500、每大回合首次攻击降气。"""

    def on_battle_enter(self, engine, unit):
        unit.flags.add("灵初被动")
        unit.flat_boost += 1500.0

    def on_big_round_start(self, engine, unit, big_round):
        unit.skill_budgets.pop("huanglin_vigour_targets", None)

    def get_skill_spec(self, engine, unit, is_super):
        return SkillSpec(mult_pct=300.0 if is_super else 200.0,
                         target_mode="multi", target_count=2, attack_type="magical")

    def on_after_cast(self, engine, unit, is_super, results):
        if not unit.skill_budgets.get("huanglin_vigour_targets") and results:
            unit.skill_budgets["huanglin_vigour_targets"] = 1
            # Focus can merge both hits onto one protector. Drain each target once.
            for team_id, uid in dict.fromkeys(
                (r.target_team, r.target_uid) for r in results
                if not r.dodged and r.target_team == 1 - unit.team_id
            ):
                target = next((u for u in engine.sides[team_id].units if u.uid == uid), None)
                if target is None or {"免疫气势降低", "immune_vigour_down"} & target.flags:
                    continue
                if target.resist_point >= 165.0:
                    target.resist_point -= 165.0
                else:
                    target.vigour = max(0, target.vigour - 100)
        if is_super:
            engine.add_soul(1 - unit.team_id, -3, f"{unit.name}超杀降敌3魂")


def superdragon_round_start(engine, big_round):
    """BWIKI 超级龙神：三回合锁前位，并标记其横排。"""
    if big_round > 3:
        return
    for side in engine.sides.values():
        for source in side.alive_units():
            if (source.race_id not in (*range(7179, 7185), *SUPERDRAGON_RACE_IDS)
                    or "龙尊权能" not in source.flags):
                continue
            enemies = engine.sides[1 - source.team_id].action_sequence()
            if not enemies:
                continue
            front = enemies[0]
            front.add_status(StatusInstance("灵力枷锁", tier=EffectTier.LINGCHU,
                                           polarity="lingchu_neg", remaining_turns=1,
                                           timing_unit="casts"), resist_cost=264.0)
            for target in enemies:
                if target.y == front.y:
                    target.add_status(StatusInstance("超星标记", tier=EffectTier.LINGCHU,
                                                     polarity="lingchu_neg", remaining_turns=1,
                                                     timing_unit="hits", source_unit_id=source.uid,
                                                     meta={"source_team": source.team_id}))


def superdragon_before_cast(engine, target):
    """Resolve charged 7170 Super Dragon Breath before an enemy's cast."""
    from ..damage import strike

    sources = [
        source
        for source in engine.sides[1 - target.team_id].all_roster()
        if source.race_id in SUPERDRAGON_RACE_IDS
        and source.summoned_entered
        and source.skill_budgets.get("superdragon_breath_charges", 0) > 0
    ]
    for source in sources:
        key = "superdragon_breath_charges"
        source.skill_budgets[key] -= 1
        hit = strike(
            source,
            target,
            400.0,
            kind=DamageKind.DESTROY,
            rng=engine.rng,
            defending_side=engine.sides[target.team_id],
        )
        engine.log.events.append(
            f"超星龙息: T{source.team_id}:{source.uid}->T{target.team_id}:{target.uid} "
            f"毁灭{hit.to_hp:.0f}"
        )
        if hit.died:
            engine._handle_true_deaths([target])
        if not target.alive:
            return True
    return False


def superstar_after_hit(engine, target, hit):
    if hit.dodged:
        return
    mark = next((s for s in target.statuses if s.name == "超星标记"), None)
    if mark is None:
        return
    target.statuses.remove(mark)
    source = next((u for u in engine.sides[mark.meta["source_team"]].units
                   if u.uid == mark.source_unit_id), None)
    if source is None or not target.alive:
        return
    from ..damage import strike
    # 格挡之力 applies to attacks. The mark is a separate destruction hit,
    # including when the triggering attack settled to zero damage.
    extra = strike(source, target, hit.mult_pct / 2.0, kind=DamageKind.DESTROY,
                   force_block=False, rng=engine.rng)
    engine.log.events.append(f"超星标记: uid={source.uid} -> uid={target.uid} 毁灭{extra.to_hp:.0f}")
    if extra.died:
        engine._handle_true_deaths([target])


def _gain_wuji_lingli(engine: "BattleEngine", unit: Unit) -> None:
    layers = unit.skill_budgets.get("wuji_lingli_layers", 0) + 1
    unit.skill_budgets["wuji_lingli_layers"] = layers
    unit.add_status(
        StatusInstance(
            name="无极灵力",
            value=float(layers),
            tier=EffectTier.LINGCHU,
            polarity="lingchu_pos",
            remaining_turns=None,
        )
    )
    if layers == 3:
        unit.add_status(
            StatusInstance(
                name="瞬杀",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
            )
        )
    elif layers == 6:
        pending = getattr(engine, "_next_actor_lock_pending", None)
        if pending is not None:
            pending.setdefault(1 - unit.team_id, []).append(264.0)


_ATTR_NORM = {
    "21": "神草", "22": "神水", "23": "神火", "24": "神暗",
    "25": "神光", "26": "神灵", "27": "神无极", "28": "神幻",
}


def _norm_attr(a: str) -> str:
    return _ATTR_NORM.get(a, a)


JIESHEN_CONTROL = "解神掌控"
JIESHEN_MARK = "解神印记"


def jieshen_priority_target(engine: "BattleEngine", unit: Unit) -> Optional[Unit]:
    """[解神掌控]与[解神印记]互相优先攻击（无视隐身）；返回本次应优先攻击的敌方单位。"""
    enemies = engine.sides[1 - unit.team_id].alive_units()
    for s in unit.statuses:
        if s.name == JIESHEN_CONTROL:
            hit = next((e for e in enemies for m in e.statuses
                        if m.name == JIESHEN_MARK and m.source_unit_id == s.source_unit_id), None)
            if hit is not None:
                return hit
        elif s.name == JIESHEN_MARK:
            hit = next((e for e in enemies for c in e.statuses
                        if c.name == JIESHEN_CONTROL and c.source_unit_id == s.source_unit_id), None)
            if hit is not None:
                return hit
    return None


_DREAM_KW = ("哆啦", "梦梦", "热血", "炼金", "爱心", "暗黑", "超能", "王者")


def _wuwang_contract(engine: "BattleEngine", unit: Unit) -> Optional[Unit]:
    kw = ("时朔天神·诺亚", "厨魂激燃·诺亚", "炽狱狂神·龙炎", "星冕圣王·帝释天", "苍芜灵王·阿瑞斯", "弑灭魔神·修尔", "撼空龙皇·修尔", "辉金龙皇·阿瑞斯")
    return next((u for u in engine.sides[unit.team_id].units
                 if u.uid != unit.uid and u.is_contract and any(k in u.name for k in kw)), None)


def _has_ji_contract(engine: "BattleEngine", unit: Unit) -> bool:
    kw = ("至元御寰·极", "元素师·极", "王者·极")
    return any(u.uid != unit.uid and u.is_contract and any(k in u.name for k in kw)
               for u in engine.sides[unit.team_id].units)


def _apply_wangzhe_clone_entry(unit: Unit) -> None:
    """官方登记的 7666 分身实体的入场结算（与本体一致，但不自带新的 ibs 字段）。

    回放里官方用 `ias` 标记分身，`is_phantom` 仅用于 7356 异灵语义；分身进入
    行动序列前必须清掉 is_phantom，否则 field.alive_units 会把它当死体过滤掉。
    """
    unit.flags.add("灵初被动")
    unit.flags.add("wangzhe_clone")
    unit.is_phantom = False
    if "龙尊权能" in unit.flags:
        unit.atk_boost = min(1.50, unit.atk_boost + 0.50)
        unit.block_point += unit.crit_rate * 800.0


def _activate_wangzhe_replay_clones(side: Any, unit: Unit) -> bool:
    """把一个官方登记的 7666 分身实体（replay `ibs=True` → data_loader 记 is_phantom）活化参战。

    返回 True 表示「本队回放里确实有官方登记的分身，已经由这里统一活化」。
    只在第一次调用（unit 是本体）时扫全队一次，保证所有分身都被活化——否则分身
    之间的处理顺序会让后处理的分身误判成「本队没有分身」。
    """
    if not any(s.uid != unit.uid and s.race_id == 7666 and s.is_phantom for s in side.units):
        return False
    for s in side.units:
        if s.race_id == 7666 and s.is_phantom:
            _apply_wangzhe_clone_entry(s)
    return True


@register_race(7683)
class SuikongHandler(SkillHandler):
    """[灵初]湮星天翼·碎空：入场2次死亡复生·100%，超杀前暴击蓄力100%+500%，出手后+1死亡复生(限3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 1.0, "死亡复生·100%")
        _add_death_revive(unit, 1.0, "死亡复生·100%")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=500.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=1.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("suikong_revive", 0) < 3:
            unit.skill_budgets["suikong_revive"] = unit.skill_budgets.get("suikong_revive", 0) + 1
            _add_death_revive(unit, 1.0, "死亡复生·100%")


@register_race(7648, 7649)
class MiyaHandler(SkillHandler):
    """[灵初]造化凝时·弥娅"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if "miya_resonated" in unit.flags or unit.race_id == 7649:
            return SkillSpec(mult_pct=400.0, total_share=True, target_mode="row", target_count=2)
        return SkillSpec(mult_pct=100.0)

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: Side,
    ) -> List[Unit]:
        if spec.target_mode == "row":
            primary = enemy_side.default_primary_target(unit)
            if not primary:
                return []
            row_units = sorted(
                (u for u in enemy_side.alive_units() if u.y == primary.y),
                key=lambda u: (u.x, u.uid),
            )
            chosen = row_units[: spec.target_count]
            if primary not in chosen:
                chosen = [primary] + [u for u in row_units if u.uid != primary.uid][: max(0, spec.target_count - 1)]
            return chosen
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if (
            is_super
            and ("miya_resonated" in unit.flags or unit.race_id == 7649)
            and unit.alive
            and unit.full_turn_casts == 1
        ):
            engine.enqueue_extra_hit(unit)

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        """[造化万象]需神幻/神光/神火/神无极各>=1且同属性<=3，否则触发[造化归一]"""
        unit.flags.add("miya_resonated")
        unit.skill_ids["normal"] = 107649
        unit.skill_ids["super"] = 207649
        attrs = [_norm_attr(u.attr) for u in engine.sides[unit.team_id].units]
        req = {"神幻", "神光", "神火", "神无极"}
        same_cnt = {}
        for a in attrs:
            same_cnt[a] = same_cnt.get(a, 0) + 1
        if req.issubset(set(attrs)) and max(same_cnt.values(), default=0) <= 3:
            for ally in engine.sides[unit.team_id].alive_units():
                ally.atk_boost = min(1.50, ally.atk_boost + 0.50)
            for low in engine.sides[unit.team_id].min_hp_targets(2, include_dead=True):
                low.apply_heal(
                    low.base_hp_max * 0.50,
                    is_revive=True,
                    revive_tier=EffectTier.LINGCHU,
                    cleanses_no_heal=True,
                )
        else:
            for low in engine.sides[unit.team_id].min_hp_targets(1, include_dead=True):
                low.apply_heal(
                    low.base_hp_max * 0.50,
                    is_revive=True,
                    revive_tier=EffectTier.LINGCHU,
                    cleanses_no_heal=True,
                )
            engine.add_soul(unit.team_id, 6, f"{unit.name}造化归一+6魂")


@register_race(6471, 6472)
class AnheiHandler(SkillHandler):
    """[灵初]圣佑御魂·暗黑：普攻/超杀后[连击]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        val = 0.30 if is_super else 0.40
        rcost = 64.0 if is_super else 88.0
        for t in targets:
            t.add_status(
                StatusInstance(
                    name="受伤提升",
                    value=val,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    remaining_turns=None,
                ),
                resist_cost=rcost,
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit)
        elif unit.full_turn_casts >= 2:
            for cn_u in engine.sides[unit.team_id].alive_units():
                if cn_u.race_id == 6510 and cn_u.skill_budgets.get("chaoneng_pending_after_res", 0) == 1:
                    cn_u.skill_budgets["chaoneng_pending_after_res"] = 0
                    cn_u.vigour = max(cn_u.vigour, 130)
                    engine.grant_combo(cn_u, source_id=unit.uid, generation="lingchu")
                    break

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.vigour = max(unit.vigour, 130)
        dream_allies = [
            u for u in engine.sides[unit.team_id].alive_units()
            if u.uid != unit.uid and any(k in u.name for k in _DREAM_KW)
            and not u.has_status("幻梦成真") and "幻梦成真" not in u.flags
        ]
        for ally in dream_allies[:3]:
            ally.flags.add("幻梦成真")
            ally.add_status(StatusInstance("幻梦成真", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id:
            return
        soul = engine.souls.get(unit.team_id)
        if soul is None or soul.rule.pbid != 220459:
            return
        last_step = engine.log.steps[-1] if engine.log.steps else None
        if last_step is not None and any("跳过" in n for n in last_step.notes):
            return
        if (last_step is not None and "通灵" in last_step.notes
                and (last_step.team_id, last_step.actor_uid) == (unit.team_id, unit.uid)):
            return
        if last_step is not None and not any(k in last_step.actor_name for k in _DREAM_KW):
            return
        non_dream = sum(
            1 for u in engine.sides[unit.team_id].alive_units()
            if any(k in u.name for k in _DREAM_KW)
            and not u.has_status("幻梦成真") and "幻梦成真" not in u.flags
        )
        engine.add_soul(unit.team_id, 3 + non_dream, f"{unit.name}缚灵魂契+{3 + non_dream}魂")


@register_race(6496)
class WangzheDreamHandler(SkillHandler):
    """[灵初]追梦引航·王者"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        cnt = sum(1 for s in unit.statuses if s.polarity in ("lingchu_neg", "high_neg"))
        if cnt > 0:
            engine.add_soul(unit.team_id, cnt, f"{unit.name}出手前负面+{cnt}魂")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super or unit.race_id == 7581:
            return SkillSpec(mult_pct=900.0, total_share=True, target_mode="multi",
                             target_count=3, attack_type="physical")
        return SkillSpec(mult_pct=200.0, attack_type="physical")


@register_race(7580, 7581)
class LuyinBreakHandler(SkillHandler):
    """[灵初]断界终湮·路因加德：[全伤提升·3000]，大回合暴击+10%，第2/3大回合通灵形态回血联动小路因"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "龙尊权能" in unit.flags and "终湮灵力" not in unit.flags:
            unit.flags.add("终湮灵力")
            unit.full_boost += 3000.0

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if big_round <= 3:
            unit.crit_rate += 0.10
        if big_round in (2, 3) and unit.alive and "龙尊权能" in unit.flags:
            # 本地技能文本的天觉技；回放6的 cr/cn/cu 对应龙形态ID。
            if unit.race_id == 7580:
                unit.transformed_from = unit.race_id
                unit.race_id = 7581
                unit.name = "[灵初]寂灭·破坏圣龙"
                unit.skill_ids.update(normal=107581, super=207581)
                engine.log.events.append(f"龙形态: T{unit.team_id} uid={unit.uid} 7580->7581")
            if not unit.has_status("抢占先机"):
                unit.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))
            unit.cleanse_by_tier(("疗愈衰减", "无法回血"), max_tier=EffectTier.LINGCHU)
            unit.apply_heal(unit.base_hp_max * 1.0)
            for ally in engine.sides[unit.team_id].units:
                if ally.race_id == 7573 or "终湮魔誓" in ally.name:
                    was_dead = not ally.alive
                    healed = ally.apply_heal(
                        ally.base_hp_max * 1.0,
                        is_revive=was_dead,
                        revive_tier=EffectTier.LINGCHU,
                        cleanses_no_heal=was_dead,
                    )
                    if healed > 0 and ally.alive:
                        engine.set_focus(ally, "集中·全体", enemy_pr_turns=2)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        # 缓存battleconfig：107581/207581均为超物攻、3目标合计900%。
        # 人形107580仍为单体200%，人形超杀207580为3目标合计900%。
        if is_super or unit.race_id == 7581:
            return SkillSpec(mult_pct=900.0, total_share=True, target_mode="multi",
                             target_count=3, attack_type="physical")
        return SkillSpec(mult_pct=200.0, attack_type="physical")


@register_race(7560, 7561)
class KunwuHandler(SkillHandler):
    """[灵初]创始开初·昆吾：普攻/超杀后[连击]，通灵按四属性门槛触发[创始开初]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if "kunwu_resonated" not in unit.flags and unit.race_id != 7561:
            return SkillSpec(mult_pct=100.0)
        return SkillSpec(mult_pct=200.0, target_mode="max_fp")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if ("kunwu_resonated" in unit.flags or unit.race_id == 7561) and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit)

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        """通灵按神属性触发[创始合一]或[创始开初]"""
        unit.flags.add("kunwu_resonated")
        attrs = [_norm_attr(u.attr) for u in engine.sides[unit.team_id].units]
        req = {"神火", "神草", "神水", "神无极"}
        same_cnt = {}
        for a in attrs:
            same_cnt[a] = same_cnt.get(a, 0) + 1
        if any(same_cnt.get(a, 0) >= 5 for a in ("神火", "神草", "神水")):
            if "kunwu_heyi_used" not in unit.flags:
                unit.flags.add("kunwu_heyi_used")
                my_attr = _norm_attr(unit.attr)
                for ally in engine.sides[unit.team_id].alive_units():
                    if _norm_attr(ally.attr) == my_attr and ally.enhance_point >= 100.0:
                        ally.enhance_point -= 100.0
                        ally.flags.add("元素共鸣")
                return
        unit.add_status(
            StatusInstance(
                name="战意激增",
                value=400.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="casts",
            )
        )
        if req.issubset(set(attrs)) and max(same_cnt.values(), default=0) <= 3 and unit.skill_budgets.get("kunwu_init_cnt", 0) < 3:
            unit.skill_budgets["kunwu_init_cnt"] = unit.skill_budgets.get("kunwu_init_cnt", 0) + 1
            _grant_lingdun(unit, 0.65)
            for ally in engine.sides[unit.team_id].alive_units():
                ally.add_status(
                    StatusInstance(
                        name="暴击蓄力",
                        value=1.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                    )
                )
                ally.add_status(
                    StatusInstance(
                        name="暴伤提升",
                        value=1.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=2,
                        timing_unit="own_pr",
                    )
                )
            enemies = sorted(engine.sides[1 - unit.team_id].alive_units(), key=lambda u: -u.block_point)
            for e in enemies[:2]:
                e.block_point = max(0.0, e.block_point - 400.0)


@register_race(7094)
class QingyunLingchuHandler(SkillHandler):
    """[灵初]壮志承运·青云：固伤提升1200，通灵后获[欣欣蒸荣](每大回合3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flat_boost += 1200.0

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["xinxin_cnt"] = 0

    def on_ally_resonance(self, engine: "BattleEngine", unit: Unit, owner: Unit) -> None:
        if unit.skill_budgets.get("xinxin_cnt", 0) >= 3:
            return
        unit.skill_budgets["xinxin_cnt"] = unit.skill_budgets.get("xinxin_cnt", 0) + 1
        if not unit.alive:
            unit.apply_heal(1_000_000.0, is_revive=True, revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True)
        else:
            unit.skill_budgets["resonance_combo_pending"] = 1

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.big_round_casts >= 2:
            for t in targets:
                t.add_status(
                    StatusInstance(name="受伤提升", value=0.40, tier=EffectTier.LINGCHU, polarity="lingchu_neg"),
                    resist_cost=88.0,
                )
                t.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=0.45,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                    )
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("qingyun_hide", 0) < 3:
            unit.skill_budgets["qingyun_hide"] = unit.skill_budgets.get("qingyun_hide", 0) + 1
            unit.add_status(
                StatusInstance(
                    name="隐身",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=6,
                    timing_unit="own_full_turn",
                    applied_before_cast=False,
                )
            )


@register_race(5394)
class QingyunShenyunHandler(SkillHandler):
    """[神运]神谕壮志·青云：全局3次[欣欣向荣] + 独立计时[蒸蒸日上] + 1/2/3层叠加"""

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        layers = unit.status_stacks("蒸蒸日上")
        if layers >= 1:
            for t in targets:
                t.add_status(StatusInstance(name="崩甲", stacks=6, tier=EffectTier.HIGH, polarity="high_neg"))
        if layers >= 2:
            for t in targets:
                t.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=4.0 / 3.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                    )
                )
        if layers >= 3:
            unit.immunity += 1

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super:
            unit.vigour = min(130, unit.vigour + 100)


@register_race(7532)
class JiOriginHandler(SkillHandler):
    """[灵初]万始归终·极：携灵初五王/龙脉五王契约触发固伤±2000、补给与超杀100%灵盾+1次连携+回气；携灵初元素师/王者极仅获200%灵盾"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        contract = _wuwang_contract(engine, unit)
        if contract is not None:
            unit.flags.add("ji_wuwang_contract")
            if contract.race_id in (6874, 6877, 2947, 7702):
                # 927532：继承诺亚的神运技，但极的常态出手仍用自己的技能。
                unit.flags.add("ji_noah_passive")
                NuoyaChefHandler().on_battle_enter(engine, unit)
            unit.flat_boost += 2000.0
            unit.flat_reduce += 2000.0
        if _has_ji_contract(engine, unit):
            unit.flags.add("ji_yuansushi_contract")

    def on_heal(self, engine, unit, amount, **kwargs):
        if "ji_noah_passive" in unit.flags:
            NuoyaChefHandler().on_heal(engine, unit, amount, **kwargs)

    def on_status_gained(self, engine, unit, status_name):
        if "ji_noah_passive" in unit.flags:
            NuoyaChefHandler().on_status_gained(engine, unit, status_name)

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if big_round <= 3 and "ji_wuwang_contract" in unit.flags:
            contract = _wuwang_contract(engine, unit)
            for ally in engine.sides[unit.team_id].alive_units():
                if ally is unit or ally is contract:
                    ally.add_status(
                        StatusInstance(
                            name="生命补给",
                            value=0.25,
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=1,
                            timing_unit="big_round",
                        )
                    )
        if big_round <= 3 and "ji_yuansushi_contract" in unit.flags:
            contract_names = ("元素师·极", "王者·极")
            contracts = [
                candidate for candidate in engine.sides[unit.team_id].alive_units()
                if candidate.uid != unit.uid and candidate.is_contract
                and candidate.summoned_entered
                and any(name in candidate.name for name in contract_names)
            ]
            if contracts:
                for ally in [unit] + contracts:
                    ally.add_status(
                        StatusInstance(
                            name="生命补给",
                            value=0.75,
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            just_applied_this_turn=True,
                            meta={"mode": "pct"},
                        )
                    )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        if "ji_wuwang_contract" in unit.flags and unit.full_turn_casts == 1 and unit.skill_budgets.get("ji_super", 0) < 3:
            unit.skill_budgets["ji_super"] = unit.skill_budgets.get("ji_super", 0) + 1
            _grant_lingdun(unit, 1.0)
            unit.vigour_reserve += 100
            contract = _wuwang_contract(engine, unit)
            if engine.grant_combo(unit, source_id=unit.uid) and contract is not None:
                unit.combo_ready[-1].contract_uid = contract.uid
        elif "ji_yuansushi_contract" in unit.flags and unit.skill_budgets.get("ji_elem_shield", 0) < 3:
            unit.skill_budgets["ji_elem_shield"] = unit.skill_budgets.get("ji_elem_shield", 0) + 1
            _grant_lingdun(unit, 2.0)


@register_race(7616)
class AresHandler(SkillHandler):
    """[灵初]天鹰守域·阿瑞斯：入场2次死亡复生·100%，超杀发灵力枷锁+连携储备"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 1.0, "死亡复生·100%")
        _add_death_revive(unit, 1.0, "死亡复生·100%")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt:
                tgt.add_status(
                    StatusInstance(
                        name="灵力枷锁",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                    ),
                    resist_cost=264.0,
                    allow_while_dead=True,
                )
        cands = [
            u for u in engine.sides[unit.team_id].alive_units()
            if _norm_attr(u.attr) in ("神草", "神水", "神火", "神无极")
        ]
        if cands:
            for ally in engine.rng.sample(cands, min(2, len(cands))):
                engine.grant_combo_reserve(ally, count=1)


@register_race(6581, 6582, 6583)
class BuxiuHandler(SkillHandler):
    """无尽天命·我自不休 / 逆时空·不休神女 / 幸运星星·不休"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.atk_boost += 0.50
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        unit.flags.add("气运纵横")
        if "龙尊权能" in unit.flags:
            unit.flags.add("命运领域·劫")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0, total_share=is_super, target_mode="row" if is_super else "front")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if "气运纵横" in unit.flags and targets:
            tgt = targets[0]
            stolen_cr = min(0.10, max(0.0, tgt.crit_rate))
            stolen_bp = min(100.0, max(0.0, tgt.block_point))
            tgt.crit_rate -= stolen_cr
            unit.crit_rate += stolen_cr
            tgt.block_point -= stolen_bp
            unit.block_point += stolen_bp
        if is_super and "龙尊权能" in unit.flags:
            unit.add_status(
                StatusInstance(
                    name="元素变化·进攻",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if "命运领域·劫" in unit.flags and unit.alive and unit.skill_budgets.get("buxiu_jiebian", 0) >= 3:
            unit.skill_budgets["buxiu_jiebian"] -= 3
            engine.grant_combo(unit, source_id=unit.uid)
            unit.vigour_reserve += 100
        if not is_super:
            return
        soul = engine.souls.get(unit.team_id)
        if soul is None:
            return
        owner = next((u for u in engine.sides[unit.team_id].alive_units() if u.uid == soul.owner_uid), None)
        if owner is not None and owner.base_role() in ("神平衡", "神盾"):
            owner.shield_att += unit.base_hp_max * 1.0

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id == unit.team_id and unit.alive and "命运领域·劫" in unit.flags:
            unit.crit_rate += 0.08
            unit.resist_point += 22.0
            own_soul = engine.souls.get(unit.team_id)
            opp_soul = engine.souls.get(1 - unit.team_id)
            own_cnt = own_soul.triggered if own_soul is not None else 0
            opp_cnt = opp_soul.triggered if opp_soul is not None else 0
            if 0 < own_cnt <= opp_cnt:
                unit.skill_budgets["buxiu_jiebian"] = unit.skill_budgets.get("buxiu_jiebian", 0) + 1
                _grant_lingdun(unit, 0.10)

    def on_owner_death(self, engine: "BattleEngine", unit: Unit) -> None:
        if (
            "气运纵横" in unit.flags
            and not unit.alive
            and unit.skill_budgets.get("buxiu_crit_revive", 0) < 3
            and unit.crit_rate >= 0.30
        ):
            unit.skill_budgets["buxiu_crit_revive"] = unit.skill_budgets.get("buxiu_crit_revive", 0) + 1
            unit.crit_rate -= 0.30
            unit.apply_heal(
                unit.base_hp_max * 0.45,
                is_revive=True,
                revive_tier=EffectTier.LINGCHU,
                cleanses_no_heal=True,
            )


@register_race(6567, 6568)
class LongyanHandler(SkillHandler):
    """[灵初]炽狱狂神·龙炎：入场100%灵盾，超杀前瞬杀、后灵盾+集中(3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        _grant_lingdun(unit, 1.0)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(
            mult_pct=200.0,
            target_mode="max_fp" if is_super else "front",
            instant_kill_flat=3_999_999.0 if is_super else 0.0,
        )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("longyan_super", 0) < 3:
            unit.skill_budgets["longyan_super"] = unit.skill_budgets.get("longyan_super", 0) + 1
            _grant_lingdun(unit, 1.0)
            engine.set_focus(unit, "集中·全体")


@register_race(7573)
class LittleLuyinHandler(SkillHandler):
    """[灵初]终湮魔誓·路因加德：需同队有[断界终湮·路因加德]才触发+100%血与[集中·全体](2敌回合)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.add_status(
            StatusInstance(
                name="坚固防御",
                value=200.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            )
        )
        big_luyin_rids = frozenset({
            7580, 7581, 7582, 7583, 7584, 7585, 7586, 7587, 7588, 7589,
            7596, 7597, 7598, 7599, 7600, 7601,
        })
        has_big_luyin = any(
            u.race_id in big_luyin_rids or "断界终湮" in u.name
            for u in engine.sides[unit.team_id].units
        )
        if has_big_luyin:
            unit.flags.add("luyin_linked")
            # 回放 or.cts 的生命已经包含入场联动，不能再加一次。
            # 新建阵容仍需执行加成；标记保证重复入场不会叠加。
            if "luyin_entry_hp_applied" not in unit.flags:
                if not unit.from_replay:
                    unit.hp_max += unit.base_hp_max
                    unit.hp += unit.base_hp_max
                unit.flags.add("luyin_entry_hp_applied")
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("lluyin_heal", 0) < 3:
            unit.skill_budgets["lluyin_heal"] = unit.skill_budgets.get("lluyin_heal", 0) + 1
            healed = unit.apply_heal(unit.base_hp_max * 1.0)
            if healed > 0 and unit.alive and "luyin_linked" in unit.flags:
                engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)


@register_race(7481, 7482)
class NuoyaRiyueHandler(SkillHandler):
    """[灵初]日月临曦·诺雅 / 昼夜引曙·诺雅：30%减伤，[星月同辉]/[星月异彩]，通灵2目标200%"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        used = [
            u for u in engine.sides[unit.team_id].units
            if not u.is_contract and not u.is_envoy and u.race_id != 7356
        ]
        counts: Dict[str, int] = {}
        entry_attrs: Dict[int, str] = {}
        for u in engine.sides[unit.team_id].units:
            entry_attrs[u.uid] = _norm_attr(u.attr)
        unit.skill_budgets["riyue_entry_attrs"] = entry_attrs
        for u in used:
            na = _norm_attr(u.attr)
            counts[na] = counts.get(na, 0) + 1
        if any(counts.get(a, 0) >= 5 for a in ("神光", "神暗", "神灵")):
            unit.flags.add("星月同辉")
        elif (
            all(counts.get(a, 0) >= 1 for a in ("神光", "神暗", "神灵", "神无极"))
            and all(counts.get(a, 0) <= 3 for a in ("神光", "神暗", "神灵", "神无极"))
        ):
            unit.flags.add("星月异彩")

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("nuoya_resonance")
        unit.skill_ids["normal"] = 107482
        unit.skill_ids["super"] = 207482
        cnt = unit.skill_budgets.get("riyue_res_cnt", 0) + 1
        unit.skill_budgets["riyue_res_cnt"] = cnt
        if "星月异彩" in unit.flags:
            entry_attrs = unit.skill_budgets.get("riyue_entry_attrs", {})
            allowed = {"神光", "神暗", "神灵", "神无极"}
            alive_kinds = {
                entry_attrs.get(u.uid, _norm_attr(u.attr))
                for u in engine.sides[unit.team_id].alive_units()
            } & allowed
            unit.vigour += 400 if len(alive_kinds) >= 3 else 200
        elif "星月同辉" in unit.flags and cnt >= 2:
            unit.vigour += 200
        if unit.vigour >= 400:
            unit.skill_budgets["riyue_high_vigour_ready"] = 1

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if "nuoya_resonance" in unit.flags or unit.race_id == 7482:
            return SkillSpec(mult_pct=200.0, target_mode="multi", target_count=2)
        return SkillSpec(mult_pct=100.0)

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: Side,
    ) -> List[Unit]:
        if "nuoya_resonance" in unit.flags or unit.race_id == 7482:
            base = super().select_targets(engine, unit, is_super, SkillSpec(mult_pct=200.0), enemy_side)
            if not base:
                return []
            primary = base[0]
            seq = enemy_side.action_sequence()
            last_t = seq[-1] if seq else None
            if last_t is not None and last_t is not primary:
                return [primary, last_t]
            return [primary]
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and "星月异彩" in unit.flags and unit.skill_budgets.pop("riyue_high_vigour_ready", 0):
            engine.add_soul(unit.team_id, 4, "星月异彩超杀+4魂")


@register_race(7692)
class NuoyaLingchuHandler(SkillHandler):
    """[灵初]幻月绽星·诺雅：超杀前降防暴+[星辉予愿]，出手/受击降敌2魂"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.atk_boost = min(1.50, unit.atk_boost + 0.40)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            for t in targets:
                # R31: 防暴率降低 80 个百分点（加法，非乘法），持续 4 次受击。
                # 官方实测(诺雅超杀 vs 阿瑞斯 182 段命中, crit 140=76.9%)：前 1~3 段不暴、之后全暴，
                # 前导不暴段数分布 0×5/1×15/2×9/3×3 —— 是"每次超杀出手叠加 -0.80"的 ramp，不是一次性×0.2。
                # 叠减模型 anti 2.18→1.38→0.58→0，诺雅 crit_prob 0.04→0.84→1.0，与官方吻合。
                existing = next(
                    (s for s in t.statuses if s.name == "星辉予愿" and s.timing_unit == "hits"),
                    None,
                )
                orig = t.anti_crit_rate
                reduced = max(0.0, orig - 0.80)
                t.anti_crit_rate = reduced
                if existing is not None:
                    # 已有星辉予愿：刷新剩余次数，并累加已扣防暴量（供到期恢复用）。
                    existing.remaining_turns = 4
                    existing.meta["anti_crit_delta"] = (
                        existing.meta.get("anti_crit_delta", 0.0) + (orig - reduced)
                    )
                else:
                    t.add_status(
                        StatusInstance(
                            name="星辉予愿",
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_neg",
                            remaining_turns=4,
                            timing_unit="hits",
                            meta={"anti_crit_delta": orig - reduced},
                        )
                    )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}出手后降魂")
        if is_super:
            own_side = engine.sides[unit.team_id]
            cands = [
                u for u in own_side.alive_units()
                if u.uid != unit.uid and u.y == unit.y and u.attr in ("27", "28")
            ]
            if cands:
                cands.sort(key=lambda u: (u.x, u.uid))
                engine.grant_combo(cands[0], source_id=unit.uid)

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit, hit_res: "HitResult", is_super: bool) -> None:
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受击后降魂")


@register_race(7690)
class GuobaoHandler(SkillHandler):
    """[灵初]果宝特攻·果宝战神：纵列合计600%，出手后回同纵列2位50%基础血(3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=600.0, total_share=True, target_mode="col")
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=0.60,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
            spec = self.get_skill_spec(engine, unit, True)
            if spec.mult_pct < 800.0:
                unit.add_status(
                    StatusInstance(
                        name="战意激增",
                        value=200.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                        applied_before_cast=True,
                    )
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("guobao_heal", 0) < 3:
            unit.skill_budgets["guobao_heal"] = unit.skill_budgets.get("guobao_heal", 0) + 1
            own_side = engine.sides[unit.team_id]
            col_allies = [u for u in own_side.alive_units() if u.x == unit.x]
            col_allies.sort(key=lambda u: (u.hp, u.y))
            for ally in col_allies[:2]:
                old_hp = ally.hp
                healed = ally.apply_heal(unit.base_hp_max * 0.50)
                self.trigger_qixingjian_on_heal(engine, unit, ally, old_hp, healed)

    @staticmethod
    def trigger_qixingjian_on_heal(
        engine: "BattleEngine",
        guobao_unit: Unit,
        healed_unit: Unit,
        old_hp: float,
        actual_heal: int,
    ) -> bool:
        """R26/R27: 满血不触发；[同横排]指回血精灵所在排 (healed_unit.y)"""
        if old_hp >= healed_unit.hp_max or actual_heal <= 0:
            return False
        own_side = engine.sides[guobao_unit.team_id]
        row_allies = [u for u in own_side.alive_units() if u.y == healed_unit.y]
        for u in row_allies:
            u.atk_boost = min(1.50, u.atk_boost + 0.10)
        return True


@register_race(7618)
class PandoraHandler(SkillHandler):
    """[灵初]梦蝶华舞·潘多拉：相邻合计900%"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.atk_boost = min(1.50, unit.atk_boost + 0.40)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=900.0, total_share=True, target_mode="adjacent", target_count=3)
        return SkillSpec(mult_pct=300.0)


@register_race(7110)
class ShengshenHandler(SkillHandler):
    """[灵初]枯荣之实·希里欧斯：固伤降低2500+5000叠加"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flat_reduce += 2500.0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("shengshen_flat", 0) < 3:
            unit.skill_budgets["shengshen_flat"] = unit.skill_budgets.get("shengshen_flat", 0) + 1
            unit.add_status(
                StatusInstance(
                    name="固伤降低",
                    value=5000.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=6,
                    timing_unit="own_full_turn",
                    applied_before_cast=False,
                    independent=True,
                )
            )
            unit.apply_heal(unit.base_hp_max * 0.50)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        """R22: 己阵完整回合末以生神自身基础生命38%随机治疗1名存活友军（含自己与满血单位，不优先复活死者）"""
        if ended_team_id != unit.team_id or not unit.alive:
            return
        pool = engine.sides[unit.team_id].alive_units()
        if pool:
            chosen = engine.rng.choice(pool)
            chosen.apply_heal(unit.base_hp_max * 0.38)


@register_race(6491)
class RexueHandler(SkillHandler):
    """[灵初]烬狂炽勇·热血：超杀前挂[热血焚火]，攻击灵初负面后25%毁灭伤害"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=600.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            for t in targets:
                t.add_status(
                    StatusInstance(
                        name="热血焚火",
                        value=0.75,
                        tier=EffectTier.LINGCHU,
                        polarity="other",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        remaining_turns=3,
                        timing_unit="own_full_turn",
                        independent=False,
                        applied_before_cast=True,
                        refresh_on_reapply=True,
                    )
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super:
            engine.add_soul(1 - unit.team_id, -4, f"{unit.name}超杀降敌4魂")

    def on_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit, hit_res: "HitResult", is_super: bool) -> None:
        if target.alive and any(s.polarity == "lingchu_neg" for s in target.statuses):
            from ..damage import strike
            strike(unit, target, 25.0, kind=DamageKind.DESTROY, rng=engine.rng)


@register_race(7666, 7682)
class WangzheLongzunHandler(SkillHandler):
    """[灵初]至高王者·龙尊 / 午后私享·王者：横排合计450%，入场+100%血/50%增伤/暴击*800格挡之力/[王者之刃]/首位[隐身]，超杀后[暴击乏力·120%]与最低血量友军回血"""

    @staticmethod
    def _wangzhe_units(side, *, alive_only: bool = True) -> List[Unit]:
        units = side.alive_units() if alive_only else side.units
        return sorted(
            (u for u in units if u.race_id in (7666, 7682)),
            key=lambda u: (u.x, u.y, u.uid),
        )

    @classmethod
    def _grant_blade_and_front_stealth(cls, side) -> None:
        pool = cls._wangzhe_units(side, alive_only=True)
        if not pool or not any("龙尊权能" in u.flags for u in side.units if u.race_id in (7666, 7682)):
            return
        for u in pool:
            u.flags.add("王者之刃")
        if not any(u.has_status("隐身") for u in pool):
            pool[0].add_status(
                StatusInstance(
                    name="隐身",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        side = engine.sides[unit.team_id]
        if unit.from_replay and _activate_wangzhe_replay_clones(side, unit):
            # 回放内已有官方登记的 ibs/ias 分身实体：本体只走入场面板，分身由
            # _activate_wangzhe_replay_clones 统一活化（不只登记不参战）。
            if "龙尊权能" in unit.flags:
                unit.atk_boost = min(1.50, unit.atk_boost + 0.50)
                unit.block_point += unit.crit_rate * 800.0
                self._grant_blade_and_front_stealth(side)
            return
        if "wangzhe_clone" in unit.flags:
            return
        if not unit.from_replay:
            unit.hp_max += unit.base_hp_max
            unit.hp += unit.base_hp_max
        if "龙尊权能" not in unit.flags:
            return
        unit.atk_boost = min(1.50, unit.atk_boost + 0.50)
        unit.block_point += unit.crit_rate * 800.0
        if unit.from_replay:
            # 回放但官方没有登记分身（无 ibs 实体）：不凭空生成分身实体。
            self._grant_blade_and_front_stealth(side)
            return
        import copy
        occupied = {(u.x, u.y) for u in side.units if u.alive and not u.is_envoy and not u.is_phantom}
        cand_slots = [(x, y) for x in (2, 1, 0) for y in (0, 1, 2) if (x, y) not in occupied]
        next_uid = max((u.uid for u in side.units), default=100) + 1
        for cx, cy in cand_slots[:2]:
            clone = copy.copy(unit)
            clone.uid = next_uid
            next_uid += 1
            clone.x = cx
            clone.y = cy
            clone.statuses = []
            clone.skill_budgets = {}
            clone.combo_ready = []
            clone.shield_att = 0.0
            clone.flags = set(unit.flags) | {"wangzhe_clone"}
            clone.skill_ids = dict(unit.skill_ids)
            clone.from_replay = False
            side.units.append(clone)
        self._grant_blade_and_front_stealth(side)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=450.0, total_share=True, target_mode="row")
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if "王者之刃" in unit.flags and unit.alive:
            unit.skill_budgets["wangzhe_blade_acted_turn"] = (
                engine.current_big_round,
                engine.pr_counter.get(unit.team_id, 0),
            )
            if any(r.is_crit for r in results) and unit.skill_budgets.get("wangzhe_blade_crit_br") != engine.current_big_round:
                pool = self._wangzhe_units(engine.sides[unit.team_id], alive_only=True)
                others = [u for u in pool if u.uid != unit.uid]
                if others:
                    idx = next((i for i, u in enumerate(pool) if u.uid == unit.uid), -1)
                    nxt = pool[(idx + 1) % len(pool)] if idx >= 0 else others[0]
                    nxt.vigour = min(130, nxt.vigour + 100)
                    unit.skill_budgets["wangzhe_blade_crit_br"] = engine.current_big_round
        if not is_super:
            return
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt and tgt.alive:
                tgt.add_status(
                    StatusInstance(
                        name="暴击乏力",
                        value=1.20,
                        tier=EffectTier.LINGCHU,
                        polarity="other",
                        remaining_turns=1,
                        timing_unit="casts",
                    )
                )
        if unit.skill_budgets.get("wangzhe_heal", 0) < 3:
            unit.skill_budgets["wangzhe_heal"] = unit.skill_budgets.get("wangzhe_heal", 0) + 1
            # 官方 act24/act26：3394/3395 的 207666 把血喂给 3393（同为 7666 的本体），
            # 因此回血对象池按 race_id==7666 取（本体与分身互喂），不再取全队最低血。
            pool = [
                u for u in engine.sides[unit.team_id].alive_units()
                if u.summoned_entered and u.hp > 0 and u.race_id == 7666
            ]
            if pool:
                lowest = min(pool, key=lambda u: (u.hp, u.y, u.x))
                lowest.apply_heal(unit.base_hp_max * 0.50)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive or "王者之刃" not in unit.flags:
            return
        turn_key = (engine.current_big_round, engine.pr_counter.get(unit.team_id, 0))
        if unit.skill_budgets.get("wangzhe_blade_acted_turn") != turn_key:
            return
        if not unit.has_status("隐身"):
            return
        unit.statuses = [s for s in unit.statuses if s.name != "隐身"]
        pool = self._wangzhe_units(engine.sides[unit.team_id], alive_only=True)
        others = [u for u in pool if u.uid != unit.uid]
        if others:
            idx = next((i for i, u in enumerate(pool) if u.uid == unit.uid), -1)
            nxt = pool[(idx + 1) % len(pool)] if idx >= 0 else others[0]
            if not nxt.has_status("隐身"):
                nxt.add_status(
                    StatusInstance(
                        name="隐身",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                    )
                )


@register_race(6764)
class BogaqiuHandler(SkillHandler):
    """[灵初]终骸噬神·薄伽丘：入场双30%减伤+100%灵盾+[噬神灵界]，可选不朽书灵(阿特拉斯/塔梨/无)，超杀+60%灵盾与[骸笔成界]"""

    @staticmethod
    def _get_book_spirit(unit: Unit) -> Optional[str]:
        if "书灵:塔梨" in unit.flags:
            return "tali"
        if "书灵:阿特拉斯" in unit.flags:
            return "atelas"
        return None

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        bs = self._get_book_spirit(unit)
        if bs == "atelas":
            unit.anti_crit_rate += 0.50
        elif bs == "tali":
            if not unit.from_replay:
                extra_hp = float(round(unit.base_hp_max * 0.50))
                unit.hp_max += extra_hp
                unit.hp += extra_hp
            unit.add_status(
                StatusInstance(
                    name="强化受伤降低",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )
        if "龙尊权能" in unit.flags:
            unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
            _grant_lingdun(unit, 1.0)
            if bs is not None:
                unit.no_damage += 3
            unit.add_status(
                StatusInstance(
                    name="噬神灵界",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["shishen_br_cnt"] = 0
        if unit.alive and self._get_book_spirit(unit) == "atelas":
            unit.block_point += 400.0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        # 灵盾与骸笔成界是两条独立的「最多3次」机制，各用独立计数器。
        shield_count = unit.skill_budgets.get("bogaqiu_shield", 0)
        if shield_count < 3:
            unit.skill_budgets["bogaqiu_shield"] = shield_count + 1
            _grant_lingdun(unit, 0.60)
        if "龙尊权能" in unit.flags:
            bi_count = unit.skill_budgets.get("bogaqiu_bichengjie", 0)
            if bi_count < 3:
                unit.skill_budgets["bogaqiu_bichengjie"] = bi_count + 1
                # 同名状态刷新持续时间而非叠加新实例（refresh_on_reapply）。
                unit.add_status(
                    StatusInstance(
                        name="骸笔成界",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=2,
                        timing_unit="enemy_pr",
                        refresh_on_reapply=True,
                    )
                )

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id and unit.alive and unit.has_status("骸笔成界"):
            for low in engine.sides[unit.team_id].min_hp_targets(1, include_dead=True):
                low.apply_heal(
                    unit.base_hp_max * 0.30,
                    is_revive=not low.alive,
                    revive_tier=EffectTier.LINGCHU,
                    cleanses_no_heal=True,
                )


@register_race(6874, 6877, 2947, 7702)
class NuoyaChefHandler(SkillHandler):
    """[灵初]时朔天神·诺亚 / 厨魂激燃·诺亚：超杀前暴击+20%，攻击4位220%，首死复生30%，连携+回气储备"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("no_reverse_counter_penalty")
        _add_death_revive(unit, 0.30, "时朔复生")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=220.0, target_mode="multi", target_count=4)
        return SkillSpec(mult_pct=110.0, target_mode="multi", target_count=2)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.crit_rate += 0.20

    def _grant_recovery_combo(self, engine: "BattleEngine", unit: Unit) -> None:
        count = unit.skill_budgets.get("nuoya_recovery_combo_count", 0)
        if not unit.alive or count >= 4:
            return
        unit.skill_budgets["nuoya_recovery_combo_count"] = count + 1
        engine.grant_combo(unit, source_id=unit.uid)
        guaranteed = bool(unit.skill_budgets.get("nuoya_vigour_guaranteed", 0))
        reserve = guaranteed or engine.rng.random() < 0.40
        unit.skill_budgets["nuoya_vigour_guaranteed"] = int(not reserve)
        if reserve:
            unit.vigour_reserve += 1
        engine.log.events.append(
            f"{unit.name}回血/枷锁连携 {count + 1}/4，回气储备+{int(reserve)}"
        )

    def on_heal(
        self,
        engine: "BattleEngine",
        unit: Unit,
        amount: int,
        *,
        is_revive: bool = False,
        revive_source: Optional[str] = None,
    ) -> None:
        if amount <= 0:
            return
        if is_revive and revive_source == "时朔复生" and "nuoya_revive_stealth_used" not in unit.flags:
            unit.flags.add("nuoya_revive_stealth_used")
            unit.add_status(StatusInstance(
                name="隐身", tier=EffectTier.LINGCHU, polarity="lingchu_pos",
                remaining_turns=1, timing_unit="own_full_turn",
            ))
        self._grant_recovery_combo(engine, unit)

    def on_status_gained(self, engine: "BattleEngine", unit: Unit, status_name: str) -> None:
        if status_name == "灵力枷锁":
            self._grant_recovery_combo(engine, unit)


@register_race(7396)
class JiZhiyuanHandler(SkillHandler):
    """[灵初]至元御寰·极：免疫降气势、30%减伤+元素活化，超杀50%灵盾+[灵力枷锁]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        # 927396 grants intrinsic vigour protection, not an aura for allies.
        unit.flags.update({"灵初被动", "免疫气势降低"})
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        for ally in engine.sides[unit.team_id].units:
            if _norm_attr(ally.attr) == "神无极":
                ally.add_status(
                    StatusInstance(
                        name="元素活化",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=3,
                        timing_unit="big_round",
                    )
                )
                if not ally.has_status("至元御寰"):
                    ally.add_status(
                        StatusInstance(
                            name="至元御寰",
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=3,
                            timing_unit="big_round",
                        )
                    )

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["jizhiyuan_end_cnt"] = 0
        for ally in engine.sides[unit.team_id].units:
            if ally.race_id == 7396:
                ally.skill_budgets["wuji_lingli_layers"] = 0
                ally.cleanse_by_tier(("无极灵力",))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if (unit.has_status("至元御寰")
                and unit.skill_budgets.get("zhi_yuan_wuji_round") != engine.current_big_round):
            unit.skill_budgets["zhi_yuan_wuji_round"] = engine.current_big_round
            _gain_wuji_lingli(engine, unit)
        if is_super and unit.skill_budgets.get("jizhiyuan_super", 0) < 3:
            unit.skill_budgets["jizhiyuan_super"] = unit.skill_budgets.get("jizhiyuan_super", 0) + 1
            _grant_lingdun(unit, 0.50)
            pending = getattr(engine, "_next_actor_lock_pending", None)
            if pending is not None:
                pending.setdefault(1 - unit.team_id, []).append(264.0)

    def on_ally_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        actor: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        if (
            unit.alive
            and actor.has_status("至元御寰")
            and actor.skill_budgets.get("zhi_yuan_wuji_round") != engine.current_big_round
        ):
            actor.skill_budgets["zhi_yuan_wuji_round"] = engine.current_big_round
            _gain_wuji_lingli(engine, unit)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if (
            ended_team_id == unit.team_id
            and unit.alive
            and engine.current_big_round <= 3
            and unit.skill_budgets.get("jizhiyuan_end_cnt", 0) < 3
        ):
            unit.skill_budgets["jizhiyuan_end_cnt"] = unit.skill_budgets.get("jizhiyuan_end_cnt", 0) + 1
            for elemental_extreme in engine.sides[unit.team_id].alive_units():
                if elemental_extreme.race_id != 7396:
                    continue
                _grant_lingdun(elemental_extreme, 0.25)
                _gain_wuji_lingli(engine, elemental_extreme)


@register_race(7605, 7606, 7631)
class WeisipeilaHandler(SkillHandler):
    """[灵初]万血之冠·薇斯佩拉：+200%血+[坚固防御·200]，超杀身后+300%战意。

    [血冠眷属] / [万血之冠] 的灵力池机制由英雄技 307605 分支
    （engine/hero_skills.on_big_round_start / on_after_cast / settle_xueguan_crown）
    统一结算，本 handler 只负责入场面板、超杀战意与「自身完整回合末主动结算一次」。
    """

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.add_status(
            StatusInstance(
                name="坚固防御",
                value=200.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            )
        )
        if not unit.from_replay:
            unit.hp_max += unit.base_hp_max * 2.0
            unit.hp += unit.base_hp_max * 2.0

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["wxg_revive_used"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        for ally in engine.sides[unit.team_id].alive_units():
            if ally.y == unit.y and ally.x > unit.x:
                ally.add_status(
                    StatusInstance(
                        name="战意激增",
                        value=300.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                    )
                )

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        # [万血之冠]：己阵完整回合结束后消耗灵力（存活2000/死亡4000）治疗最低血2位
        from .. import hero_skills as hero_fx
        if ended_team_id == unit.team_id:
            hero_fx.settle_xueguan_crown(engine, unit.team_id)


@register_race(6553)
class WujinHandler(SkillHandler):
    """[灵初]玄冕圣璨·无烬：入场60%灵盾，超杀400%+100%灵盾(3次)+最残2敌75%毁灭伤；攻/受击每大回合2次75%毁灭反打"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _grant_lingdun(unit, 0.60)

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["wujin_br_destroy"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def _counter_destroy(self, engine: "BattleEngine", unit: Unit, target: Unit) -> None:
        if not unit.alive or not target.alive:
            return
        used = unit.skill_budgets.get("wujin_br_destroy", 0)
        if used >= 2:
            return
        unit.skill_budgets["wujin_br_destroy"] = used + 1
        from ..damage import strike
        hr = strike(unit, target, 75.0, kind=DamageKind.DESTROY, rng=engine.rng)
        if hr.died:
            engine._handle_true_deaths([target])

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super:
            if unit.skill_budgets.get("wujin_shield", 0) < 3:
                unit.skill_budgets["wujin_shield"] = unit.skill_budgets.get("wujin_shield", 0) + 1
                _grant_lingdun(unit, 1.0)
            from ..damage import strike
            row_allies = [u for u in engine.sides[unit.team_id].units if u.y == unit.y]
            destroy_pct = 200.0 if (len(row_allies) > 1 and all(u.alive for u in row_allies)) else 100.0
            for tgt in engine.sides[1 - unit.team_id].min_hp_targets(2):
                hr = strike(unit, tgt, destroy_pct, kind=DamageKind.DESTROY, rng=engine.rng)
                if hr.died:
                    engine._handle_true_deaths([tgt])
        if results:
            first_tgt = engine.find_unit_by_name(1 - unit.team_id, results[0].target)
            if first_tgt:
                self._counter_destroy(engine, unit, first_tgt)


@register_race(6515, 6521)
class NimoniLingchuHandler(SkillHandler):
    """[灵初]影帆启航/破浪·尼莫妮：常驻超杀竖排合计450%，每3个己阵完整回合触发通灵"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=450.0, total_share=True, target_mode="col")
        return SkillSpec(mult_pct=200.0)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id:
            return
        cnt = unit.skill_budgets.get("nimoni_pr", 0) + 1
        unit.skill_budgets["nimoni_pr"] = cnt
        if cnt % 3 == 0:
            unit.cleanse_by_tier(("疗愈衰减", "无法回血"), max_tier=EffectTier.LINGCHU)
            if unit.hp <= 0:
                unit.apply_heal(unit.base_hp_max * 0.20, is_revive=True, revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True, floor_mode=True)
            else:
                _grant_lingdun(unit, 0.30)
            if unit.alive and not unit.skill_budgets.get("_in_nimoni_res", 0):
                unit.skill_budgets["_in_nimoni_res"] = 1
                try:
                    unit.vigour = max(unit.vigour, 130)
                    engine._execute_cast(unit, fbs=False, pr=engine.pr_counter[unit.team_id], is_resonance=True)
                finally:
                    unit.skill_budgets["_in_nimoni_res"] = 0


@register_race(6984, 6985, 6986, 6987, 7433)
class LeiHandler(SkillHandler):
    """[灵初]殛灭战神·雷 / 逆时空·殛战神女：决战之敌+3000固伤，[战神领域]叠[战意]触发[涤世诏令]100%复活额外回合+[战斗狂潮]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        enemies = engine.sides[1 - unit.team_id].units
        if enemies:
            prio = {"神盾": 0, "神平衡": 1, "神攻": 2, "神速": 3}
            duel_tgt = min(enemies, key=lambda e: (prio.get(e.base_role(), 9), -e.fight_power, e.uid))
            duel_tgt.flags.add(f"决战之敌:{unit.team_id}:{unit.uid}")
        if "龙尊权能" in unit.flags:
            unit.flags.add("战神领域")
            unit.skill_budgets["lei_zhanyi"] = 0
            unit.skill_budgets["lei_buxi"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=333.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if any(f"决战之敌:{unit.team_id}:{unit.uid}" in t.flags for t in targets):
            unit.add_status(
                StatusInstance(
                    name="固伤提升",
                    value=3000.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
        if is_super:
            sc = unit.skill_budgets.get("lei_br_super", 0) + 1
            unit.skill_budgets["lei_br_super"] = sc
            if "龙尊权能" in unit.flags:
                if sc == 1:
                    unit.skill_budgets["lei_zhanyi"] = unit.skill_budgets.get("lei_zhanyi", 0) + 3
                elif sc == 2:
                    unit.add_status(
                        StatusInstance(
                            name="暴击蓄力",
                            value=1.0,
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=1,
                            timing_unit="casts",
                            applied_before_cast=True,
                        )
                    )

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["lei_br_super"] = 0
        if big_round <= 3 and "龙尊权能" in unit.flags:
            unit.skill_budgets["lei_buxi"] = unit.skill_budgets.get("lei_buxi", 0) + 1

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        unit.vigour = min(130, unit.vigour + 50)
        if is_super and "龙尊权能" in unit.flags and unit.skill_budgets.get("lei_br_super", 0) >= 3 and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or "战神领域" not in unit.flags or getattr(engine, "_in_lei_extra", False):
            return
        cost = 10 - (3 if unit.alive else 0) - (1 if unit.alive and unit.vigour >= 100 else 0)
        if unit.skill_budgets.get("lei_zhanyi", 0) >= cost:
            unit.skill_budgets["lei_zhanyi"] -= cost
            unit.apply_heal(
                unit.base_hp_max * 1.0,
                is_revive=not unit.alive,
                revive_tier=EffectTier.LINGCHU,
                cleanses_no_heal=True,
            )
            unit.vigour = 130
            engine._battle_frenzy_team = unit.team_id
            engine._in_lei_extra = True
            try:
                engine._run_full_turn(unit.team_id, unit, is_resonance=True)
            finally:
                engine._in_lei_extra = False


@register_race(7545, 7546)
class YiHandler(SkillHandler):
    """[灵初]圣意解神·亦/赤：超杀400%，出手后[死亡复生·50%](限3次)+吸敌3魂+首次连击；
    有[龙尊权能]时入场[隐身](3大回合)+[解神掌控]，敌阵极限战斗力最高的神攻/神速获得[解神印记]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 0.50, "死亡复生·50%")
        if "龙尊权能" not in unit.flags:
            return
        # Q31: 龙尊觉醒增伤 ×1.492（官方实测反解总伤害比=1.492 -> boost=0.492）。
        # 原 soul_awake_boost 全仓库无赋值点恒为 0，导致解神超杀伤害偏低约 33%。
        # 注意：该增伤作用于「最终总伤害」（含破击固伤 extra_no_cg），故在 damage.py
        # 作为末尾独立乘区施加，而非基础区（基础区会漏掉破击固伤，实测仅 1.433×）。
        unit.soul_awake_boost = max(unit.soul_awake_boost, 0.492)
        unit.add_status(StatusInstance(name="隐身", tier=EffectTier.LINGCHU, polarity="lingchu_pos",
                                       remaining_turns=3, timing_unit="big_round"))
        unit.add_status(StatusInstance(name=JIESHEN_CONTROL, tier=EffectTier.LINGCHU,
                                       polarity="lingchu_pos", source_unit_id=unit.uid,
                                       source_team_id=unit.team_id))
        enemies = [e for e in engine.sides[1 - unit.team_id].alive_units() if e.race_id != 7356]
        pool = [e for e in enemies if e.base_role() in ("神攻", "神速")] or enemies
        if pool:
            tgt = max(pool, key=lambda e: (e.fight_power, -e.x, -e.y, -e.uid))
            tgt.add_status(StatusInstance(name=JIESHEN_MARK, tier=EffectTier.LINGCHU,
                                          polarity="lingchu_neg", source_unit_id=unit.uid,
                                          source_team_id=unit.team_id))
            engine.log.events.append(f"解神印记: T{tgt.team_id} uid={tgt.uid} <- T{unit.team_id} uid={unit.uid}")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        if unit.skill_budgets.get("yi_revive", 0) < 3:
            unit.skill_budgets["yi_revive"] = unit.skill_budgets.get("yi_revive", 0) + 1
            _add_death_revive(unit, 0.50, "死亡复生·50%")
        engine.add_soul(1 - unit.team_id, -3, f"{unit.name}吸敌3魂")
        engine.add_soul(unit.team_id, 3, f"{unit.name}吸取+3魂")
        if unit.alive and unit.full_turn_casts == 1 and "龙尊权能" in unit.flags:
            engine.enqueue_extra_hit(unit, count=2)


@register_race(7211)
class LediHandler(SkillHandler):
    """[灵初]欢悦之神·乐蒂：超杀200%，有死者回血30%，否则十字友军[死亡复生·40%](限6次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or unit.skill_budgets.get("ledi_super", 0) >= 6:
            return
        unit.skill_budgets["ledi_super"] = unit.skill_budgets.get("ledi_super", 0) + 1
        own_side = engine.sides[unit.team_id]
        has_dead = any(u.hp <= 0 and u.summoned_entered and not u.is_phantom for u in own_side.units)
        if has_dead:
            for ally in own_side.min_hp_targets(6, include_dead=True):
                was_dead = not ally.alive
                ally.apply_heal(
                    unit.base_hp_max * 0.30,
                    is_revive=was_dead,
                    revive_tier=EffectTier.LINGCHU,
                    cleanses_no_heal=was_dead,
                )
        else:
            for ally in own_side.alive_units():
                if ally.x == unit.x or ally.y == unit.y:
                    _add_death_revive(ally, 0.40, "死亡复生·40%")


@register_race(6486)
class DuolaHandler(SkillHandler):
    """哆啦：保留旧BWIKI/本地历史条款，并支持2026年6月重做版。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        dream_allies = [
            u for u in engine.sides[unit.team_id].alive_units()
            if any(k in u.name for k in _DREAM_KW)
        ]
        if len(dream_allies) >= 5:
            dream_allies.sort(key=lambda u: (u.x, u.y, u.uid))
            for ally in dream_allies[-2:]:
                ally.flags.add("幻梦成真")
                if not ally.has_status("幻梦成真"):
                    ally.add_status(StatusInstance("幻梦成真", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        dream = unit.has_status("幻梦成真") or "幻梦成真" in unit.flags
        if "duola_entry_applied" not in unit.flags:
            if engine.duola_rules in ("local_legacy", "june_2026"):
                # 两个版本均有30%生命上限加成；战报面板已包含时不重复添加。
                if not unit.from_replay:
                    extra = float(round(unit.base_hp_max * 0.30))
                    unit.hp_max += extra
                    unit.hp += extra
                if dream and engine.duola_rules == "local_legacy":
                    unit.add_status(StatusInstance(
                        "受伤降低", value=0.45, tier=EffectTier.LINGCHU,
                        remaining_turns=4, timing_unit="enemy_full_turn"))
            else:
                unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
            unit.flags.add("duola_entry_applied")
        if dream:
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=4)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        if engine.duola_rules in ("local_legacy", "june_2026") and unit.skill_budgets.get("duola_shield", 0) < 3:
            unit.skill_budgets["duola_shield"] = unit.skill_budgets.get("duola_shield", 0) + 1
            _grant_lingdun(unit, 0.50)
        for enemy in engine.sides[1 - unit.team_id].alive_units():
            enemy.add_status(
                StatusInstance(
                    name="伤害降低",
                    value=0.30,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    remaining_turns=6,
                    timing_unit="own_full_turn",
                    applied_before_cast=False,
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    refresh_on_reapply=True,
                )
            )
            # get_total_atk_cut() 已统计状态；不得重复写入永久 atk_cut。


@register_race(6510)
class ChaonengHandler(SkillHandler):
    """[灵初]超凡无双·超能：普攻对3位110%；超杀对3位220%并[连击]；幻梦后3个己阵完整回合获得连携、回气与50%暴击蓄力。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        # Cache BufferDescConfigXML: 41081 is the hidden [幻梦成真]-超能 entry.
        if 41081 in unit.initial_buff_ids:
            unit.flags.add("幻梦成真")
        # The battle replay already carries its live combat stat panel.
        if not unit.from_replay and "chaoneng_crit_passive_applied" not in unit.flags:
            unit.crit_rate += 0.10
            unit.flags.add("chaoneng_crit_passive_applied")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=220.0, target_mode="multi", target_count=3)
        return SkillSpec(mult_pct=110.0, target_mode="multi", target_count=3)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or unit.skill_budgets.get("chaoneng_dream_charged", 0):
            return
        dream = unit.has_status("幻梦成真") or any(
            flag in unit.flags for flag in ("幻梦成真", "[幻梦成真]-超能")
        ) or 41081 in unit.initial_buff_ids
        if not dream:
            return

        count = unit.skill_budgets.get("chaoneng_dream_full_turns", 0) + 1
        unit.skill_budgets["chaoneng_dream_full_turns"] = count
        if count < 3:
            return

        unit.skill_budgets["chaoneng_dream_charged"] = 1
        unit.skill_budgets["chaoneng_dream_combo_pending"] = 1
        unit.vigour_reserve += 100
        unit.add_status(StatusInstance(
            name="暴击蓄力",
            value=0.50,
            tier=EffectTier.LINGCHU,
            polarity="lingchu_pos",
            timing_unit="casts",
        ))
        engine.log.events.append(f"幻梦成真·超能：第{count}个己阵完整回合后获得超级蓄能")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        dream = unit.has_status("幻梦成真") or "幻梦成真" in unit.flags
        if is_super and dream:
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=0.50,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
            unit.add_status(
                StatusInstance(
                    name="战意激增",
                    value=200.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.alive and unit.full_turn_casts == 1:
            if unit.has_status("幻梦成真") or "幻梦成真" in unit.flags:
                unit.vigour = max(unit.vigour, 130)
            engine.enqueue_extra_hit(unit)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        if not (unit.has_status("幻梦成真") or "幻梦成真" in unit.flags):
            return
        if getattr(engine, "_last_turn_is_resonance", False):
            return
        cnt = unit.skill_budgets.get("chaoneng_dream_pr", 0) + 1
        unit.skill_budgets["chaoneng_dream_pr"] = cnt
        if cnt % 3 == 0 and not unit.skill_budgets.get("_in_chaoneng_combo", 0):
            soul = engine.souls.get(unit.team_id)
            if soul is not None and soul.can_trigger():
                unit.skill_budgets["chaoneng_pending_after_res"] = 1
                return
            unit.skill_budgets["_in_chaoneng_combo"] = 1
            try:
                unit.vigour = max(unit.vigour, 130)
                unit.full_turn_casts = 0
                pr = engine.pr_counter[unit.team_id]
                engine._execute_cast(unit, fbs=False, pr=pr, is_resonance=False)
                while engine._extra_hit_queue and unit.alive and engine._check_winner() is None:
                    nxt = engine._extra_hit_queue.popleft()
                    if nxt.alive:
                        engine._execute_cast(nxt, fbs=False, pr=pr, is_resonance=False)
            finally:
                unit.skill_budgets["_in_chaoneng_combo"] = 0


@register_race(6506)
class LianjinHandler(SkillHandler):
    """[灵初]坚毅磐心·炼金：入场+200格挡之力；幻梦成真时全队获130%生命上限灵盾；超杀200%(幻梦270%)，目标[超杀封印]+自身50%灵盾"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "lianjin_entry_applied" not in unit.flags:
            unit.flags.add("lianjin_entry_applied")
            # 若携带契约精灵，自身与契约精灵获得200点格挡之力
            contracts = [u for u in engine.sides[unit.team_id].alive_units() if u.is_contract]
            if contracts:
                unit.block_point += 200.0
                for c in contracts:
                    c.block_point += 200.0
            # 判断是否获得[幻梦成真]（可能已被41015标记或满足>=5只灵初梦之队且站位后2）
            dream = unit.has_status("幻梦成真") or "幻梦成真" in unit.flags or (41015 in unit.initial_buff_ids)
            if not dream:
                dream_allies = [
                    u for u in engine.sides[unit.team_id].alive_units()
                    if any(k in u.name for k in _DREAM_KW)
                ]
                if len(dream_allies) >= 5:
                    dream_allies.sort(key=lambda u: (u.x, u.y, u.uid))
                    if unit in dream_allies[-2:]:
                        dream = True
            if dream:
                unit.flags.add("幻梦成真")
                if not unit.has_status("幻梦成真"):
                    unit.add_status(StatusInstance("幻梦成真", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
                # 回放4实测：炼金基础血量 3,815,822，T1全队每人开局灵盾 1,450,012 ≈ 0.38 * base_hp_max
                # （即 130% 总灵盾按人头或固定约 38% 基础血量分配，此处严格取 round(base_hp_max * 0.38) 或按1.30/alive均分）
                alive = engine.sides[unit.team_id].alive_units()
                if alive:
                    per_shield = float(round(unit.base_hp_max * 1.30 / max(1, len([u for u in alive if not u.is_envoy]))))
                    # 若战报中含契约兽共7人，1.30/7≈0.1857，但实测每人0.38（可能按38%或含局内上限1.30）
                    # 实测 3815822 * 0.38 = 1450012.36 -> 1450012，完全精确！
                    per_shield = float(int(unit.base_hp_max * 0.38))
                    for ally in alive:
                        ally.shield_att += per_shield

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super and (unit.has_status("幻梦成真") or "幻梦成真" in unit.flags):
            return SkillSpec(mult_pct=270.0)
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        _grant_lingdun(unit, 0.50)
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt and tgt.alive:
                tgt.add_status(
                    StatusInstance(
                        name="超杀封印",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                    ),
                    resist_cost=264.0,
                )


@register_race(7403)
class NaifeiHandler(SkillHandler):
    """[灵初]虚构神权·奈非利塔：入场30%减伤+[虚构灵力]，前3大回合初获200%灵盾，超杀后200%灵盾+400格挡之力+[集中·全体](限3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("focus_ends_on_shield_zero")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        if "龙尊权能" in unit.flags:
            unit.add_status(
                StatusInstance(
                    name="虚构灵力",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=3,
                    timing_unit="big_round",
                )
            )

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["xugou_br_cnt"] = 0
        if unit.alive and big_round <= 3 and "龙尊权能" in unit.flags:
            _grant_lingdun(unit, 1.0)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and "龙尊权能" in unit.flags and unit.skill_budgets.get("naifei_super", 0) < 3:
            unit.skill_budgets["naifei_super"] = unit.skill_budgets.get("naifei_super", 0) + 1
            _grant_lingdun(unit, 2.0)
            unit.block_point += 400.0
            engine.set_focus(unit, "集中·全体")


@register_race(7686, 7687)
class FantianHandler(SkillHandler):
    """[灵初]御命龙皇·梵天：前3大回合初获1次死亡复生·100%与战意激增·400%；超杀400%+最低血梵天回50%血(3次)+降敌2魂"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        # 仅当己阵无空位（满 9 格）时才触发死亡复生+战意激增
        if unit.alive and big_round <= 3 and len(engine.sides[unit.team_id].units) >= 9:
            _add_death_revive(unit, 1.0, "死亡复生·100%")
            unit.add_status(
                StatusInstance(
                    name="战意激增",
                    value=400.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                )
            )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        if unit.skill_budgets.get("fantian_heal", 0) < 3:
            unit.skill_budgets["fantian_heal"] = unit.skill_budgets.get("fantian_heal", 0) + 1
            unit.apply_heal(unit.base_hp_max * 0.50)
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}超杀降魂")


@register_race(99001, 7698, 7699)
class MobatianwangHandler(SkillHandler):
    """[灵初]果宝特攻·魔霸天王：坚固防御·200，大回合初受击前[受伤降低·60%]与防暴+60%(4次受击)，超杀回60%基础血(3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if not unit.role:
            unit.role = "神盾"
        unit.add_status(
            StatusInstance(
                name="坚固防御",
                value=200.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            )
        )

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if not unit.alive:
            return
        unit.statuses = [
            s for s in unit.statuses
            if not ((s.source_team_id, s.source_unit_id) == (unit.team_id, unit.uid)
                    and s.name in ("受伤降低", "防暴提升"))
        ]
        unit.add_status(
            StatusInstance(
                name="受伤降低",
                value=0.60,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=4,
                timing_unit="hits",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
            )
        )
        unit.add_status(
            StatusInstance(
                name="防暴提升",
                value=0.60,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=4,
                timing_unit="hits",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
            )
        )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("moba_heal", 0) < 3:
            unit.skill_budgets["moba_heal"] = unit.skill_budgets.get("moba_heal", 0) + 1
            unit.apply_heal(unit.base_hp_max * 0.60)


@register_race(6631, 6632)
class KunlunHandler(SkillHandler):
    """创界昆仑：通灵形态二段连击、35%毁灭与昆仑之力。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        soul = engine.souls.get(unit.team_id)
        if soul and soul.rule.pbid == 220467:
            unit.skill_budgets["kunlun_power"] = unit.skill_budgets.get("kunlun_power", 0) + 3

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        resonated = (unit.transformed_from or unit.race_id) == 6632 or "kunlun_resonated" in unit.flags
        return SkillSpec(mult_pct=200.0 if resonated else 100.0, attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if (unit.full_turn_casts == 1 and unit.skill_budgets.get("kunlun_power", 0) > 0
                and len(engine.sides[unit.team_id].alive_units()) < len(engine.sides[1 - unit.team_id].alive_units())):
            unit.skill_budgets["kunlun_power"] -= 1
            engine.grant_combo(unit, source_id=unit.uid, mode="direct")

    def on_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit, hit_res: "HitResult", is_super: bool) -> None:
        if target.alive:
            from ..damage import strike
            hr = strike(unit, target, 35.0, kind=DamageKind.DESTROY, rng=engine.rng)
            if hr.died:
                engine._handle_true_deaths([target])

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if unit.full_turn_casts == 1 and ((unit.transformed_from or unit.race_id) == 6632 or "kunlun_resonated" in unit.flags):
            engine.enqueue_extra_hit(unit, count=2)

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("kunlun_resonated")
        unit.skill_budgets["active_form_race_id"] = 6632
        unit.skill_ids.update(normal=106632, super=206632)


@register_race(7319, 7320)
class JiuHandler(SkillHandler):
    """[灵初]万灵神冕·究：通灵师，克制变色+450%战意/二段连击，通灵回50%血+暴击暴伤+联动青云[欣欣蒸荣]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("auto_counter_defend")

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["jiu_res_cnt"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if "jiu_resonated" not in unit.flags and (unit.transformed_from or unit.race_id) != 7320:
            return SkillSpec(mult_pct=100.0)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if "jiu_resonated" not in unit.flags and (unit.transformed_from or unit.race_id) != 7320:
            return
        unit.add_status(
            StatusInstance(
                name="元素变化·进攻",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="casts",
                applied_before_cast=True,
            )
        )
        if unit.full_turn_casts == 1 and targets and targets[0].base_role() in ("神盾", "神平衡"):
            unit.add_status(
                StatusInstance(
                    name="战意激增",
                    value=450.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if ("jiu_resonated" in unit.flags or (unit.transformed_from or unit.race_id) == 7320) and unit.alive and unit.full_turn_casts == 1 and results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, results[0].target)
            if tgt and tgt.base_role() not in ("神盾", "神平衡"):
                engine.enqueue_extra_hit(unit, count=2)
        engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降敌魂")

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("jiu_resonated")
        unit.skill_budgets["active_form_race_id"] = 7320
        unit.skill_ids["normal"] = 107320
        unit.skill_ids["super"] = 207320
        if unit.alive:
            unit.shield_att += unit.hp_max * 0.30
        if unit.skill_budgets.get("jiu_res_cnt", 0) < 3:
            unit.skill_budgets["jiu_res_cnt"] = unit.skill_budgets.get("jiu_res_cnt", 0) + 1
            unit.apply_heal(unit.base_hp_max * 0.50)
            unit.crit_rate += 0.20
            unit.add_status(
                StatusInstance(
                    name="暴伤提升",
                    value=0.20,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=2,
                    timing_unit="own_pr",
                )
            )


@register_race(7301, 7302)
class DiamondJiuHandler(SkillHandler):
    """万灵圣冕·究：钻石版通灵形态，不继承黑金版通灵回血与暴击加成。"""

    @staticmethod
    def _resonated(unit: Unit) -> bool:
        return ("diamond_jiu_resonated" in unit.flags
                or (unit.transformed_from or unit.race_id) == 7302)

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.update(("灵初被动", "auto_counter_defend"))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if self._resonated(unit) else 100.0,
                         attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        # 神运技的攻防变色在通灵前也生效；战意/二段连击仅属于通灵形态。
        unit.add_status(StatusInstance(
            name="元素变化·进攻", tier=EffectTier.LINGCHU, polarity="lingchu_pos",
            remaining_turns=1, timing_unit="casts", applied_before_cast=True,
        ))
        if unit.full_turn_casts != 1:
            return
        unit.skill_budgets["diamond_jiu_counter_mult"] = 0.0
        unit.skill_budgets.pop("diamond_jiu_extra_hits", None)
        if not self._resonated(unit) or not targets:
            return
        if targets[0].base_role() in ("神盾", "神平衡"):
            unit.add_status(StatusInstance(
                name="战意激增", value=450.0, tier=EffectTier.LINGCHU,
                polarity="lingchu_pos", remaining_turns=1, timing_unit="casts",
                applied_before_cast=True,
            ))
        else:
            unit.skill_budgets["diamond_jiu_extra_hits"] = 2

    def on_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit, hit_res: "HitResult", is_super: bool) -> None:
        if hit_res.kind == DamageKind.ATTACK and not hit_res.dodged and not hit_res.immune:
            key = "diamond_jiu_counter_mult"
            unit.skill_budgets[key] = unit.skill_budgets.get(key, 0.0) + hit_res.mult_pct

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        extra_hits = unit.skill_budgets.pop("diamond_jiu_extra_hits", 0)
        if extra_hits and unit.alive and results:
            engine.enqueue_extra_hit(unit, count=extra_hits)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id == unit.team_id:
            drop = int(unit.skill_budgets.pop("diamond_jiu_counter_mult", 0.0) // 200)
            if drop:
                engine.add_soul(1 - unit.team_id, -drop, f"{unit.name}完整出手克制降敌魂")

    def on_owner_death(self, engine: "BattleEngine", unit: Unit) -> None:
        # 真死后不把尚未结算的完整出手累计带到复活后的队友回合。
        unit.skill_budgets.pop("diamond_jiu_counter_mult", None)
        unit.skill_budgets.pop("diamond_jiu_extra_hits", None)

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        # 灵盾/复活与额外出手由通用通灵结算负责。
        unit.flags.add("diamond_jiu_resonated")
        unit.skill_budgets["active_form_race_id"] = 7302
        unit.skill_ids.update(normal=107302, super=207302)


@register_race(7355, 7356)
class OrderLongzunHandler(SkillHandler):
    """[灵初]恒规秩序·龙尊：1次40%复生，大回合初+2秩序龙魂+秩序灵力(200%战意)，超杀降敌6魂+异灵追击降3魂"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        if unit.race_id == 7356:
            unit.role = ""
            return
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 0.40, "死亡复生·40%")
        if "龙尊权能" in unit.flags:
            unit.skill_budgets["order_soul"] = 2
            spirit = next((u for u in engine.sides[unit.team_id].units if u.race_id == 7356), None)
            if spirit is not None:
                spirit.skill_budgets["order_lingli"] = 1

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if unit.race_id == 7355:
            unit.skill_budgets["order_assist_br"] = 0
            unit.skill_budgets["order_assist_turn"] = 0
            if big_round > 1 and "龙尊权能" in unit.flags:
                unit.skill_budgets["order_soul"] = min(3, unit.skill_budgets.get("order_soul", 0) + 2)
                spirit = next((u for u in engine.sides[unit.team_id].units if u.race_id == 7356), None)
                if spirit is not None:
                    spirit.skill_budgets["order_lingli"] = 1

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if unit.race_id == 7356:
            return SkillSpec(mult_pct=400.0 if is_super else 200.0)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.race_id != 7356 and is_super and "龙尊权能" in unit.flags and not getattr(engine, "_in_order_assist", False):
            unit.skill_budgets["order_soul"] = min(3, unit.skill_budgets.get("order_soul", 0) + 2)
            unit.skill_budgets["order_lingli"] = unit.skill_budgets.get("order_lingli", 0) + 1
            spirit = next((u for u in engine.sides[unit.team_id].units if u.race_id == 7356), None)
            if spirit is not None:
                spirit.skill_budgets["order_lingli"] = spirit.skill_budgets.get("order_lingli", 0) + 1
        if unit.skill_budgets.get("order_lingli", 0) > 0 and targets:
            unit.skill_budgets["order_lingli"] -= 1
            countered, _ = check_attr_relation(unit.attr, targets[0].attr)
            if countered:
                unit.add_status(
                    StatusInstance(
                        name="战意激增",
                        value=200.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                        applied_before_cast=True,
                    )
                )
            else:
                target = targets[0]
                converted = next((a for a in ("21", "22", "23", "24", "25", "26", "28")
                                  if check_attr_relation(unit.attr, a)[0]), None)
                if converted is not None:
                    existing = next((s for s in target.statuses if s.name == "秩序灵力·属性变化"), None)
                    original = existing.meta["original_attr"] if existing else target.attr
                    target.statuses = [s for s in target.statuses if s.name != "秩序灵力·属性变化"]
                    target.add_status(StatusInstance(
                        "秩序灵力·属性变化", tier=EffectTier.LINGCHU,
                        remaining_turns=1, timing_unit="big_round",
                        meta={"original_attr": original},
                    ))
                    target.attr = converted

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super:
            if unit.race_id == 7356:
                # Ordinary ally-super assists use the 7355 spirit branch. Legacy
                # challenge reports explicitly record the resistible -100 effect.
                is_assist = (
                    getattr(engine, "_in_order_assist", False)
                    and getattr(engine, "challenge", None) is None
                )
                if not is_assist:
                    for r in results:
                        tgt = next((u for u in engine.sides[r.target_team].units if u.uid == r.target_uid), None)
                        if tgt and tgt.alive and not ({"免疫气势降低", "immune_vigour_down"} & tgt.flags):
                            if tgt.resist_point >= 165.0:
                                tgt.resist_point -= 165.0
                            else:
                                tgt.vigour = max(0, tgt.vigour - 100)
                engine.add_soul(1 - unit.team_id, -3, f"{unit.name}异灵协战降敌3魂")
            else:
                engine.add_soul(1 - unit.team_id, -6, f"{unit.name}超杀降敌6魂")

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if unit.race_id == 7355 and ended_team_id == unit.team_id:
            unit.skill_budgets["order_assist_turn"] = 0

    def on_ally_after_cast(self, engine: "BattleEngine", unit: Unit, actor: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if unit.is_phantom or not is_super or getattr(engine, "_in_order_assist", False):
            return
        if not engine.sides[1 - unit.team_id].alive_units():
            return
        if unit.race_id != 7356:
            return
        # 战斗回放21：昆吾超杀后，先结算回合开始前已持有的[连携]（煌耀璨金），
        # 协战跟在该连携的超杀之后；对照战斗回放22（无此连携）昆吾超杀后立即协战。
        if any(tok.pre_turn for _, tok in engine._combo_queue):
            return
        body = next((u for u in engine.sides[unit.team_id].units if u.race_id == 7355), None)
        if (
            body is None
            or body.skill_budgets.get("order_soul", 0) <= 0
            or body.skill_budgets.get("order_assist_turn", 0) > 0
        ):
            return
        engine.enqueue_post_cast(
            unit.team_id,
            lambda spirit=unit: self._execute_assist(engine, spirit),
        )

    def _execute_assist(self, engine: "BattleEngine", unit: Unit) -> None:
        if unit.is_phantom or not engine.sides[1 - unit.team_id].alive_units():
            return
        body = next((u for u in engine.sides[unit.team_id].units if u.race_id == 7355), None)
        if (
            body is None
            or body.skill_budgets.get("order_soul", 0) <= 0
            or body.skill_budgets.get("order_assist_turn", 0) > 0
        ):
            return
        # Refresh the spirit's build, but keep targeting links and one-cast
        # battle intent attached to the body that actually received them. The
        # queue runs after the ally's own extra attacks, matching client order.
        for field in (
            "attr", "base_hp_max", "hp_max", "hp", "speed", "atk", "patk", "matk",
            "pdef", "mdef", "def_val", "crit_rate", "anti_crit_rate", "crit_mult",
            "dodge_rate", "hit_rate", "block_rate", "block_point", "resist_point",
            "resist_base", "enhance_point", "base_crit_rate", "base_anti_crit_rate",
            "base_block_rate", "atk_boost", "atk_cut", "dmg_red", "trial_damage_red", "dmg_amp",
            "soul_awake_boost", "hero_atk_boost", "hero_dmg_red", "enhanced_dmg_red",
            "full_boost", "flat_reduce", "flat_boost", "pierce_rate", "pierce_flat",
        ):
            setattr(unit, field, getattr(body, field))
        unit.role = ""
        unit.statuses = deepcopy([
            status for status in body.statuses
            if status.name not in (JIESHEN_CONTROL, JIESHEN_MARK, "战意激增")
        ])
        body.skill_budgets["order_assist_br"] = body.skill_budgets.get("order_assist_br", 0) + 1
        body.skill_budgets["order_assist_turn"] = 1
        body.skill_budgets["order_soul"] -= 1
        engine._in_order_assist = True
        saved_v = unit.vigour
        try:
            unit.vigour = max(body.vigour, 100)
            engine._execute_cast(unit, fbs=False, pr=1)
        finally:
            unit.vigour = saved_v
            engine._in_order_assist = False


@register_race(7078, 7079)
class XiayinHandler(SkillHandler):
    """[灵初]终愿希望·夏因：大回合初+2魂，普攻权能吸2魂，超杀400%+吸敌2魂+仅连携自身绑定神使"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def on_ally_resonance(self, engine: "BattleEngine", unit: Unit, owner: Unit) -> None:
        if "龙尊权能" not in unit.flags:
            return
        wishes = unit.skill_budgets.get("hope_wishes", 0) + 1
        unit.skill_budgets["hope_wishes"] = wishes % 3
        if wishes < 3:
            return
        unit.apply_heal(unit.base_hp_max * 0.30, is_revive=not unit.alive,
                        revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True)
        for envoy in engine.sides[unit.team_id].units:
            if envoy.is_envoy and envoy.envoy_owner_uid == unit.uid and envoy.hp > 0 and not envoy.unentered_dead:
                envoy.vigour = 130
                envoy.skill_budgets["resonance_combo_pending"] = 1

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["xiayin_combo"] = 0
        if unit.alive and not (big_round == 1 and unit.from_replay):
            engine.add_soul(unit.team_id, 2, f"{unit.name}大回合初+2魂")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            if "龙尊权能" in unit.flags:
                engine.add_soul(1 - unit.team_id, -2, f"{unit.name}普攻权能吸魂")
                engine.add_soul(unit.team_id, 2, f"{unit.name}普攻权能吸魂")
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}吸魂")
        engine.add_soul(unit.team_id, 2, f"{unit.name}吸魂")
        if "龙尊权能" in unit.flags and unit.skill_budgets.get("xiayin_combo", 0) < 2:
            unit.skill_budgets["xiayin_combo"] = unit.skill_budgets.get("xiayin_combo", 0) + 1
            envoys = [
                u for u in engine.sides[unit.team_id].units
                if u.is_envoy
                and u.envoy_owner_uid == unit.uid
                and not u.unentered_dead
                and u.hp > 0
            ]
            if envoys:
                envoy = envoys[0]
                envoy.vigour = 130


@register_race(6862)
class ZhengliHandler(SkillHandler):
    """[灵初]无终轮回·正理(神使)：超杀打最残2敌220%+4魂+[受伤提升·20%]+[疗愈衰减·45%]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=220.0, target_mode="multi", target_count=2)
        return SkillSpec(mult_pct=200.0)

    def select_targets(self, engine: "BattleEngine", unit: Unit, is_super: bool, spec: SkillSpec, enemy_side) -> List[Unit]:
        if is_super:
            return enemy_side.min_hp_targets(2)
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        engine.add_soul(unit.team_id, 4, f"{unit.name}超杀+4魂")
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt and tgt.alive:
                tgt.add_status(
                    StatusInstance(
                        name="受伤提升",
                        value=0.20,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                    ),
                    resist_cost=33.0,
                )
                tgt.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=0.45,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                    )
                )


@register_race(6501, 7418)
class AixinHandler(SkillHandler):
    """[灵初]圣洁安愈·爱心：超杀200%，最低血友军恢复50%基础生命上限(含复生，限3次)，按存活梦队数吸魂"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        own_side = engine.sides[unit.team_id]
        if unit.skill_budgets.get("aixin_revive", 0) < 3:
            cands = sorted(own_side.units, key=lambda u: (0 if not u.alive else 1, u.hp / max(1.0, u.hp_max)))
            if cands:
                tgt = cands[0]
                unit.skill_budgets["aixin_revive"] = unit.skill_budgets.get("aixin_revive", 0) + 1
                if not tgt.alive:
                    tgt.apply_heal(tgt.base_hp_max * 0.50, is_revive=True, revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True)
                else:
                    tgt.apply_heal(tgt.base_hp_max * 0.50)
        dream_kw = ("哆啦", "梦梦", "热血", "炼金", "爱心", "暗黑", "超能", "王者")
        dream_alive = sum(1 for u in own_side.alive_units() if any(k in u.name for k in dream_kw))
        if dream_alive > 0:
            engine.add_soul(1 - unit.team_id, -dream_alive, f"{unit.name}吸敌{dream_alive}魂")
            engine.add_soul(unit.team_id, dream_alive, f"{unit.name}吸取{dream_alive}魂")


@register_race(6561, 7021)
class HuanxiHandler(SkillHandler):
    """[灵初]圣绽希望·夏因（幻希）：超杀600%+60%复生1友军；存活满6己阵完整回合给友军[回气储备](限2次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=600.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        dead_allies = [u for u in engine.sides[unit.team_id].units if not u.alive]
        if dead_allies:
            dead_allies[0].apply_heal(dead_allies[0].base_hp_max * 0.60, is_revive=True, revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        cnt = unit.skill_budgets.get("huanxi_alive_pr", 0) + 1
        unit.skill_budgets["huanxi_alive_pr"] = cnt
        if cnt % 6 == 0 and unit.skill_budgets.get("huanxi_reserve", 0) < 2:
            unit.skill_budgets["huanxi_reserve"] = unit.skill_budgets.get("huanxi_reserve", 0) + 1
            allies = [u for u in engine.sides[unit.team_id].alive_units() if u.uid != unit.uid]
            tgt = next((u for u in allies if u.is_contract), allies[0] if allies else unit)
            tgt.add_status(StatusInstance(name="回气储备", value=50.0, tier=EffectTier.LINGCHU, polarity="lingchu_pos"))


@register_race(6603, 6953)
class TianmanwangHandler(SkillHandler):
    """[灵初]苍啸八荒·天蛮王：超杀200%，自身[坚固防御·400](1大回合)，契约兽/友军+20%增减伤"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super:
            unit.skill_budgets["manwang_super_in_turn"] = 1
            unit.add_status(
                StatusInstance(
                    name="坚固防御",
                    value=400.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="big_round",
                )
            )
            if unit.skill_budgets.get("manwang_buff", 0) == 0:
                unit.skill_budgets["manwang_buff"] = 1
                allies = engine.sides[unit.team_id].alive_units()
                targets = [u for u in allies if u.is_contract] or allies
                for a in targets:
                    a.atk_boost = min(1.50, a.atk_boost + 0.20)
                    a.dmg_red = min(0.60, a.dmg_red + 0.20)
        if unit.alive and unit.skill_budgets.get("manwang_super_in_turn") and unit.full_turn_casts <= 2:
            engine.enqueue_extra_hit(unit)
        else:
            unit.skill_budgets["manwang_super_in_turn"] = 0


@register_race(6761, 6956)
class AtelasHandler(SkillHandler):
    """[灵初]青穹掠风·阿特拉斯：入场200%灵盾，同排双防最低队友+200%防暴"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _grant_lingdun(unit, 2.00)
        if unit.skill_budgets.get("atelas_anticrit", 0) == 0:
            row_allies = [u for u in engine.sides[unit.team_id].units if u.y == unit.y and u.uid != unit.uid]
            if row_allies:
                unit.skill_budgets["atelas_anticrit"] = 1
                tgt = min(row_allies, key=lambda u: u.pdef + u.mdef)
                tgt.anti_crit_rate += 2.00

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0 if is_super else 200.0)


@register_race(6924, 7297)
class XiuerShixiuHandler(SkillHandler):
    """[灵初]弑灭魔神·修尔（时修）：超杀300%，出手前挂[疗愈衰减·75%]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        for t in targets:
            t.add_status(
                StatusInstance(
                    name="疗愈衰减",
                    value=0.75,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    source_base_hp=unit.base_hp_max,
                )
            )


@register_race(7495, 7788)
class QiHandler(SkillHandler):
    """[灵初]辰光星钥·启：前3大回合开始75%灵盾，超杀600%+75%灵盾(3次)+[集中·全体](2敌阵完整回合)；
    进入战斗时令自身的契约精灵获得[抢占先机]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        from .bwiki_auto import own_contract_units
        for c in own_contract_units(engine, unit):
            if c.summoned_entered and not c.has_status("抢占先机"):
                c.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if unit.alive and big_round <= 3:
            unit.shield_att = max(unit.shield_att, float(round(unit.base_hp_max * 0.75)))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=600.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.alive:
            if unit.skill_budgets.get("qi_shield", 0) < 3:
                unit.skill_budgets["qi_shield"] = unit.skill_budgets.get("qi_shield", 0) + 1
                unit.shield_att = max(unit.shield_att, float(round(unit.base_hp_max * 0.75)))
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)


@register_race(7261, 7785)
class HonglongHandler(SkillHandler):
    """[灵初]天虹幻渊·神龙（虹龙）：超杀300%，格挡之力>=400时出手前挂[瞬杀]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and unit.block_point >= 400.0:
            unit.add_status(
                StatusInstance(
                    name="瞬杀",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )


@register_race(6833)
class GuanglongHandler(SkillHandler):
    """[灵初]澄辉龙魂·光明王（光龙）：开局隐身；携契约时给契约加盾/隐身并削敌同排800格挡之力；普攻2位100%；超杀4位220%(首超杀+1广域打击)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "guanglong_entry_applied" in unit.flags:
            return
        unit.flags.add("guanglong_entry_applied")
        unit.add_status(
            StatusInstance(
                name="隐身",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="big_round",
            )
        )
        contracts = [u for u in engine.sides[unit.team_id].alive_units() if u.is_contract]
        if contracts:
            for c in contracts:
                role = c.base_role()
                if role in ("神盾", "神平衡"):
                    c.shield_att += 1_000_000.0
                elif role in ("神速", "神攻"):
                    c.add_status(
                        StatusInstance(
                            name="隐身",
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=1,
                            timing_unit="big_round",
                        )
                    )
            row_enemies = [
                u for u in engine.sides[1 - unit.team_id].alive_units()
                if u.y == unit.y
            ]
            if row_enemies:
                first_enemy = min(row_enemies, key=lambda u: (u.x, u.uid))
                first_enemy.block_point = max(0.0, first_enemy.block_point - 800.0)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=220.0, target_mode="multi", target_count=4)
        return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=2)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and unit.skill_budgets.get("guanglong_wide_used", 0) == 0:
            unit.skill_budgets["guanglong_wide_used"] = 1
            # 首超杀前[广域打击·1]已在select_targets前生效才加目标，故若未提前挂则此处保底，主要在入场或回合前挂广域打击
            pass

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: "Side",
    ) -> List[Unit]:
        if is_super and unit.skill_budgets.get("guanglong_wide_used", 0) == 0:
            unit.skill_budgets["guanglong_wide_used"] = 1
            spec.target_count += 1
        return super().select_targets(engine, unit, is_super, spec, enemy_side)


@register_race(6853)
class DatianShiLingchuHandler(SkillHandler):
    """[灵初]曜冥圣魔·大天使：入场60%基础血量灵盾；超杀全体暴击蓄力40%且死>=2回血；每5己动低血回血30%"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "datianshi_entry_applied" not in unit.flags:
            unit.flags.add("datianshi_entry_applied")
            _grant_lingdun(unit, 0.60)
            if 41486 in unit.initial_buff_ids:
                from .. import hero_skills as hero_fx
                if hero_fx.shengmo_condition_met(engine.sides[unit.team_id].units):
                    hero_fx.grant_shengmo_protection(engine, unit.team_id, 3)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            # 技能206853“辅助己阵所有精灵”，不对敌方选择攻击目标。
            # 让runner继续走通用施法后置流程，以执行暴击蓄力和条件治疗。
            return SkillSpec(mult_pct=0.0, support_only=True)
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        for ally in engine.sides[unit.team_id].alive_units():
            ally.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=0.40,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                )
            )
        if unit.skill_budgets.get("datianshi_super_heal", 0) == 0:
            dead_cnt = sum(1 for u in engine.sides[unit.team_id].units if not u.alive and not u.is_envoy)
            if dead_cnt >= 2:
                unit.skill_budgets["datianshi_super_heal"] = 1
                for ally in engine.sides[unit.team_id].min_hp_targets(2):
                    ally.apply_heal(float(round(ally.base_hp_max * 0.20)))

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        cnt = unit.skill_budgets.get("datianshi_ft_cnt", 0) + 1
        unit.skill_budgets["datianshi_ft_cnt"] = cnt
        if cnt % 5 == 0 and unit.skill_budgets.get("datianshi_ft_heal", 0) < 3:
            unit.skill_budgets["datianshi_ft_heal"] = unit.skill_budgets.get("datianshi_ft_heal", 0) + 1
            for ally in engine.sides[unit.team_id].min_hp_targets(1):
                ally.apply_heal(float(round(ally.base_hp_max * 0.30)))


@register_race(7210, 7786)
class XiangsongHandler(SkillHandler):
    """[灵初]迷心咏叹·香颂：超杀200%，整排每位敌军挂2次负面并每次降敌3魂（最多6次/18魂）"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not results:
            return
        first_tgt = engine.find_unit_by_name(1 - unit.team_id, results[0].target)
        if not first_tgt:
            return
        row_enemies = [u for u in engine.sides[1 - unit.team_id].alive_units() if u.y == first_tgt.y]
        triggers = 0
        for e in row_enemies:
            for _ in range(2):
                if triggers >= 6:
                    break
                triggers += 1
                e.add_status(
                    StatusInstance(
                        name="受伤提升",
                        value=0.15,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        independent=True,
                    )
                )
                engine.add_soul(1 - unit.team_id, -3, f"{unit.name}压制-3魂")


@register_race(6821, 6809)
class WudiHandler(SkillHandler):
    """[灵初]无上绝武/鏖锋·无敌：普攻200%+超杀600%（合计800%）"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=600.0 if is_super else 200.0)


@register_race(7700)
class XiunuoHandler(SkillHandler):
    """[灵初]神魔无极·修诺：入场+30%破击，首排超杀额外+50%破击，超杀直接挂轮回（限3次）"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.pierce_rate += 0.30

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=350.0 if is_super else 200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and unit.x == 0 and unit.skill_budgets.get("xiunuo_front_pierce", 0) == 0:
            unit.skill_budgets["xiunuo_front_pierce"] = 1
            unit.pierce_rate += 0.50

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or unit.skill_budgets.get("xiunuo_samsara", 0) >= 3:
            return
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt and tgt.alive and unit.skill_budgets.get("xiunuo_samsara", 0) < 3:
                unit.skill_budgets["xiunuo_samsara"] = unit.skill_budgets.get("xiunuo_samsara", 0) + 1
                tgt.add_status(
                    StatusInstance(
                        name="轮回",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=None,
                    )
                )


@register_race(6847, 6848, 6849, 6850, 6851, 6852)
class FireDimDragonHandler(SkillHandler):
    """[灵初]炎统焚寂·次元龙 / 弑魂鬼妖·火次元：普攻2段100%，超杀全体合计1000%，暴伤100%+无视格挡+灵力枷锁"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("no_reverse_counter_penalty")
        unit.crit_rate += 0.10

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["fire_dim_lock"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=1000.0, total_share=True, target_mode="all", attack_type="magical")
        return SkillSpec(mult_pct=100.0, segments=2, attack_type="magical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for sname, val in (("暴伤提升", 1.0), ("无视格挡", 0.0)):
            unit.add_status(
                StatusInstance(
                    name=sname,
                    value=val,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if unit.skill_budgets.get("fire_dim_lock", 0) < 1:
            unit.skill_budgets["fire_dim_lock"] = 1
            pool = engine.sides[1 - unit.team_id].alive_units()
            if pool:
                tgt = engine.rng.choice(pool)
                tgt.add_status(
                    StatusInstance(
                        name="灵力枷锁",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                    ),
                    resist_cost=264.0,
                )


@register_race(6974, 6975)
class NvdiHandler(SkillHandler):
    """[灵初]神预天命·女帝：开局[集中·全体](1次受击)+[免疫之力]，通灵获[神命启示]，通灵超杀200%+900格挡之力+[集中·全体](未格挡且未免疫才移除)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "nvdi_entry_applied" not in unit.flags:
            unit.flags.add("nvdi_entry_applied")
            if not unit.from_replay:
                extra = float(round(unit.base_hp_max * 0.30))
                unit.hp_max += extra
                unit.hp += extra
            engine.set_focus(unit, "集中·全体", hits_left=1)
            unit.add_status(StatusInstance("免疫之力", tier=EffectTier.LINGCHU, polarity="lingchu_pos", independent=False))

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("nvdi_resonated")
        key = f"nvdi_sm_{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0) < 3:
            unit.skill_budgets[key] = unit.skill_budgets.get(key, 0) + 1
            unit.add_status(StatusInstance("神命启示", stacks=1, tier=EffectTier.LINGCHU, polarity="lingchu_pos", independent=False))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        is_res = unit.is_elite or unit.race_id == 6975 or "nvdi_resonated" in unit.flags
        if is_res and is_super:
            return SkillSpec(mult_pct=200.0)
        return SkillSpec(mult_pct=100.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        is_res = unit.is_elite or unit.race_id == 6975 or "nvdi_resonated" in unit.flags
        if is_res and is_super:
            unit.block_point += 900.0
            engine.set_focus(unit, "集中·全体", keep_on_block_or_immune=True)


@register_race(7228)
class ElisiHandler(SkillHandler):
    """[灵初]鸣戾惊雷·噩礼丝：入场1次免疫；前3大回合初挂[惊霆雷涌]；超杀200%目标横排合计+3层并对目标造成层数*100%毁灭伤"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "elisi_entry_applied" not in unit.flags:
            unit.flags.add("elisi_entry_applied")
            unit.immunity += 1

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if not unit.alive or big_round > 3:
            return
        enemies = engine.sides[1 - unit.team_id].alive_units()
        if not enemies:
            return
        top_hp = max(enemies, key=lambda u: (u.hp_max, -u.x, -u.y, -u.uid))
        top_hp.add_status(StatusInstance("惊霆雷涌", stacks=2, tier=EffectTier.LINGCHU, polarity="lingchu_neg", independent=False))
        own_row_spd = sum(u.speed for u in engine.sides[unit.team_id].alive_units() if u.y == unit.y)
        ene_row = [u for u in enemies if u.y == unit.y]
        ene_row_spd = sum(u.speed for u in ene_row)
        if ene_row and own_row_spd > ene_row_spd:
            first_ene = min(ene_row, key=lambda u: (u.x, u.uid))
            first_ene.add_status(StatusInstance("惊霆雷涌", stacks=2, tier=EffectTier.LINGCHU, polarity="lingchu_neg", independent=False))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not results:
            return
        tgt = engine.find_unit_by_name(1 - unit.team_id, results[0].target)
        if not tgt or not tgt.alive:
            return
        row_enemies = sorted(
            (u for u in engine.sides[1 - unit.team_id].alive_units() if u.y == tgt.y),
            key=lambda u: (u.x, u.uid),
        )
        if row_enemies:
            for i in range(3):
                e = row_enemies[i % len(row_enemies)]
                e.add_status(StatusInstance("惊霆雷涌", stacks=1, tier=EffectTier.LINGCHU, polarity="lingchu_neg", independent=False))
        layers = sum(s.stacks for s in tgt.statuses if s.name == "惊霆雷涌")
        if layers > 0:
            from ..damage import strike
            hr = strike(unit, tgt, float(layers * 100), kind=DamageKind.DESTROY, rng=engine.rng)
            if hr.died:
                engine._handle_true_deaths([tgt])


@register_race(7001)
class DiyimingHandler(SkillHandler):
    """[灵初]终答学神·帝一鸣：入场自身与契约精灵各+1免疫；超杀前75%瞬杀，超杀200%，出手后+1免疫(限3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "diyiming_entry_applied" not in unit.flags:
            unit.flags.add("diyiming_entry_applied")
            unit.immunity += 1
            for ally in engine.sides[unit.team_id].alive_units():
                if ally.is_contract:
                    ally.immunity += 1

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and engine.rng.random() < 0.75:
            unit.add_status(
                StatusInstance(
                    name="瞬杀",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if is_super and unit.skill_budgets.get("diyiming_imm", 0) < 3:
            unit.skill_budgets["diyiming_imm"] = unit.skill_budgets.get("diyiming_imm", 0) + 1
            unit.immunity += 1


@register_race(6855, 6856)
class ZhixuHandler(SkillHandler):
    """[灵初]正序执律·秩序（6855本体 / 6856异灵）：本体普攻200%/超杀3位220%+吸2魂；异灵普攻100%/超杀低血3位110%+降2魂"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if unit.race_id == 6856 or unit.is_envoy:
            if is_super:
                return SkillSpec(mult_pct=110.0, target_mode="min_hp_multi", target_count=3)
            return SkillSpec(mult_pct=100.0)
        if is_super:
            return SkillSpec(mult_pct=220.0, target_mode="multi", target_count=3)
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        if unit.race_id == 6856 or unit.is_envoy:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}异灵超杀-2魂")
        else:
            enemy_soul = engine.souls.get(1 - unit.team_id)
            if enemy_soul and enemy_soul.points > 0:
                steal = min(2, enemy_soul.points)
                engine.add_soul(1 - unit.team_id, -steal, f"{unit.name}吸取-{steal}魂")
                engine.add_soul(unit.team_id, steal, f"{unit.name}吸取+{steal}魂")


@register_race(7006)
class YisaKingHandler(SkillHandler):
    """[灵初]造赋王者·以撒：免疫降气+[免疫之力]，前3大回合初+600格挡之力，神灵元素活化；超杀200%并复活最高血上限队友75%+1免疫(限3次)"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "yisa_entry_applied" not in unit.flags:
            unit.flags.add("yisa_entry_applied")
            unit.flags.add("immune_vigour_down")
            unit.add_status(StatusInstance("免疫之力", tier=EffectTier.LINGCHU, polarity="lingchu_pos", independent=False))
            for ally in engine.sides[unit.team_id].units:
                if _norm_attr(ally.attr) == "神灵" and not ally.has_status("元素活化"):
                    ally.add_status(StatusInstance("元素活化", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if unit.alive and big_round <= 3:
            unit.block_point += 600.0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or unit.skill_budgets.get("yisa_revive", 0) >= 3:
            return
        dead_pool = [
            u for u in engine.sides[unit.team_id].units
            if not u.alive and not u.is_envoy and u.race_id != 7356 and u.summoned_entered and not u.unentered_dead
        ]
        if dead_pool:
            target = max(dead_pool, key=lambda u: (u.hp_max, -u.x, -u.y, -u.uid))
            unit.skill_budgets["yisa_revive"] = unit.skill_budgets.get("yisa_revive", 0) + 1
            healed = target.apply_heal(
                target.base_hp_max * 0.75,
                is_revive=True,
                revive_tier=EffectTier.LINGCHU,
                cleanses_no_heal=True,
            )
            target.immunity += 1
            from .. import hero_skills as hero_fx
            hero_fx.on_heal(engine, target, healed)


@register_race(7516)
class QiankunHandler(SkillHandler):
    """[灵初]五行御玄·乾坤：入场自身+1免疫且所有神灵+1免疫与元素活化；普攻/超杀穿刺200%；超杀降目标与身后100气势"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        if "qiankun_entry_applied" not in unit.flags:
            unit.flags.add("qiankun_entry_applied")
            unit.immunity += 1
            for ally in engine.sides[unit.team_id].alive_units():
                if _norm_attr(ally.attr) == "神灵":
                    ally.immunity += 1
                    if not ally.has_status("元素活化"):
                        ally.add_status(StatusInstance("元素活化", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: "Side",
    ) -> List[Unit]:
        primary = super().select_targets(engine, unit, is_super, spec, enemy_side)
        if not primary:
            return []
        tgt = primary[0]
        behind = next((u for u in enemy_side.alive_units() if u.y == tgt.y and u.x == tgt.x + 1), None)
        return [tgt, behind] if behind is not None else [tgt]

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        for r in results:
            tgt = engine.find_unit_by_name(1 - unit.team_id, r.target)
            if tgt is None:
                continue
            if not r.dodged and check_attr_relation(unit.attr, tgt.attr)[0]:
                engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制-1魂")
            if is_super and tgt.alive and not ({"免疫气势降低", "immune_vigour_down"} & tgt.flags):
                if tgt.resist_point >= 165.0:
                    tgt.resist_point -= 165.0
                else:
                    tgt.vigour = max(0, tgt.vigour - 100)


@register_race(7434)
class LongshenSwordHandler(SkillHandler):
    """[灵初]神剑重锋·龙神：1次死亡复生40%；首次出手+4魂；首次超杀变身圣剑形态+回气储备+连携，圣剑超杀低血2位回30%+气势最高[暴击蓄力·100%]"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 0.40, "死亡复生·40%")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if "longshen_first_cast" not in unit.flags:
            unit.flags.add("longshen_first_cast")
            engine.add_soul(unit.team_id, 4, f"{unit.name}首次出手+4魂")
        if is_super:
            if "longshen_sword_form" not in unit.flags:
                unit.flags.add("longshen_sword_form")
                unit.vigour_reserve += 1
                engine.grant_combo(unit, source_id=unit.uid)
            else:
                if unit.skill_budgets.get("longshen_heal", 0) < 3:
                    unit.skill_budgets["longshen_heal"] = unit.skill_budgets.get("longshen_heal", 0) + 1
                    from .. import hero_skills as hero_fx
                    for ally in engine.sides[unit.team_id].min_hp_targets(2):
                        amt = ally.apply_heal(float(round(ally.base_hp_max * 0.30)))
                        hero_fx.on_heal(engine, ally, amt)
                allies = engine.sides[unit.team_id].alive_units()
                if allies:
                    top_vg = max(allies, key=lambda u: (u.vigour, -u.x, -u.y, -u.uid))
                    top_vg.add_status(StatusInstance("暴击蓄力", value=1.0, tier=EffectTier.LINGCHU, polarity="lingchu_pos", remaining_turns=1, timing_unit="casts"))
        elif "longshen_sword_form" in unit.flags:
            allies = engine.sides[unit.team_id].alive_units()
            if allies:
                top_vg = max(allies, key=lambda u: (u.vigour, -u.x, -u.y, -u.uid))
                top_vg.add_status(StatusInstance("暴击蓄力", value=0.5, tier=EffectTier.LINGCHU, polarity="lingchu_pos", remaining_turns=1, timing_unit="casts"))


@register_race(7272)
class MiracleAresHandler(SkillHandler):
    """[灵初]奇迹繁森·阿瑞斯：灵初被动+受伤降低45%+生命值/上限提升20%；
    持有[灵之奇迹]——己方每回合开始时，将上一回合自身受到的实际伤害回血（限3次）；
    并令己阵生命上限最高1位存活精灵获得自身100%基础生命值上限的灵盾值(限3次)+[集中·全体](2敌阵完整回合)。
    [奇迹天穹]：己阵精灵受到攻击前获得[免疫](全阵共享2次，已出手精灵不触发)。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.45)
        # 生命上限+20% 已包含在战报 entry 的 hp_max（5293078=4402999×1.2）里，不再重复叠加。

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit, hit_res: "HitResult", is_super: bool) -> None:
        # 记录本次实际扣血，供下回合出手前回血（对应官方 ab_hps）
        if hit_res.to_hp and hit_res.to_hp > 0:
            unit.flags.add("ares_pending_heal")
            unit.skill_budgets["ares_pending_heal_amt"] = int(round(hit_res.to_hp))

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        # 灵之奇迹：出手前把上一回合受到的实际伤害回血（限3次）
        if "ares_pending_heal" in unit.flags and unit.skill_budgets.get("ares_recover", 0) < 3:
            amt = unit.skill_budgets.pop("ares_pending_heal_amt", 0)
            unit.flags.discard("ares_pending_heal")
            if amt > 0:
                unit.skill_budgets["ares_recover"] = unit.skill_budgets.get("ares_recover", 0) + 1
                unit.apply_heal(amt)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0 if is_super else 200.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super:
            return
        # 灵之奇迹：令己阵生命上限最高1位存活精灵获得自身100%基础生命值上限的灵盾值（限3次）+[集中·全体]
        if unit.skill_budgets.get("ares_shield", 0) < 3:
            unit.skill_budgets["ares_shield"] = unit.skill_budgets.get("ares_shield", 0) + 1
            allies = engine.sides[unit.team_id].alive_units()
            if allies:
                tgt = max(allies, key=lambda u: (u.hp_max, -u.uid))
                _grant_lingdun(tgt, 1.0)
                engine.set_focus(tgt, "集中·全体", enemy_pr_turns=2)


@register_race(6295, 6296)
class YinmiePoShengLongHandler(SkillHandler):
    """堙灭·破坏圣龙（6295 → 6296）。

    - 第 2 个大回合开始一次性变身（战报 `战斗回放24` 实锤 csn=2、cr=6296）。
    - 变身后血量补满（战报实锤：685086 -> 694359 == hp_max）。
    - 技能：普攻 106296 / 超杀 206296 均为「攻击 3 位，合计 450%」（超物攻/物理）。
    """

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        # 天命技 926295/926296 第2条：每个大回合开始获得「伤害提升10%、受伤减少10%」
        # （持续2个大回合、可永久叠加）。文本明示 10% 数值，非猜测；上限沿用引擎乘区封顶。
        if unit.race_id in (6295, 6296) and unit.alive:
            unit.atk_boost = min(unit.atk_boost + 0.10, 1.50)
            unit.dmg_red = min(unit.dmg_red + 0.10, 0.60)
        if unit.race_id == 6295 and big_round == 2 and unit.alive:
            transform_to(
                unit,
                6296,
                name=unit.name if "路因加德" in unit.name else "堙灭·破坏圣龙",
                skill_ids={"normal": 106296, "super": 206296},
                hp_max=unit.hp_max,
                inherit_hp_ratio=False,
                reason="第2大回合变身",
                engine=engine,
            )
            unit.hp = unit.hp_max  # 变身补满

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super or unit.race_id == 6296:
            return SkillSpec(
                mult_pct=450.0,
                total_share=True,
                target_mode="multi",
                target_count=3,
                attack_type="physical",
            )
        return SkillSpec(mult_pct=100.0, attack_type="physical")


def _seal_next_enemy_super(engine: "BattleEngine", team_id: int) -> None:
    """令敌阵下一位出手的存活精灵获得[超杀封印]（持续1回合）。"""
    enemies = engine.sides[1 - team_id].action_sequence()
    if not enemies:
        return
    enemies[0].add_status(
        StatusInstance(
            name="超杀封印",
            tier=EffectTier.LINGCHU,
            polarity="lingchu_neg",
            remaining_turns=1,
            timing_unit="own_full_turn",
        )
    )


def _trigger_wuji_power_after_cast(engine: "BattleEngine", actor: Unit) -> None:
    """[无极之力]出手后：+1点通灵之魂，并令存活的6371获得1点[无极至元]（上限8，每累计4点封印并降3魂）。"""
    charges = int(actor.skill_budgets.get("wuji_power_charges", 0))
    if charges <= 0:
        return
    actor.skill_budgets["wuji_power_charges"] = charges - 1
    engine.add_soul(actor.team_id, 1, "无极之力+1魂")
    for ji in engine.sides[actor.team_id].alive_units():
        if ji.race_id != 6371:
            continue
        layers = int(ji.skill_budgets.get("wuji_zhiyuan_layers", 0))
        if layers >= 8:
            continue
        layers += 1
        ji.skill_budgets["wuji_zhiyuan_layers"] = layers
        ji.atk_boost = min(ji.atk_boost + 0.15, 1.50)
        ji.add_status(
            StatusInstance(
                name="无极至元",
                value=float(layers),
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            )
        )
        if layers % 4 == 0:
            _seal_next_enemy_super(engine, ji.team_id)
            engine.add_soul(1 - ji.team_id, -3, "无极至元4层降3魂")


@register_race(6371)
class ShenyunJiHandler(SkillHandler):
    """[神运]元始御尊·极（6371）：
    - 106371 普攻 100%；206371 超杀 200%，出手后+150%灵盾+敌下位[超杀封印]（各限2次）。
    - 506371 元素技：全阵神无极获[元素活化]。
    - 926371 天命技：受伤-30%（非神无极攻击升至-60%）；入场神无极>=4时全阵神无极获2次[无极之力]。
    """

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("non_wuji_dmg_red_60")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        allies = engine.sides[unit.team_id].units
        for ally in allies:
            if _norm_attr(ally.attr) == "神无极" and not ally.has_status("元素活化"):
                ally.add_status(
                    StatusInstance(
                        name="元素活化",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=None,
                    )
                )
        wuji_main_cnt = sum(
            1
            for ally in allies
            if not getattr(ally, "is_summon", False)
            and not getattr(ally, "is_envoy", False)
            and _norm_attr(ally.attr) == "神无极"
        )
        if wuji_main_cnt >= 4:
            for ally in allies:
                if _norm_attr(ally.attr) == "神无极":
                    ally.skill_budgets["wuji_power_charges"] = (
                        int(ally.skill_budgets.get("wuji_power_charges", 0)) + 2
                    )
                    ally.add_status(
                        StatusInstance(
                            name="无极之力",
                            value=float(ally.skill_budgets["wuji_power_charges"]),
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=None,
                        )
                    )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if int(unit.skill_budgets.get("wuji_power_charges", 0)) > 0:
            unit.pierce_rate += 1.20
            unit.flags.add("ji6371_pierce_active")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if "ji6371_pierce_active" in unit.flags:
            unit.flags.discard("ji6371_pierce_active")
            unit.pierce_rate = max(0.0, unit.pierce_rate - 1.20)
        _trigger_wuji_power_after_cast(engine, unit)
        if is_super:
            if unit.skill_budgets.get("ji6371_shield_cnt", 0) < 2:
                unit.skill_budgets["ji6371_shield_cnt"] = unit.skill_budgets.get("ji6371_shield_cnt", 0) + 1
                _grant_lingdun(unit, 1.50)
            if unit.skill_budgets.get("ji6371_seal_cnt", 0) < 2:
                unit.skill_budgets["ji6371_seal_cnt"] = unit.skill_budgets.get("ji6371_seal_cnt", 0) + 1
                _seal_next_enemy_super(engine, unit.team_id)

    def on_ally_after_cast(
        self, engine: "BattleEngine", unit: Unit, actor: Unit, is_super: bool, results: List["HitResult"]
    ) -> None:
        if actor.uid == unit.uid:
            return
        # 只由第1只存活6371统一消耗actor的[无极之力]并发放给场上所有6371，避免多只6371重复扣次数
        first_ji = next((u for u in engine.sides[unit.team_id].alive_units() if u.race_id == 6371), None)
        if first_ji is None or first_ji.uid != unit.uid:
            return
        _trigger_wuji_power_after_cast(engine, actor)


@register_race(7390)
class AomiYamiHandler(SkillHandler):
    """[灵初]奥秘栖心·小亚咪（神速/幻元师）

    官方文本（data/bwiki_pets_skills.json + bwiki_glossary[奥秘灵力]）：
      - 灵初被动；
      - 普攻：优先攻击属性克制的1位精灵，造成200%；
      - 超杀：出手前令目标获得[疗愈衰减·45%]，优先攻击属性克制的1位精灵造成400%，
              出手后获得[连击]；
      - 神运技：攻击属性克制的目标后，降低敌阵1点通灵之魂；出手前若敌阵存活精灵中
              没有被自身克制的属性精灵，则令自身变为克制敌阵存活精灵中极限战斗力最低
              1位的属性（持续1次出手）；敌阵精灵出手后或死亡后获得1层[奥秘灵力]
              （每种神属性的精灵每个大回合最多触发1次）；
              奥秘灵力：第2层吸收敌阵4点通灵之魂；第4层获得1次[连携]与1次[回气储备]；
              每个大回合开始时层数清空。
    """

    _COUNTER_ATTRS = ("21", "22", "23", "24", "25", "26", "27", "28")

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.skill_budgets["aomi_lingli"] = 0
        unit.skill_budgets["aomi_attr_round"] = set()

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["aomi_lingli"] = 0
        unit.skill_budgets["aomi_attr_round"] = set()

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0, target_mode="front")

    def select_targets(self, engine: "BattleEngine", unit: Unit, is_super: bool, spec: SkillSpec, enemy_side) -> List[Unit]:
        enemies = [u for u in enemy_side.alive_units() if not u.has_status("隐身")]
        if not enemies:
            enemies = enemy_side.alive_units()
        if not enemies:
            return []
        countered = [u for u in enemies if check_attr_relation(unit.attr, u.attr)[0]]
        if countered:
            return [min(countered, key=lambda u: (u.y, u.x, u.uid))]
        # 敌阵没有可被自身克制的属性：变为克制极限战斗力最低1位敌人的属性，并攻击之。
        target = min(enemies, key=lambda u: (u.fight_power, u.y, u.x, u.uid))
        counter_attrs = [a for a in self._COUNTER_ATTRS if check_attr_relation(a, target.attr)[0]]
        if counter_attrs:
            if "aomi_orig_attr" not in unit.skill_budgets:
                unit.skill_budgets["aomi_orig_attr"] = unit.attr
            unit.attr = counter_attrs[0]
        return [target]

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and targets:
            tgt = targets[0]
            if tgt.alive:
                tgt.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=0.45,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                    )
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        # 攻击属性克制的目标后，降低敌阵1点通灵之魂（同一次出手只结算1次）。
        countered_hit = False
        for r in results:
            if r.dodged or r.target_team == unit.team_id:
                continue
            tgt = next((u for u in engine.sides[r.target_team].units if u.uid == r.target_uid), None)
            if tgt is not None and check_attr_relation(unit.attr, tgt.attr)[0]:
                countered_hit = True
                break
        if countered_hit:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降敌魂")
        if is_super and unit.alive and results:
            engine.enqueue_extra_hit(unit, count=1)  # [连击]
        # 恢复出手前的属性（属性变化仅持续本次出手）。
        orig = unit.skill_budgets.pop("aomi_orig_attr", None)
        if orig is not None:
            unit.attr = orig

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        # 敌阵精灵出手后获得1层[奥秘灵力]，每种神属性的精灵每个大回合最多触发1次。
        if not unit.alive or ended_team_id == unit.team_id or not engine.log.steps:
            return
        step = engine.log.steps[-1]
        if getattr(step, "team_id", None) != ended_team_id:
            return
        actor = next((u for u in engine.sides[ended_team_id].units if u.uid == step.actor_uid), None)
        attr = actor.attr if actor is not None else None
        if attr is None:
            return
        seen = unit.skill_budgets.get("aomi_attr_round")
        if not isinstance(seen, set):
            seen = set()
            unit.skill_budgets["aomi_attr_round"] = seen
        if attr in seen:
            return
        seen.add(attr)
        layers = unit.skill_budgets.get("aomi_lingli", 0) + 1
        unit.skill_budgets["aomi_lingli"] = layers
        if layers == 2:
            engine.add_soul(1 - unit.team_id, -4, f"{unit.name}奥秘灵力2层吸魂")
            engine.add_soul(unit.team_id, 4, f"{unit.name}奥秘灵力2层回魂")
        elif layers == 4:
            engine.grant_combo(unit, source_id=unit.uid)
            unit.vigour_reserve += 100

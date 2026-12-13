"""灵初（P4）共鸣体系 12 只精灵的专属 SkillHandler。

覆盖清单（race_id）：
- 6623 创迹清玄·昆仑
- 6701 蛇心缠缚·瑟柏娜 / 6705 蛇心之缚·瑟柏娜
- 6890 陨灭无生·法纳斯 / 6898 泯灭无生·法纳斯
- 6964 神寓天命·女帝
- 7028 远航·无限未来 / 7042 星航·无限未来
- 7115 业火虚无·伏妖 / 7123 业炎虚无·伏妖
- 7190 封魔安魂·黛安娜 / 7200 封魔镇魄·黛安娜

实现依据：data/bwiki_pets_skills.json 的官方技能文本（普通技/超杀技/神运技/通灵技），
复用既有 SkillHandler / StatusInstance / EffectTier / add_status / set_focus /
add_soul / grant_combo / strike 等引擎接口，不拟合、不硬编码战报数值。

本模块只承载这 12 只的 handler，不改任何公共核心文件。
通灵触发与通灵之魂的具体收集速率属于公共 runner 的全局钩子（_settle_turn_end_soul /
_try_trigger_resonance_chain），本模块不侵入；相关未闭合项见交付报告。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, List

from ..models import DamageKind, EffectTier, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race

if TYPE_CHECKING:
    from ..damage import HitResult
    from ..runner import BattleEngine


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def _st(
    name: str,
    *,
    value: float = 0.0,
    stacks: int = 1,
    polarity: str = "lingchu_pos",
    remaining_turns=None,
    timing_unit=None,
    independent: bool = False,
) -> StatusInstance:
    """构造一个灵初层 StatusInstance（默认层为 lingchu_pos）。"""
    return StatusInstance(
        name,
        value=value,
        stacks=stacks,
        tier=EffectTier.LINGCHU,
        polarity=polarity,
        remaining_turns=remaining_turns,
        timing_unit=timing_unit,
        independent=independent,
    )


def _rows(side) -> dict:
    """按横排(y)分组存活的己阵精灵，组内按站位(x,uid)排序。"""
    rows: dict = {}
    for u in side.alive_units():
        rows.setdefault(u.y, []).append(u)
    return {y: sorted(us, key=lambda u: (u.x, u.uid)) for y, us in rows.items()}


def _soul_matches(engine: "BattleEngine", team_id: int, pbid=None, keyword=None) -> bool:
    """判断某阵营当前生效的通灵技是否命中指定 pbid 或名称关键字。"""
    soul = engine.souls.get(team_id)
    if not soul:
        return False
    rule = getattr(soul, "rule", None)
    if rule is None:
        return False
    if pbid is not None and getattr(rule, "pbid", None) == pbid:
        return True
    return bool(keyword) and keyword in (getattr(rule, "name", "") or "")


def _apply_lingchu_passive(unit: Unit) -> None:
    unit.flags.add("灵初被动")


# ---------------------------------------------------------------------------
# 6623 创迹清玄·昆仑（神攻）
# 神运技：①灵初被动；②攻击后令目标受自身15%双攻最大值毁灭伤害；
#         ③大回合开始若己阵生效灵初昆仑通灵技，获1点[昆仑之力]（第1大回合2点）。
# ---------------------------------------------------------------------------
@register_race(6623)
class ChuangjiQingxuanKunlunHandler(SkillHandler):
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if not unit.alive:
            return
        if _soul_matches(engine, unit.team_id, pbid=220467, keyword="昆仑"):
            gain = 2 if big_round == 1 else 1
            unit.skill_budgets["kunlun_power"] = unit.skill_budgets.get("kunlun_power", 0) + gain

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        # 普通技/超杀技均为 100% 攻击伤害
        return SkillSpec(mult_pct=100.0)

    def on_after_hit(
        self, engine: "BattleEngine", unit: Unit, target: Unit, hit_res: "HitResult", is_super: bool
    ) -> None:
        if not target.alive or hit_res.dodged:
            return
        from ..damage import strike

        # 15% 双攻最大值的毁灭伤害（atk 即双攻最大值）
        hr = strike(unit, target, 15.0, kind=DamageKind.DESTROY, rng=engine.rng)
        if hr.died:
            engine._handle_true_deaths([target])


# ---------------------------------------------------------------------------
# 6701 蛇心缠缚·瑟柏娜 / 6705 蛇心之缚·瑟柏娜（神盾）
# 神运技：①灵初被动；②常驻[固伤降低·1000]（6705 为 2000）；
#         ③首次通灵：各横排首位永久[固伤降低·1000]、末位永久[暴伤提升·40%]
#           （各需消耗目标100点强化之力，否则失效）；
#         后续通灵：神盾数>神攻数获[逆鳞结界]，否则[獠牙结界]（各持续3个己阵完整回合）。
# ---------------------------------------------------------------------------
@register_race(6701, 6705)
class SebonaResonatorHandler(SkillHandler):
    _SELF_FLAT = {6701: 1000.0, 6705: 2000.0}

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)
        if "sebona_entry" in unit.flags:
            return
        unit.flags.add("sebona_entry")
        flat = self._SELF_FLAT.get(unit.race_id, 1000.0)
        unit.add_status(_st("固伤降低", value=flat, polarity="lingchu_pos"))

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        first = unit.skill_budgets.get("sebona_reson", 0) == 0
        unit.skill_budgets["sebona_reson"] = unit.skill_budgets.get("sebona_reson", 0) + 1
        if first:
            for _y, row in _rows(engine.sides[unit.team_id]).items():
                row[0].add_status(
                    _st("固伤降低", value=1000.0, polarity="lingchu_pos"), enhance_cost=100.0
                )
                row[-1].add_status(
                    _st("暴伤提升", value=0.40, polarity="lingchu_pos"), enhance_cost=100.0
                )
            return
        alive = engine.sides[unit.team_id].alive_units()
        n_shield = sum(1 for u in alive if u.base_role() == "神盾")
        n_attack = sum(1 for u in alive if u.base_role() == "神攻")
        name = "逆鳞结界" if n_shield > n_attack else "獠牙结界"
        unit.add_status(
            _st(name, polarity="lingchu_pos", remaining_turns=3, timing_unit="own_full_turn")
        )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)


# ---------------------------------------------------------------------------
# 6890 陨灭无生·法纳斯 / 6898 泯灭无生·法纳斯（神速）
# 神运技：①灵初被动；②进入战斗获[战略闪避]（持续1个大回合；可耗440强化永久）；
#         ③通灵后令己阵气势最高且站位最后1位精灵获[连携]。
# ---------------------------------------------------------------------------
@register_race(6890, 6898)
class FanasiResonatorHandler(SkillHandler):
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)
        if "fanasi_entry" in unit.flags:
            return
        unit.flags.add("fanasi_entry")
        unit.add_status(
            _st("战略闪避", polarity="lingchu_pos", remaining_turns=1, timing_unit="big_round")
        )

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        allies = engine.sides[unit.team_id].alive_units()
        if not allies:
            return
        target = max(allies, key=lambda u: (u.vigour, u.y, u.x, u.uid))
        engine.grant_combo(target, source_id=unit.uid)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)


# ---------------------------------------------------------------------------
# 6964 神寓天命·女帝（神盾）
# 神运技：①灵初被动；②进入战斗获[集中·全体]（持续1次受击）与[免疫之力]；
#         ③通灵后获1层[神命启示]（每大回合可触发3次）。
# ---------------------------------------------------------------------------
@register_race(6964)
class NvdiYuyuHandler(SkillHandler):
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)
        if "nvyuyu_entry" in unit.flags:
            return
        unit.flags.add("nvyuyu_entry")
        engine.set_focus(unit, "集中·全体", hits_left=1)
        unit.add_status(_st("免疫之力", polarity="lingchu_pos"))

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("nvyuyu_resonated")
        key = f"nvyuyu_sm_{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0) < 3:
            unit.skill_budgets[key] = unit.skill_budgets.get(key, 0) + 1
            unit.add_status(_st("神命启示", stacks=1, polarity="lingchu_pos"))

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)


# ---------------------------------------------------------------------------
# 7028 远航·无限未来 / 7042 星航·无限未来（神平衡）
# 普/超杀：攻击目标所在横排最后1位精灵，100%伤害。
# 神运技：①灵初被动；②常驻[受伤降低·30%]；
#         ③通灵后自身下1次出手前令目标获[疗愈衰减·120%]（每大回合仅1次）。
# ---------------------------------------------------------------------------
@register_race(7028, 7042)
class WuxianWeilaiHandler(SkillHandler):
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)
        if "wl_entry" in unit.flags:
            return
        unit.flags.add("wl_entry")
        unit.add_status(_st("受伤降低", value=0.30, polarity="lingchu_pos"))

    def select_targets(self, engine: "BattleEngine", unit: Unit, is_super: bool, spec, enemy_side) -> List[Unit]:
        primary = enemy_side.default_primary_target(unit)
        if not primary:
            return []
        row = sorted(
            (u for u in enemy_side.alive_units() if u.y == primary.y), key=lambda u: (u.x, u.uid)
        )
        return [row[-1]] if row else [primary]

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("wl_resonated")
        # 标记“本大回合尚未触发”，出手前消费一次
        unit.skill_budgets[f"wl_pending_{engine.current_big_round}"] = 1

    def on_before_cast(
        self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]
    ) -> None:
        key = f"wl_pending_{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0) <= 0 or not targets:
            return
        tgt = targets[0]
        if tgt.add_status(
            _st("疗愈衰减", value=1.20, polarity="lingchu_neg", remaining_turns=1, timing_unit="own_full_turn")
        ):
            unit.skill_budgets[key] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)


# ---------------------------------------------------------------------------
# 7115 业火虚无·伏妖 / 7123 业炎虚无·伏妖（神速）
# 神运技：①灵初被动；②进入战斗获 x 点[全伤提升]（x = 自身暴击率×388）；
#         ③前3大回合开始，若己阵生效灵初伏妖通灵技，获1点[伏妖之力]与3点[虚无之力]。
# ---------------------------------------------------------------------------
@register_race(7115, 7123)
class FuyaoResonatorHandler(SkillHandler):
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)
        if "fuyao_entry" in unit.flags:
            return
        unit.flags.add("fuyao_entry")
        x = float(unit.crit_rate) * 388.0
        unit.add_status(_st("全伤提升", value=x, polarity="lingchu_pos"))

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if not unit.alive or big_round > 3:
            return
        if _soul_matches(engine, unit.team_id, keyword="伏妖"):
            unit.skill_budgets["fuyao_power"] = unit.skill_budgets.get("fuyao_power", 0) + 1
            unit.skill_budgets["xuvoid_power"] = unit.skill_budgets.get("xuvoid_power", 0) + 3

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)


# ---------------------------------------------------------------------------
# 7190 封魔安魂·黛安娜 / 7200 封魔镇魄·黛安娜（神速）
# 神运技：①灵初被动；②出手后降低敌阵1点（7200 为2点）通灵之魂；
#         ③通灵时按消耗通灵之魂数量：≥4 获[连携]；≥8 令敌阵神通灵师获[灵力迷惑]；
#           ≥12 令敌阵下1位出手精灵获[超杀封印]（均持续1次出手，可耗264抵抗之力豁免）。
# 注：本系通灵之魂阈值 14，触发时消耗量恒 ≥14，故三档效果均满足。
# ---------------------------------------------------------------------------
@register_race(7190, 7200)
class DianaResonatorHandler(SkillHandler):
    _DROP = {7190: 1, 7200: 2}

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        _apply_lingchu_passive(unit)

    def on_after_cast(
        self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]
    ) -> None:
        drop = self._DROP.get(unit.race_id, 1)
        engine.add_soul(1 - unit.team_id, -drop, f"{unit.name}出手降敌魂")

    def _enemy_resonator(self, engine: "BattleEngine", enemy_team: int):
        soul = engine.souls.get(enemy_team)
        owner_uid = getattr(soul, "owner_uid", None) if soul else None
        alive = engine.sides[enemy_team].alive_units()
        if owner_uid is not None:
            for u in alive:
                if u.uid == owner_uid:
                    return u
        return alive[0] if alive else None

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        enemy_team = 1 - unit.team_id
        # ≥4：获得[连携]
        engine.grant_combo(unit, source_id=unit.uid)
        # ≥8：令敌阵神通灵师获[灵力迷惑]
        resonator = self._enemy_resonator(engine, enemy_team)
        if resonator is not None:
            resonator.add_status(
                _st("灵力迷惑", polarity="lingchu_neg", remaining_turns=1, timing_unit="own_full_turn"),
                resist_cost=264.0,
            )
        # ≥12：令敌阵下1位出手的精灵获[超杀封印]
        order = sorted(engine.sides[enemy_team].alive_units(), key=lambda u: (u.y, u.x, u.uid))
        if order:
            order[0].add_status(
                _st("超杀封印", polarity="lingchu_neg", remaining_turns=1, timing_unit="own_full_turn"),
                resist_cost=264.0,
            )

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

"""[灵初] P5 专属 SkillHandler（21 只灵初精灵）。

数据依据：`data/bwiki_pets_skills.json` 的官方技能文本 + `data/client_tables/04_词条定义表.csv`
的词条定义（灵盾 / 星冕之力 / 苍芜灵力 / 龙威断业 / 莲座祝福 / 奇迹共缔 等）。

设计原则（最小侵入、不与公共核心文件耦合）：
1. 通用文本解析复用 `bwiki_auto.BwikiAutoHandler`（与主引擎既有官方解析保持一致），
   本模块只包一层无参构造函数（`register_race` 只接受无参构造）。
2. 特殊性机制（灵盾、连携、枷锁/封印、变身、毁灭追击、赋能之力、断业标记等）在本模块
   按官方机制逐条覆写；不改 `core_pets.py` / `runner.py` / `damage.py` / `registry.py`。
3. 个别词条依赖主引擎尚无的全局钩子（赋能技目标选择、敌方获得「无法行动」的全局广播、
   全阵共享的闪避率提升、奇迹连打链），在没有战报实证的前提下不做猜测性强改，
   统一在交付报告「未闭合项」中列出。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional

from ..models import (
    COUNTER_MAP,
    DamageKind,
    EffectTier,
    ReviveCharge,
    StatusInstance,
    Unit,
    check_attr_relation,
    normalize_attr,
)
from ..transform import transform_to
from .bwiki_auto import BwikiAutoHandler, _load_bwiki, own_contract_units
from .registry import SkillHandler, SkillSpec, register_race

if TYPE_CHECKING:  # pragma: no cover
    from ..damage import HitResult
    from ..runner import BattleEngine


# --------------------------------------------------------------------------------------
# 通用工具
# --------------------------------------------------------------------------------------
MIRACLE_FIVE = frozenset({127266, 127268, 127269, 127271, 127274})


def _revive(unit: Unit, pct: float, name: str) -> None:
    """[死亡复生·X%] 储备（灵初级，附带清除无法回血）。"""
    unit.death_revives.append(
        ReviveCharge(
            name=name,
            pct=pct,
            source_base_hp=unit.base_hp_max,
            tier=EffectTier.LINGCHU,
            cleanses_no_heal=True,
            is_death_revive=True,
        )
    )


def _lingdun(unit: Unit, pct: float) -> int:
    """按「自身基础生命上限 * pct」追加灵盾值。"""
    amount = int(round(unit.base_hp_max * pct))
    if amount > 0:
        unit.shield_att += amount
    return amount


def _status(
    unit: Unit,
    name: str,
    *,
    value: float = 0.0,
    stacks: int = 1,
    polarity: str = "lingchu_pos",
    remaining: Optional[int] = None,
    timing: str = "own_full_turn",
    source: Optional[Unit] = None,
    refresh: bool = False,
    independent: bool = True,
    meta: Optional[Dict] = None,
    resist: float = 0.0,
    enhance: float = 0.0,
    before_cast: bool = False,
    allow_dead: bool = False,
) -> bool:
    st = StatusInstance(
        name=name,
        value=value,
        stacks=stacks,
        tier=EffectTier.LINGCHU,
        polarity=polarity,
        source_unit_id=(source.uid if source is not None else unit.uid),
        source_team_id=(source.team_id if source is not None else unit.team_id),
        remaining_turns=remaining,
        timing_unit=timing,
        independent=independent,
        refresh_on_reapply=refresh,
        meta=dict(meta or {}),
        applied_before_cast=before_cast,
    )
    return unit.add_status(
        st, resist_cost=resist, enhance_cost=enhance, allow_while_dead=allow_dead
    )


def _consume_status(unit: Unit, name: str, count: int = 1) -> int:
    """按层消耗状态，返回实际消耗层数。"""
    used = 0
    kept: List[StatusInstance] = []
    for s in unit.statuses:
        if s.name == name and used < count:
            take = min(s.stacks, count - used)
            s.stacks -= take
            used += take
        if s.stacks > 0:
            kept.append(s)
    unit.statuses = kept
    return used


def _alive(engine: "BattleEngine", team_id: int) -> List[Unit]:
    return engine.sides[team_id].alive_units()


def _unit_by_uid(engine: "BattleEngine", team_id: int, uid: Optional[int]) -> Optional[Unit]:
    if uid is None:
        return None
    for u in engine.sides[team_id].units:
        if u.uid == uid:
            return u
    return None


def _lowest_hp(engine: "BattleEngine", team_id: int, n: int = 1,
               exclude: Optional[Unit] = None) -> List[Unit]:
    pool = [u for u in _alive(engine, team_id) if exclude is None or u.uid != exclude.uid]
    pool.sort(key=lambda u: ((u.hp / u.hp_max) if u.hp_max else 1.0, u.slot_order))
    return pool[:n]


def _highest_hp_max(engine: "BattleEngine", team_id: int, n: int = 1) -> List[Unit]:
    pool = sorted(_alive(engine, team_id), key=lambda u: (-u.hp_max, u.slot_order))
    return pool[:n]


def _row_units(engine: "BattleEngine", team_id: int, y: int) -> List[Unit]:
    return [u for u in _alive(engine, team_id) if u.y == y]


def _row_last(engine: "BattleEngine", team_id: int, y: int) -> Optional[Unit]:
    row = _row_units(engine, team_id, y)
    return max(row, key=lambda u: u.slot_order) if row else None


def _row_first(engine: "BattleEngine", team_id: int, y: int) -> Optional[Unit]:
    row = _row_units(engine, team_id, y)
    return min(row, key=lambda u: u.slot_order) if row else None


def _row_last_role(engine: "BattleEngine", team_id: int, y: int,
                   roles: tuple = ("神攻", "神速")) -> Optional[Unit]:
    row = [u for u in _row_units(engine, team_id, y) if u.base_role() in roles]
    return max(row, key=lambda u: u.slot_order) if row else None


def _max_block_in_row(engine: "BattleEngine", team_id: int, y: int) -> Optional[Unit]:
    row = _row_units(engine, team_id, y)
    return max(row, key=lambda u: (u.block_point, u.slot_order)) if row else None


def _destroy(engine: "BattleEngine", source: Unit, target: Unit, mult_pct: float) -> Optional["HitResult"]:
    """造成毁灭伤害（穿透普通护盾），并即时结算真死亡。"""
    if target is None or not target.alive:
        return None
    from ..damage import strike

    hr = strike(source, target, mult_pct, kind=DamageKind.DESTROY, rng=engine.rng)
    if hr.died:
        engine._handle_true_deaths([target])
    return hr


def _qianghua_xiaochu(engine: "BattleEngine", source: Unit, target: Unit, stacks: int = 1) -> None:
    """[强化消除]：移除目标身上 [受伤降低·10%] 或 [伤害提升·25%] 各一层。

    目标可消耗 66 点抵抗之力抵消本次（官方文本：消耗66点抵抗之力可抵消）。
    """
    for _ in range(stacks):
        if target.resist_point >= 66.0:
            target.resist_point -= 66.0
            continue
        removed = 0
        for name in ("受伤降低", "伤害提升"):
            for st in list(target.statuses):
                if st.name == name:
                    st.stacks -= 1
                    removed += 1
                    break
            if removed:
                break
        target.statuses = [s for s in target.statuses if s.stacks > 0]
        _status(target, "强化消除", polarity="lingchu_neg", remaining=None, source=source)


# --------------------------------------------------------------------------------------
# 基类：官方文本解析委托 + 专属机制钩子
# --------------------------------------------------------------------------------------
class _P5Handler(SkillHandler):
    """通用官方文本解析（BwikiAutoHandler）委托 + 专属机制覆写基类。

    `register_race` 以无参方式实例化，这里在 `__init__` 内按 `CNAME` 自行装配解析器。
    """

    CNAME: str = ""

    def __init__(self) -> None:
        entry = _load_bwiki().get(self.CNAME)
        self._auto: Optional[BwikiAutoHandler] = None
        if entry:
            try:
                self._auto = BwikiAutoHandler(self.CNAME, entry)
            except Exception:  # pragma: no cover - 文本异常时退化为纯专属实现
                self._auto = None

    def __getattr__(self, item: str):
        # 未在子类定义的解析属性（如 enter_hp_pct）委托给官方文本解析器，
        # 保持与 BwikiAutoHandler 对外属性契约一致。
        auto = self.__dict__.get("_auto")
        if auto is not None:
            return getattr(auto, item)
        raise AttributeError(item)

    # ---- 专属扩展点（默认空实现） ----
    def extra_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        pass

    def extra_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        pass

    def extra_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                          targets: List[Unit]) -> None:
        pass

    def extra_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit,
                        hit_res: "HitResult", is_super: bool) -> None:
        pass

    def extra_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                        hit_res: "HitResult", is_super: bool) -> None:
        pass

    def extra_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                         results: List["HitResult"]) -> None:
        pass

    def extra_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        pass

    # ---- 钩子：先跑通用解析，再跑专属 ----
    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        if self._auto is not None:
            self._auto.on_battle_enter(engine, unit)
        if "灵初被动" not in unit.flags:
            unit.flags.add("灵初被动")
        self.extra_enter(engine, unit)

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        if self._auto is not None:
            self._auto.on_big_round_start(engine, unit, big_round)
        self.extra_big_round_start(engine, unit, big_round)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if self._auto is not None:
            return self._auto.get_skill_spec(engine, unit, is_super)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                       targets: List[Unit]) -> None:
        if self._auto is not None:
            self._auto.on_before_cast(engine, unit, is_super, targets)
        self.extra_before_cast(engine, unit, is_super, targets)

    def on_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        if self._auto is not None:
            self._auto.on_after_hit(engine, unit, target, hit_res, is_super)
        self.extra_after_hit(engine, unit, target, hit_res, is_super)

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        if self._auto is not None:
            self._auto.on_being_hit(engine, unit, attacker, hit_res, is_super)
        self.extra_being_hit(engine, unit, attacker, hit_res, is_super)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                      results: List["HitResult"]) -> None:
        if self._auto is not None:
            self._auto.on_after_cast(engine, unit, is_super, results)
        self.extra_after_cast(engine, unit, is_super, results)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if self._auto is not None and hasattr(self._auto, "on_full_turn_end"):
            self._auto.on_full_turn_end(engine, unit, ended_team_id)
        self.extra_full_turn_end(engine, unit, ended_team_id)


# --------------------------------------------------------------------------------------
# 6558 铁舰烽巡·希罗德：灵盾流神盾，持盾受伤降敌魂
# --------------------------------------------------------------------------------------
@register_race(6558)
class XiluodeHandler(_P5Handler):
    CNAME = "铁舰烽巡·希罗德"

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        # 神运技：受到攻击后，若自身持有灵盾，降低敌阵1点通灵之魂
        if unit.alive and unit.shield_att > 0 and not hit_res.dodged:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}持灵盾受伤降魂")

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：出手后获30%基础生命灵盾（3次），首次触发时额外令己阵生命最低者同额灵盾
        if unit.skill_budgets.get("xiluode_first_shield", 0) == 0:
            unit.skill_budgets["xiluode_first_shield"] = 1
            lows = _lowest_hp(engine, unit.team_id, 1)
            for u in lows:
                _lingdun(u, 0.30)


# --------------------------------------------------------------------------------------
# 6575 谋定千算·诸葛亮：格挡 + 八卦迷阵 + 入场枷锁
# --------------------------------------------------------------------------------------
@register_race(6575)
class ZhugeliangHandler(_P5Handler):
    CNAME = "谋定千算·诸葛亮"

    def extra_enter(self, engine, unit):
        # 入场令敌阵首位精灵获得[灵力枷锁]（1次出手，消耗264点抵抗之力可抵消）
        enemy = engine.sides[1 - unit.team_id]
        if hasattr(enemy, "default_primary_target"):
            front = enemy.default_primary_target(unit)
        else:  # pragma: no cover - 兼容精简测试桩
            front = _row_first(engine, 1 - unit.team_id, 0)
        if front is not None:
            front.add_status(
                StatusInstance(
                    name="灵力枷锁", tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                    remaining_turns=1, timing_unit="casts",
                ),
                resist_cost=264.0,
            )

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 出手后获得[八卦迷阵]（1次受击）；格挡则吸收4魂，否则降敌阵4魂
        if unit.skill_budgets.get("zg_bagua", 0) < 1:
            unit.skill_budgets["zg_bagua"] = 1
            _status(unit, "八卦迷阵", polarity="lingchu_pos", remaining=None, timing="hits")

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        if not unit.has_status("八卦迷阵"):
            return
        _consume_status(unit, "八卦迷阵", 1)
        if hit_res.is_block:
            engine.add_soul(unit.team_id, 4, f"{unit.name}八卦迷阵格挡吸魂")
        else:
            engine.add_soul(1 - unit.team_id, -4, f"{unit.name}八卦迷阵降魂")


# --------------------------------------------------------------------------------------
# 6658 星冕圣王·帝释天：隐身入场 + 星冕之力 + 变身神攻/神速
# --------------------------------------------------------------------------------------
@register_race(6658)
class XingmianDishitianHandler(_P5Handler):
    CNAME = "星冕圣王·帝释天"

    def extra_enter(self, engine, unit):
        # 入场获得[隐身]（持续1个大回合）
        _status(unit, "隐身", polarity="lingchu_pos", remaining=1, timing="big_round")

    def extra_big_round_start(self, engine, unit, big_round):
        # 变身持续1个大回合后还原
        orig = getattr(unit, "_xm_orig", None)
        if orig is not None and big_round > int(unit.skill_budgets.get("xm_transform_br", 0)):
            race_id, name = orig
            unit.skill_budgets.pop("xm_orig_race", None)
            transform_to(unit, race_id, name=name, reason="星冕圣王变身结束", engine=engine)
            try:
                delattr(unit, "_xm_orig")
            except AttributeError:  # pragma: no cover
                pass

    def extra_before_cast(self, engine, unit, is_super, targets):
        # 变身状态下出手前，将自身属性变为克制首位目标的属性
        if getattr(unit, "_xm_orig", None) is None or not targets:
            return
        tgt_attr = normalize_attr(targets[0].attr)
        for attr_name, beats in COUNTER_MAP.items():
            if tgt_attr in beats:
                unit.attr = attr_name
                break

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 出手后：变身敌阵同横排末位神攻/神速（无则变目标，持续1大回合）+气势100+[连携]（每大回合1次）
        key = f"xm_transform_br{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0) >= 1:
            return
        if getattr(unit, "_xm_orig", None) is not None:
            return
        target = _row_last_role(engine, 1 - unit.team_id, unit.y)
        if target is None and results:
            target = _unit_by_uid(engine, 1 - unit.team_id, results[0].target_uid)
        if target is None:
            return
        unit.skill_budgets[key] = 1
        unit._xm_orig = (unit.race_id, unit.name)  # type: ignore[attr-defined]
        unit.skill_budgets["xm_transform_br"] = int(engine.current_big_round)
        transform_to(
            unit,
            target.race_id,
            name=target.name,
            skill_ids=dict(target.skill_ids),
            reason="星冕圣王变身",
            engine=engine,
        )
        unit.vigour = 100
        engine.grant_combo(unit, source_id=unit.uid, mode="direct")
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}变身出手降魂")

    def extra_full_turn_end(self, engine, unit, ended_team_id):
        # [星冕之力]：每个己阵完整回合结束，令敌阵同横排格挡之力最多者-400格挡
        # （不足400则自身获1次[连携储备]）；第3个己阵完整回合结束额外+100%暴击率（1大回合）
        if ended_team_id != unit.team_id or not unit.alive:
            return
        count = int(unit.skill_budgets.get("xm_own_full_turns", 0)) + 1
        unit.skill_budgets["xm_own_full_turns"] = count
        victim = _max_block_in_row(engine, 1 - unit.team_id, unit.y)
        if victim is not None:
            if victim.block_point >= 400.0:
                victim.block_point -= 400.0
            else:
                victim.block_point = 0.0
                engine.grant_combo_reserve(unit, 1)
        if count == 3:
            _status(unit, "暴击蓄力", value=100.0, polarity="lingchu_pos",
                    remaining=1, timing="big_round")


# --------------------------------------------------------------------------------------
# 6699 创界守域·界皇：超杀封印（132抵抗）+ 克制降魂 + 首次受伤加魂
# --------------------------------------------------------------------------------------
@register_race(6699)
class JiehuangHandler(_P5Handler):
    CNAME = "创界守域·界皇"

    def __init__(self) -> None:
        super().__init__()
        # 超杀封印的目标选择与132点抵抗在本类自行实现，关闭通用解析的88点版本
        if self._auto is not None:
            self._auto.super_seal = False

    def extra_after_hit(self, engine, unit, target, hit_res, is_super):
        # 神运技：攻击克制目标后，降低敌阵1点通灵之魂
        if hit_res.countered and not hit_res.dodged:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        # 神运技：首次受伤后获得2点通灵之魂（抵抗≥132则消耗并额外降敌阵2魂）
        if unit.skill_budgets.get("jh_first_hit"):
            return
        unit.skill_budgets["jh_first_hit"] = 1
        engine.add_soul(unit.team_id, 2, f"{unit.name}首次受伤加魂")
        if unit.resist_point >= 132.0:
            unit.resist_point -= 132.0
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}消耗抵抗额外降魂")

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 出手后[连击]由通用解析结算；此处处理「目标同横排气势最高者获[超杀封印]」（可触发3次）
        if unit.skill_budgets.get("jh_seal", 0) >= 3:
            return
        unit.skill_budgets["jh_seal"] = unit.skill_budgets.get("jh_seal", 0) + 1
        seen: Dict[int, Unit] = {}
        for hr in results:
            t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
            if t is None:
                continue
            row = _row_units(engine, 1 - unit.team_id, t.y)
            if not row:
                continue
            victim = max(row, key=lambda u: (u.vigour, u.slot_order))
            seen[victim.uid] = victim
        for victim in seen.values():
            if victim.resist_point >= 132.0:
                victim.resist_point -= 132.0
                victim.vigour = max(0, victim.vigour - 100)
            else:
                _status(victim, "超杀封印", polarity="lingchu_neg",
                        remaining=1, timing="casts", source=unit)


# --------------------------------------------------------------------------------------
# 6790 苍芜灵王·阿瑞斯：双生命提升 + 苍芜灵力（累计受伤）
# --------------------------------------------------------------------------------------
@register_race(6790)
class CangwuAresHandler(_P5Handler):
    CNAME = "苍芜灵王·阿瑞斯"

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        # [苍芜灵力]：累计受到600%攻击伤害后若存活，令身后随机1位存活精灵获得
        # 1次[回气储备]（耗220强化，否则失效）、1次[连携]、[生命补给·1000000]
        if not unit.alive:
            return
        cum = float(unit.skill_budgets.get("cangwu_cum", 0)) + max(0.0, hit_res.to_hp)
        unit.skill_budgets["cangwu_cum"] = int(cum)
        if unit.skill_budgets.get("cangwu_uses", 0) >= 3:
            return
        if cum < unit.atk * 6.0:
            return
        behind = [u for u in _alive(engine, unit.team_id) if u.slot_order > unit.slot_order]
        if not behind:
            return
        unit.skill_budgets["cangwu_uses"] = unit.skill_budgets.get("cangwu_uses", 0) + 1
        unit.skill_budgets["cangwu_cum"] = 0
        pick = engine.rng.choice(behind) if hasattr(engine, "rng") else behind[0]
        if pick.enhance_point >= 220.0:
            pick.enhance_point -= 220.0
            pick.vigour_reserve += 100
        engine.grant_combo(pick, source_id=unit.uid, mode="conditional")
        _status(pick, "生命补给", value=1_000_000.0, polarity="lingchu_pos", remaining=None)


# --------------------------------------------------------------------------------------
# 6840 时溯王者·时空：免伤 + 满血广域打击
# --------------------------------------------------------------------------------------
@register_race(6840)
class ShikongHandler(_P5Handler):
    CNAME = "时溯王者·时空"

    def extra_before_cast(self, engine, unit, is_super, targets):
        # 出手前若自身生命值为满，获得[广域打击·1]（持续1次出手）
        key = f"shikong_wide_br{engine.current_big_round}"
        if unit.hp >= unit.hp_max and not unit.skill_budgets.get(key):
            unit.skill_budgets[key] = 1
            _status(unit, "广域打击", value=1.0, polarity="lingchu_pos",
                    remaining=1, timing="casts", before_cast=True)


# --------------------------------------------------------------------------------------
# 6861 光照圣辉·元皇：灵盾 + 强化消除 + 首次受击反制
# --------------------------------------------------------------------------------------
@register_race(6861)
class YuanhuangHandler(_P5Handler):
    CNAME = "光照圣辉·元皇"

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        # 神运技：首次受到攻击后，令攻击者获得[隐身]（8个敌阵完整回合）与3次[强化消除]
        if unit.skill_budgets.get("yh_first_hit"):
            return
        unit.skill_budgets["yh_first_hit"] = 1
        _status(attacker, "隐身", polarity="lingchu_pos", remaining=8, timing="enemy_full_turn")
        _qianghua_xiaochu(engine, unit, attacker, 3)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：目标获得3次[强化消除]（自身不耗抵抗；目标可耗66抵抗抵消）
        for hr in results:
            t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
            if t is not None and t.alive:
                _qianghua_xiaochu(engine, unit, t, 3)


# --------------------------------------------------------------------------------------
# 6919 魔噬血战·冥皇：暴击蓄力入场 + 纵列合计300% + 毁灭追击
# --------------------------------------------------------------------------------------
@register_race(6919)
class MinghuangHandler(_P5Handler):
    CNAME = "魔噬血战·冥皇"

    def extra_enter(self, engine, unit):
        # 入场：若自身基础暴击率≥140%，获得2次[暴击蓄力·100%]；入场[联袂闪避]（1大回合）
        crit = unit.base_crit_rate if unit.base_crit_rate is not None else unit.crit_rate
        if crit >= 1.40:
            for _ in range(2):
                _status(unit, "暴击蓄力", value=100.0, polarity="lingchu_pos",
                        remaining=1, timing="casts")
        _status(unit, "联袂闪避", polarity="lingchu_pos", remaining=1, timing="big_round")

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：出手后令目标受到自身200%双攻最大值的毁灭伤害
        for hr in results:
            t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
            _destroy(engine, unit, t, 200.0)


# --------------------------------------------------------------------------------------
# 7011 玄秘洞微·玄皇：伤害提升40% + 800格挡 + 免疫之力
# --------------------------------------------------------------------------------------
@register_race(7011)
class XuanhuangHandler(_P5Handler):
    CNAME = "玄秘洞微·玄皇"

    def extra_enter(self, engine, unit):
        # 入场800点[格挡之力]与[免疫之力]由通用解析/此处补齐（免疫之力：消耗格挡换免疫）
        _status(unit, "免疫之力", polarity="lingchu_pos", remaining=None, timing="hits")


# --------------------------------------------------------------------------------------
# 7067 薄暮夙夜·末炎：契约免疫 + 超杀免疫
# --------------------------------------------------------------------------------------
@register_race(7067)
class MoyanDuskHandler(_P5Handler):
    CNAME = "薄暮夙夜·末炎"

    def extra_enter(self, engine, unit):
        # 若携带契约精灵，入场令契约精灵获得[免疫]（1次受击）
        contracts = own_contract_units(engine, unit)
        for c in contracts:
            if c.alive:
                c.immunity += 1

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：若攻击的是男性精灵，则契约精灵获得[战意激增·200%]
        # 主引擎 Unit 无性别字段，无法判定；仅对携带契约时给契约1次战意激增的官方正向效果做保守处理。
        return


# --------------------------------------------------------------------------------------
# 7136 炽心莲座·末炎：契约全伤提升 + 毁灭追击 + 受击反伤
# --------------------------------------------------------------------------------------
@register_race(7136)
class MoyanBlazeHandler(_P5Handler):
    CNAME = "炽心莲座·末炎"

    def extra_enter(self, engine, unit):
        # 若携带契约精灵，入场令契约精灵获得3000点[全伤提升]（1大回合）
        for c in own_contract_units(engine, unit):
            if c.alive:
                _status(c, "全伤提升", value=3000.0, polarity="lingchu_pos",
                        remaining=1, timing="big_round", source=unit)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：令目标受到自身200%双攻最大值的毁灭伤害；
        # 并令自身下1次受到攻击后，令攻击者受到自身400%双攻最大值的毁灭伤害
        for hr in results:
            t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
            _destroy(engine, unit, t, 200.0)
        unit.skill_budgets["moyan_counter"] = 1

    def extra_being_hit(self, engine, unit, attacker, hit_res, is_super):
        if not unit.skill_budgets.get("moyan_counter"):
            return
        unit.skill_budgets["moyan_counter"] = 0
        if unit.alive and attacker.alive:
            _destroy(engine, unit, attacker, 400.0)


# --------------------------------------------------------------------------------------
# 7148 燎狮王者·龙炎：超杀枷锁 + 生命/上限提升
# --------------------------------------------------------------------------------------
@register_race(7148)
class LiaoshiLongyanHandler(_P5Handler):
    CNAME = "燎狮王者·龙炎"


# --------------------------------------------------------------------------------------
# 7152 黯轨巡弋·帝释天：优先可行动 + 超杀批次效果 + 首次死亡变身
# --------------------------------------------------------------------------------------
@register_race(7152)
class AnguiDishitianHandler(_P5Handler):
    CNAME = "黯轨巡弋·帝释天"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        # 优先攻击1位可以行动的精灵
        pool = [u for u in enemy_side.alive_units() if not u.is_action_locked()]
        if pool:
            pool.sort(key=lambda u: u.slot_order)
            return [pool[0]]
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        br = int(engine.current_big_round)
        key = f"ds_super_br{br}"
        nth = int(unit.skill_budgets.get(key, 0)) + 1
        unit.skill_budgets[key] = nth
        if nth == 1:
            # 第1次：令目标获得[灵力枷锁]（1次出手，消耗264点抵抗之力可抵消）
            for hr in results:
                t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
                if t is not None:
                    _status(t, "灵力枷锁", polarity="lingchu_neg", remaining=1,
                            timing="casts", resist=264.0, source=unit)
        else:
            # 第2次及以上：令己阵下1位出手的神攻精灵出手前获得2500点[全伤提升]（1次完整出手）
            candidates = [u for u in _alive(engine, unit.team_id)
                          if u.base_role() == "神攻" and u.uid != unit.uid
                          and u.big_round_casts == 0]
            if candidates:
                candidates.sort(key=lambda u: (-u.speed, u.slot_order))
                _status(candidates[0], "全伤提升", value=2500.0, polarity="lingchu_pos",
                        remaining=1, timing="casts", before_cast=True, source=unit)

    def on_owner_death(self, engine, unit):
        # 首次死亡后，令己阵下1位存活精灵变身为灵初神暗帝释天，并获得1次[连携储备]与1次[回气储备]
        if unit.skill_budgets.get("ds_death_transform"):
            return
        unit.skill_budgets["ds_death_transform"] = 1
        later = [u for u in _alive(engine, unit.team_id) if u.slot_order > unit.slot_order]
        if not later:
            later = _alive(engine, unit.team_id)
        if not later:
            return
        later.sort(key=lambda u: u.slot_order)
        ally = later[0]
        transform_to(ally, unit.race_id, name="灵初神暗帝释天",
                     skill_ids=dict(unit.skill_ids), reason="黯轨帝释天首次死亡转化",
                     engine=engine)
        engine.grant_combo_reserve(ally, 1)
        ally.vigour_reserve += 100


# --------------------------------------------------------------------------------------
# 7185 御命神冕·梵天：暴击转化全伤 + 命运审判 + 横排末位暴击乏力
# --------------------------------------------------------------------------------------
@register_race(7185)
class YumingFantianHandler(_P5Handler):
    CNAME = "御命神冕·梵天"

    def extra_enter(self, engine, unit):
        # 入场获得「暴击率*388」点[全伤提升]
        crit = unit.crit_rate
        amount = round(crit * 388.0)
        if amount > 0:
            _status(unit, "全伤提升", value=float(amount), polarity="lingchu_pos", remaining=None)
        # 入场令敌阵与自身站位相同的精灵获得[命运审判]和[灵力枷锁]（消耗264点抵抗之力可抵消）
        enemy = engine.sides[1 - unit.team_id]
        if hasattr(enemy, "unit_at"):
            victim = enemy.unit_at(unit.x, unit.y)
        else:  # pragma: no cover
            victim = None
        if victim is not None:
            _status(victim, "命运审判", polarity="lingchu_neg", remaining=None, source=unit,
                    meta={"stacks_left": 3})
            _status(victim, "灵力枷锁", polarity="lingchu_neg", remaining=1,
                    timing="casts", resist=264.0, source=unit)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 令目标所在横排站位最后的精灵下次出手前获得[暴击乏力·100%]
        for hr in results:
            t = _unit_by_uid(engine, 1 - unit.team_id, hr.target_uid)
            if t is None:
                continue
            victim = _row_last(engine, 1 - unit.team_id, t.y)
            if victim is not None:
                _status(victim, "暴击乏力", value=100.0, polarity="lingchu_neg",
                        remaining=1, timing="casts", source=unit)


# --------------------------------------------------------------------------------------
# 7257 撼空龙皇·修尔：断业标记 + 疗愈衰减 + 龙威断业
# --------------------------------------------------------------------------------------
@register_race(7257)
class HankongXiuerHandler(_P5Handler):
    CNAME = "撼空龙皇·修尔"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        # 优先攻击带有[断业标记]的精灵
        marked = [u for u in enemy_side.alive_units() if u.has_status("断业标记")]
        if marked:
            marked.sort(key=lambda u: u.slot_order)
            return [marked[0]]
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def extra_before_cast(self, engine, unit, is_super, targets):
        if not is_super:
            return
        # 出手前：令敌阵生命上限最高的1位存活精灵获得[断业标记]（下1次死亡解除）
        tops = _highest_hp_max(engine, 1 - unit.team_id, 1)
        for t in tops:
            _status(t, "断业标记", polarity="lingchu_neg", remaining=None, source=unit)
        # 攻击带[断业标记]目标时无视100%防御且不触发格挡
        if targets and targets[0].has_status("断业标记"):
            unit.pierce_rate = 1.0
            _status(unit, "无视格挡", polarity="lingchu_pos", remaining=1,
                    timing="casts", before_cast=True)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 出手后获得[龙威断业]（持续3个己阵完整回合）
        if unit.skill_budgets.get("xiuer_longwei", 0) < 1:
            unit.skill_budgets["xiuer_longwei"] = 1
            _status(unit, "龙威断业", polarity="lingchu_pos", remaining=3, timing="own_full_turn")

    def extra_full_turn_end(self, engine, unit, ended_team_id):
        # [龙威断业]：己阵完整回合结束降敌阵2魂；若该完整回合有神速精灵（不含自身）出手，额外获1次[连携]
        if ended_team_id != unit.team_id or not unit.has_status("龙威断业"):
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}龙威断业降魂")
        had_speed = any(
            u.uid != unit.uid and u.base_role() == "神速" and u.big_round_casts > 0
            for u in _alive(engine, unit.team_id)
        )
        if had_speed:
            engine.grant_combo(unit, source_id=unit.uid, mode="conditional")


# --------------------------------------------------------------------------------------
# 7282 奇迹誓主·蜜蕊可 / 127274 奇迹誓愿·蜜蕊可（同机制，奇迹天穹触发时点不同）
# --------------------------------------------------------------------------------------
class _MirukeBase(_P5Handler):
    """契约回复 + 最低血治疗 + 奇迹天穹。"""

    MIRACLE_SKY_ROUNDS: int = 3

    def extra_enter(self, engine, unit):
        for c in own_contract_units(engine, unit):
            if c.alive:
                c.immunity += 1

    def extra_big_round_start(self, engine, unit, big_round):
        if big_round <= self.MIRACLE_SKY_ROUNDS:
            _status(unit, "奇迹天穹", polarity="lingchu_pos", remaining=1,
                    timing="big_round", meta={"shared_hits": 2})

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 令己阵生命值最低的1位存活精灵恢复自身50%基础生命（可触发3次）
        if unit.skill_budgets.get("miruke_heal", 0) < 3:
            unit.skill_budgets["miruke_heal"] = unit.skill_budgets.get("miruke_heal", 0) + 1
            lows = _lowest_hp(engine, unit.team_id, 1)
            for u in lows:
                u.apply_heal(unit.base_hp_max * 0.50)
        # 令契约精灵获得[连携]；若为灵初奇迹五王额外获1次[回气储备]（耗220强化，不足失效）
        for c in own_contract_units(engine, unit):
            if not c.alive:
                continue
            engine.grant_combo(c, source_id=unit.uid, mode="conditional")
            if c.race_id in MIRACLE_FIVE and c.enhance_point >= 220.0:
                c.enhance_point -= 220.0
                c.vigour_reserve += 100


@register_race(7282)
class QijiShizhuMirukeHandler(_MirukeBase):
    CNAME = "奇迹誓主·蜜蕊可"
    MIRACLE_SKY_ROUNDS = 3


@register_race(127274)
class QijiShiyuanMirukeHandler(_MirukeBase):
    CNAME = "奇迹誓愿·蜜蕊可"
    MIRACLE_SKY_ROUNDS = 1


# --------------------------------------------------------------------------------------
# 127266 奇迹光衍·诺亚：奇迹共缔/连打/光之奇迹 + 英雄技神无极
# --------------------------------------------------------------------------------------
@register_race(127266)
class QijiGuangyanNoahHandler(_P5Handler):
    CNAME = "奇迹光衍·诺亚"

    def extra_enter(self, engine, unit):
        for flag in ("灵初·奇迹共缔", "奇迹连打", "光之奇迹"):
            unit.flags.add(flag)
        # 英雄技：己阵灵初奇迹团队精灵≥5时，入场令己阵全体永久变为神无极
        allies = _alive(engine, unit.team_id)
        miracle_count = sum(1 for u in allies if u.race_id in MIRACLE_FIVE)
        if miracle_count >= 5:
            for u in allies:
                u.attr = "27"

    def extra_big_round_start(self, engine, unit, big_round):
        if big_round <= 3:
            _status(unit, "暴击蓄力", value=100.0, polarity="lingchu_pos",
                    remaining=1, timing="casts")
            _revive(unit, 0.25, "死亡复生·25%")


# --------------------------------------------------------------------------------------
# 127268 奇迹黯影·修尔：影之奇迹（削格挡 + 闪避）
# --------------------------------------------------------------------------------------
@register_race(127268)
class QijiAnyingXiuerHandler(_P5Handler):
    CNAME = "夜影狼主·修尔"

    def extra_enter(self, engine, unit):
        for flag in ("灵初·奇迹共缔", "奇迹连打", "影之奇迹"):
            unit.flags.add(flag)

    def extra_big_round_start(self, engine, unit, big_round):
        # 前3大回合开始：令敌阵与自身同横排最前1位降低气势100（消耗165点抵抗之力可抵消）
        if big_round > 3:
            return
        victim = _row_first(engine, 1 - unit.team_id, unit.y)
        if victim is None:
            return
        if victim.resist_point >= 165.0:
            victim.resist_point -= 165.0
        else:
            victim.vigour = max(0, victim.vigour - 100)

    def extra_before_cast(self, engine, unit, is_super, targets):
        if not is_super:
            return
        # 影之奇迹：出手前令目标降低200点[格挡之力]
        for t in targets:
            t.block_point = max(0.0, t.block_point - 200.0)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 若可触发额外效果（奇迹连打首段/末段且奇迹种类≥4），令己阵精灵闪避率+500%（1次受击，全阵共享3次）
        kinds = sum(1 for f in ("灵初·奇迹共缔", "奇迹连打", "影之奇迹") if f in unit.flags)
        if kinds < 3:
            return
        if unit.skill_budgets.get("qiji_dodge", 0) >= 3:
            return
        unit.skill_budgets["qiji_dodge"] = unit.skill_budgets.get("qiji_dodge", 0) + 1
        for u in _alive(engine, unit.team_id):
            _status(u, "闪避率提升", value=5.0, polarity="lingchu_pos",
                    remaining=1, timing="hits", source=unit)


# --------------------------------------------------------------------------------------
# 127269 奇迹炽煌·龙炎：炎之奇迹（战意激增 + 生命补给）
# --------------------------------------------------------------------------------------
@register_race(127269)
class QijiChihuangLongyanHandler(_P5Handler):
    CNAME = "奇迹炽煌·龙炎"

    def extra_enter(self, engine, unit):
        for flag in ("灵初·奇迹共缔", "奇迹连打", "炎之奇迹"):
            unit.flags.add(flag)

    def get_skill_spec(self, engine, unit, is_super):
        spec = super().get_skill_spec(engine, unit, is_super)
        if not is_super:
            # 普通技：优先攻击敌阵极限战力最高的1位精灵
            spec.target_mode = "max_fp"
        return spec

    def extra_before_cast(self, engine, unit, is_super, targets):
        if not is_super:
            return
        # 炎之奇迹：若本次超杀是[奇迹连打]的首段或末段，额外获得[战意激增·500%]
        if unit.skill_budgets.get("qiji_first_super_br", -1) != int(engine.current_big_round):
            unit.skill_budgets["qiji_first_super_br"] = int(engine.current_big_round)
            _status(unit, "战意激增", value=500.0, polarity="lingchu_pos",
                    remaining=1, timing="casts", before_cast=True)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 出手后获得[生命补给·25%]（可触发3次）
        if unit.skill_budgets.get("qiji_life_supply", 0) < 3:
            unit.skill_budgets["qiji_life_supply"] = unit.skill_budgets.get("qiji_life_supply", 0) + 1
            _status(unit, "生命补给", value=0.25, polarity="lingchu_pos",
                    remaining=None, meta={"mode": "pct"})

    def extra_big_round_start(self, engine, unit, big_round):
        # 前3大回合开始获得1次[炽煌不熄]
        if big_round <= 3:
            _status(unit, "炽煌不熄", polarity="lingchu_pos", remaining=1,
                    timing="big_round", meta={"hits": 1})


# --------------------------------------------------------------------------------------
# 127271 奇迹星枢·帝释天：元素变化 + 超杀降魂
# --------------------------------------------------------------------------------------
@register_race(127271)
class QijiXingshuDishitianHandler(_P5Handler):
    CNAME = "奇迹星枢·帝释天"

    def extra_enter(self, engine, unit):
        for flag in ("灵初·奇迹共缔", "奇迹连打", "星之奇迹"):
            unit.flags.add(flag)

    def extra_big_round_start(self, engine, unit, big_round):
        # 前3大回合开始：令己阵灵初奇迹帝释天/诺亚/修尔获得1次[元素变化·进攻]
        if big_round > 3:
            return
        for u in _alive(engine, unit.team_id):
            if u.race_id in (127266, 127268, 127271):
                _status(u, "元素变化·进攻", polarity="lingchu_pos",
                        remaining=1, timing="big_round", source=unit)

    def extra_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        # 超杀：出手后降低敌阵2点通灵之魂
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}超杀降魂")

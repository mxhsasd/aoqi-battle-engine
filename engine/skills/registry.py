from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Dict, List, Optional

from ..field import Side, select_adjacent
from ..models import DamageKind, Unit

if TYPE_CHECKING:
    from ..damage import HitResult
    from ..runner import BattleEngine


@dataclass
class SkillSpec:
    mult_pct: float = 200.0
    total_share: bool = False       # True=合计造成X%（均分）
    segments: int = 1
    kind: DamageKind = DamageKind.ATTACK
    target_mode: str = "front"      # front | max_fp | adjacent | col | row | all
    target_count: int = 1
    ignore_focus: bool = False
    instant_kill_flat: float = 0.0
    attack_type: Optional[str] = None
    support_only: bool = False       # 纯辅助施法：不选择敌方目标、不结算伤害
    vigour_absorb: int = 0           # 命中后定额获得，目标最多扣到0
    secondary_mult_pct: Optional[float] = None


class SkillHandler:
    """精灵技能钩子基类"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        pass

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        pass

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=400.0 if unit.is_lingchu() else 200.0)
        return SkillSpec(mult_pct=200.0 if unit.is_lingchu() else 100.0)

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: Side,
    ) -> List[Unit]:
        if spec.target_mode == "max_fp":
            t = enemy_side.max_fp_target()
            return [t] if t else []
        if spec.target_mode == "adjacent":
            primary = enemy_side.default_primary_target(unit)
            if not primary:
                return []
            adj = select_adjacent(enemy_side, primary, count=max(0, spec.target_count - 1), rng=engine.rng)
            return [primary] + adj
        if spec.target_mode == "col":
            primary = enemy_side.default_primary_target(unit)
            if not primary:
                return []
            return [u for u in enemy_side.alive_units() if u.x == primary.x]
        if spec.target_mode == "row":
            primary = enemy_side.default_primary_target(unit)
            if not primary:
                return []
            return [u for u in enemy_side.alive_units() if u.y == primary.y]
        if spec.target_mode == "all":
            return enemy_side.alive_units()
        if spec.target_mode == "multi":
            primary = enemy_side.default_primary_target(unit)
            if not primary:
                return []
            out: List[Unit] = [primary]
            others = sorted(
                [u for u in enemy_side.alive_units() if u.uid != primary.uid and not u.has_status("隐身")],
                key=lambda u: (u.y, u.x, u.uid),
            )
            for u in others:
                if len(out) >= spec.target_count:
                    break
                out.append(u)
            return out
        t = enemy_side.default_primary_target(unit)
        return [t] if t else []

    def on_before_cast(
        self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]
    ) -> None:
        pass

    def on_after_hit(
        self,
        engine: "BattleEngine",
        unit: Unit,
        target: Unit,
        hit_res: "HitResult",
        is_super: bool,
    ) -> None:
        pass

    def on_being_hit(
        self,
        engine: "BattleEngine",
        unit: Unit,
        attacker: Unit,
        hit_res: "HitResult",
        is_super: bool,
    ) -> None:
        pass

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        pass

    def on_heal(
        self,
        engine: "BattleEngine",
        unit: Unit,
        amount: int,
        *,
        is_revive: bool = False,
        revive_source: Optional[str] = None,
    ) -> None:
        pass

    def on_status_gained(self, engine: "BattleEngine", unit: Unit, status_name: str) -> None:
        pass

    def on_ally_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        actor: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        pass

    def on_owner_death(self, engine: "BattleEngine", unit: Unit) -> None:
        pass

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        pass

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        pass

    def on_ally_resonance(self, engine: "BattleEngine", unit: Unit, owner: Unit) -> None:
        pass


REGISTRY: Dict[int, SkillHandler] = {}
DEFAULT_HANDLER = SkillHandler()
_CANONICAL_HANDLER_MAP: Optional[Dict[str, SkillHandler]] = None


def register_race(*race_ids: int) -> Callable[[type], type]:
    def deco(cls: type) -> type:
        inst = cls()
        for rid in race_ids:
            REGISTRY[rid] = inst
        return cls
    return deco


def _ensure_canonical_map() -> Dict[str, SkillHandler]:
    global _CANONICAL_HANDLER_MAP
    if _CANONICAL_HANDLER_MAP is None:
        from ..data_loader import load_pet_stats
        db = load_pet_stats()
        by_rid = db.get("by_race_id", {})
        cmap: Dict[str, SkillHandler] = {}
        for rid, handler in REGISTRY.items():
            cname = by_rid.get(str(rid))
            if cname and cname not in cmap:
                cmap[cname] = handler
        if 6877 in REGISTRY:
            cmap["时朔天神·诺亚"] = REGISTRY[6877]
        _CANONICAL_HANDLER_MAP = cmap
    return _CANONICAL_HANDLER_MAP


def get_handler_for_unit(race_id: int, name: str = "") -> SkillHandler:
    if race_id in REGISTRY:
        return REGISTRY[race_id]
    from ..data_loader import lookup_pet_stats
    from .bwiki_auto import get_bwiki_auto_handler
    st = lookup_pet_stats(race_id, name)
    cname = st.get("canonical_name") if st else ""
    if cname:
        cmap = _ensure_canonical_map()
        if cname in cmap:
            return cmap[cname]
        auto_h = get_bwiki_auto_handler(cname)
        if auto_h is not None:
            return auto_h
    if name:
        auto_h = get_bwiki_auto_handler(name)
        if auto_h is not None:
            return auto_h
    return DEFAULT_HANDLER


def get_handler(race_id: int) -> SkillHandler:
    return get_handler_for_unit(race_id)


def resolve_attack_type(unit: Unit, is_super: bool) -> Optional[str]:
    """Use skill metadata, including canonical skins. Unknown forms stay unknown."""
    from ..data_loader import lookup_pet_stats
    from .bwiki_auto import _load_bwiki
    import re
    name = re.sub(r"^\[[^\]]+\]", "", unit.name).strip()
    entries = _load_bwiki()
    entry = entries.get(name)
    # A transformed form may have a different attack type; never borrow its base form.
    if entry is None and unit.transformed_from is None:
        stats = lookup_pet_stats(unit.race_id, unit.name)
        if stats:
            entry = entries.get(stats.get("canonical_name", ""))
    value = (entry or {}).get("skills", {}).get("超杀技属性类型" if is_super else "普通技属性类型", "")
    return {"超物攻": "physical", "超魔攻": "magical", "物攻": "physical", "魔攻": "magical"}.get(value.strip())

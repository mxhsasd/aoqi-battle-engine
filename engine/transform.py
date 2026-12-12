"""通用「精灵变身」机制：单位在战斗中的形态切换。

设计原则（最小侵入）：
- 只修改 `race_id / name / skill_ids / hp_max / hp`，保留 `uid / team_id / x / y`
  不变（`uid` 是回放对齐锚点，见 replay_compare 的 (team_id, uid) 匹配）。
- **不改写** `transformed_from` 的既有语义，避免与英雄技/试炼逻辑发生冲突；
  形态链单独记录在 `unit.form_chain`。
- 幂等：目标形态与当前一致时直接返回。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Optional

if TYPE_CHECKING:  # pragma: no cover
    from .models import Unit
    from .runner import BattleEngine


def transform_to(
    unit: "Unit",
    new_race_id: int,
    *,
    skill_ids: Optional[Dict[str, int]] = None,
    name: Optional[str] = None,
    hp_max: Optional[float] = None,
    inherit_hp_ratio: bool = True,
    keep_status: bool = True,
    keep_vigour: bool = True,
    reset_skill_budget: bool = False,
    reason: str = "",
    engine: Optional["BattleEngine"] = None,
) -> "Unit":
    """把一个单位切换到 `new_race_id` 形态。

    - `inherit_hp_ratio=True` 时按血量比例继承 (hp/hp_max)，否则保持当前 hp 数值。
    - `hp_max` 显式给出时同步更新 hp_max 与 base_hp_max（战斗上限）。
    - `keep_status/keep_vigour` 为 False 时清空对应状态（默认保留）。
    """
    if unit.race_id == new_race_id:
        return unit  # 幂等

    old_race_id = unit.race_id
    old_name = unit.name
    ratio = (unit.hp / unit.hp_max) if (unit.hp_max and unit.hp_max > 0) else 1.0

    # 记录形态链（若单位尚无该属性则动态创建）
    chain = getattr(unit, "form_chain", None)
    if not isinstance(chain, list):
        chain = []
        try:
            setattr(unit, "form_chain", chain)
        except Exception:
            pass
    if isinstance(getattr(unit, "form_chain", None), list):
        unit.form_chain.append(new_race_id)  # type: ignore[attr-defined]

    unit.race_id = new_race_id
    if name is not None:
        unit.name = name

    if skill_ids:
        unit.skill_ids.update({k: int(v) for k, v in skill_ids.items()})

    if hp_max is not None and hp_max > 0:
        unit.hp_max = float(hp_max)
        unit.base_hp_max = float(hp_max)

    if inherit_hp_ratio:
        unit.hp = min(unit.hp_max, unit.hp_max * ratio)

    if not keep_status:
        unit.statuses = []
    if not keep_vigour:
        unit.vigour = 0
    if reset_skill_budget:
        unit.skill_budgets.clear()

    if engine is not None:
        try:
            engine.log.events.append(
                f"变身 {old_name}({old_race_id}) -> {unit.name}({new_race_id})"
                + (f"：{reason}" if reason else "")
            )
        except Exception:
            pass

    return unit

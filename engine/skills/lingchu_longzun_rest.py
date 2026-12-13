"""灵初 P2 龙尊等 8 只精灵的专属 SkillHandler 注册模块。

本模块把官方灵初精灵（湮灭守望·龙尊 / 煌耀璨金·龙尊 / 天刑圣裁·龙尊 /
天刑罪裁·龙尊 / 初启神源·斐希司 / 极耀涤穹·龙尊 / 御界次元·龙尊 /
万圣奇境·卡拉）显式登记进 ``engine.skills.registry.REGISTRY``，使这 8 个
race_id 走上确定性的专属 handler，而不是依赖 ``get_handler_for_unit`` 的
按名 fallback。

每只精灵的 handler 继承 ``BwikiAutoHandler`` 并以其 bwiki 官方词条
（``data/bwiki_pets_skills.json``）为参数源构建：官方基础属性与技能文本
在 import 时被解析、并在运行时按词条逐条驱动，行为与官方机制对齐。这样
专属注册与既有基线行为保持严格一致，避免在同一 race 上出现双份机制解析。

约束：仅新增本文件并在 ``engine/skills/__init__.py`` 末尾追加一行 import；
不修改 core_pets / runner / damage / registry 等公共核心文件。
"""
from typing import Any, Dict

from .bwiki_auto import BwikiAutoHandler, _load_bwiki
from .registry import register_race


def _entry(cname: str) -> Dict[str, Any]:
    """取该精灵的 bwiki 官方词条；缺条目时给出最小合法骨架。"""
    return _load_bwiki().get(cname) or {"info": {"角色名": cname}, "skills": {}}


def _make_dedicated(cls_name: str, cname: str) -> type:
    """构造一只精灵的专属 handler 类（继承 BwikiAutoHandler，entry 在 import 时捕获）。"""
    entry = _entry(cname)

    class _Dedicated(BwikiAutoHandler):
        """专属 handler 基座：参数源锁定为该精灵的官方词条。"""

        dedicated_race_cname = cname

        def __init__(self) -> None:
            super().__init__(cname, entry)

    _Dedicated.__name__ = cls_name
    _Dedicated.__qualname__ = cls_name
    return _Dedicated


# (race_id, 官方名, 专属类名)
_SPECS = [
    (7134, "湮灭守望·龙尊", "YanmieShouwangLongzunHandler"),
    (7213, "煌耀璨金·龙尊", "HuangyaoCanjinLongzunHandler"),
    (7237, "天刑圣裁·龙尊", "TianxingShengcaiLongzunHandler"),
    (7238, "天刑罪裁·龙尊", "TianxingZuicaiLongzunHandler"),
    (7264, "初启神源·斐希司", "ChuqiShenyuanFeixisiHandler"),
    (7514, "极耀涤穹·龙尊", "JiyaoDiqiongLongzunHandler"),
    (166645, "御界次元·龙尊", "YujieCiyuanLongzunHandler"),
    (7688, "万圣奇境·卡拉", "WanshengQijingKalaHandler"),
]


def _register_all() -> Dict[int, type]:
    """生成并注册 8 个专属 handler 类，返回 race_id -> 类。"""
    made: Dict[int, type] = {}
    for rid, cname, cls_name in _SPECS:
        cls = _make_dedicated(cls_name, cname)
        register_race(rid)(cls)
        made[rid] = cls
    return made


DEDICATED_HANDLERS: Dict[int, type] = _register_all()

__all__ = ["DEDICATED_HANDLERS"]

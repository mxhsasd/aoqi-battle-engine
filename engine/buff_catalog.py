"""Client Buff identity and diagnostic metadata, never combat instructions."""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from functools import lru_cache
from types import MappingProxyType

from .config import data_path


@dataclass(frozen=True)
class BuffMapping:
    category: int
    kind: str
    canonical_status: str | None = None
    initial_handler: str | None = None


_MAPPINGS = {
    40099: BuffMapping(2, "mechanic", "灵力枷锁"),
    40100: BuffMapping(4, "unknown", "灵力混乱"),
    40101: BuffMapping(2, "mechanic", "灵力迷惑"),
    40102: BuffMapping(2, "mechanic", "连携"),
    40146: BuffMapping(2, "mechanic", "灵力迷惑"),
    40151: BuffMapping(2, "mechanic", "灵力迷惑"),
    40164: BuffMapping(2, "mechanic", "连携储备"),
    40165: BuffMapping(2, "marker", "连携储备"),
    40167: BuffMapping(2, "marker", "连携"),
    6767: BuffMapping(2, "marker", "通灵额外出手"),
    31875: BuffMapping(2, "marker", "集中·全体"),
    40192: BuffMapping(2, "mechanic", "隐身"),
    40183: BuffMapping(2, "mechanic", "隐身"),
    40275: BuffMapping(2, "mechanic", "隐身"),
    31302: BuffMapping(2, "marker", "抢占先机", "runner"),
    40200: BuffMapping(2, "mechanic", "免伤", "runner"),
    41081: BuffMapping(2, "marker", "幻梦成真", "ChaonengHandler"),
    41015: BuffMapping(2, "marker", "幻梦成真", "LianjinHandler"),
    41486: BuffMapping(2, "marker", "圣魔护佑", "DatianShiLingchuHandler"),
    42596: BuffMapping(2, "marker", "龙化"),
    41436: BuffMapping(3, "mechanic", "噬神灵界"),
    41439: BuffMapping(3, "mechanic", "尘渊新界"),
}
for _buff_id in (42295, 42296, 13153, 13152, 41411, 7056, 7057, 42622,
                 42297, 30990, 30991, 30098, 42074, 41992, 31838, 30992,
                 32344, 31539):
    _MAPPINGS[_buff_id] = BuffMapping(1, "presentation")
for _buff_id in (500073, 12336, 12337, 500074, 6746, 17149, 200076,
                 200077, 7255, 300061, 12335, 17111, 17101, 17102, 17112,
                 17113, 17117, 12338, 200047, 300119):
    _MAPPINGS[_buff_id] = BuffMapping(4, "unknown")

BUFF_MAPPINGS = MappingProxyType(_MAPPINGS)
INITIAL_BUFF_HANDLERS = MappingProxyType({
    buff_id: mapping.initial_handler for buff_id, mapping in BUFF_MAPPINGS.items()
    if mapping.initial_handler is not None
})
_UNKNOWN = BuffMapping(4, "unknown")


def parse_initial_buff_ids(value) -> list[int]:
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, (list, tuple)):
        parts = value
    elif value is None:
        return []
    else:
        parts = [value]
    result = []
    for part in parts:
        text = str(part).strip()
        if text.isdigit():
            result.append(int(text))
    return result


def parse_buff_changes(value) -> list[dict]:
    if value is None:
        return []
    parts = value.split(",") if isinstance(value, str) else [value]
    result = []
    for part in parts:
        raw = str(part).strip()
        if not raw:
            continue
        fields = raw.split("_")
        valid = len(fields) == 3 and fields[1].isdigit()
        result.append({"raw": raw, "buff_id": int(fields[1]) if valid else None,
                       "protocol_fields": fields, "valid": valid})
    return result


def mapping_for(buff_id: int) -> BuffMapping:
    return BUFF_MAPPINGS.get(buff_id, _UNKNOWN)


def buff_ids_for_status(name: str) -> tuple[int, ...]:
    return tuple(buff_id for buff_id, mapping in BUFF_MAPPINGS.items()
                 if mapping.canonical_status == name)


@lru_cache(maxsize=1)
def load_buff_catalog():
    path = data_path("buff_table_path", "data/client_tables/02_Buff状态完整表.csv")
    if not path.exists():
        return MappingProxyType({})
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = {int(row["BuffID"]): MappingProxyType(dict(row))
                for row in csv.DictReader(stream) if row.get("BuffID", "").lstrip("-").isdigit()}
    return MappingProxyType(rows)


def describe_buff(buff_id: int) -> dict:
    row = load_buff_catalog().get(buff_id, {})
    result = {"buff_id": buff_id,
              "name": row.get("名称") or ("客户端表空名" if row else "未知Buff"),
              "effect_class": row.get("特效分类", ""), "short_name": row.get("简称", ""),
              "description": row.get("描述", ""), "in_client_table": bool(row)}
    result.update(asdict(mapping_for(buff_id)))
    result["label"] = f"{buff_id}·{result['name']}"
    return result

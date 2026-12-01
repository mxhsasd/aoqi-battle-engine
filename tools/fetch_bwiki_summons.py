from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")


def _parse_era_names(cell: str) -> List[Tuple[str, str]]:
    """解析带时代前缀的精灵名，支持斜杠多形态拆分"""
    cleaned = re.sub(r"\[\[|\]\]|\'\'\'", "", cell).strip()
    out: List[Tuple[str, str]] = []
    for part in re.split(r"[、,，]", cleaned):
        s = part.strip()
        if not s:
            continue
        m = re.match(r"^\[([^\]]+)\]\s*(.+)$", s)
        if m:
            era, rest = m.group(1).strip(), m.group(2).strip()
        else:
            era, rest = "", s
        for sub in rest.split("/"):
            nm = sub.strip()
            if nm:
                out.append((era, nm))
    return out


def main() -> None:
    form = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "redirects": "1",
            "format": "json",
            "titles": "召唤图鉴",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://wiki.biligame.com/aoqi/api.php",
        data=form,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://wiki.biligame.com/aoqi/",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    page = next(iter(data["query"]["pages"].values()))
    wikitext = page["revisions"][0]["*"]

    summoners: Dict[str, Dict[str, Any]] = {}
    lingchu_contracts: Dict[str, List[str]] = {}
    total_contracts = 0

    for line in wikitext.splitlines():
        if not line.startswith("|") or "||" not in line:
            continue
        parts = [p.strip() for p in line.lstrip("|").split("||")]
        if len(parts) < 2:
            continue
        s_items = _parse_era_names(parts[0])
        if not s_items:
            continue
        s_era, s_name = s_items[0]
        c_items = _parse_era_names(parts[1])
        total_contracts += len(c_items)
        summoners[s_name] = {
            "era": s_era,
            "contracts": [{"era": e, "name": n} for e, n in c_items],
        }
        if s_era == "灵初":
            lc_list = [n for e, n in c_items if e == "灵初"]
            if lc_list:
                lingchu_contracts[s_name] = lc_list

    payload = {
        "total_summoners": len(summoners),
        "total_contracts": total_contracts,
        "lingchu_summoner_count": len(lingchu_contracts),
        "summoners": summoners,
        "lingchu_contracts": lingchu_contracts,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"已生成召唤图鉴: {len(summoners)} 位召唤师, {total_contracts} 条契约关系, "
        f"其中灵初召唤师 {len(lingchu_contracts)} 位 -> {OUT_PATH}"
    )


if __name__ == "__main__":
    main()

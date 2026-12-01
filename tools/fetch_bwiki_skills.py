from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATS_PATH = os.path.join(ROOT, "data", "pet_stats_lingchu169.json")
OUT_PATH = os.path.join(ROOT, "data", "bwiki_pets_skills.json")

EXTRA_TITLES = [
    "殛灭战神·雷",
    "夕辉映影·雷",
    "果宝特攻·魔霸天王",
    "幻月绽星·诺雅",
    "御命龙皇·梵天",
    "造化凝时·弥娅",
]


def _clean_wikitext(val: str) -> str:
    s = val.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    s = s.replace("'''", "").replace("''", "")
    # [[目标|显示]] -> 显示；[[目标]] -> 目标
    s = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    # 清理残余 HTML 标签（如 <span ...>）
    s = re.sub(r"<[^>]+>", "", s)
    lines = [ln.strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln != "").strip()


def _extract_template(content: str, tpl_name: str) -> Dict[str, str]:
    """提取 Wikitext 中指定模板（{{tpl_name ... }}）的 |key = value 字典（支持跨行与嵌套大括号）"""
    marker = "{{" + tpl_name
    idx = content.find(marker)
    if idx < 0:
        return {}
    depth = 0
    end_idx = -1
    i = idx
    n = len(content)
    while i < n - 1:
        two = content[i:i + 2]
        if two == "{{":
            depth += 1
            i += 2
            continue
        if two == "}}":
            depth -= 1
            i += 2
            if depth <= 0:
                end_idx = i
                break
            continue
        i += 1
    block = content[idx + len(marker): (end_idx - 2 if end_idx > 0 else n)]

    # 切分顶层 |key = val（忽略嵌套模板里的 |）
    fields: Dict[str, str] = {}
    cur_lines: List[str] = []
    cur_key: str | None = None

    def flush() -> None:
        nonlocal cur_key, cur_lines
        if cur_key is not None:
            fields[cur_key] = _clean_wikitext("\n".join(cur_lines))
        cur_key = None
        cur_lines = []

    for line in block.splitlines():
        m = re.match(r"^\|\s*([^=|]+?)\s*=\s*(.*)$", line)
        if m:
            flush()
            cur_key = m.group(1).strip()
            cur_lines = [m.group(2)]
        elif cur_key is not None:
            cur_lines.append(line)
    flush()
    return fields


def fetch_batch(titles: List[str]) -> Dict[str, Any]:
    form = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "redirects": "1",
            "format": "json",
            "titles": "|".join(titles),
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
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1.2 * (attempt + 1))
    return {}


def main() -> None:
    with open(STATS_PATH, "r", encoding="utf-8") as f:
        stats = json.load(f)

    seen = set()
    titles: List[str] = []
    for name in list(stats.get("pets", {}).keys()) + EXTRA_TITLES:
        if name not in seen:
            seen.add(name)
            titles.append(name)

    pets_out: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []

    batch_size = 25
    for start in range(0, len(titles), batch_size):
        batch = titles[start:start + batch_size]
        data = fetch_batch(batch)
        query = data.get("query", {})
        redirects = {r["from"]: r["to"] for r in query.get("redirects", [])}
        pages_by_title: Dict[str, Dict[str, Any]] = {}
        for _pid, page in query.get("pages", {}).items():
            t = page.get("title", "")
            if t:
                pages_by_title[t] = page

        for req_title in batch:
            resolved = redirects.get(req_title, req_title)
            page = pages_by_title.get(resolved)
            if not page or "missing" in page or not page.get("revisions"):
                missing.append(req_title)
                continue
            content = page["revisions"][0].get("*", "")
            info = _extract_template(content, "角色信息")
            skills = _extract_template(content, "技能列表")
            pets_out[req_title] = {
                "title": resolved,
                "info": info,
                "skills": skills,
            }
        time.sleep(0.5)

    payload = {
        "count": len(pets_out),
        "missing_count": len(missing),
        "missing": missing,
        "pets": pets_out,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"已抓取 BWIKI 精灵图鉴: 成功 {len(pets_out)} 只, 缺失 {len(missing)} 只 -> {OUT_PATH}")
    if missing:
        print("缺失示例:", missing[:10])


if __name__ == "__main__":
    main()

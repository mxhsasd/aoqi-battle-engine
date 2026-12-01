import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / '报告与资源包' / '全部灵初属性'
FIELDS = [
    ('race_id', 'race_id'),
    ('name', 'name'),
    ('canonical_race_id', 'canonical_race_id'),
    ('生命', '生命'),
    ('超物攻', '超物攻'),
    ('超物防', '超物防'),
    ('超魔攻', '超魔攻'),
    ('超魔防', '超魔防'),
    ('速度', '速度'),
    ('暴击率', '暴击率'),
    ('防暴率', '防暴率'),
    ('命中率', '命中率'),
    ('闪避率', '闪避率'),
    ('破击率', '破击率'),
    ('格挡率', '格挡率'),
    ('强化之力', '强化之力'),
    ('抵抗之力', '抵抗之力'),
    ('气势', '气势'),
]


def main():
    components_path = ROOT / 'data' / 'trial_all_lingchu_components.json'
    coverage_path = ROOT / 'data' / 'trial_all_lingchu_coverage.json'
    components = json.loads(components_path.read_text(encoding='utf-8'))
    coverage = json.loads(coverage_path.read_text(encoding='utf-8'))
    rows = []
    for rid, record in sorted(components.items(), key=lambda item: int(item[0])):
        row = {
            'race_id': int(rid),
            'name': record['name'],
            'canonical_race_id': record['canonical_race_id'],
            'attribute': record['attribute'],
            'role_code': record['role_code'],
        }
        row.update(record['stats'])
        rows.append(row)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / '全部灵初默认面板.json').write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    shutil.copyfile(components_path, OUT / 'trial_all_lingchu_components.json')
    shutil.copyfile(coverage_path, OUT / 'trial_all_lingchu_coverage.json')

    table_head = ''.join(f'<th>{html.escape(label)}</th>' for label, _ in FIELDS)
    table_rows = []
    for row in rows:
        cells = ''.join(f'<td>{html.escape(str(row[key]))}</td>' for _, key in FIELDS)
        table_rows.append(f'<tr>{cells}</tr>')
    page = (
        '<!doctype html><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>灵初超完美默认属性</title>'
        '<style>body{font:14px system-ui;margin:24px}table{border-collapse:collapse;white-space:nowrap}'
        'th,td{padding:7px;border:1px solid #ddd;text-align:right}th{position:sticky;top:0;background:#eef3fa}'
        'td:nth-child(2){text-align:left}input{padding:10px;width:min(340px,90%);margin-bottom:16px}'
        '.table-wrap{overflow:auto;max-height:78vh}</style>'
        '<h1>灵初超完美默认属性</h1>'
        f'<p>{len(rows)}个图鉴ID可计算；另有{coverage["selected"] - len(rows)}个条目缺可验证预设或基础数值。'
        '来自本机缓存SWF默认set3配装，非用户实际配装。百分率列使用小数：1.78=178%。不含英雄等局内加成。</p>'
        '<input id="q" placeholder="搜索名称或ID">'
        f'<div class="table-wrap"><table><thead><tr>{table_head}</tr></thead>'
        f'<tbody>{"".join(table_rows)}</tbody></table></div>'
        '<script>document.querySelector("#q").addEventListener("input",e=>{'
        'for(const r of document.querySelectorAll("tbody tr"))'
        'r.hidden=!r.textContent.toLowerCase().includes(e.target.value.toLowerCase())})</script>'
    )
    (OUT / '全部灵初默认面板.html').write_text(page, encoding='utf-8')
    print(f'exported {len(rows)} panels; missing {coverage["selected"] - len(rows)}')


if __name__ == '__main__':
    main()

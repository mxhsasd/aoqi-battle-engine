"""独立复验一份已保存的结果；只读总表，不运行新一轮引擎。"""
import argparse
import hashlib
import json
from pathlib import Path

from tools.compare_suite import canonicalize_rows, fingerprint, load_payload, manifest_sha
from tools.regress_all import BLIND_REPLAYS, _pick_glob
from tools.regress_shape import battle_r


def check(details, reference):
    payload = load_payload(details)
    reference_doc = json.loads(reference.read_text(encoding='utf-8'))
    rows = canonicalize_rows(payload)['comparable']
    assert hashlib.sha256(details.read_bytes()).hexdigest() == reference_doc['details_sha256']
    assert payload['seed'] == 42 and not payload['errors'] and len(rows) == 303
    assert all(row['seed'] == 42 for row in rows)
    assert len({fingerprint(row) for row in rows}) == len(rows)
    assert all(row['winner_matches'] == (row['official_winner'] == row['engine_winner']) for row in rows)
    _, paths = _pick_glob(None)
    assert manifest_sha(paths) == payload['manifest_sha256']
    assert all(hashlib.sha256(Path(row['path']).read_bytes()).hexdigest() == row['source_sha256'] for row in rows)
    by_key = {fingerprint(row): row for row in rows}

    shape = []
    guarded = []
    for item in reference_doc['observation']['cases']:
        row = by_key.get(fingerprint(item))
        assert row is not None, (item['path'], item['report_index'])
        for key in ('profile', 'scene', 'stats_provenance', 'official_winner', 'official_trace', 'winner_matches'):
            assert row[key] == item[key], (item['path'], item['report_index'], key)
        value = battle_r(row)
        if item.get('independent') is False and item.get('highfid_r') is not None:
            assert item.get('highfid_index') not in {x[0] for x in guarded}
            guarded.append((item['highfid_index'], item['path'], item['report_index'], value, item['highfid_r']))
        if value is not None:
            shape.append(value)
    assert len(guarded) == 41 and len(shape) == 298
    r_tolerance = reference_doc['minimums']['highfidelity_r_tol']
    shapes_lost = [(index, path, idx, old, now) for index, path, idx, now, old in guarded
                   if now is None or now < old - r_tolerance]
    assert not shapes_lost, shapes_lost
    assert all(abs(now - old) < 1e-12 for _, _, _, now, old in guarded)

    # 第二参考只含证据充分的同输入旧记录。旧可编辑字段不能充当旧引擎实际胜者。
    matched, removed = [], []
    for old in reference_doc['same_input_legacy']:
        hit = by_key.get(fingerprint(old))
        assert hit is not None and hit['official_trace'] == old['official_trace'], old['path']
        before, now = battle_r(old), battle_r(hit)
        if before is not None and now is None and old.get('engine_trace') and old.get('official_trace'):
            removed.append((Path(old['path']).name, old['report_index'], before, now))
        elif before is not None and now is not None and now < before - r_tolerance:
            removed.append((Path(old['path']).name, old['report_index'], before, now))
        matched.append(hit)

    wins = sum(bool(row['winner_matches']) for row in rows)
    blind_rows = [row for row in rows if Path(row['path']).name in BLIND_REPLAYS]
    blind_wins = sum(bool(row['winner_matches']) for row in blind_rows)
    assert len(blind_rows) == 24
    minimums = reference_doc['minimums']
    print(f'实跑：{wins}/{len(rows)} = {wins / len(rows):.2%}；留出 {blind_wins}/24')
    print(f'形状：{len(shape)}/{len(rows)}，r均值 {sum(shape) / len(shape):.6f}，≥0.8 {sum(v >= .8 for v in shape) / len(shape):.2%}')
    print(f'高保真 {len(guarded)} 场均无变化，容差漂移 {len(shapes_lost)} 场；相同输入交叉参考 {len(matched)} 场，容差掉线 {len(removed)} 场')
    for name, idx, before, now in removed:
        print(f'  {name}#{idx}: {before:.6f} -> {now:.6f}' if now is not None else f'  {name}#{idx}: {before:.6f} -> 无有效形状计分')
    failures = []
    if wins < minimums['wins']:
        failures.append(f'零回归未过: {wins} < {minimums["wins"]}')
    if wins / len(rows) < minimums['ratio']:
        failures.append('全量比例未过')
    if blind_wins < minimums['blind_wins']:
        failures.append('留出未满24胜')
    if removed:
        failures.append('同输入形状容差掉线（诊断参考，不是历史高保真验收表）')
    print('FAIL: ' + '; '.join(failures) if failures else 'PASS')
    return int(bool(failures))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--details', type=Path, required=True)
    p.add_argument('--reference', type=Path, required=True)
    args = p.parse_args()
    raise SystemExit(check(args.details, args.reference))

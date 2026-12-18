from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from engine.config import CONFIG, data_path
from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import compare_bundle


def main():
    ap = argparse.ArgumentParser(description='逐行动比较战报；固定 seed 不等于复现服务器随机数。')
    ap.add_argument('paths', nargs='*', help='战报文件或目录，支持 txt/json 及 reports/records 导出')
    ap.add_argument('--all', action='store_true',
                    help='检查精度对比集：配置 compare_dir 下匹配 compare_glob 的文件（未配置时回退 replay_dir 的所有 txt/json）')
    ap.add_argument('--profile', type=Path, help='显式规则/装备假设JSON；在报告中保留依据标签')
    ap.add_argument('--infer-trial-panels', action='store_true',
                    help='诊断：只推定双方开局特征都吻合的试用面板，不代表实战配装')
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--buff-diagnostics', action='store_true',
                    help='输出状态、气势与变身的逐行动上下文（不参与胜负判定）')
    ap.add_argument('--exact-report-index', action='store_true',
                    help='按导出序号逐场读取；为兼容保留，现为默认行为')
    ap.add_argument('--legacy-report-selection', action='store_true',
                    help='兼容旧版：若第 0 场总生命较低，则用第 1 场替换')
    ap.add_argument('--json-out', type=Path)
    ap.add_argument('--strict', action='store_true', help='任何偏差、胜负差异或读取失败返回非零')
    args = ap.parse_args()
    if args.profile and args.infer_trial_panels:
        ap.error('--profile 与 --infer-trial-panels 不能同时使用')
    profile = None
    if args.profile:
        from engine.profiles import validate_profile
        try:
            profile = validate_profile(json.loads(args.profile.read_text(encoding='utf-8-sig')))
        except (OSError, ValueError, TypeError) as e:
            ap.error(str(e))
    inputs = [Path(p) for p in args.paths]
    if args.all:
        if CONFIG.get('compare_dir') or os.environ.get('AOQI_COMPARE_DIR'):
            pattern = os.environ.get('AOQI_COMPARE_GLOB', CONFIG.get('compare_glob', '*.json'))
            inputs.extend(sorted(data_path('compare_dir', 'data/replays').glob(pattern)))
        else:
            inputs.append(data_path('replay_dir', 'data/replays'))
    if not inputs:
        inputs = [data_path('replay_dir', 'data/replays') / n for n in ('20261119160448-0-win.txt', '20261122203625-12-win.txt')]
    paths = sorted({f for p in inputs for f in (list(p.glob('*.txt')) + list(p.glob('*.json')) if p.is_dir() else [p])})
    if not paths:
        ap.error('未找到战报')
    rows, errors = [], []
    for p in paths:
        try:
            reports = extract_reports(json.loads(p.read_text(encoding='utf-8-sig')))
        except (OSError, ValueError, KeyError, TypeError) as e:
            errors.append({'path':str(p), 'error':str(e)})
            print(f'ERROR {p}: {e}')
            continue
        for i in range(len(reports)):
            try:
                exact_index = not args.legacy_report_selection
                bundle = load_battle_from_replay(str(p), i, infer_trial_panels=args.infer_trial_panels,
                                                 exact_report_index=exact_index)
                result = compare_bundle(bundle, args.seed, profile,
                                        buff_diagnostics=args.buff_diagnostics)
                result['report_index'] = i
                rows.append(result)
                d = result['first_divergence']
                if args.infer_trial_panels:
                    print(f"推定面板 {len(result.get('inferred_trial_panels', []))} 个（非实测装备）")
                print(f"{p.name}#{i}: 胜负 {result['official_winner']}/{result['engine_winner']}; 行动 {result['official_actions']}/{result['engine_actions']}; 首差 {d}")
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                errors.append({'path':str(p), 'report_index':i, 'error':str(e)})
                print(f'ERROR {p}#{i}: {e}')
    n = len(rows)
    summary = {'reports':n, 'errors':len(errors), 'winner_matches':sum(r['winner_matches'] for r in rows),
               'exact_traces':sum(r['first_divergence'] is None for r in rows),
               'missing_stats_units':sum(len(r['missing_stats']) for r in rows),
               'official_actions':sum(r['official_actions'] for r in rows),
               'engine_actions':sum(r['engine_actions'] for r in rows)}
    print(json.dumps(summary, ensure_ascii=False))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps({'summary':summary,'results':rows,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
    return 2 if errors or not rows else 1 if args.strict and any(not r['winner_matches'] or r['first_divergence'] for r in rows) else 0

if __name__ == '__main__':
    raise SystemExit(main())


import json, collections
d=json.load(open('reports/replays_check.json',encoding='utf-8'))
rs=d['results']
wm=sum(1 for r in rs if r.get('winner_matches'))
print("winner_matches", wm, "/", len(rs), "=", round(100*wm/len(rs),2),"%")
# unique files
files=set(r['path'] for r in rs)
print("unique files:", len(files))
# missing stats count
ms=sum(1 for r in rs if r.get('missing_stats'))
print("reports with missing_stats:", ms)
# scene distribution
sc=collections.Counter(r.get('scene') for r in rs)
print("scenes:", sc.most_common(10))
# first_divergence field-name
fn=collections.Counter()
for r in rs:
    fd=r.get('first_divergence')
    if fd and fd.get('field'):
        f=fd['field']
        fn[f.split('.',1)[1] if '.' in f else f]+=1
print("first-diff mechanism:", fn.most_common())
# winner mismatch list
mm=[r for r in rs if not r.get('winner_matches')]
print("mismatch count:", len(mm))
for r in mm[:15]:
    print("  ", r['path'], r.get('report_index'), "official=",r.get('official_winner'),"engine=",r.get('engine_winner'))


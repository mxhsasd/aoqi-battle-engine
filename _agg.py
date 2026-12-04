
import json, collections
d=json.load(open('reports/replays_check.json',encoding='utf-8'))
print("SUMMARY:", json.dumps(d['summary'],ensure_ascii=False))
rs=d['results']
print("sample keys:", list(rs[0].keys()))
# winner match stats
wm=sum(1 for r in rs if r.get('winner_match') or r.get('winner_matches'))
print("results len",len(rs))
# field first-diff mechanism distribution
fields=collections.Counter()
fnames=collections.Counter()
for r in rs:
    fd=r.get('first_diff') or r.get('first_divergence')
    if fd:
        f=str(fd.get('field',''))
        fields[f]+=1
        if '.' in f:
            fnames[f.split('.',1)[1]]+=1
print("TOP first-diff fields:", fields.most_common(20))
print("TOP first-diff field-name:", fnames.most_common(20))


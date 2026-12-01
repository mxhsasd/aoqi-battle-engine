import sys,csv,hashlib
import json,re,math,xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict
B=Path(__file__).resolve().parents[2]/'反编译与面板还原'
def xml(path):return ET.parse(B/path).getroot()
pets={e.get('RaceId'):e.attrib for e in xml('petdataservice/binaryData/1_mmo.pet.dataservice.PetDataService__xmlClass.bin').iter('petdata')}
stars={e.get('defineId'):e for e in xml('starassets/2_mmo.stargodv3.other.Sgsv3Config_sXMLClass.bin').iter('s')}
badges={e.get('defineId'):e for e in xml('petbadgeservice/binaryData/1_mmo.petbadge.config.PetBadgeConfig_sXMLClass.bin').iter('s')}
traces={e.get('defineId'):e for e in xml('astrolabeservice/binaryData/1_mmo.astrolabe.config.AstrolabeConfig_sXMLClass.bin').iter('s')}
raw=(B/'idealpet/scripts/mmo/idealpet/update/IdealProductionContents.as').read_text(encoding='utf-8-sig')
race_names=['物攻','魔攻','超攻','物防','魔防','超防','超物攻','超魔攻','超物防','超魔防','速度','生命','命中率','闪避率','破击率','格挡率','暴击率','防暴率']
gift_names=['生命','物攻','物防','魔攻','魔防','超攻','超防','速度','超物攻','超物防','超魔攻','超魔防']
physical=['超物攻','超魔攻','超物防','超魔防','生命','速度']
def plan(which,pid):
 text=(B/f'sacredequipmentservice/scripts/mmo/sacredequipment/config/common/SE_{which}UpgradeConfig.as').read_text(encoding='utf-8-sig')
 line=next(l for l in text.splitlines() if re.match(r'\s*"'+str(pid)+r'":',l))
 vals=re.findall(r'new SE_'+which+r'LevelDefine\((\d+),\[([^]]+)\]',line)
 level,arr=max(vals,key=lambda v:int(v[0]));return int(level),[float(v) for v in arr.split(',')]

configs={k:json.loads(a) for k,a in re.findall(r'"(\d+)":(\[[^\n]+\])',raw)}
dictionary={}
for folder in ('petdictionarydata','petdictionarydataupdate'):
 for file in (B/folder).rglob('*.as'):
  for line in file.read_text(encoding='utf-8-sig').splitlines():
   m=re.search(r'"(\d+)":PetDictionaryDataItem.create\((.*)\),?$',line.strip())
   if m:dictionary[m[1]]=next(csv.reader([m[2]],skipinitialspace=True))
skin_text=(B/'skins/scripts/mmo/changepetskinv3/other/Cpsv3SkinConfig.as').read_text(encoding='utf-8-sig')
skin_map=dict(re.findall(r'"raceId":(\d+),\s*"raceIdNeed":(\d+)',skin_text))
def canonical_id(rid):
 seen=set()
 while rid in skin_map:
  if rid in seen:raise ValueError('cyclic skin mapping')
  seen.add(rid);rid=skin_map[rid]
 while rid not in configs:
  if rid in seen:raise ValueError('cyclic preset mapping')
  seen.add(rid)
  entry=dictionary.get(rid)
  group_race_id=entry[42] if entry and len(entry)>42 else '0'
  if not group_race_id or group_race_id=='0' or group_race_id==rid:break
  rid=group_race_id
  while rid in skin_map:
   if rid in seen:raise ValueError('cyclic skin mapping')
   seen.add(rid);rid=skin_map[rid]
 return rid
selected={rid:a for rid,a in dictionary.items() if '灵初' in a[28].split(',') or a[1].startswith('[灵初]')}
def build(rid):
 entry=selected[rid]
 canonical=canonical_id(rid)
 if canonical not in configs:
  raise ValueError('missing canonical preset '+canonical)
 star_level=int(entry[63]) or 6
 arr=configs[canonical];p=defaultdict(float);parts={}
 def add(k,v):p[k]+=v
 def props(s,equipment=False):
  if not s or s=='null':return
  for term in s.split('#'):
   m=re.fullmatch(r'([^+\-]+)([+\-])([0-9.]+)',term)
   if not m:raise ValueError(term)
   k,sign,n=m.groups();k+= '装备' if equipment and '率' not in k else ''
   add(k,float(n)*(1 if sign=='+' else -1))
 def snap(label,old):parts[str(len(parts))+':'+label]={k:v-old.get(k,0) for k,v in p.items() if v!=old.get(k,0)}
 base=pets[rid];lv=float(arr[0]);g=float(base['growthValue']);L=lv*g
 for k,v in zip(race_names,base['BaseStatuses'].split('#')):add(k+'种族' if '率' not in k else k,float(v))
 for k,v in zip(gift_names,arr[1].split('#')):add(k+'个体',80*[1,1.25,1.5][int(v)-1])
 snap('race_gift',{})
 for sid in (arr[7].split(',') if arr[7] else []):
  old=dict(p);s=stars[sid];level=next(e for e in s if e.get('level')==str(star_level));props(level.get('battleProperty'));snap('star:'+sid+':'+s.get('name'),old)
 for slot in (arr[10].split('|') if arr[10] else []):
  old=dict(p);j,*exclusive=slot.split('#');bid,lvb=j.split(':');e=badges[bid];l=next(l for l in e if l.get('level')==lvb);props(l.get('propsStr'),True)
  if exclusive:
   eid,active=exclusive[0].split(':')
   if int(active):props(badges[eid].get('propsStr'),True)
  snap('badge:'+slot,old)
 for chain in (arr[12].split('|') if arr[12] else []):
  for slot in chain.split('#'):
   tid,light,twinkle=slot.split(':')
   if not int(light):continue
   old=dict(p);t=traces[tid];props(t.get('basicBuff'),True)
   if int(twinkle):props(t.get('twinkleProps'),True)
   snap('trace:'+slot,old)
 starlevel=stagelevel=0
 if arr[14]:
  sid,starplan,stageplan=arr[14].split('#');old=dict(p)
  starlevel,starvals=plan('Star',starplan);stagelevel,stagevals=plan('Stage',stageplan)
  for k,a,b in zip(physical,starvals,stagevals):add(k+'装备',a+b)
  snap('sacred:'+arr[14],old)
 if any(arr[i] for i in [2,3,4]):raise ValueError('unimplemented equipment/stone')
 def value(k):return p[k]+(p['全属性率'] if k.endswith('率') and k[:-1] in physical and k!='速度率' else 0)
 final={}
 for k in physical:
  if k=='生命':v=(.06*L*p[k+'种族']+.18*L*p[k+'个体']+20*L+p[k+'装备']+p[k])*(1+value(k+'率'))
  elif k=='速度':v=((.06*L*p[k+'种族']+.18*L*p[k+'个体']+20*L+p[k])/20+p[k+'装备'])*(1+p[k+'率'])*(1+p['速度装备率'])
  else:v=(.12*L*p[k+'种族']+.18*L*p[k+'个体']+(20*L if k in ['超物攻','超魔攻'] else 0)+p[k+'装备']+p[k]+p['全属性'])*(1+value(k+'率'))
  final[k]=math.floor(v)
 for k in race_names[-6:]:final[k]=math.floor(p[k]*100+0.5)/100
 final['气势']=50+p['起始气势']
 for key in ['强化之力','抵抗之力']:final[key]=math.floor(p[key]+p[key+'装备'])
 result={'stats':final,'components':parts,'totals':dict(p),'sacred_levels':[starlevel,stagelevel],'scope':'default set3; star max level8 from dictionary; not observed user override'}

 relation='PetDictionaryDataItem.groupRaceId' if rid!=canonical and rid not in skin_map else 'Cpsv3SkinConfig.raceIdNeed' if rid!=canonical else 'raceId'
 result.update(name=entry[1],canonical_race_id=int(canonical),canonical_source=relation,level=lv,growth=g,star_level=star_level,
               qiguan_level=star_level if '66' in arr[7].split(',') else 0,
               source='SWF client set3 default; own race stats; skin-derived preset where available',
               raw_preset=arr,role_code=entry[9],attribute=entry[8])
 return result

if __name__=='__main__':
 results={};missing=[]
 for rid in sorted(selected,key=int):
  try:results[rid]=build(rid)
  except (KeyError,ValueError,StopIteration,IndexError) as e:
   missing.append({'race_id':int(rid),'name':selected[rid][1],'reason':type(e).__name__+': '+str(e),'raw_race_data':pets.get(rid),'dictionary':selected[rid]})
 report={'scope':'cache dictionary exact 灵初 tag or [灵初] name; includes skins/forms','selected':len(selected),'calculated':len(results),'missing':missing}
 root=Path(__file__).resolve().parent.parent
 source_files=[f for folder in ('idealpet','petdataservice','petdictionarydata','petdictionarydataupdate','skins','sacredequipmentservice','starassets','petbadgeservice','astrolabeservice','interfaces') for f in (B/folder).rglob('*') if f.is_file() and f.suffix in ('.as','.bin')]
 report['source_sha256']={str(f.relative_to(B)):hashlib.sha256(f.read_bytes()).hexdigest() for f in source_files}
 (root/'data/trial_all_lingchu_components.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
 (root/'data/trial_all_lingchu_coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('selected',len(selected),'computed',len(results),'missing',len(missing))
 from collections import Counter
 print(Counter(x['reason'] for x in missing).most_common(15))
 print(missing[:15])

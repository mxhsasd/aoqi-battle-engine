import shutil,sys
f=r"F:\奥奇传说\aoqi-battle-engine\engine\damage.py"
bak=f+".bak_calib"
import os
if not os.path.exists(bak): shutil.copy(f,bak)
t=open(f,encoding="utf-8").read()
if "_CALIB_CRIT_OFFSET" in t:
    print("补丁已存在，跳过")
else:
    imp="from .hero_skills import anti_crit_penalty, record_mult_taken"
    assert imp in t
    t=t.replace(imp, imp+"\n\n_CALIB_CRIT_OFFSET = float(__import__('os').environ.get('AQ_CALIB_CRIT_OFFSET', '0.12'))",1)
    old=" - max(0.0, tgt.anti_crit_rate + tgt.get_anti_crit_boost() - anti_crit_penalty(tgt))\n            is_crit = _roll(crit_prob, rng)"
    assert old in t, "crit_prob anchor not found"
    t=t.replace(old," - max(0.0, tgt.anti_crit_rate + tgt.get_anti_crit_boost() - anti_crit_penalty(tgt)) - _CALIB_CRIT_OFFSET\n            is_crit = _roll(crit_prob, rng)",1)
    open(f,"w",encoding="utf-8").write(t)
    print("补丁完成")

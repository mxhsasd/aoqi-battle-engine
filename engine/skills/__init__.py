from .registry import SkillSpec, SkillHandler, get_handler, register_race, REGISTRY
from . import core_pets  # noqa: F401  确保注册表加载
from . import lingchu_meta_new  # noqa: F401
from . import lingchu_resonators  # noqa: F401
from . import lingchu_heroes  # noqa: F401
from . import lingchu_roster_mid  # noqa: F401
from . import lingchu_roster_old  # noqa: F401
from . import shenyun_p0  # noqa: F401  神运验收 P0：5322/6274
from . import shenyun_p1  # noqa: F401  神运验收 P1：5590
from . import shenyun_p2  # noqa: F401  神运验收 P2：5235/5451/6226
from . import shenyun_p3  # noqa: F401  神运验收 P2：5612/5397/5792/5960
from . import shenyun_p3b  # noqa: F401  神运验收 P2：5264/5455/6009/6264
from . import shenyun_p4  # noqa: F401  神运验收 P3：5257/5283/5430/5440/5539/5618/5874/6017/6018/6195
from . import shenyun_p5  # noqa: F401  神运验收 P3：5237/5299/5387/5474/5526/5534/5748/5801/5807/6360
from . import shenyun_p6  # noqa: F401  神运验收 P3：5914/5923/5930/5966/5967/5974/6049/6225
from . import shenyun_p7  # noqa: F401  神运验收 P3：5389/5395/5516/5524/5794/5873/6222/6260
from . import shenyun_p8  # noqa: F401  神运验收 P3：5261/5297/5317/5431/5443/5461/5466/5555
from . import shenyun_p9  # noqa: F401  神运验收 P3：5559/5637/5669/5684/5758/5763/5779/5864
from . import shenyun_p10  # noqa: F401  神运验收 P3：5882/5886/5931/5986/6013/6198/6312/6330
from . import shenyun_p11  # noqa: F401  神运验收 P3：6350/6368/6469
from . import shenyun_p12  # noqa: F401  神运验收 P3：5313/5385/5502/5512/5541/5839/5871/6366
from . import shenyun_p13  # noqa: F401  神运验收 P3：5234/5549/5919/5933/5972/5987/6024/6217
from . import shenyun_p14  # noqa: F401  神运验收 P3：5350/5355/5568/6307/6372/6449/6454/6456
from . import shenyun_p15  # noqa: F401  神运验收 P3：5259/5360/5545/5918/6020/6220/6234/6453
from . import shenyun_p16  # noqa: F401  神运验收 P3：5390/5419/5753/6295
from . import shenyun_p17  # noqa: F401  神运验收 P3：6465/6231/5406/5285/6641
from . import shenyun_p18  # noqa: F401  神运验收 P3：5990/6209/6340/5780
from . import shenyun_p19  # noqa: F401  神运验收 P3：5238/5904/5432/5676
from . import shenyun_p20  # noqa: F401  神运验收 P3：6711/6645/6203/6197
from . import shenyun_p21  # noqa: F401  神运验收 P3：5811/5825/6228/6320

__all__ = [
    "SkillSpec",
    "SkillHandler",
    "get_handler",
    "register_race",
    "REGISTRY",
]

from . import lingchu_longzun_rest  # noqa: F401  确保灵初 P2 专属 handler 注册
from . import shenyun_p22  # noqa: F401  神运验收 P3：7238/7744/5503/5993
from . import shenyun_p23  # noqa: F401  神运验收 P3：7740/7748
from . import shenyun_p24  # noqa: F401  神运验收 P3：5369/5377/5485/5493
from . import shenyun_p25  # noqa: F401  神运验收 P3：7722/5214/5224/5267
from . import shenyun_p26  # noqa: F401  神运验收 P3：5327/5275
from . import shenyun_p27  # noqa: F401  神运验收 P3：5262/6576
from . import shenyun_p28  # noqa: F401  神运验收 P3：6531
from . import shenyun_p29  # noqa: F401  神运验收 P3：5732/5733 双生白龙/黑龙
from . import shenyun_p30  # noqa: F401  神运验收 P3：6001 封魔禁邪·黛安娜
from . import shenyun_p31  # noqa: F401  神运验收 P3：5436/5767 尼莫妮/伊桑
from . import shenyun_p32  # noqa: F401  神运验收 P3：5773/5623 伊桑/超神龙
from . import shenyun_p33  # noqa: F401  神运验收 P3：5847/5887/5895 夏因/法纳斯
from . import shenyun_p34  # noqa: F401  神运验收 P3：5944/5952/6240/6248 伏妖/吞天
from . import shenyun_p35  # noqa: F401  神运验收 P3：5645/6281 龙神/黄金龙尊
from . import shenyun_p36  # noqa: F401  神运验收 P3：6025/6586 秩序龙尊/不休

from .registry import SkillSpec, SkillHandler, get_handler, register_race, REGISTRY
from . import core_pets  # noqa: F401  确保注册表加载
from . import lingchu_meta_new  # noqa: F401
from . import lingchu_resonators  # noqa: F401
from . import lingchu_heroes  # noqa: F401
from . import lingchu_roster_mid  # noqa: F401
from . import lingchu_roster_old  # noqa: F401

__all__ = [
    "SkillSpec",
    "SkillHandler",
    "get_handler",
    "register_race",
    "REGISTRY",
]

from . import lingchu_longzun_rest  # noqa: F401  确保灵初 P2 专属 handler 注册

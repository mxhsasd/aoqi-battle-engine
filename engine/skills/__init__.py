from .registry import SkillSpec, SkillHandler, get_handler, register_race, REGISTRY
from . import core_pets  # noqa: F401  确保注册表加载
from . import lingchu_meta_new  # noqa: F401

__all__ = [
    "SkillSpec",
    "SkillHandler",
    "get_handler",
    "register_race",
    "REGISTRY",
]

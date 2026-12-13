from .registry import SkillSpec, SkillHandler, get_handler, register_race, REGISTRY
from . import core_pets  # noqa: F401  确保注册表加载
from . import lingchu_resonators  # noqa: F401

__all__ = [
    "SkillSpec",
    "SkillHandler",
    "get_handler",
    "register_race",
    "REGISTRY",
]

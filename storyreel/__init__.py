"""StoryReel AI — story text in, short-film production package out.

The directing and continuity layer for AI short films: parse a story, lock a
character bible, check continuity, plan every shot, time the dialogue, and
emit ready-to-submit render jobs for Wan 2.2, LTX via ComfyUI, or a hosted
text-to-video API.  Pure Python standard library, zero runtime dependencies.
"""

from .pipeline import (
    ProductionPackage,
    build_package,
    plan_story_file,
    plan_story_text,
    validate_package,
    write_package,
)

__version__ = "1.0.0"
__all__ = [
    "ProductionPackage",
    "build_package",
    "plan_story_file",
    "plan_story_text",
    "validate_package",
    "write_package",
    "__version__",
]

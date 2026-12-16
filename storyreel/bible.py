"""Character bible: one locked descriptor per character, reused everywhere.

Consistency is the hardest problem in AI short-film generation: the same
character must look and sound identical in every clip.  StoryReel solves the
directing half of that problem by locking, per character, an appearance
descriptor, a wardrobe descriptor, a voice note and a deterministic seed, and
then embedding the descriptor *verbatim* in every scene prompt.

Declared cast entries (the ``Cast:`` block) are used as written.  Characters
who only appear in dialogue/action get a deterministic generated descriptor:
the same story always yields the same bible, on any machine, with no random
state involved.
"""

from __future__ import annotations

import hashlib
import re

from .models import CharacterProfile, Story
from .parser import mentioned_characters

_APPEARANCES = (
    "in their early thirties, warm brown eyes, dark wavy hair tied back, "
    "a small scar through the left eyebrow, expressive hands",
    "in their late forties, silver-streaked hair cut short, deep-set grey eyes, "
    "weathered skin, a calm and deliberate posture",
    "in their mid-twenties, bright hazel eyes, curly black hair, "
    "a quick half-smile, lean athletic build",
    "in their late thirties, straight auburn hair to the shoulders, green eyes, "
    "freckles across the nose, upright confident bearing",
    "in their early fifties, close-cropped salt-and-pepper hair, round glasses, "
    "kind tired eyes, broad shoulders",
    "in their late twenties, long dark hair in a braid, amber eyes, "
    "a silver ring on the right hand, graceful economical movements",
)
_WARDROBES = (
    "a mustard-yellow raincoat over a charcoal sweater and dark jeans",
    "a worn navy peacoat, cream scarf and brown leather boots",
    "an olive field jacket over a white shirt and black trousers",
    "a deep-red knitted cardigan, grey skirt and scuffed ankle boots",
    "a faded denim jacket, striped shirt and canvas shoes",
    "a tailored charcoal blazer, plain black tee and dark chinos",
)
_VOICES = (
    "warm alto voice, measured pace, slight coastal accent, pauses before hard truths",
    "low gravelly baritone, slow deliberate delivery, dry humour under pressure",
    "bright clear soprano, fast when excited, softens on names that matter",
    "calm mid-range voice, precise diction, quiet authority in a crisis",
    "husky tenor, unhurried, sentences that land like verdicts",
    "gentle mezzo voice, musical intonation, whispers when afraid",
)


def deterministic_seed(*parts: str) -> int:
    """Stable 31-bit seed from text parts (identical across runs/machines)."""
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % (2**31)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "character"


def discover_character_names(story: Story) -> list[str]:
    """All characters, in first-appearance order (cast, speakers, mentions)."""
    names: list[str] = []

    def add(name: str) -> None:
        cleaned = " ".join(name.strip().upper().split())
        if cleaned and cleaned not in names:
            names.append(cleaned)

    for name in story.cast_hints:
        add(name)
    for scene in story.scenes:
        for speaker in scene.speakers:
            add(speaker)
    # Declared cast members who never speak still belong in the bible; the
    # reverse (mentioned-only names) cannot be discovered reliably from
    # prose, so mention-tracking works over the names found above.
    return names


def build_character_bible(story: Story) -> list[CharacterProfile]:
    """Build the locked bible for every character in the story."""
    profiles: list[CharacterProfile] = []
    for name in discover_character_names(story):
        hint = story.cast_hints.get(name, {})
        seed = deterministic_seed(story.title, name)
        appearance = hint.get("appearance") or _APPEARANCES[seed % len(_APPEARANCES)]
        wardrobe = hint.get("wardrobe") or _WARDROBES[(seed // 7) % len(_WARDROBES)]
        voice = hint.get("voice_note") or _VOICES[(seed // 13) % len(_VOICES)]
        first_scene = next(
            (
                scene.index
                for scene in story.scenes
                if name in scene.speakers or name in mentioned_characters(scene, [name])
            ),
            story.scenes[0].index if story.scenes else 1,
        )
        lines = [line for scene in story.scenes for line in scene.dialogue
                 if line.speaker == name]
        profiles.append(
            CharacterProfile(
                name=name,
                slug=slugify(name),
                appearance=appearance,
                wardrobe=wardrobe,
                voice_note=voice,
                seed=seed,
                first_scene=first_scene,
                dialogue_lines=len(lines),
                dialogue_words=sum(line.word_count for line in lines),
                source="declared" if hint.get("appearance") else "generated",
            )
        )
    return profiles

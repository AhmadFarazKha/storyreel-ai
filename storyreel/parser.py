"""Story parsing: plain text in, ordered scenes and characters out.

Supported story format (all parts optional except the story itself)::

    Title: The Last Signal
    Logline: One sentence about the film.

    Cast:
    - MAYA | appearance descriptor | wardrobe descriptor | voice note

    SCENE 1 - INT. LIGHTHOUSE CONTROL ROOM - NIGHT
    Action paragraphs describe what the camera sees.
    [Wardrobe: MAYA = yellow raincoat over a grey sweater]
    [Props: brass key, radio]
    MAYA: Dialogue is written like this.
    ELIAS: And answered like this.

Stories without scene headings are split on paragraph breaks instead, and
location / time of day are inferred from keywords.  Dialogue speakers and
characters named in action lines are extracted either way, so a bare prose
story still produces a usable production package.
"""

from __future__ import annotations

import re
from pathlib import Path

from .models import DialogueLine, Scene, Story

_SCENE_HEADING = re.compile(
    r"^(?:SCENE\s+\d+\s*[-—:.]?\s*)?(INT\.?|EXT\.?|INT/EXT\.?)?\s*"
    r"([A-Z][A-Z0-9 '&/-]{2,}?)(?:\s*[-—]\s*([A-Z][A-Z ]{2,}))?$"
)
_SCENE_PREFIX = re.compile(r"^SCENE\s+(\d+)\b\s*[-—:.]?\s*(.*)$", re.IGNORECASE)
_DIALOGUE = re.compile(r"^([A-Z][A-Z0-9 .'-]{1,30}):\s+(.+)$")
_WARDROBE_DIRECTIVE = re.compile(r"^\[\s*Wardrobe:\s*([^=\]]+?)\s*=\s*(.+?)\s*\]$", re.IGNORECASE)
_PROPS_DIRECTIVE = re.compile(r"^\[\s*Props:\s*(.+?)\s*\]$", re.IGNORECASE)
_TRANSITION_DIRECTIVE = re.compile(r"^\[\s*Transition:\s*(.+?)\s*\]$", re.IGNORECASE)

_TIME_WORDS = (
    "dawn", "sunrise", "morning", "midday", "noon", "afternoon",
    "golden hour", "dusk", "sunset", "evening", "night", "midnight",
)
_LOCATION_HINTS = (
    "kitchen", "bedroom", "office", "street", "harbour", "harbor", "lighthouse",
    "station", "cafe", "café", "rooftop", "garden", "forest", "beach", "market",
    "hospital", "school", "workshop", "library", "bridge", "tunnel", "village",
    "city", "desert", "mountain", "river", "boat", "train", "room", "hall",
)
_TRANSITION_WORDS = ("later", "meanwhile", "next", "following", "hours later",
                     "the next", "that evening", "that night", "by morning")

# Words that look like dialogue speakers in prose but never are.
_NOT_SPEAKERS = {"TITLE", "LOGLINE", "CAST", "SCENE", "NOTE", "INT", "EXT"}


def _clean_heading_part(value: str) -> str:
    return " ".join(value.strip().strip("-—").split()).title()


def _parse_heading(line: str) -> tuple[str, str, str] | None:
    """Return (interior_exterior, location, time_of_day) or None."""
    text = line.strip()
    prefix = _SCENE_PREFIX.match(text)
    body = prefix.group(2).strip() if prefix else text
    if not body:
        return ("UNKNOWN", "Unspecified Location", "Unspecified")
    match = _SCENE_HEADING.match(body.upper())
    if not match:
        if prefix:  # "SCENE 3 - The harbour at dawn" style free heading.
            return ("UNKNOWN", _clean_heading_part(body), _infer_time(body))
        return None
    interior = (match.group(1) or "UNKNOWN").replace(".", "").upper()
    location = _clean_heading_part(match.group(2))
    time_of_day = _clean_heading_part(match.group(3)) if match.group(3) else _infer_time(body)
    return (interior, location, time_of_day)


def _infer_time(text: str) -> str:
    lowered = text.lower()
    for word in _TIME_WORDS:
        if word in lowered:
            return word.title()
    return "Unspecified"


def _infer_location(text: str) -> str:
    lowered = text.lower()
    for hint in _LOCATION_HINTS:
        if hint in lowered:
            return f"The {hint.title()}"
    return "Unspecified Location"


def _is_heading(line: str) -> bool:
    text = line.strip()
    if _SCENE_PREFIX.match(text):
        return True
    # Bare sluglines must be mostly uppercase and carry INT./EXT.
    return bool(re.match(r"^(INT\.?|EXT\.?)\s+[A-Z]", text))


def parse_story(text: str, source_name: str = "") -> Story:
    """Parse story text into a :class:`Story` with ordered scenes."""
    title = "Untitled Story"
    logline = ""
    cast_hints: dict[str, dict[str, str]] = {}
    scenes: list[Scene] = []
    current: Scene | None = None
    in_cast = False
    dialogue_order = 0

    def ensure_scene(heading: str = "") -> Scene:
        nonlocal current
        if current is None:
            current = Scene(
                index=len(scenes) + 1,
                heading=heading or f"Scene {len(scenes) + 1}",
                interior_exterior="UNKNOWN",
                location="Unspecified Location",
                time_of_day="Unspecified",
            )
            scenes.append(current)
        return current

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith("title:"):
            title = line.split(":", 1)[1].strip() or title
            continue
        if lowered.startswith("logline:"):
            logline = line.split(":", 1)[1].strip()
            continue
        if lowered.rstrip(":") == "cast":
            in_cast = True
            continue
        if in_cast:
            if _is_heading(line):
                in_cast = False
            elif line.startswith(("-", "*")):
                parts = [part.strip() for part in line.lstrip("-* ").split("|")]
                if parts and parts[0]:
                    name = parts[0].upper()
                    cast_hints[name] = {
                        "appearance": parts[1] if len(parts) > 1 else "",
                        "wardrobe": parts[2] if len(parts) > 2 else "",
                        "voice_note": parts[3] if len(parts) > 3 else "",
                    }
                continue
            else:
                in_cast = False

        if _is_heading(line):
            parsed = _parse_heading(line)
            assert parsed is not None
            interior, location, time_of_day = parsed
            current = Scene(
                index=len(scenes) + 1,
                heading=line,
                interior_exterior=interior,
                location=location,
                time_of_day=time_of_day,
            )
            scenes.append(current)
            continue

        wardrobe = _WARDROBE_DIRECTIVE.match(line)
        if wardrobe:
            ensure_scene().wardrobe_overrides[wardrobe.group(1).strip().upper()] = (
                wardrobe.group(2).strip()
            )
            continue
        props = _PROPS_DIRECTIVE.match(line)
        if props:
            scene = ensure_scene()
            for prop in props.group(1).split(","):
                cleaned = prop.strip().lower()
                if cleaned and cleaned not in scene.declared_props:
                    scene.declared_props.append(cleaned)
            continue
        transition = _TRANSITION_DIRECTIVE.match(line)
        if transition:
            ensure_scene().transition = transition.group(1).strip()
            continue

        dialogue = _DIALOGUE.match(line)
        if dialogue and dialogue.group(1).strip().upper() not in _NOT_SPEAKERS:
            scene = ensure_scene()
            dialogue_order += 1
            scene.dialogue.append(
                DialogueLine(
                    speaker=dialogue.group(1).strip().upper(),
                    text=dialogue.group(2).strip(),
                    scene_index=scene.index,
                    order=dialogue_order,
                )
            )
            continue

        # Plain action / prose line.
        scene = ensure_scene()
        scene.action_lines.append(line)
        if not scene.transition:
            for word in _TRANSITION_WORDS:
                if word in lowered:
                    scene.transition = word
                    break

    if not scenes:
        raise ValueError("No scenes could be parsed from the story text.")

    # Heading-less prose: if we ended up with a single giant scene built from
    # many paragraphs and there were no headings/dialogue structure, split it
    # on paragraph breaks so each beat becomes its own scene.
    only = scenes[0]
    if (
        len(scenes) == 1
        and only.heading.startswith("Scene ")
        and len(only.action_lines) > 3
        and not only.dialogue
    ):
        scenes = []
        for paragraph in only.action_lines:
            scene = Scene(
                index=len(scenes) + 1,
                heading=f"Scene {len(scenes) + 1}",
                interior_exterior="UNKNOWN",
                location=_infer_location(paragraph),
                time_of_day=_infer_time(paragraph),
                action_lines=[paragraph],
            )
            scenes.append(scene)

    # Fill in inferred location/time where a heading left them unspecified.
    for scene in scenes:
        if scene.location == "Unspecified Location":
            scene.location = _infer_location(scene.action_text)
        if scene.time_of_day == "Unspecified":
            scene.time_of_day = _infer_time(scene.action_text)

    return Story(
        title=title,
        logline=logline,
        scenes=scenes,
        cast_hints=cast_hints,
        source_name=source_name,
    )


def parse_story_file(path: str | Path) -> Story:
    """Read and parse a story file (UTF-8)."""
    story_path = Path(path)
    return parse_story(story_path.read_text(encoding="utf-8"), source_name=story_path.name)


def mentioned_characters(scene: Scene, names: list[str]) -> list[str]:
    """Characters named (by full name or first name) in a scene's action."""
    action = scene.action_text.lower()
    present: list[str] = []
    for name in names:
        first = name.split()[0].lower()
        if re.search(rf"\b{re.escape(first)}\b", action):
            present.append(name)
    return present

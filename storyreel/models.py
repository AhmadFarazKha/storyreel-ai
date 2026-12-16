"""Typed data model for a StoryReel production package.

Everything in this module is plain standard-library Python.  The dataclasses
are deliberately small and serialisable so the same objects can drive the CLI,
the JSON package, the backend manifests and the test-suite without any
translation layer in between.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DialogueLine:
    """One spoken line, attributed to a named character."""

    speaker: str
    text: str
    scene_index: int
    order: int

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["word_count"] = self.word_count
        return data


@dataclass
class Scene:
    """One parsed scene: heading facts, action, dialogue and directives."""

    index: int
    heading: str
    interior_exterior: str  # "INT", "EXT" or "UNKNOWN"
    location: str
    time_of_day: str
    action_lines: list[str] = field(default_factory=list)
    dialogue: list[DialogueLine] = field(default_factory=list)
    wardrobe_overrides: dict[str, str] = field(default_factory=dict)
    declared_props: list[str] = field(default_factory=list)
    transition: str = ""

    @property
    def action_text(self) -> str:
        return " ".join(self.action_lines)

    @property
    def dialogue_words(self) -> int:
        return sum(line.word_count for line in self.dialogue)

    @property
    def action_beats(self) -> int:
        """Rough count of distinct action beats (sentences, minimum one)."""
        text = self.action_text.strip()
        if not text:
            return 0
        beats = sum(text.count(mark) for mark in ".!?")
        return max(1, beats)

    @property
    def speakers(self) -> list[str]:
        seen: list[str] = []
        for line in self.dialogue:
            if line.speaker not in seen:
                seen.append(line.speaker)
        return seen

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["dialogue"] = [line.to_dict() for line in self.dialogue]
        data["dialogue_words"] = self.dialogue_words
        data["action_beats"] = self.action_beats
        data["speakers"] = self.speakers
        return data


@dataclass
class Story:
    """A parsed story: metadata, declared cast hints and ordered scenes."""

    title: str
    logline: str
    scenes: list[Scene]
    cast_hints: dict[str, dict[str, str]] = field(default_factory=dict)
    source_name: str = ""

    @property
    def dialogue_words(self) -> int:
        return sum(scene.dialogue_words for scene in self.scenes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "logline": self.logline,
            "source_name": self.source_name,
            "scene_count": len(self.scenes),
            "dialogue_words": self.dialogue_words,
            "scenes": [scene.to_dict() for scene in self.scenes],
        }


@dataclass
class CharacterProfile:
    """The locked character-bible entry reused verbatim in every prompt."""

    name: str
    slug: str
    appearance: str
    wardrobe: str
    voice_note: str
    seed: int
    first_scene: int
    dialogue_lines: int
    dialogue_words: int
    source: str  # "declared" (cast block) or "generated" (deterministic)

    @property
    def prompt_descriptor(self) -> str:
        """The exact string embedded in every video prompt for this character."""
        return f"{self.name}: {self.appearance}; wearing {self.wardrobe}"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["prompt_descriptor"] = self.prompt_descriptor
        return data


@dataclass
class ContinuityWarning:
    """One continuity finding, tied to a scene, with a severity."""

    scene_index: int
    code: str
    severity: str  # "low" | "medium" | "high"
    character: str
    message: str
    points: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SceneContinuity:
    """Ledger row plus drift-risk score for one scene."""

    scene_index: int
    location: str
    time_of_day: str
    characters_present: list[str]
    wardrobe: dict[str, str]
    props: list[str]
    drift_risk_score: int
    risk_level: str  # "low" | "medium" | "high"
    warnings: list[ContinuityWarning] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["warnings"] = [warning.to_dict() for warning in self.warnings]
        return data


@dataclass
class ShotPlan:
    """Directing plan for one scene, ready to hand to a render backend."""

    scene_index: int
    heading: str
    shot_size: str
    camera_move: str
    lighting: str
    lens_note: str
    video_prompt: str
    negative_prompt: str
    duration_seconds: float
    dialogue_seconds: float
    action_seconds: float
    clip_segments: int
    seed: int
    characters: list[str]
    coverage: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TimedLine:
    """A dialogue line placed on the film timeline (for SRT + script)."""

    scene_index: int
    speaker: str
    text: str
    start_seconds: float
    end_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

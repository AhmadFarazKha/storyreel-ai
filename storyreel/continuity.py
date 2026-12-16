"""Continuity ledger and drift-risk checker.

AI video models drift: wardrobes change between clips, props vanish,
characters teleport.  The ledger records, per scene, exactly who is present,
what each character is wearing, where they are and which props are in play.
The checker then scores every scene for drift risk and explains each finding
with a severity, so problems are caught on paper — before GPU time is spent.
"""

from __future__ import annotations

import re

from .models import CharacterProfile, ContinuityWarning, SceneContinuity, Story
from .parser import mentioned_characters

# Props recognised in action lines even without an explicit [Props:] line.
_PROP_LEXICON = (
    "brass key", "key", "letter", "envelope", "photograph", "photo", "phone",
    "radio", "lantern", "torch", "flashlight", "notebook", "map", "ticket",
    "umbrella", "bag", "backpack", "watch", "ring", "necklace", "cup", "mug",
    "bottle", "knife", "rope", "ladder", "bicycle", "car", "boat", "signal lamp",
    "logbook", "compass", "glasses", "scarf", "coat", "hat", "box", "folder",
)

_SEVERITY_POINTS = {"low": 8, "medium": 18, "high": 34}


def extract_props(scene_action: str, declared: list[str]) -> list[str]:
    """Declared props plus lexicon props found in the action text."""
    props = list(declared)
    lowered = scene_action.lower()
    for prop in _PROP_LEXICON:
        if re.search(rf"\b{re.escape(prop)}s?\b", lowered):
            # Avoid double-counting "brass key" and "key" as separate props.
            if any(prop in existing and prop != existing for existing in props):
                continue
            if prop not in props:
                props.append(prop)
    return props


def _risk_level(score: int) -> str:
    if score >= 50:
        return "high"
    if score >= 20:
        return "medium"
    return "low"


def build_continuity_ledger(
    story: Story, bible: list[CharacterProfile]
) -> list[SceneContinuity]:
    """Build the per-scene ledger and score drift risk for every scene."""
    by_name = {profile.name: profile for profile in bible}
    names = [profile.name for profile in bible]
    ledger: list[SceneContinuity] = []

    previous: SceneContinuity | None = None
    wardrobe_history: dict[str, list[str]] = {}

    for scene in story.scenes:
        mentioned = mentioned_characters(scene, names)
        present = list(dict.fromkeys(mentioned + scene.speakers))
        wardrobe: dict[str, str] = {}
        for name in present:
            override = scene.wardrobe_overrides.get(name)
            if override:
                wardrobe[name] = override
            elif previous is not None and name in previous.wardrobe:
                wardrobe[name] = previous.wardrobe[name]
            elif name in by_name:
                wardrobe[name] = by_name[name].wardrobe
        props = extract_props(scene.action_text, scene.declared_props)

        warnings: list[ContinuityWarning] = []

        def warn(code: str, severity: str, character: str, message: str) -> None:
            warnings.append(
                ContinuityWarning(
                    scene_index=scene.index,
                    code=code,
                    severity=severity,
                    character=character,
                    message=message,
                    points=_SEVERITY_POINTS[severity],
                )
            )

        # 1. Wardrobe drift: descriptor changed since the character last wore it.
        for name, descriptor in wardrobe.items():
            history = wardrobe_history.setdefault(name, [])
            if history and descriptor != history[-1]:
                same_place = previous is not None and previous.location == scene.location
                severity = "high" if same_place else "medium"
                warn(
                    "wardrobe_change", severity, name,
                    f"{name} wardrobe changed from '{history[-1]}' to "
                    f"'{descriptor}'"
                    + (" within the same location." if same_place
                       else " across a location change; confirm the change is intentional."),
                )
            if not history or history[-1] != descriptor:
                history.append(descriptor)

        # 2. Location jump with no transition marker and no time change.
        if previous is not None and previous.location != scene.location:
            if not scene.transition and previous.time_of_day == scene.time_of_day:
                warn(
                    "location_jump", "medium", "",
                    f"Location jumps from {previous.location} to {scene.location} "
                    f"at the same time of day ({scene.time_of_day}) with no "
                    "transition marker; add a transition or an establishing beat.",
                )
            elif not scene.transition:
                warn(
                    "location_jump", "low", "",
                    f"Location changes from {previous.location} to {scene.location}; "
                    "no explicit transition marker was declared.",
                )

        # 3. A character speaks but is never placed in the scene's action.
        for speaker in scene.speakers:
            if speaker not in mentioned:
                warn(
                    "speaker_not_placed", "medium", speaker,
                    f"{speaker} has dialogue in scene {scene.index} but is never "
                    "named in the action lines; the render prompt may omit or "
                    "misplace them.",
                )

        # 4. Character vanishes inside the same location.
        if previous is not None and previous.location == scene.location:
            for name in previous.characters_present:
                if name not in present:
                    warn(
                        "character_vanishes", "low", name,
                        f"{name} was present in the previous scene at "
                        f"{scene.location} and is absent here with no exit beat.",
                    )

        # 5. Props that disappear inside the same location.
        if previous is not None and previous.location == scene.location:
            for prop in previous.props:
                if prop not in props:
                    warn(
                        "prop_disappears", "low", "",
                        f"Prop '{prop}' was in play in the previous scene at "
                        f"{scene.location} and is not mentioned here.",
                    )

        # 6. Very long single dialogue lines are hard to lip-sync in one clip.
        for line in scene.dialogue:
            if line.word_count > 32:
                warn(
                    "long_dialogue_line", "low", line.speaker,
                    f"{line.speaker} speaks {line.word_count} words in one line; "
                    "consider splitting it across a reaction shot.",
                )

        # 7. A scene with nobody present cannot be directed or rendered.
        if not present:
            warn(
                "empty_scene", "high", "",
                f"Scene {scene.index} names no characters in action or dialogue.",
            )

        score = min(100, sum(warning.points for warning in warnings))
        row = SceneContinuity(
            scene_index=scene.index,
            location=scene.location,
            time_of_day=scene.time_of_day,
            characters_present=present,
            wardrobe=wardrobe,
            props=props,
            drift_risk_score=score,
            risk_level=_risk_level(score),
            warnings=warnings,
        )
        ledger.append(row)
        previous = row

    return ledger


def continuity_summary(ledger: list[SceneContinuity]) -> dict[str, int]:
    """Aggregate warning counts by severity plus the peak drift score."""
    summary = {"low": 0, "medium": 0, "high": 0, "total": 0, "peak_drift_risk": 0}
    for row in ledger:
        summary["peak_drift_risk"] = max(summary["peak_drift_risk"], row.drift_risk_score)
        for warning in row.warnings:
            summary[warning.severity] += 1
            summary["total"] += 1
    return summary

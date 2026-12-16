"""Shot planning, dialogue timing and subtitle generation.

Duration model (documented, measurable, and used identically everywhere):

* dialogue runs at ``WORDS_PER_SECOND`` = 2.5 words/second (150 wpm, a
  natural screen-dialogue pace);
* each action beat (sentence of action) adds ``SECONDS_PER_ACTION_BEAT``;
* a scene is at least ``MIN_SCENE_SECONDS`` long;
* render clips are capped at ``MAX_CLIP_SECONDS``, so longer scenes are
  split into that many clip segments for the backend manifests.
"""

from __future__ import annotations

import math

from .bible import deterministic_seed
from .models import CharacterProfile, SceneContinuity, ShotPlan, Story, TimedLine

WORDS_PER_SECOND = 2.5
SECONDS_PER_ACTION_BEAT = 1.8
MIN_SCENE_SECONDS = 4.0
MAX_CLIP_SECONDS = 8.0
LEAD_IN_SECONDS = 1.2  # establishing beat before the first line of a scene
LINE_GAP_SECONDS = 0.35  # breath between dialogue lines

_SHOT_SIZES = ("wide establishing shot", "medium wide shot", "medium shot",
               "medium close-up", "close-up", "over-the-shoulder shot")
_CAMERA_MOVES = ("slow push-in", "gentle tracking shot following the action",
                 "static locked-off frame",
                 "slow pan revealing the space", "handheld, restrained energy",
                 "slow dolly-out to widen the world")
_LIGHTING_BY_TIME = {
    "dawn": "soft blue-gold dawn light through haze, long shadows",
    "sunrise": "warm low sunrise light, gentle lens flare, fresh contrast",
    "morning": "clean morning light, soft shadows, natural skin tones",
    "midday": "bright overhead daylight softened by diffusion, crisp detail",
    "noon": "bright overhead daylight softened by diffusion, crisp detail",
    "afternoon": "warm afternoon light raking across the set",
    "golden hour": "golden-hour backlight, warm rim light on hair and shoulders",
    "dusk": "deep blue dusk ambience with warm practical lights",
    "sunset": "amber sunset glow against cooling blue shadows",
    "evening": "warm practical lamps against blue evening windows",
    "night": "moody night lighting, motivated practicals, deep shadows, "
             "cinematic contrast",
    "midnight": "near-darkness broken by a single motivated light source",
}
_NEGATIVE_PROMPT = (
    "identity drift, different person, changed wardrobe, changed hairstyle, "
    "extra limbs, deformed hands, morphing face, flicker, watermark, "
    "on-screen text, subtitles burned into frame, cartoon, CGI look, "
    "low resolution, blurry, duplicated character"
)


def scene_duration(scene_dialogue_words: int, action_beats: int) -> tuple[float, float, float]:
    """Return (total, dialogue, action) seconds for one scene."""
    dialogue_seconds = scene_dialogue_words / WORDS_PER_SECOND
    action_seconds = action_beats * SECONDS_PER_ACTION_BEAT
    total = max(MIN_SCENE_SECONDS, dialogue_seconds + action_seconds)
    return round(total, 2), round(dialogue_seconds, 2), round(action_seconds, 2)


def _lighting_for(time_of_day: str, interior_exterior: str) -> str:
    base = _LIGHTING_BY_TIME.get(time_of_day.lower(),
                                 "natural motivated lighting, cinematic contrast")
    if interior_exterior == "INT":
        return base + ", interior practicals shaping the faces"
    if interior_exterior == "EXT":
        return base + ", open-air depth with layered background"
    return base


def build_shot_plan(
    story: Story,
    bible: list[CharacterProfile],
    ledger: list[SceneContinuity],
) -> list[ShotPlan]:
    """Direct every scene: shot size, camera, lighting, prompt, duration."""
    by_name = {profile.name: profile for profile in bible}
    ledger_by_scene = {row.scene_index: row for row in ledger}
    plans: list[ShotPlan] = []

    for scene in story.scenes:
        row = ledger_by_scene[scene.index]
        characters = row.characters_present
        seed = deterministic_seed(story.title, f"scene-{scene.index}", scene.location)

        # Shot grammar: open wide, tighten as dialogue density rises, and
        # alternate camera language so consecutive scenes never feel identical.
        if scene.index == 1:
            shot_size = "wide establishing shot"
        elif scene.dialogue_words >= 45:
            shot_size = "medium close-up"
        elif len(characters) >= 3:
            shot_size = "medium wide shot"
        else:
            shot_size = _SHOT_SIZES[seed % len(_SHOT_SIZES)]
        camera_move = _CAMERA_MOVES[(seed // 11) % len(_CAMERA_MOVES)]
        if scene.index == 1:
            camera_move = "slow push-in"
        lighting = _lighting_for(scene.time_of_day, scene.interior_exterior)

        descriptors = "; ".join(
            by_name[name].prompt_descriptor for name in characters if name in by_name
        )
        action_summary = " ".join(scene.action_lines).strip()
        if len(action_summary) > 420:
            action_summary = action_summary[:417].rsplit(" ", 1)[0] + "..."
        props_note = f" Props in frame: {', '.join(row.props)}." if row.props else ""
        overrides = [
            f"{name} wears {row.wardrobe[name]} in this scene"
            for name in characters
            if name in by_name and row.wardrobe.get(name) != by_name[name].wardrobe
        ]
        override_note = (
            f" Scene wardrobe (continuity ledger): {'; '.join(overrides)}."
            if overrides else ""
        )
        video_prompt = (
            f"Cinematic live-action short film, {shot_size}, {camera_move}. "
            f"{scene.interior_exterior}. {scene.location} — {scene.time_of_day}. "
            f"{action_summary} "
            f"Characters (keep identical in every clip): {descriptors}. "
            f"Lighting: {lighting}.{props_note}{override_note} "
            "Photorealistic skin and fabric detail, consistent faces and "
            "wardrobe, natural lip movement synced to dialogue, shallow depth "
            "of field, film grain, 24fps motion."
        )

        total, dialogue_seconds, action_seconds = scene_duration(
            scene.dialogue_words, scene.action_beats
        )
        coverage = [f"Master: {shot_size}, {camera_move}"]
        for name in characters:
            coverage.append(f"Coverage: medium close-up on {name} for dialogue")
        if row.props:
            coverage.append(f"Insert: close-up detail of {row.props[0]}")

        plans.append(
            ShotPlan(
                scene_index=scene.index,
                heading=scene.heading,
                shot_size=shot_size,
                camera_move=camera_move,
                lighting=lighting,
                lens_note="35mm spherical lens, shallow depth of field"
                if shot_size != "wide establishing shot"
                else "24mm spherical lens, deep focus establishing geography",
                video_prompt=video_prompt,
                negative_prompt=_NEGATIVE_PROMPT,
                duration_seconds=total,
                dialogue_seconds=dialogue_seconds,
                action_seconds=action_seconds,
                clip_segments=max(1, math.ceil(total / MAX_CLIP_SECONDS)),
                seed=seed,
                characters=characters,
                coverage=coverage,
            )
        )
    return plans


def build_timeline(story: Story, plans: list[ShotPlan]) -> list[TimedLine]:
    """Place every dialogue line on the film timeline, scene by scene."""
    plan_by_scene = {plan.scene_index: plan for plan in plans}
    timed: list[TimedLine] = []
    cursor = 0.0
    for scene in story.scenes:
        plan = plan_by_scene[scene.index]
        scene_start = cursor
        line_cursor = scene_start + min(LEAD_IN_SECONDS, plan.duration_seconds * 0.2)
        for line in scene.dialogue:
            duration = max(0.8, line.word_count / WORDS_PER_SECOND)
            timed.append(
                TimedLine(
                    scene_index=scene.index,
                    speaker=line.speaker,
                    text=line.text,
                    start_seconds=round(line_cursor, 3),
                    end_seconds=round(line_cursor + duration, 3),
                )
            )
            line_cursor += duration + LINE_GAP_SECONDS
        cursor = scene_start + plan.duration_seconds
    return timed


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as an SRT timestamp (HH:MM:SS,mmm)."""
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt(timed_lines: list[TimedLine]) -> str:
    """Render timed dialogue as a valid SRT subtitle file."""
    blocks = []
    for number, line in enumerate(timed_lines, start=1):
        blocks.append(
            f"{number}\n"
            f"{format_srt_timestamp(line.start_seconds)} --> "
            f"{format_srt_timestamp(line.end_seconds)}\n"
            f"{line.speaker}: {line.text}\n"
        )
    return "\n".join(blocks)


def build_dialogue_script(
    story: Story, bible: list[CharacterProfile], timed_lines: list[TimedLine]
) -> str:
    """Human-readable voice/dialogue script with voice notes and timings."""
    by_name = {profile.name: profile for profile in bible}
    lines = [
        f"{story.title} — dialogue & voiceover script",
        "=" * 60,
        "",
        "Voice notes (locked per character):",
    ]
    for profile in bible:
        lines.append(f"  {profile.name}: {profile.voice_note}")
    lines.append("")
    current_scene = 0
    scene_by_index = {scene.index: scene for scene in story.scenes}
    for line in timed_lines:
        if line.scene_index != current_scene:
            current_scene = line.scene_index
            scene = scene_by_index[current_scene]
            lines.extend(["", f"SCENE {current_scene} — {scene.location} — "
                              f"{scene.time_of_day}", "-" * 60])
        stamp = format_srt_timestamp(line.start_seconds).replace(",", ".")
        voice = by_name[line.speaker].voice_note if line.speaker in by_name else ""
        lines.append(f"[{stamp}] {line.speaker} ({voice}):")
        lines.append(f"    {line.text}")
    lines.append("")
    return "\n".join(lines)

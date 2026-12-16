"""End-to-end pipeline: story text -> complete production package on disk."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .bible import build_character_bible
from .continuity import build_continuity_ledger, continuity_summary
from .manifests import all_manifests
from .models import CharacterProfile, SceneContinuity, ShotPlan, Story, TimedLine
from .parser import parse_story, parse_story_file
from .shots import build_dialogue_script, build_shot_plan, build_srt, build_timeline

PACKAGE_FILES = (
    "production_package.json",
    "character_bible.json",
    "character_bible.md",
    "continuity_ledger.json",
    "continuity_report.md",
    "shot_plan.json",
    "shot_plan.md",
    "dialogue_script.txt",
    "subtitles.srt",
    "manifests/wan22_jobs.json",
    "manifests/ltx_comfyui_workflows.json",
    "manifests/hosted_api_payloads.json",
)


@dataclass
class ProductionPackage:
    """Everything StoryReel derives from one story, before writing to disk."""

    story: Story
    bible: list[CharacterProfile]
    ledger: list[SceneContinuity]
    plans: list[ShotPlan]
    timed_lines: list[TimedLine]
    manifests: dict[str, dict[str, Any]]
    runtime_ms: float

    @property
    def total_duration_seconds(self) -> float:
        return round(sum(plan.duration_seconds for plan in self.plans), 2)

    @property
    def jobs_emitted(self) -> int:
        return sum(manifest["job_count"] for manifest in self.manifests.values())

    def measured(self) -> dict[str, Any]:
        """Exact measured numbers for this run (no estimates, no rounding up)."""
        summary = continuity_summary(self.ledger)
        return {
            "film_title": self.story.title,
            "scenes": len(self.story.scenes),
            "characters": len(self.bible),
            "dialogue_lines": len(self.timed_lines),
            "dialogue_words": self.story.dialogue_words,
            "total_duration_seconds": self.total_duration_seconds,
            "clip_segments": sum(plan.clip_segments for plan in self.plans),
            "continuity_warnings": {
                "low": summary["low"],
                "medium": summary["medium"],
                "high": summary["high"],
                "total": summary["total"],
            },
            "peak_drift_risk": summary["peak_drift_risk"],
            "jobs_emitted": self.jobs_emitted,
            "jobs_by_backend": {
                name: manifest["job_count"]
                for name, manifest in self.manifests.items()
            },
            "runtime_ms": round(self.runtime_ms, 2),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "film_title": self.story.title,
            "logline": self.story.logline,
            "generated_by": "StoryReel AI (directing + continuity layer; "
                            "a GPU backend renders the footage)",
            "measured": self.measured(),
            "story": self.story.to_dict(),
            "character_bible": [profile.to_dict() for profile in self.bible],
            "continuity_ledger": [row.to_dict() for row in self.ledger],
            "shot_plan": [plan.to_dict() for plan in self.plans],
            "timeline": [line.to_dict() for line in self.timed_lines],
        }


def build_package(story: Story) -> ProductionPackage:
    """Run every directing stage over a parsed story."""
    started = time.perf_counter()
    bible = build_character_bible(story)
    ledger = build_continuity_ledger(story, bible)
    plans = build_shot_plan(story, bible, ledger)
    timed_lines = build_timeline(story, plans)
    manifests = all_manifests(story, plans, bible)
    runtime_ms = (time.perf_counter() - started) * 1000
    return ProductionPackage(
        story=story, bible=bible, ledger=ledger, plans=plans,
        timed_lines=timed_lines, manifests=manifests, runtime_ms=runtime_ms,
    )


def plan_story_text(text: str, source_name: str = "") -> ProductionPackage:
    return build_package(parse_story(text, source_name=source_name))


def plan_story_file(path: str | Path) -> ProductionPackage:
    return build_package(parse_story_file(path))


def _bible_markdown(package: ProductionPackage) -> str:
    lines = [f"# Character Bible — {package.story.title}", "",
             "Locked descriptors. Every scene prompt embeds these verbatim so "
             "faces, wardrobe and voices stay identical across clips.", ""]
    for profile in package.bible:
        lines += [
            f"## {profile.name}  (seed {profile.seed}, {profile.source})",
            "",
            f"- **Appearance:** {profile.appearance}",
            f"- **Wardrobe:** {profile.wardrobe}",
            f"- **Voice:** {profile.voice_note}",
            f"- **First appears:** scene {profile.first_scene}; "
            f"{profile.dialogue_lines} dialogue lines, "
            f"{profile.dialogue_words} spoken words",
            f"- **Prompt descriptor:** `{profile.prompt_descriptor}`",
            "",
        ]
    return "\n".join(lines)


def _continuity_markdown(package: ProductionPackage) -> str:
    summary = continuity_summary(package.ledger)
    lines = [f"# Continuity Report — {package.story.title}", "",
             f"Warnings: {summary['total']} total "
             f"({summary['high']} high, {summary['medium']} medium, "
             f"{summary['low']} low). Peak drift risk: "
             f"{summary['peak_drift_risk']}/100.", ""]
    for row in package.ledger:
        lines += [
            f"## Scene {row.scene_index} — {row.location} — {row.time_of_day}",
            "",
            f"- Present: {', '.join(row.characters_present) or 'nobody'}",
            f"- Props: {', '.join(row.props) or 'none tracked'}",
            f"- Drift risk: **{row.drift_risk_score}/100 ({row.risk_level})**",
        ]
        for name, descriptor in row.wardrobe.items():
            lines.append(f"- Wardrobe {name}: {descriptor}")
        for warning in row.warnings:
            lines.append(f"- [{warning.severity.upper()}] {warning.code}: "
                         f"{warning.message}")
        lines.append("")
    return "\n".join(lines)


def _shot_plan_markdown(package: ProductionPackage) -> str:
    lines = [f"# Shot Plan — {package.story.title}", "",
             f"Total planned duration: {package.total_duration_seconds}s across "
             f"{len(package.plans)} scenes.", ""]
    for plan in package.plans:
        lines += [
            f"## Scene {plan.scene_index} — {plan.heading}",
            "",
            f"- Shot: {plan.shot_size}; camera: {plan.camera_move}; "
            f"lens: {plan.lens_note}",
            f"- Lighting: {plan.lighting}",
            f"- Duration: {plan.duration_seconds}s "
            f"(dialogue {plan.dialogue_seconds}s + action "
            f"{plan.action_seconds}s), {plan.clip_segments} clip segment(s), "
            f"seed {plan.seed}",
            f"- Coverage: {'; '.join(plan.coverage)}",
            "",
            "**Video prompt**",
            "",
            f"> {plan.video_prompt}",
            "",
            f"**Negative prompt:** {plan.negative_prompt}",
            "",
        ]
    return "\n".join(lines)


def write_package(package: ProductionPackage, out_dir: str | Path) -> list[Path]:
    """Write the full production package; returns the files written."""
    out = Path(out_dir)
    (out / "manifests").mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def write(relative: str, content: str) -> None:
        path = out / relative
        path.write_text(content, encoding="utf-8")
        written.append(path)

    def write_json(relative: str, payload: Any) -> None:
        write(relative, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    write_json("production_package.json", package.to_dict())
    write_json("character_bible.json",
               [profile.to_dict() for profile in package.bible])
    write("character_bible.md", _bible_markdown(package))
    write_json("continuity_ledger.json",
               [row.to_dict() for row in package.ledger])
    write("continuity_report.md", _continuity_markdown(package))
    write_json("shot_plan.json", [plan.to_dict() for plan in package.plans])
    write("shot_plan.md", _shot_plan_markdown(package))
    write("dialogue_script.txt",
          build_dialogue_script(package.story, package.bible, package.timed_lines))
    write("subtitles.srt", build_srt(package.timed_lines))
    for name, manifest in package.manifests.items():
        write_json(f"manifests/{name}.json", manifest)
    return written


_SRT_BLOCK = re.compile(
    r"(\d+)\n(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> "
    r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\n(.+)"
)


def validate_package(out_dir: str | Path) -> list[str]:
    """Validate a written package; returns a list of problems (empty = valid)."""
    out = Path(out_dir)
    problems: list[str] = []
    for relative in PACKAGE_FILES:
        if not (out / relative).is_file():
            problems.append(f"missing file: {relative}")
    if problems:
        return problems

    try:
        package = json.loads((out / "production_package.json").read_text("utf-8"))
        bible = json.loads((out / "character_bible.json").read_text("utf-8"))
        plans = json.loads((out / "shot_plan.json").read_text("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        return [f"unreadable JSON: {error}"]

    descriptors = {entry["name"]: entry["prompt_descriptor"] for entry in bible}
    for plan in plans:
        if not plan.get("seed"):
            problems.append(f"scene {plan.get('scene_index')}: missing seed")
        if plan.get("duration_seconds", 0) <= 0:
            problems.append(f"scene {plan.get('scene_index')}: non-positive duration")
        for name in plan.get("characters", []):
            if name in descriptors and descriptors[name] not in plan["video_prompt"]:
                problems.append(
                    f"scene {plan['scene_index']}: prompt does not embed the "
                    f"locked descriptor for {name} verbatim"
                )
    if package.get("measured", {}).get("scenes") != len(plans):
        problems.append("measured scene count does not match the shot plan")

    srt = (out / "subtitles.srt").read_text(encoding="utf-8")
    previous_end = -1.0
    for match in _SRT_BLOCK.finditer(srt):
        start = (int(match.group(2)) * 3600 + int(match.group(3)) * 60
                 + int(match.group(4)) + int(match.group(5)) / 1000)
        end = (int(match.group(6)) * 3600 + int(match.group(7)) * 60
               + int(match.group(8)) + int(match.group(9)) / 1000)
        if end <= start:
            problems.append(f"subtitle {match.group(1)} ends before it starts")
        if start < previous_end:
            problems.append(f"subtitle {match.group(1)} overlaps the previous cue")
        previous_end = end
    return problems

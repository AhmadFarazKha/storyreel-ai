"""Command-line interface: ``plan`` a story, ``validate`` a package."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import plan_story_file, validate_package, write_package


def _cmd_plan(args: argparse.Namespace) -> int:
    story_path = Path(args.story)
    if not story_path.is_file():
        print(f"error: story file not found: {story_path}", file=sys.stderr)
        return 2
    try:
        package = plan_story_file(story_path)
    except (ValueError, UnicodeDecodeError) as error:
        print(f"error: could not parse story: {error}", file=sys.stderr)
        return 2
    written = write_package(package, args.out)
    measured = package.measured()
    warnings = measured["continuity_warnings"]

    print(f"StoryReel AI — production package for '{package.story.title}'")
    print(f"  scenes:            {measured['scenes']}")
    print(f"  characters:        {measured['characters']} "
          f"({', '.join(p.name for p in package.bible)})")
    print(f"  dialogue:          {measured['dialogue_lines']} lines, "
          f"{measured['dialogue_words']} words")
    print(f"  planned duration:  {measured['total_duration_seconds']}s "
          f"({measured['clip_segments']} clip segments)")
    print(f"  continuity:        {warnings['total']} warnings "
          f"({warnings['high']} high, {warnings['medium']} medium, "
          f"{warnings['low']} low), peak drift risk "
          f"{measured['peak_drift_risk']}/100")
    print(f"  backend jobs:      {measured['jobs_emitted']} "
          f"(Wan 2.2 {measured['jobs_by_backend']['wan22_jobs']}, "
          f"LTX/ComfyUI {measured['jobs_by_backend']['ltx_comfyui_workflows']}, "
          f"hosted API {measured['jobs_by_backend']['hosted_api_payloads']})")
    print(f"  runtime:           {measured['runtime_ms']} ms")
    print(f"  files written:     {len(written)} -> {args.out}")
    for row in package.ledger:
        for warning in row.warnings:
            print(f"  [{warning.severity}] scene {row.scene_index}: "
                  f"{warning.message}")
    print("Note: StoryReel is the directing/continuity layer; submit the "
          "manifests to a GPU backend (Wan 2.2 / LTX / hosted API) to render.")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    target = Path(args.target)
    if target.is_dir():
        problems = validate_package(target)
        if problems:
            print(f"INVALID package at {target}:")
            for problem in problems:
                print(f"  - {problem}")
            return 1
        print(f"VALID production package at {target}: all files present, "
              "prompts embed locked descriptors verbatim, subtitles are "
              "monotonic, seeds and durations check out.")
        return 0
    if target.is_file():
        try:
            package = plan_story_file(target)
        except (ValueError, UnicodeDecodeError) as error:
            print(f"INVALID story {target}: {error}")
            return 1
        measured = package.measured()
        print(f"VALID story '{package.story.title}': {measured['scenes']} "
              f"scenes, {measured['characters']} characters, "
              f"{measured['dialogue_words']} dialogue words, planned "
              f"{measured['total_duration_seconds']}s.")
        return 0
    print(f"error: no such file or directory: {target}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="storyreel",
        description="StoryReel AI: story text in, multi-scene short-film "
                    "production package out.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan = subparsers.add_parser("plan", help="build a production package")
    plan.add_argument("story", help="path to the story text file")
    plan.add_argument("--out", default="outputs",
                      help="output directory (default: outputs)")
    plan.set_defaults(func=_cmd_plan)

    validate = subparsers.add_parser(
        "validate", help="validate a story file or a written package")
    validate.add_argument("target", help="story file or package directory")
    validate.set_defaults(func=_cmd_validate)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

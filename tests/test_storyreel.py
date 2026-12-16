"""StoryReel test-suite (standard-library unittest, no dependencies).

Run from the project root:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storyreel.bible import build_character_bible, deterministic_seed  # noqa: E402
from storyreel.cli import main as cli_main  # noqa: E402
from storyreel.continuity import build_continuity_ledger, continuity_summary  # noqa: E402
from storyreel.manifests import all_manifests  # noqa: E402
from storyreel.parser import parse_story  # noqa: E402
from storyreel.pipeline import (  # noqa: E402
    plan_story_file,
    plan_story_text,
    validate_package,
    write_package,
)
from storyreel.shots import (  # noqa: E402
    build_srt,
    format_srt_timestamp,
    scene_duration,
)

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sample_story.txt"

MINI_STORY = """Title: Mini
Logline: A tiny test film.

Cast:
- ANA | a woman with red hair and green eyes | a blue coat | calm clear voice

SCENE 1 - INT. KITCHEN - MORNING
Ana pours tea beside the window while Ben watches the door.
[Props: mug]
ANA: The train leaves in an hour, Ben.
BEN: Then we drink fast and run.

SCENE 2 - EXT. STATION PLATFORM - MORNING
Ana and Ben sprint along the platform as the train sighs to a stop.
ANA: We made it. Barely, but we made it.
"""


class ParserTests(unittest.TestCase):
    def test_scene_headings_location_and_time(self):
        story = parse_story(MINI_STORY)
        self.assertEqual(story.title, "Mini")
        self.assertEqual(len(story.scenes), 2)
        self.assertEqual(story.scenes[0].interior_exterior, "INT")
        self.assertEqual(story.scenes[0].location, "Kitchen")
        self.assertEqual(story.scenes[0].time_of_day, "Morning")
        self.assertEqual(story.scenes[1].location, "Station Platform")

    def test_dialogue_speakers_and_word_counts(self):
        story = parse_story(MINI_STORY)
        self.assertEqual(story.scenes[0].speakers, ["ANA", "BEN"])
        self.assertEqual(story.scenes[0].dialogue[0].word_count, 7)
        self.assertGreater(story.dialogue_words, 15)

    def test_cast_block_hints_are_parsed(self):
        story = parse_story(MINI_STORY)
        self.assertEqual(story.cast_hints["ANA"]["wardrobe"], "a blue coat")
        self.assertIn("red hair", story.cast_hints["ANA"]["appearance"])

    def test_headingless_prose_splits_into_scenes(self):
        prose = "\n\n".join(
            f"Paragraph {n} happens in the garden at dawn, quietly."
            for n in range(1, 6)
        )
        story = parse_story(prose)
        self.assertEqual(len(story.scenes), 5)
        self.assertEqual(story.scenes[0].location, "The Garden")
        self.assertEqual(story.scenes[0].time_of_day, "Dawn")

    def test_wardrobe_and_props_directives(self):
        story = parse_story(
            "Title: X\n\nSCENE 1 - INT. HALL - NIGHT\n"
            "Ana waits.\n[Wardrobe: ANA = a silver dress]\n"
            "[Props: brass key, letter]\nANA: Here.\n"
        )
        scene = story.scenes[0]
        self.assertEqual(scene.wardrobe_overrides["ANA"], "a silver dress")
        self.assertEqual(scene.declared_props, ["brass key", "letter"])


class BibleTests(unittest.TestCase):
    def test_declared_character_keeps_written_descriptor(self):
        bible = build_character_bible(parse_story(MINI_STORY))
        ana = next(p for p in bible if p.name == "ANA")
        self.assertEqual(ana.source, "declared")
        self.assertIn("red hair", ana.prompt_descriptor)
        self.assertIn("wearing a blue coat", ana.prompt_descriptor)

    def test_undeclared_character_gets_generated_descriptor(self):
        bible = build_character_bible(parse_story(MINI_STORY))
        ben = next(p for p in bible if p.name == "BEN")
        self.assertEqual(ben.source, "generated")
        self.assertTrue(ben.appearance and ben.wardrobe and ben.voice_note)

    def test_bible_is_deterministic_across_runs(self):
        first = build_character_bible(parse_story(MINI_STORY))
        second = build_character_bible(parse_story(MINI_STORY))
        self.assertEqual([p.to_dict() for p in first],
                         [p.to_dict() for p in second])

    def test_seeds_differ_per_character(self):
        self.assertNotEqual(deterministic_seed("Film", "ANA"),
                            deterministic_seed("Film", "BEN"))


class ContinuityTests(unittest.TestCase):
    def _ledger(self, text):
        story = parse_story(text)
        return build_continuity_ledger(story, build_character_bible(story))

    def test_wardrobe_change_is_flagged(self):
        ledger = self._ledger(
            "Title: X\n\nCast:\n- ANA | red hair | a blue coat | calm voice\n\n"
            "SCENE 1 - INT. HALL - NIGHT\nAna waits by the door.\nANA: One.\n\n"
            "SCENE 2 - INT. HALL - NIGHT\nAna still waits by the door.\n"
            "[Wardrobe: ANA = a silver dress]\nANA: Two.\n"
        )
        codes = [w.code for w in ledger[1].warnings]
        self.assertIn("wardrobe_change", codes)
        warning = next(w for w in ledger[1].warnings
                       if w.code == "wardrobe_change")
        self.assertEqual(warning.severity, "high")  # same location

    def test_location_jump_without_transition_is_flagged(self):
        ledger = self._ledger(MINI_STORY)
        codes = [w.code for w in ledger[1].warnings]
        self.assertIn("location_jump", codes)

    def test_speaker_not_placed_in_action_is_flagged(self):
        ledger = self._ledger(
            "Title: X\n\nSCENE 1 - INT. HALL - NIGHT\n"
            "Ana waits alone.\nBEN: I am a voice from nowhere.\n"
        )
        codes = [w.code for w in ledger[0].warnings]
        self.assertIn("speaker_not_placed", codes)

    def test_prop_disappearing_in_same_location_is_flagged(self):
        ledger = self._ledger(
            "Title: X\n\nSCENE 1 - INT. HALL - NIGHT\n"
            "Ana holds the brass key tightly.\nANA: Got it.\n\n"
            "SCENE 2 - INT. HALL - NIGHT\nAna stands empty-handed.\nANA: Gone.\n"
        )
        codes = [w.code for w in ledger[1].warnings]
        self.assertIn("prop_disappears", codes)

    def test_drift_score_and_summary_are_consistent(self):
        ledger = self._ledger(MINI_STORY)
        for row in ledger:
            self.assertEqual(
                row.drift_risk_score,
                min(100, sum(w.points for w in row.warnings)),
            )
            self.assertIn(row.risk_level, {"low", "medium", "high"})
        summary = continuity_summary(ledger)
        self.assertEqual(summary["total"],
                         summary["low"] + summary["medium"] + summary["high"])


class ShotAndTimingTests(unittest.TestCase):
    def test_duration_model_math(self):
        total, dialogue, action = scene_duration(25, 2)
        self.assertEqual(dialogue, 10.0)          # 25 words / 2.5 wps
        self.assertAlmostEqual(action, 3.6)       # 2 beats * 1.8s
        self.assertAlmostEqual(total, 13.6)
        self.assertEqual(scene_duration(1, 0)[0], 4.0)  # minimum scene

    def test_prompt_embeds_bible_descriptor_verbatim(self):
        package = plan_story_text(MINI_STORY)
        descriptors = {p.name: p.prompt_descriptor for p in package.bible}
        for plan in package.plans:
            for name in plan.characters:
                self.assertIn(descriptors[name], plan.video_prompt)
            self.assertIn("identity drift", plan.negative_prompt)
            self.assertGreater(plan.seed, 0)

    def test_wardrobe_override_appears_in_prompt(self):
        package = plan_story_text(
            "Title: X\n\nCast:\n- ANA | red hair | a blue coat | calm voice\n\n"
            "SCENE 1 - EXT. BEACH - DAWN\nAna walks the shoreline.\n"
            "[Wardrobe: ANA = a white summer dress]\nANA: Morning.\n"
        )
        self.assertIn("white summer dress", package.plans[0].video_prompt)

    def test_timeline_is_monotonic_and_inside_the_film(self):
        package = plan_story_file(SAMPLE)
        previous_end = 0.0
        for line in package.timed_lines:
            self.assertGreaterEqual(line.start_seconds, previous_end - 0.001)
            self.assertGreater(line.end_seconds, line.start_seconds)
            previous_end = line.end_seconds
        self.assertLessEqual(previous_end, package.total_duration_seconds + 0.5)

    def test_srt_format(self):
        self.assertEqual(format_srt_timestamp(3661.5), "01:01:01,500")
        package = plan_story_text(MINI_STORY)
        srt = build_srt(package.timed_lines)
        self.assertIn("00:00:", srt)
        self.assertIn("-->", srt)
        self.assertIn("ANA:", srt)


class ManifestTests(unittest.TestCase):
    def test_all_three_backends_emit_jobs(self):
        package = plan_story_file(SAMPLE)
        manifests = all_manifests(package.story, package.plans, package.bible)
        self.assertEqual(set(manifests),
                         {"wan22_jobs", "ltx_comfyui_workflows",
                          "hosted_api_payloads"})
        wan = manifests["wan22_jobs"]
        self.assertEqual(wan["job_count"],
                         sum(p.clip_segments for p in package.plans))
        self.assertTrue(all(job["seed"] > 0 for job in wan["jobs"]))
        self.assertTrue(all(job["frames"] > 0 for job in wan["jobs"]))

    def test_comfyui_graph_shape(self):
        package = plan_story_text(MINI_STORY)
        graph = package.manifests["ltx_comfyui_workflows"]["jobs"][0][
            "comfyui_api_prompt"]
        class_types = {node["class_type"] for node in graph.values()}
        self.assertIn("KSampler", class_types)
        self.assertIn("CLIPTextEncode", class_types)
        self.assertIn("SaveVideo", class_types)

    def test_hosted_payload_carries_character_references(self):
        package = plan_story_text(MINI_STORY)
        payload = package.manifests["hosted_api_payloads"]["jobs"][0]
        references = payload["request"]["character_references"]
        self.assertTrue(references)
        self.assertIn("prompt", payload["request"])


class PackageTests(unittest.TestCase):
    def test_sample_story_package_numbers(self):
        package = plan_story_file(SAMPLE)
        measured = package.measured()
        self.assertEqual(measured["scenes"], 7)
        self.assertEqual(measured["characters"], 3)
        self.assertGreater(measured["dialogue_words"], 250)
        self.assertGreater(measured["total_duration_seconds"], 120)
        self.assertEqual(measured["jobs_emitted"],
                         sum(measured["jobs_by_backend"].values()))

    def test_write_and_validate_round_trip(self):
        package = plan_story_file(SAMPLE)
        with tempfile.TemporaryDirectory() as tmp:
            written = write_package(package, tmp)
            self.assertEqual(len(written), 12)
            self.assertEqual(validate_package(tmp), [])
            payload = json.loads(
                (Path(tmp) / "production_package.json").read_text("utf-8"))
            self.assertEqual(payload["measured"]["scenes"], 7)

    def test_validate_detects_missing_and_tampered_files(self):
        package = plan_story_text(MINI_STORY)
        with tempfile.TemporaryDirectory() as tmp:
            write_package(package, tmp)
            (Path(tmp) / "subtitles.srt").unlink()
            self.assertTrue(validate_package(tmp))
        with tempfile.TemporaryDirectory() as tmp:
            write_package(package, tmp)
            plans_path = Path(tmp) / "shot_plan.json"
            plans = json.loads(plans_path.read_text("utf-8"))
            plans[0]["video_prompt"] = "a person walks"
            plans_path.write_text(json.dumps(plans), encoding="utf-8")
            problems = validate_package(tmp)
            self.assertTrue(any("verbatim" in p for p in problems))

    def test_cli_plan_and_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "outputs")
            self.assertEqual(
                cli_main(["plan", str(SAMPLE), "--out", out]), 0)
            self.assertEqual(cli_main(["validate", out]), 0)
            self.assertEqual(cli_main(["validate", str(SAMPLE)]), 0)
            self.assertEqual(
                cli_main(["plan", str(Path(tmp) / "missing.txt")]), 2)


if __name__ == "__main__":
    unittest.main()

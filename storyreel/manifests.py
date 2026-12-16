"""Backend render-job manifests.

StoryReel is the directing and continuity layer: it does not render footage
itself and never pretends to.  What it emits is a complete, ready-to-submit
job package for real GPU text-to-video backends:

* **Wan 2.2** — open-weights model (Apache-2.0), one job per clip segment;
* **LTX via ComfyUI** — a ComfyUI API-format node graph per scene;
* **Hosted text-to-video API** — a provider-neutral JSON payload per scene.

Every job carries the locked character descriptors, the negative prompt, the
deterministic seed and the exact duration, so the same story always produces
the same render queue.
"""

from __future__ import annotations

from typing import Any

from .models import CharacterProfile, ShotPlan, Story
from .shots import MAX_CLIP_SECONDS

WIDTH = 720
HEIGHT = 1280  # vertical short-film master
FPS = 24


def _segment_durations(plan: ShotPlan) -> list[float]:
    """Split a scene duration into backend-sized clip segments."""
    segments: list[float] = []
    remaining = plan.duration_seconds
    while remaining > MAX_CLIP_SECONDS:
        segments.append(MAX_CLIP_SECONDS)
        remaining = round(remaining - MAX_CLIP_SECONDS, 2)
    if remaining > 0:
        segments.append(round(remaining, 2))
    return segments or [plan.duration_seconds]


def wan22_jobs(story: Story, plans: list[ShotPlan]) -> dict[str, Any]:
    """Wan 2.2 text-to-video jobs, one per clip segment."""
    jobs = []
    for plan in plans:
        for segment, duration in enumerate(_segment_durations(plan), start=1):
            jobs.append({
                "job_id": f"wan22-scene{plan.scene_index:02d}-seg{segment:02d}",
                "backend": "wan2.2-t2v",
                "model": "Wan-AI/Wan2.2-T2V-A14B",
                "license": "Apache-2.0",
                "scene_index": plan.scene_index,
                "segment": segment,
                "prompt": plan.video_prompt,
                "negative_prompt": plan.negative_prompt,
                "width": WIDTH,
                "height": HEIGHT,
                "fps": FPS,
                "duration_seconds": duration,
                "frames": int(round(duration * FPS)),
                "seed": plan.seed + segment - 1,
                "guidance_scale": 5.0,
                "characters": plan.characters,
                "output_file": f"renders/scene{plan.scene_index:02d}_seg{segment:02d}.mp4",
            })
    return {
        "backend": "wan2.2",
        "note": "Submit each job to a GPU host running Wan 2.2; StoryReel "
                "directs and checks continuity, the backend renders footage.",
        "film_title": story.title,
        "job_count": len(jobs),
        "jobs": jobs,
    }


def ltx_comfyui_workflows(story: Story, plans: list[ShotPlan]) -> dict[str, Any]:
    """LTX-Video jobs as ComfyUI API-format node graphs, one per scene."""
    workflows = []
    for plan in plans:
        frames = int(round(min(plan.duration_seconds, MAX_CLIP_SECONDS) * FPS))
        graph = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": "ltx-video-2b-v0.9.safetensors"}},
            "2": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": plan.video_prompt, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": plan.negative_prompt, "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLTXVLatentVideo",
                  "inputs": {"width": WIDTH, "height": HEIGHT,
                             "length": frames, "batch_size": 1}},
            "5": {"class_type": "KSampler",
                  "inputs": {"seed": plan.seed, "steps": 30, "cfg": 3.0,
                             "sampler_name": "euler", "scheduler": "normal",
                             "denoise": 1.0, "model": ["1", 0],
                             "positive": ["2", 0], "negative": ["3", 0],
                             "latent_image": ["4", 0]}},
            "6": {"class_type": "VAEDecode",
                  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveVideo",
                  "inputs": {"images": ["6", 0], "fps": FPS,
                             "filename_prefix":
                                 f"storyreel/scene{plan.scene_index:02d}"}},
        }
        workflows.append({
            "job_id": f"ltx-scene{plan.scene_index:02d}",
            "backend": "ltx-via-comfyui",
            "scene_index": plan.scene_index,
            "seed": plan.seed,
            "duration_seconds": plan.duration_seconds,
            "clip_segments": plan.clip_segments,
            "comfyui_api_prompt": graph,
            "submit_to": "POST http://127.0.0.1:8188/prompt  {\"prompt\": <graph>}",
        })
    return {
        "backend": "ltx-comfyui",
        "note": "Each comfyui_api_prompt is a ComfyUI API-format graph; queue "
                "it on a GPU host running ComfyUI with LTX-Video weights. "
                "Scenes longer than one clip repeat with seed+segment.",
        "film_title": story.title,
        "job_count": len(workflows),
        "jobs": workflows,
    }


def hosted_api_payloads(
    story: Story, plans: list[ShotPlan], bible: list[CharacterProfile]
) -> dict[str, Any]:
    """Provider-neutral hosted text-to-video API payloads, one per scene."""
    by_name = {profile.name: profile for profile in bible}
    payloads = []
    for plan in plans:
        payloads.append({
            "job_id": f"hosted-scene{plan.scene_index:02d}",
            "backend": "hosted-text-to-video-api",
            "scene_index": plan.scene_index,
            "request": {
                "prompt": plan.video_prompt,
                "negative_prompt": plan.negative_prompt,
                "aspect_ratio": "9:16",
                "resolution": f"{WIDTH}x{HEIGHT}",
                "duration_seconds": plan.duration_seconds,
                "seed": plan.seed,
                "camera": {"shot_size": plan.shot_size, "move": plan.camera_move},
                "character_references": [
                    {
                        "name": name,
                        "descriptor": by_name[name].prompt_descriptor,
                        "voice_note": by_name[name].voice_note,
                        "seed": by_name[name].seed,
                    }
                    for name in plan.characters if name in by_name
                ],
            },
            "expected_response": {"video_url": "<provider returns rendered clip URL>"},
        })
    return {
        "backend": "hosted-api",
        "note": "Map request fields to your provider's schema; character "
                "references carry the locked bible descriptors verbatim.",
        "film_title": story.title,
        "job_count": len(payloads),
        "jobs": payloads,
    }


def all_manifests(
    story: Story, plans: list[ShotPlan], bible: list[CharacterProfile]
) -> dict[str, dict[str, Any]]:
    """All three backend manifests, keyed by output filename stem."""
    return {
        "wan22_jobs": wan22_jobs(story, plans),
        "ltx_comfyui_workflows": ltx_comfyui_workflows(story, plans),
        "hosted_api_payloads": hosted_api_payloads(story, plans, bible),
    }

# StoryReel AI

**Story text in → multi-scene short-film production package out.**

StoryReel AI is the directing and continuity layer for AI short films. You give
it a story as plain text; it parses the scenes, locks a character bible so the
same faces, wardrobes and voices repeat in every clip, checks continuity
before any GPU time is spent, plans every shot, times the dialogue, and emits
ready-to-submit render jobs for **Wan 2.2**, **LTX-Video via ComfyUI**, and a
**hosted text-to-video API**.

It is pure Python 3.10+ standard library — **zero runtime dependencies** — and
it is honest about its boundary: StoryReel directs and checks; a GPU backend
renders the footage. There is no fake "generated video" anywhere in this repo.

![Storyboard for the sample film](outputs/storyboard.png)

## The problem

Anyone can prompt a text-to-video model for one beautiful clip. A *film* is
harder: the same character must keep the same face, hair, wardrobe and voice
across seven scenes; props must not vanish; a raincoat removed at dawn must be
a decision, not an accident; dialogue must fit the clip length; and every
scene needs a shot size, a camera move and a lighting idea before rendering.
Today that directing work is done by hand, in spreadsheets, or not at all —
and the drift is discovered after expensive renders.

StoryReel turns that hand work into a deterministic pipeline with measurable
output: the same story always produces the same bible, the same seeds, the
same shot plan and the same render queue, on any machine.

## What it does

- **Story parser** — scene headings (`SCENE 1 - INT. LIGHTHOUSE - NIGHT`),
  `CHARACTER: dialogue` lines, an optional declared cast block, and
  `[Wardrobe: …]`, `[Props: …]`, `[Transition: …]` directives. Heading-less
  prose is split on paragraph breaks with location/time inferred from
  keywords, so even a bare story produces a usable package.
- **Character bible** — one locked entry per character: appearance descriptor,
  wardrobe descriptor, voice note and a deterministic seed. Declared cast
  entries are used exactly as written; undeclared characters get a stable
  generated descriptor (hash-derived, identical across runs and machines).
- **Continuity ledger + drift checker** — per scene: who is present, what
  each character wears, where they are, which props are in play. The checker
  scores drift risk 0–100 per scene and reports findings with severities:
  wardrobe changes (high inside one location, medium across a move),
  location jumps without a transition, speakers never placed in the action,
  characters or props vanishing inside a location, over-long dialogue lines,
  and empty scenes.
- **Shot planner** — shot size, camera move, lighting by time of day and
  interior/exterior, lens note, coverage list, and a video prompt that embeds
  every present character's bible descriptor **verbatim** (plus any scene
  wardrobe override from the ledger), with a shared negative prompt against
  identity drift, morphing, watermarks and burned-in text.
- **Duration model** — dialogue at 2.5 words/second (150 wpm) plus 1.8s per
  action beat, minimum 4s per scene, split into ≤8s clip segments for
  backends. The model is documented in code and used identically everywhere.
- **Dialogue timing** — every line placed on the film timeline, emitted as a
  voice/dialogue script with locked voice notes and as valid, monotonic
  `subtitles.srt`.
- **Backend job manifests** — Wan 2.2 jobs (one per clip segment), LTX-Video
  ComfyUI API-format node graphs (one per scene), and provider-neutral hosted
  API payloads carrying character references — all with prompts, negative
  prompts, seeds, durations and frame counts.
- **Package validator** — re-checks a written package: required files,
  prompts embedding locked descriptors verbatim, monotonic subtitles,
  positive durations, seeds present, measured counts consistent.

## How it is different

Most AI-video tools generate clips. StoryReel generates the *production
package around the clips*: the locked character bible, the continuity ledger
with a scored drift report, the shot grammar, the timed dialogue, and three
backend-ready job queues from one story file — deterministically, offline, in
milliseconds, with no dependencies. It catches the raincoat change and the
unplaced radio voice on paper, before a single GPU minute is billed.

## Architecture

```mermaid
flowchart LR
    A[Story text<br/>headings · dialogue · cast] --> B[parser.py<br/>scenes · characters]
    B --> C[bible.py<br/>locked descriptors + seeds]
    B --> D[continuity.py<br/>ledger + drift scoring]
    C --> D
    C --> E[shots.py<br/>shot plan · prompts · timing · SRT]
    D --> E
    E --> F[manifests.py]
    F --> G[Wan 2.2 jobs]
    F --> H[LTX / ComfyUI graphs]
    F --> I[Hosted API payloads]
    E --> J[dialogue script + subtitles.srt]
    D --> K[continuity report]
    G & H & I --> L[(GPU backend<br/>renders footage)]
```

## Measured results (sample film, real run)

Sample: [`examples/sample_story.txt`](examples/sample_story.txt) — *The Last
Signal*, an original 7-scene mini-drama written for this project. Numbers
below are from an actual run; `outputs/measured.json` records them exactly
(runtime varies slightly per machine).

| Metric | Measured |
|---|---|
| Scenes parsed | 7 |
| Characters in bible | 3 (MAYA, ELIAS, NOOR) |
| Dialogue | 28 lines · 320 words |
| Planned film duration | 165.8s (2m 46s) |
| Clip segments (≤8s) | 23 |
| Continuity warnings | 3 total — 0 high, 2 medium, 1 low |
| Peak drift risk | 18/100 (all scenes in the low-risk band) |
| Backend jobs emitted | 37 — Wan 2.2: 23 · LTX/ComfyUI: 7 · hosted API: 7 |
| Pipeline runtime | single-digit milliseconds (exact value in `outputs/measured.json`) |
| Package validation | passed |
| Tests | 26 unit tests, all passing |

The three warnings are the checker doing its job on the sample itself: Elias
speaks by radio in scene 1 without being placed in the action (medium), the
signal lamp drops out of scene 2 in the same room (low), and Maya's raincoat
comes off at dawn in scene 4 (medium — confirm intentional). Each is exactly
the kind of drift that ruins a rendered sequence if nobody flags it.

![Continuity drift risk by scene](outputs/continuity_chart.png)

![Real CLI output](outputs/cli_output.png)

A presenter-led demo walkthrough (57.7s, English voiceover, burned-in
captions, real storyboard/chart/CLI output on screen) lives at
`outputs/storyreel_presenter_demo.mp4`. It is a labelled pipeline
walkthrough — no footage is rendered by this repo; a GPU backend renders
the film from the manifests.

## Setup

Python 3.10 or newer. Nothing to install for the core tool.

**Linux / macOS**

```bash
git clone https://github.com/AhmadFarazKha/storyreel-ai.git
cd storyreel-ai
python3 -m storyreel plan examples/sample_story.txt --out outputs
python3 -m storyreel validate outputs
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/AhmadFarazKha/storyreel-ai.git
cd storyreel-ai
py -m storyreel plan examples\sample_story.txt --out outputs
py -m storyreel validate outputs
```

Optional: `pip install Pillow` if you want to re-render the evidence images
with `python scripts/run_demo.py` (the only place Pillow is used).

## Usage

```bash
# Build a production package from your story
python -m storyreel plan examples/sample_story.txt --out outputs

# Validate a story file, or a written package directory
python -m storyreel validate examples/sample_story.txt
python -m storyreel validate outputs

# Re-run the full demo (package + storyboard + chart + CLI capture + measured.json)
python scripts/run_demo.py

# Tests (standard-library unittest)
python -m unittest discover -s tests -v
```

As a library:

```python
from storyreel import plan_story_file, write_package, validate_package

package = plan_story_file("examples/sample_story.txt")
print(package.measured())
write_package(package, "outputs")
assert validate_package("outputs") == []
```

### Story format

```text
Title: The Last Signal
Logline: One sentence about the film.

Cast:
- MAYA | appearance descriptor | wardrobe descriptor | voice note

SCENE 1 - INT. LIGHTHOUSE CONTROL ROOM - NIGHT
Action paragraphs describe what the camera sees.
[Wardrobe: MAYA = yellow raincoat over a grey sweater]
[Props: radio, logbook]
[Transition: moments later]
MAYA: Dialogue is written like this.
ELIAS: And answered like this.
```

Everything except the story itself is optional: no cast block means generated
descriptors; no headings means paragraph scenes with inferred location/time.

### Output package

| File | Contents |
|---|---|
| `production_package.json` | Everything: story, bible, ledger, shot plan, timeline, measured numbers |
| `character_bible.json` / `.md` | Locked appearance, wardrobe, voice, seed per character |
| `continuity_ledger.json` / `continuity_report.md` | Per-scene presence, wardrobe, props, drift scores, warnings |
| `shot_plan.json` / `.md` | Shot size, camera, lighting, prompts, durations, seeds, coverage |
| `dialogue_script.txt` | Timed voice/dialogue script with locked voice notes |
| `subtitles.srt` | Monotonic SRT subtitles for the full film |
| `manifests/wan22_jobs.json` | Wan 2.2 jobs, one per clip segment |
| `manifests/ltx_comfyui_workflows.json` | ComfyUI API node graphs for LTX-Video |
| `manifests/hosted_api_payloads.json` | Provider-neutral hosted API payloads with character references |
| `storyboard.png`, `continuity_chart.png`, `cli_output.png`, `measured.json` | Demo evidence (from `scripts/run_demo.py`) |

## Rendering with a backend (credits & licenses)

StoryReel emits jobs; these backends render footage. Check each project's
license for your use before commercial work:

- **Wan 2.2** (Alibaba's Wan-AI team) — open-weights text-to-video model,
  Apache-2.0. Jobs target `Wan-AI/Wan2.2-T2V-A14B` at 720×1280, 24fps.
- **LTX-Video** (Lightricks) via **ComfyUI** — the manifests are ComfyUI
  API-format graphs (`POST /prompt`); ComfyUI itself is GPL-3.0, and the
  LTX-Video weights carry their own license terms.
- **Hosted text-to-video APIs** — payloads are provider-neutral; map the
  fields to your provider's schema and terms. Character references carry the
  locked bible descriptors verbatim for providers that support them.

## Honest limitations

- **No rendering, no TTS, no lip-sync.** Footage, voices and final assembly
  happen in the backend/editor of your choice. Descriptors and seeds strongly
  steer consistency; no text prompt *guarantees* identical faces — reference
  images / character adapters in your backend close the remaining gap.
- **Rule-based parsing.** English scene headings and `NAME:` dialogue are
  understood precisely; free prose is handled by keyword inference, and
  characters who are only mentioned (never speaking, never declared) are not
  auto-discovered.
- **Prop tracking is lexicon + directives**, not vision: undeclared unusual
  props can be missed, and a mentioned prop is assumed present.
- **Durations are a model**, not a measurement of rendered clips: speaking
  pace and action beats vary by performance and backend.
- **ComfyUI node names** (`EmptyLTXVLatentVideo`, `SaveVideo`, …) follow the
  current LTX workflow shape; node packs evolve, so a graph may need small
  adjustments for your ComfyUI version.

## Roadmap

- Reference-image slots in the bible (face/wardrobe sheets per character) for
  image-conditioned backends.
- Shot-level (not just scene-level) job splitting with reaction-shot coverage
  rendered as separate clips.
- An assembly manifest (clip order, trims, subtitle burn-in plan) for
  ffmpeg-based finishing.
- Multi-language dialogue timing profiles (words-per-second per language).
- A `--strict` continuity gate that fails CI-style when drift risk exceeds a
  threshold.

## Author

**Ahmad Faraz Khan** — Senior Full-Stack AI Engineer, Islamabad, Pakistan.
Building daily, working AI systems across generative AI / AI video, LLM
agents, RAG, computer vision and full-stack AI products.

## License

MIT — see [LICENSE](LICENSE). The sample story *The Last Signal* is original
work written for this project.

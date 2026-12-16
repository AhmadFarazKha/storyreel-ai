"""Run the StoryReel demo end to end and render the evidence images.

What this does, with real data only (Pillow is the sole third-party import,
used only here for image rendering — the ``storyreel`` package itself is
pure standard library):

1. runs the real CLI (``python -m storyreel plan ...``) on the sample story
   and captures its exact stdout;
2. writes the full production package into ``outputs/``;
3. renders ``outputs/storyboard.png`` — dark cinematic scene cards;
4. renders ``outputs/cli_output.png`` — the captured CLI stdout, verbatim;
5. renders ``outputs/continuity_chart.png`` — drift risk per scene;
6. writes ``outputs/measured.json`` — exact measured numbers from the run.

No video is generated here and none is claimed: a GPU backend renders the
footage from the emitted manifests.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from storyreel.pipeline import plan_story_file, validate_package, write_package  # noqa: E402

SAMPLE = ROOT / "examples" / "sample_story.txt"
OUT = ROOT / "outputs"

# --- palette: dark cinematic -------------------------------------------------
BG = (10, 13, 22)
PANEL = (18, 23, 38)
PANEL_EDGE = (52, 64, 92)
INK = (238, 242, 250)
MUTED = (158, 170, 196)
ACCENT = (255, 176, 66)      # amber
TEAL = (64, 205, 190)
RED = (255, 92, 92)
GREEN = (96, 214, 140)

_FONT_DIRS = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for directory in _FONT_DIRS:
        candidate = directory / name
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()  # type: ignore[return-value]


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_width: int) -> list[str]:
    """Wrap text to a pixel width."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words, current = paragraph.split(), ""
        for word in words:
            trial = f"{current} {word}".strip()
            if draw.textlength(trial, font=fnt) <= max_width:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        lines.append(current)
    return lines


def draw_wrapped(draw, text, xy, fnt, fill, max_width, line_gap=6, max_lines=None):
    x, y = xy
    lines = wrap(draw, text, fnt, max_width)
    if max_lines is not None:
        lines = lines[:max_lines]
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=fill)
        y += fnt.size + line_gap
    return y


# --- storyboard ---------------------------------------------------------------
_TIME_GRADIENTS = {
    "night": ((16, 24, 54), (44, 34, 84)),
    "midnight": ((8, 10, 30), (30, 26, 66)),
    "dawn": ((38, 44, 86), (196, 108, 62)),
    "sunrise": ((52, 58, 104), (230, 140, 70)),
    "morning": ((24, 70, 92), (88, 150, 150)),
    "golden hour": ((70, 44, 66), (232, 150, 58)),
    "evening": ((34, 36, 78), (150, 84, 92)),
    "dusk": ((30, 34, 76), (170, 92, 80)),
}


def _gradient(size, top, bottom) -> Image.Image:
    width, height = size
    strip = Image.new("RGB", (1, height))
    for y in range(height):
        ratio = y / max(1, height - 1)
        strip.putpixel((0, y), tuple(
            int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)))
    return strip.resize((width, height))


def render_storyboard(package) -> Path:
    width, height = 1920, 1240
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    title_f = font("DejaVuSans-Bold.ttf", 54)
    sub_f = font("DejaVuSans.ttf", 27)
    draw.text((64, 44), "STORYREEL AI", font=font("DejaVuSans-Bold.ttf", 30),
              fill=ACCENT)
    draw.text((64, 86), f"Storyboard — {package.story.title}", font=title_f,
              fill=INK)
    measured = package.measured()
    draw.text((64, 156),
              f"{measured['scenes']} scenes  ·  {measured['characters']} "
              f"characters  ·  {measured['total_duration_seconds']}s planned  ·  "
              f"{measured['jobs_emitted']} backend jobs  ·  story text in, "
              "production package out",
              font=sub_f, fill=MUTED)

    cols, rows = 4, 2
    margin, gap, top = 64, 28, 224
    card_w = (width - margin * 2 - gap * (cols - 1)) // cols
    card_h = (height - top - 56 - gap * (rows - 1)) // rows
    plans = {p.scene_index: p for p in package.plans}
    ledger = {r.scene_index: r for r in package.ledger}

    cells = list(package.story.scenes) + [None]  # last cell = summary card
    for position, scene in enumerate(cells[: cols * rows]):
        col, row = position % cols, position // cols
        x = margin + col * (card_w + gap)
        y = top + row * (card_h + gap)
        if scene is None:
            draw.rounded_rectangle((x, y, x + card_w, y + card_h), 22,
                                   fill=PANEL, outline=ACCENT, width=2)
            draw.text((x + 30, y + 28), "PRODUCTION PACKAGE",
                      font=font("DejaVuSans-Bold.ttf", 26), fill=ACCENT)
            lines = [
                "Character bible (locked)",
                "Continuity ledger + report",
                "Shot plan + video prompts",
                "Dialogue script + SRT",
                "Wan 2.2 jobs",
                "LTX / ComfyUI workflows",
                "Hosted API payloads",
                "",
                "GPU backend renders footage;",
                "StoryReel directs + checks.",
            ]
            ly = y + 84
            for line in lines:
                draw.text((x + 30, ly), line,
                          font=font("DejaVuSans.ttf", 25), fill=INK)
                ly += 36
            continue

        plan, row_data = plans[scene.index], ledger[scene.index]
        top_c, bottom_c = _TIME_GRADIENTS.get(
            scene.time_of_day.lower(), ((26, 34, 64), (70, 80, 120)))
        banner_h = 174
        banner = _gradient((card_w, banner_h), top_c, bottom_c)
        mask = Image.new("L", (card_w, banner_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, card_w, banner_h + 22), 22, fill=255)
        img.paste(banner, (x, y), mask)
        draw.rounded_rectangle((x, y, x + card_w, y + card_h), 22,
                               outline=PANEL_EDGE, width=2)
        draw.text((x + 26, y + 20), f"SCENE {scene.index}",
                  font=font("DejaVuSans-Bold.ttf", 25), fill=(255, 255, 255))
        draw_wrapped(draw, scene.location, (x + 26, y + 56),
                     font("DejaVuSans-Bold.ttf", 30), (255, 255, 255),
                     card_w - 52, max_lines=2)
        draw.text((x + 26, y + banner_h - 38),
                  f"{scene.interior_exterior}.  ·  {scene.time_of_day.upper()}",
                  font=font("DejaVuSans.ttf", 22), fill=(235, 238, 250))

        cy = y + banner_h + 22
        draw_wrapped(draw, f"{plan.shot_size} · {plan.camera_move}",
                     (x + 26, cy), font("DejaVuSans.ttf", 23), TEAL,
                     card_w - 52, max_lines=2)
        cy += 66
        quote = (f"“{scene.dialogue[0].text}”" if scene.dialogue
                 else scene.action_lines[0] if scene.action_lines else "")
        cy = draw_wrapped(draw, quote, (x + 26, cy),
                          font("DejaVuSerif.ttf", 24), INK,
                          card_w - 52, max_lines=3)
        cy += 10
        draw_wrapped(draw, "Cast: " + ", ".join(row_data.characters_present),
                     (x + 26, cy), font("DejaVuSans.ttf", 22), MUTED,
                     card_w - 52, max_lines=2)

        badge = (GREEN if row_data.risk_level == "low"
                 else ACCENT if row_data.risk_level == "medium" else RED)
        footer_y = y + card_h - 58
        draw.text((x + 26, footer_y),
                  f"{plan.duration_seconds:.1f}s · {plan.clip_segments} clips",
                  font=font("DejaVuSans-Bold.ttf", 24), fill=INK)
        label = f"drift {row_data.drift_risk_score}/100"
        label_w = draw.textlength(label, font=font("DejaVuSans-Bold.ttf", 22))
        draw.rounded_rectangle(
            (x + card_w - label_w - 48, footer_y - 6,
             x + card_w - 22, footer_y + 36), 16, fill=(0, 0, 0, 110),
            outline=badge, width=2)
        draw.text((x + card_w - label_w - 35, footer_y), label,
                  font=font("DejaVuSans-Bold.ttf", 22), fill=badge)

    path = OUT / "storyboard.png"
    img.save(path)
    return path


# --- CLI output ----------------------------------------------------------------
def render_cli_output(cli_text: str) -> Path:
    mono = font("DejaVuSansMono.ttf", 25)
    mono_bold = font("DejaVuSansMono-Bold.ttf", 25)
    width = 1680
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    wrapped: list[str] = []
    for raw in cli_text.rstrip("\n").splitlines():
        indent = "  " if raw.startswith("  ") else ""
        wrapped.extend(indent + part for part in
                       (wrap(probe, raw.strip(), mono, width - 170) or [""]))
    height = 150 + len(wrapped) * 38 + 50
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rounded_rectangle((36, 36, width - 36, height - 36), 24,
                           fill=(13, 17, 28), outline=PANEL_EDGE, width=2)
    for i, colour in enumerate((RED, ACCENT, GREEN)):
        cx = 84 + i * 44
        draw.ellipse((cx - 13, 72, cx + 13, 98), fill=colour)
    draw.text((240, 70), "python -m storyreel plan examples/sample_story.txt "
                         "--out outputs",
              font=mono_bold, fill=MUTED)
    y = 140
    for line in wrapped:
        colour = INK
        if line.startswith("StoryReel AI"):
            colour = ACCENT
        elif "[medium]" in line or "[high]" in line:
            colour = ACCENT
        elif line.startswith("Note:"):
            colour = TEAL
        draw.text((72, y), line, font=mono, fill=colour)
        y += 38
    path = OUT / "cli_output.png"
    img.save(path)
    return path


# --- continuity chart ------------------------------------------------------------
def render_continuity_chart(package) -> Path:
    width, height = 1600, 1070
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.text((72, 52), "Continuity drift risk by scene",
              font=font("DejaVuSans-Bold.ttf", 46), fill=INK)
    summary = package.measured()["continuity_warnings"]
    draw.text((72, 118),
              f"{package.story.title} · {summary['total']} warnings "
              f"({summary['high']} high, {summary['medium']} medium, "
              f"{summary['low']} low) · peak "
              f"{package.measured()['peak_drift_risk']}/100",
              font=font("DejaVuSans.ttf", 27), fill=MUTED)

    chart_x, chart_y = 150, 220
    chart_w, chart_h = width - 260, 560
    for low_v, high_v, tint in ((0, 20, (96, 214, 140, 16)),
                                (20, 50, (255, 176, 66, 14)),
                                (50, 100, (255, 92, 92, 12))):
        zone_top = chart_y + chart_h - int(chart_h * high_v / 100)
        zone_bottom = chart_y + chart_h - int(chart_h * low_v / 100)
        draw.rectangle((chart_x, zone_top, chart_x + chart_w, zone_bottom),
                       fill=tint)
    for value in (0, 20, 50, 80, 100):
        gy = chart_y + chart_h - int(chart_h * value / 100)
        colour = RED if value == 50 else ACCENT if value == 20 else PANEL_EDGE
        draw.line((chart_x, gy, chart_x + chart_w, gy), fill=colour,
                  width=2 if value in (20, 50) else 1)
        draw.text((chart_x - 62, gy - 15), str(value),
                  font=font("DejaVuSans.ttf", 24), fill=MUTED)
    draw.text((chart_x + chart_w - 300, chart_y + chart_h - int(chart_h * .5) - 38),
              "high-risk threshold (50)", font=font("DejaVuSans.ttf", 22),
              fill=RED)
    draw.text((chart_x + chart_w - 330, chart_y + chart_h - int(chart_h * .2) - 38),
              "medium-risk threshold (20)", font=font("DejaVuSans.ttf", 22),
              fill=ACCENT)

    rows = package.ledger
    slot = chart_w / len(rows)
    bar_w = min(120, slot * 0.52)
    for i, row in enumerate(rows):
        cx = chart_x + slot * i + slot / 2
        bar_h = max(6, int(chart_h * row.drift_risk_score / 100))
        colour = (GREEN if row.risk_level == "low"
                  else ACCENT if row.risk_level == "medium" else RED)
        draw.rounded_rectangle(
            (cx - bar_w / 2, chart_y + chart_h - bar_h,
             cx + bar_w / 2, chart_y + chart_h), 12, fill=colour)
        label = str(row.drift_risk_score)
        label_f = font("DejaVuSans-Bold.ttf", 32)
        draw.text((cx - draw.textlength(label, font=label_f) / 2,
                   chart_y + chart_h - bar_h - 48), label,
                  font=label_f, fill=INK)
        draw.text((cx - 52, chart_y + chart_h + 24), f"Scene {row.scene_index}",
                  font=font("DejaVuSans.ttf", 25), fill=INK)
        draw_wrapped(draw, row.location, (cx - slot / 2 + 12,
                                          chart_y + chart_h + 62),
                     font("DejaVuSans.ttf", 21), MUTED, int(slot - 24),
                     max_lines=2)

    notes = [f"Scene {row.scene_index}: {warning.code} ({warning.severity})"
             for row in rows for warning in row.warnings]
    note_y = height - 78
    draw.text((72, note_y), "Findings: " + ("; ".join(notes) if notes
                                            else "none — clean continuity"),
              font=font("DejaVuSans.ttf", 24), fill=MUTED)
    path = OUT / "continuity_chart.png"
    img.save(path)
    return path


def main() -> int:
    started = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. Real CLI run; its exact stdout becomes cli_output.png.
    cli = subprocess.run(
        [sys.executable, "-m", "storyreel", "plan",
         "examples/sample_story.txt", "--out", "outputs"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    print(cli.stdout, end="")

    # 2. Same pipeline in-process for the structured data behind the images.
    package = plan_story_file(SAMPLE)
    write_package(package, OUT)
    problems = validate_package(OUT)
    if problems:
        print("VALIDATION PROBLEMS:", *problems, sep="\n  - ")
        return 1
    print("validate: OK")

    # 3. Evidence images + measured numbers.
    for render in (render_storyboard, render_continuity_chart):
        print(f"wrote {render(package).relative_to(ROOT)}")
    print(f"wrote {render_cli_output(cli.stdout).relative_to(ROOT)}")

    measured = package.measured()
    measured["demo_script_runtime_ms"] = round(
        (time.perf_counter() - started) * 1000, 2)
    measured["package_validation"] = "passed"
    measured["test_count"] = None  # placeholder: parent fills after final run
    (OUT / "measured.json").write_text(
        json.dumps(measured, indent=2) + "\n", encoding="utf-8")
    print("wrote outputs/measured.json")
    print(json.dumps(measured, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

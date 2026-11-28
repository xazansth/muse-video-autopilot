"""Contact sheets of a finished video for the visual review.

  python3 review_sheet.py --job <dir> [--per-sheet 16] [--every 0]

Grabs evenly spaced frames by seeking (fast, exact), labels each with its time and shot id,
and tiles them 4 per row. One sheet per 16 frames: a 2-minute video gives 1 sheet, an
hour gives about 8 (one frame roughly every 28 s). --every N takes a frame every N seconds.
Writes review/sheet_NN.jpg and returns their paths with the time of each tile.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, StepError, main_wrap, probe, read_json, run  # noqa: E402


def shot_at(tl, t):
    for sc in tl.get("scenes", []):
        for j, sh in enumerate(sc["shots"]):
            if sh["start"] <= t < sh["end"]:
                return f"s{int(sc['id']):04d}_{j}"
    return ""


def main(a):
    from PIL import Image, ImageDraw, ImageFont
    job = Path(a.job)
    video = job / "out" / "video.mp4"
    dur = probe(video)["duration"]
    tl = read_json(job / "timeline.json", default={})
    if a.every:
        n = max(1, int(dur // a.every))
        times = [a.every * (i + 0.5) for i in range(n)]
    else:
        n = max(16, min(128, int(dur / 28)))
        times = [dur * (i + 0.5) / n for i in range(n)]
    out = job / "review"
    (out / "f").mkdir(parents=True, exist_ok=True)
    frames = []
    for i, t in enumerate(times):
        p = out / "f" / f"{i:04d}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=480:-2",
             "-q:v", "4", str(p)], "review", timeout=120)
        if not p.exists():
            raise StepError("review", f"could not grab a frame at {t:.1f}s")
        frames.append((t, p))
    f = ImageFont.truetype(str(ASSETS_DIR / "fonts" / "Inter.ttf"), 18)
    sheets = []
    for si in range(0, len(frames), a.per_sheet):
        chunk = frames[si:si + a.per_sheet]
        cols, TW, TH = 4, 480, 270
        rows = (len(chunk) + cols - 1) // cols
        img = Image.new("RGB", (cols * (TW + 6) + 6, rows * (TH + 30) + 6), (20, 20, 24))
        d = ImageDraw.Draw(img)
        for k, (t, p) in enumerate(chunk):
            x, y = 6 + (k % cols) * (TW + 6), 6 + (k // cols) * (TH + 30)
            img.paste(Image.open(p).convert("RGB").resize((TW, TH)), (x, y))
            d.text((x + 4, y + TH + 4), f"{int(t // 60)}:{t % 60:04.1f}  {shot_at(tl, t)}", font=f, fill=(255, 210, 0))
        sp = out / f"sheet_{si // a.per_sheet + 1:02d}.jpg"
        img.save(sp, quality=85)
        sheets.append({"sheet": str(sp), "times": [round(t, 1) for t, _ in chunk]})
    return {"sheets": sheets, "frames": len(frames), "duration": round(dur, 1)}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--per-sheet", type=int, default=16)
    ap.add_argument("--every", type=float, default=0)
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

"""Keep a finished video under the upload size limit (v6.0.2).

  python3 fit_size.py --job <dir> [--max-mb 1900]
      -> {"changed": bool, "size_mb": ..., "from_mb": ..., "video_kbps": ...}

Found live (V0013, 32:46, 2.8 GB): Muse's Drive upload sends a file in one request, and it failed every time at
2.8 GB (HTTP 500, http2 stream error) while a 544 MB video went through. A video over --max-mb is encoded again
at the bitrate that fits it (1080p30 kept, audio copied untouched), checked for length and size, and replaces
out/video.mp4. The full-size file is kept as render/video_full.mp4 until the job folder is cleaned.

render.py calls this itself. Run it by hand on a video rendered before v6.0.2, or with a lower --max-mb when the
upload of a big video still fails.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, log, main_wrap, probe, run  # noqa: E402

MAX_MB = 1900          # 1900 MB = about 7.5 Mbit/s for a 33-minute video, near YouTube's 8 Mbit/s for 1080p
MIN_VIDEO_KBPS = 2500  # below this 1080p footage turns to mush: refuse rather than upload that


def audio_kbps(video):
    try:
        raw = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=bit_rate",
                              "-of", "json", str(video)], capture_output=True, text=True, timeout=120).stdout
        br = (json.loads(raw).get("streams") or [{}])[0].get("bit_rate")
        return int(br) / 1000 if br and str(br).isdigit() else 192.0
    except Exception:
        return 192.0


def encode(src, dst, kbps):
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0",
         "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.3)}k",
         "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p", "-g", "60", "-c:a", "copy",
         "-map_metadata", "-1", "-movflags", "+faststart", str(dst)], "fit_size", timeout=6 * 3600)


def fit(video, max_mb=MAX_MB, keep=None):
    """encode `video` again when it is over max_mb; returns what happened (the file is replaced in place)"""
    video = Path(video)
    size = video.stat().st_size / 1e6
    if size <= max_mb:
        return {"changed": False, "size_mb": round(size, 1), "max_mb": max_mb}
    p = probe(video)
    dur = p["duration"]
    # MB -> kbit/s over the whole length; 6% kept back for the container and the bitrate's swing around its target
    kbps = int(max_mb * 8000 * 0.94 / dur - audio_kbps(video))
    if kbps < MIN_VIDEO_KBPS:
        raise StepError("fit_size", f"{dur / 60:.0f} min in {max_mb} MB needs {kbps} kbit/s of video, under "
                                    f"{MIN_VIDEO_KBPS}: too long for this limit", retry=False)
    tmp = video.with_name(video.stem + "_fit.mp4")
    log(f"fit_size: {size:.0f} MB over {max_mb} MB - encoding at {kbps} kbit/s")
    for attempt in range(2):
        encode(video, tmp, kbps)
        got = tmp.stat().st_size / 1e6
        if got <= max_mb:
            break
        kbps = int(kbps * max_mb / got * 0.95)   # single-pass rate control overshot: once more, lower
        log(f"fit_size: came out {got:.0f} MB - again at {kbps} kbit/s")
    else:
        tmp.unlink(missing_ok=True)
        raise StepError("fit_size", f"still {got:.0f} MB after two encodes (limit {max_mb} MB)")
    q = probe(tmp)
    if not q["has_video"] or not q["has_audio"] or abs(q["duration"] - dur) > 0.5 or (q["width"], q["height"]) != (p["width"], p["height"]):
        tmp.unlink(missing_ok=True)
        raise StepError("fit_size", f"the smaller file is wrong: {q['duration']:.1f} s {q['width']}x{q['height']}, "
                                    f"expected {dur:.1f} s {p['width']}x{p['height']}")
    keep = Path(keep) if keep else video.parent.parent / "render" / "video_full.mp4"
    keep.parent.mkdir(parents=True, exist_ok=True)
    os.replace(video, keep)
    os.replace(tmp, video)
    return {"changed": True, "from_mb": round(size, 1), "size_mb": round(got, 1), "max_mb": max_mb,
            "video_kbps": kbps, "full_size_kept": str(keep)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--max-mb", type=int, default=MAX_MB)
    a = ap.parse_args()
    video = Path(a.job) / "out" / "video.mp4"
    if not video.exists():
        raise StepError("fit_size", "out/video.mp4 missing: render first", retry=False)
    return fit(video, a.max_mb, Path(a.job) / "render" / "video_full.mp4")


if __name__ == "__main__":
    main_wrap(main)

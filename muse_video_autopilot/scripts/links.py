"""Download the row's Footage Links (the user's own or licensed clips) into <job>/own/.

  python3 links.py --job <dir> --links "<one link per line>"

Uses yt-dlp for pages (Vimeo with downloads allowed by its owner, Internet Archive, Wikimedia
Commons, Dailymotion/other sites the user has rights to) and curl for direct file links.
Google Drive links are NOT handled here: Muse downloads those with the Drive connector.

YouTube links are always skipped: YouTube's terms forbid downloading except through its own
buttons, and reposting other channels' clips is what YouTube's reused-content rules demonetise.
To use a YouTube video you own, download it in YouTube Studio and put it in Drive.

Each link gets up to 1080p, max 400 MB, and the first 20 minutes. Prints one JSON line:
{"ok": true, "saved": [...], "skipped": [{"link", "why"}]}  (ok is false only if nothing was saved)
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, download, log, main_wrap, probe  # noqa: E402

BLOCKED = re.compile(r"(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com)$", re.I)
FILE_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".ogv", ".avi", ".mpg", ".mpeg", ".flv", ".jpg", ".jpeg", ".png")


def host(url):
    m = re.match(r"https?://([^/:?#]+)", url.strip(), re.I)
    return (m.group(1).lower() if m else "")


def ytdlp_cmd():
    if shutil.which("yt-dlp"):
        return ["yt-dlp"]
    try:
        subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True, check=True, timeout=60)
        return [sys.executable, "-m", "yt_dlp"]
    except Exception:
        return None


def main(a):
    job = Path(a.job)
    dest = job / "own"
    dest.mkdir(parents=True, exist_ok=True)
    links = [x.strip() for x in re.split(r"[\n\r,; ]+", a.links or "") if x.strip().startswith("http")]
    if not links:
        raise StepError("links", "no http(s) links given", retry=False)
    saved, skipped = [], []
    ytdlp = None
    for i, url in enumerate(links, 1):
        h = host(url)
        if BLOCKED.search(h):
            skipped.append({"link": url, "why": "YouTube links are skipped (YouTube's terms): upload the file to Drive"})
            continue
        if "drive.google.com" in h or "docs.google.com" in h:
            skipped.append({"link": url, "why": "Drive link: download it with the Drive connector into own/"})
            continue
        base = dest / f"link{i:02d}"
        try:
            if url.lower().split("?")[0].endswith(FILE_EXT):
                ext = "." + url.lower().split("?")[0].rsplit(".", 1)[1]
                p = download(url, base.with_suffix(ext), "links", max_mb=400)
            else:
                ytdlp = ytdlp or ytdlp_cmd()
                if not ytdlp:
                    raise StepError("links", "yt-dlp is not installed (pip install yt-dlp)", retry=False)
                cmd = ytdlp + ["--no-playlist", "--no-progress", "--restrict-filenames", "--max-filesize", "400M",
                               "-f", "bv*[height<=1080][ext=mp4]+ba/b[height<=1080]/bv*+ba/b", "--merge-output-format", "mp4",
                               "--download-sections", "*0-1200", "-o", str(base) + ".%(ext)s", url]
                log("run: " + " ".join(cmd[:3]) + " ... " + url)
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
                got = sorted(dest.glob(base.name + ".*"))
                got = [g for g in got if g.suffix.lower() in FILE_EXT]
                if not got:   # (a finished file counts even if yt-dlp exits non-zero on a side step)
                    tail = (r.stderr or "").strip().splitlines()[-1:] or ["no file"]
                    raise StepError("links", f"yt-dlp: {tail[0][:200]}")
                p = got[0]
            info = probe(p)
            if not info["has_video"]:
                raise StepError("links", "no picture in the file")
            if info["width"] < 960:
                p.unlink(missing_ok=True)
                raise StepError("links", f"only {info['width']}x{info['height']}: too low for a 1080p video")
            saved.append({"link": url, "file": str(p), "duration": round(info["duration"], 1),
                          "size": f"{info['width']}x{info['height']}"})
        except StepError as e:
            skipped.append({"link": url, "why": e.msg})
    if not saved:
        raise StepError("links", f"nothing downloaded: {skipped[:5]}", retry=False)
    return {"saved": saved, "skipped": skipped, "next": "fetch_media.py --mode own"}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--links", required=True, help="the Footage Links cell: one link per line")
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

"""Find and download one picture or clip for every shot in timeline.json.

  python3 fetch_media.py --job <dir> --style <style> --visuals <stock|archive|mixed|ai33_image|muse_image|muse_video>
                         [--ai-images-max 10]

Sources (free to use in monetised videos when credited as recorded):
  pexels      Pexels videos + photos      (key: custom.pexels)
  pixabay     Pixabay videos + photos     (key: custom.pixabay)
  wikimedia   Wikimedia Commons           public domain / CC0 / CC BY / CC BY-SA only
  archive     Internet Archive            public domain marked items only
The style decides the order; --visuals narrows it. A source without a key is skipped.

Each shot gets a distinct asset where possible (no asset is used twice in a video until
every candidate of that query is used). Every file is checked with ffprobe before it counts.
Shots whose scene asks for muse_image / muse_video are listed as "needs_muse" for Muse to
make with its own tools: save them as media/<shot>.png|.mp4 and run this again; existing
valid files are kept. Writes media.json and CREDITS.md. Safe to re-run (resumes).
"""
import argparse
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import creds  # noqa: E402
from common import StepError, download, http, load_style, log, main_wrap, probe, read_json, run, write_json  # noqa: E402

MIN_W = 1280
ALLOWED_WIKI = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[ -]by(?:[ -]sa)?[ -]?\d|cc[ -]by(?:[ -]sa)?$)", re.I)
CACHE = {}


# ---------- source searches: each returns [{id, kind, url, page, author, license, w, h, dur}] ----------

def s_pexels(q, want_video):
    if not creds.available("custom.pexels"):
        return []
    res = []
    if want_video:
        d = http("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
            {"query": q, "orientation": "landscape", "per_page": 15}), "fetch", auth="custom.pexels")
        for v in d.get("videos", []):
            files = [f for f in v.get("video_files", []) if f.get("width") and f["width"] >= MIN_W
                     and f.get("file_type") == "video/mp4" and f["width"] <= 2560]
            if not files:
                continue
            f = min(files, key=lambda f: abs(f["width"] - 1920))
            res.append({"id": f"pexels-v{v['id']}", "kind": "video", "url": f["link"], "page": v.get("url"),
                        "author": (v.get("user") or {}).get("name", ""), "license": "Pexels License",
                        "w": f["width"], "h": f["height"], "dur": v.get("duration", 0)})
    d = http("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": q, "orientation": "landscape", "per_page": 15}), "fetch", auth="custom.pexels")
    for p in d.get("photos", []):
        if p.get("width", 0) >= MIN_W:
            res.append({"id": f"pexels-p{p['id']}", "kind": "image", "url": p["src"].get("large2x") or p["src"]["original"],
                        "page": p.get("url"), "author": p.get("photographer", ""), "license": "Pexels License",
                        "w": p["width"], "h": p["height"], "dur": 0})
    return res


def s_pixabay(q, want_video):
    if not creds.available("custom.pixabay"):
        return []
    res = []
    if want_video:
        d = http("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
            {"q": q[:100], "per_page": 15, "safesearch": "true"}), "fetch", auth="custom.pixabay")
        for h in d.get("hits", []):
            v = h.get("videos", {})
            f = next((v[k] for k in ("large", "medium") if v.get(k, {}).get("url") and v[k].get("width", 0) >= MIN_W), None)
            if f:
                res.append({"id": f"pixabay-v{h['id']}", "kind": "video", "url": f["url"], "page": h.get("pageURL"),
                            "author": h.get("user", ""), "license": "Pixabay Content License",
                            "w": f["width"], "h": f["height"], "dur": h.get("duration", 0)})
    d = http("https://pixabay.com/api/?" + urllib.parse.urlencode(
        {"q": q[:100], "per_page": 15, "image_type": "photo", "orientation": "horizontal", "safesearch": "true"}),
        "fetch", auth="custom.pixabay")
    for h in d.get("hits", []):
        if h.get("imageWidth", 0) >= MIN_W and h.get("largeImageURL"):
            res.append({"id": f"pixabay-p{h['id']}", "kind": "image", "url": h["largeImageURL"], "page": h.get("pageURL"),
                        "author": h.get("user", ""), "license": "Pixabay Content License",
                        "w": h.get("imageWidth"), "h": h.get("imageHeight"), "dur": 0})
    return res


def s_wikimedia(q, want_video):
    d = http("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": q + " filetype:bitmap",
        "gsrnamespace": 6, "gsrlimit": 20, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1920}), "fetch")
    res = []
    for p in (d.get("query") or {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = re.sub("<[^>]+>", "", (md.get("LicenseShortName") or {}).get("value", "")).strip()
        if not ALLOWED_WIKI.match(lic) or ii.get("width", 0) < 900 or ii.get("width", 0) < ii.get("height", 1):
            continue
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            continue
        author = re.sub("<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80]
        res.append({"id": f"wiki-{p['pageid']}", "kind": "image", "url": ii.get("thumburl") or ii["url"],
                    "page": ii.get("descriptionurl"), "author": author or "Wikimedia Commons", "license": lic,
                    "w": ii.get("thumbwidth") or ii["width"], "h": ii.get("thumbheight") or ii["height"], "dur": 0})
    return res


def s_archive(q, want_video):
    if not want_video:
        return []
    key = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 4]
    if not key:
        return []
    d = http("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({
        "q": f"title:({q}) AND mediatype:(movies) AND licenseurl:(*publicdomain*)",
        "fl[]": ["identifier", "title", "licenseurl"], "rows": 10, "output": "json"}, doseq=True), "fetch")
    res = []
    for doc in (d.get("response") or {}).get("docs", []):
        title = str(doc.get("title", "")).lower()
        if sum(w in title for w in key) < max(1, (len(key) + 1) // 2):   # most key words must be in the title
            continue
        if len(res) >= 3:
            break
        ident = doc["identifier"]
        try:
            m = http(f"https://archive.org/metadata/{urllib.parse.quote(ident)}", "fetch", tries=2)
        except StepError:
            continue
        files = [f for f in m.get("files", []) if str(f.get("name", "")).lower().endswith(".mp4")]
        if not files:
            continue
        f = max(files, key=lambda f: int(f.get("size") or 0) if int(f.get("size") or 0) < 2e9 else 0)
        res.append({"id": f"ia-{ident}", "kind": "remote_video",
                    "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                    "page": f"https://archive.org/details/{ident}", "author": doc.get("title", ident)[:80],
                    "license": "Public Domain", "w": 0, "h": 0, "dur": float(f.get("length") or 0)})
    return res


SOURCES = {"pexels": s_pexels, "pixabay": s_pixabay, "wikimedia": s_wikimedia, "archive": s_archive}


def search(src, q, want_video):
    key = (src, q.lower().strip(), want_video)
    if key not in CACHE:
        try:
            CACHE[key] = SOURCES[src](q, want_video)
        except StepError as e:
            log(f"{src} search '{q}' failed: {e.msg}")
            CACHE[key] = []
        time.sleep(0.4)  # polite pacing
    return CACHE[key]


# ---------- per shot ----------

def get_asset(c, dest_base, dur):
    """Download candidate c for a shot of `dur` seconds -> path, or None if it fails the checks."""
    try:
        if c["kind"] == "image":
            ext = ".png" if c["url"].lower().split("?")[0].endswith(".png") else ".jpg"
            p = download(c["url"], dest_base.with_suffix(ext), "fetch", max_mb=40)
        elif c["kind"] == "video":
            p = download(c["url"], dest_base.with_suffix(".src.mp4"), "fetch", max_mb=250)
        else:  # remote_video: cut a piece straight from the URL, never the whole film
            p = dest_base.with_suffix(".src.mp4")
            start = 30 if c.get("dur", 0) > 120 else 0
            run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-i", c["url"], "-t", str(min(max(dur + 1, 4), 30)),
                 "-an", "-vf", "scale=-2:1080", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(p)],
                "fetch", timeout=600)
        info = probe(p)
        if not info["has_video"] or info["width"] < 640:
            raise StepError("fetch", "too small or no picture")
        if c["kind"] != "image" and info["duration"] < 2:
            raise StepError("fetch", "clip shorter than 2 s")
        return p
    except StepError as e:
        log(f"  rejected {c['id']}: {e.msg}")
        for x in dest_base.parent.glob(dest_base.name + ".*"):
            x.unlink(missing_ok=True)
        return None


def existing(media_dir, shot_id):
    for p in sorted(media_dir.glob(shot_id + ".*")):
        if p.suffix in (".part", ".tmp"):
            continue
        try:
            info = probe(p)
            if info["has_video"]:
                return p
        except StepError:
            p.unlink(missing_ok=True)
    return None


def main(a):
    job = Path(a.job)
    style = load_style(a.style)
    tl = read_json(job / "timeline.json")
    media_dir = job / "media"
    media_dir.mkdir(exist_ok=True)
    manifest = read_json(job / "media.json", default={"shots": {}})
    used = {v["id"] for v in manifest["shots"].values() if v.get("id")}

    order = list(style["sources"])
    if a.visuals == "stock":
        order = [s for s in order if s in ("pexels", "pixabay")]
    elif a.visuals == "archive":
        order = [s for s in order if s in ("wikimedia", "archive")]
    have_any = [s for s in order if s in ("wikimedia", "archive") or creds.available(f"custom.{s}")]
    if not have_any and a.visuals not in ("ai33_image", "muse_image", "muse_video"):
        raise StepError("fetch", "no footage source available: add Pexels/Pixabay keys or use visuals=archive", retry=False)

    ai_used = sum(1 for v in manifest["shots"].values() if v.get("source") == "ai33_image")
    needs_muse, failed, reused = [], [], 0
    video_share = style.get("video_share", 0.6)

    for sc in tl["scenes"]:
        mode = sc.get("visual") or a.visuals
        for j, sh in enumerate(sc["shots"]):
            sid = f"s{int(sc['id']):04d}_{j}"
            have = existing(media_dir, sid)
            if have:
                manifest["shots"].setdefault(sid, {"file": have.name, "source": "existing"})
                manifest["shots"][sid]["file"] = have.name
                continue
            if mode in ("muse_image", "muse_video"):
                needs_muse.append({"shot": sid, "kind": mode, "dur": sh["dur"], "text": sc["text"][:300],
                                   "queries": sc["queries"], "save_as": f"media/{sid}." + ("png" if mode == "muse_image" else "mp4")})
                continue
            if mode == "ai33_image":
                if ai_used >= a.ai_images_max:
                    mode = "mixed"
                else:
                    prompt = f"{style['ai_image_prompt']} {sc['queries'][0]}. {sc['text'][:300]}"
                    r = run([sys.executable, str(Path(__file__).parent / "ai33.py"), "image", "--job", str(job),
                             "--prompt", prompt, "--out", f"media/{sid}.png"], "ai_image", timeout=1500)
                    manifest["shots"][sid] = {"file": f"{sid}.png", "source": "ai33_image", "id": f"ai33-{sid}",
                                              "license": "AI generated (AI33)", "author": "", "page": ""}
                    ai_used += 1
                    write_json(job / "media.json", manifest)
                    continue

            want_video = (j + int(sc["id"])) % 10 < round(video_share * 10)
            picked = None
            for q in sc["queries"]:
                for src in order:
                    for wv in ((want_video, not want_video) if src in ("pexels", "pixabay") else (want_video,)):
                        for c in search(src, q, wv):
                            if c["id"] in used:
                                continue
                            p = get_asset(c, media_dir / sid, sh["dur"])
                            if p:
                                picked = (c, p)
                                break
                        if picked:
                            break
                    if picked:
                        break
                if picked:
                    break
            if not picked:  # every candidate used: allow a repeat of this query's best asset
                for q in sc["queries"]:
                    for src in order:
                        for c in search(src, q, want_video)[:3]:
                            p = get_asset(c, media_dir / sid, sh["dur"])
                            if p:
                                picked = (c, p)
                                reused += 1
                                break
                        if picked:
                            break
                    if picked:
                        break
            if not picked:
                failed.append({"shot": sid, "queries": sc["queries"]})
                continue
            c, p = picked
            used.add(c["id"])
            manifest["shots"][sid] = {"file": p.name, "source": c["id"].split("-")[0], "id": c["id"],
                                      "page": c.get("page", ""), "author": c.get("author", ""), "license": c.get("license", "")}
            write_json(job / "media.json", manifest)
            log(f"{sid}: {c['id']}")

    total = sum(len(s["shots"]) for s in tl["scenes"])
    # a few empty shots: hold the previous shot's picture instead of failing the whole video
    if failed and len(failed) <= max(1, int(total * 0.15)):
        order_ids = [f"s{int(sc['id']):04d}_{j}" for sc in tl["scenes"] for j in range(len(sc["shots"]))]
        for f in failed:
            i = order_ids.index(f["shot"])
            donor = next((order_ids[k] for k in list(range(i - 1, -1, -1)) + list(range(i + 1, len(order_ids)))
                          if order_ids[k] in manifest["shots"]), None)
            if donor:
                src = media_dir / manifest["shots"][donor]["file"]
                dst = media_dir / (f["shot"] + src.suffix if not src.name.endswith(".src.mp4") else f["shot"] + ".src.mp4")
                dst.write_bytes(src.read_bytes())
                manifest["shots"][f["shot"]] = {**manifest["shots"][donor], "file": dst.name, "filled_from": donor}
                reused += 1
        failed = [f for f in failed if f["shot"] not in manifest["shots"]]

    write_json(job / "media.json", manifest)
    credits = ["# Credits", "", "Footage and images used in this video:", ""]
    seen = set()
    for v in manifest["shots"].values():
        if v.get("id") and v["id"] not in seen and v.get("page"):
            seen.add(v["id"])
            credits.append(f"- {v.get('author') or 'Unknown'}, {v.get('license')}: {v['page']}")
    (job / "CREDITS.md").write_text("\n".join(credits) + "\n", encoding="utf-8")

    if needs_muse:
        write_json(job / "needs_muse.json", needs_muse)
        raise StepError("fetch_needs_muse", f"{len(needs_muse)} shots need Muse-made media: make them as listed in "
                                            f"needs_muse.json, then run fetch_media.py again", retry=True)
    if failed:
        write_json(job / "fetch_failed.json", failed)
        raise StepError("fetch", f"{len(failed)}/{total} shots found nothing: rewrite their queries in plan.json "
                                 f"(see fetch_failed.json), rebuild the timeline and run again", retry=True)
    return {"shots": total, "reused_assets": reused, "ai_images": ai_used, "credits": str(job / "CREDITS.md")}


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--style", required=True)
    ap.add_argument("--visuals", default="mixed",
                    choices=["stock", "archive", "mixed", "ai33_image", "muse_image", "muse_video"])
    ap.add_argument("--ai-images-max", type=int, default=10)
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

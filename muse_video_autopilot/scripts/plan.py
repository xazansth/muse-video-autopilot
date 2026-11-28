"""Check the script and the scene plan, then time every scene to the voice-over.

  python3 plan.py check-script --job <dir> [--minutes 10]
  python3 plan.py timeline     --job <dir> --style <style>

check-script: script.txt is plain narration (no headings, markdown, stage directions, URLs)
and, when --minutes is given, within +-15% (+-10% from 5 min) of minutes x the voice's pace in words per minute:
the pace ai33.py tts learned for --voice/--speed (voice_pace.json in the work folder), else 150.

timeline: plan.json (written by Muse, format in references/pipeline.md) must cover the whole
script in order. Each scene gets start/end from the voice-over: from the AI33 transcript
when there is one, else spread by word count over the real audio length. Long scenes are
split into shots so the picture keeps changing at the style's pace. Writes timeline.json.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import StepError, load_style, main_wrap, probe, read_json, write_json  # noqa: E402

WPM = 150
TEXT_TYPES = ("year", "date", "place", "name", "number", "keyword", "fact", "quote")
BAD_PATTERNS = [
    (r"^\s{0,3}#{1,6}\s", "markdown heading"),
    (r"\*\*|__", "markdown bold"),
    (r"^\s*[-*•]\s+", "bullet list"),
    (r"\[[^\]]{0,60}\]", "[bracketed] direction"),
    (r"\((?:music|sfx|sound|pause|beat|cut|scene|b-?roll|visual|on screen|narrator)[^)]*\)", "(stage) direction"),
    (r"^\s*(narrator|host|voice ?over|vo|speaker)\s*:", "speaker label"),
    (r"https?://", "URL"),
    (r"^\s*(scene|shot|segment|chapter)\s*\d+\s*[:.-]", "scene label"),
]


def words(s):
    return re.findall(r"[\w'’-]+", s.lower())


def check_script(a):
    p = Path(a.job) / "script.txt"
    if not p.exists():
        raise StepError("script", "script.txt missing", retry=False)
    text = p.read_text(encoding="utf-8")
    problems = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for pat, what in BAD_PATTERNS:
            if re.search(pat, line, re.I):
                problems.append(f"line {line_no}: {what}: {line.strip()[:70]}")
    n = len(words(text))
    if n < 60:
        problems.append(f"only {n} words")
    wpm, pace_source = WPM, "default"
    if a.voice:
        pace = read_json(Path(a.job).resolve().parent.parent / "voice_pace.json", default={})
        rec = pace.get(f"{a.voice}@{float(a.speed):g}")
        if rec and rec.get("words", 0) >= 200 and 110 <= rec.get("wpm", 0) <= 210:
            wpm, pace_source = rec["wpm"], "learned"
    res = {"words": n, "est_minutes": round(n / wpm, 1), "wpm": wpm, "pace_source": pace_source}
    if a.minutes:
        target = round(a.minutes * wpm)
        tol = 0.15 if a.minutes < 5 else 0.10   # long videos: +-10% keeps 20 min within 18-22
        lo, hi = int(target * (1 - tol)), int(target * (1 + tol))
        res.update(target_words=target, allowed=[lo, hi])
        if not lo <= n <= hi:
            problems.append(f"{n} words, needs {lo}-{hi} for {a.minutes} min")
    if problems:
        raise StepError("script_check", "; ".join(problems[:12]), retry=False)
    return res


# ---------- timeline ----------

def parse_srt(path):
    cues = []
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8", errors="replace").strip())
    ts = r"(\d+):(\d+):(\d+)[,.](\d+)"
    for b in blocks:
        m = re.search(ts + r"\s*-->\s*" + ts, b)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        txt = b[m.end():]
        cues.append((start, end, len(words(txt))))
    return cues


def parse_json_words(path):
    """Accepts [{word|text, start, end}] or {words:[...]} or {segments:[{start,end,text}]}."""
    d = json.loads(path.read_text(encoding="utf-8"))
    items = d.get("words") or d.get("segments") or d.get("alignment") if isinstance(d, dict) else d
    cues = []
    for it in items or []:
        if not isinstance(it, dict) or "start" not in it:
            continue
        txt = it.get("word") or it.get("text") or ""
        cues.append((float(it["start"]), float(it.get("end", it["start"])), max(1, len(words(txt)))))
    return cues


def time_points(job, total_words, duration):
    """[(word_index, seconds)] anchor points; linear between them."""
    for name, parser in (("transcript.srt", parse_srt), ("transcript.json", parse_json_words)):
        p = job / name
        if p.exists():
            try:
                cues = parser(p)
            except Exception:
                cues = []
            tw = sum(c[2] for c in cues)
            if cues and tw and abs(tw - total_words) / total_words < 0.15:
                k = total_words / tw
                pts, cum = [(0, 0.0)], 0
                for s, e, n in cues:
                    pts.append((cum * k, s))
                    cum += n
                    pts.append((cum * k, e))
                pts.append((total_words, duration))
                return pts, name
    return [(0, 0.0), (total_words, duration)], "word_count"


def at(pts, w):
    for (w0, t0), (w1, t1) in zip(pts, pts[1:]):
        if w0 <= w <= w1:
            return t0 if w1 == w0 else t0 + (t1 - t0) * (w - w0) / (w1 - w0)
    return pts[-1][1]


def timeline(a):
    job = Path(a.job)
    style = load_style(a.style)
    pace = style["pace"]
    plan = read_json(job / "plan.json")
    scenes = plan.get("scenes") if isinstance(plan, dict) else None
    if not scenes:
        raise StepError("plan", "plan.json has no scenes", retry=False)
    script_words = words((job / "script.txt").read_text(encoding="utf-8"))
    voice = probe(job / "voice.mp3")
    dur = voice["duration"]

    problems, plan_words, seen = [], [], set()
    for i, s in enumerate(scenes):
        sid = s.get("id", i + 1)
        if sid in seen:
            problems.append(f"scene {sid}: duplicate id")
        seen.add(sid)
        if not str(s.get("text", "")).strip():
            problems.append(f"scene {sid}: empty text")
        q = s.get("queries")
        if not isinstance(q, list) or not 1 <= len(q) <= 4 or not all(isinstance(x, str) and x.strip() for x in q):
            problems.append(f"scene {sid}: queries must be 1-4 non-empty strings")
        pt = s.get("pop_text")
        limit = (24, 160) if s.get("text_type") == "quote" else (6, 42)
        if pt and (len(str(pt).split()) > limit[0] or len(str(pt)) > limit[1]):
            problems.append(f"scene {sid}: pop_text longer than {limit[0]} words / {limit[1]} chars")
        if s.get("visual") not in (None, "", "stock", "archive", "ai33_image", "muse_image", "muse_video"):
            problems.append(f"scene {sid}: unknown visual '{s.get('visual')}'")
        if s.get("text_type") not in (None, "", *TEXT_TYPES):
            problems.append(f"scene {sid}: text_type must be one of {', '.join(TEXT_TYPES)}")
        if s.get("text_type") and not pt:
            problems.append(f"scene {sid}: text_type set but pop_text empty")
        if s.get("pop_sub") and len(str(s["pop_sub"])) > 48:
            problems.append(f"scene {sid}: pop_sub longer than 48 chars")
        if s.get("chapter") and len(str(s["chapter"])) > 40:
            problems.append(f"scene {sid}: chapter title longer than 40 chars")
        plan_words += words(str(s.get("text", "")))

    # the scenes must be the script, in order (small wording slips allowed)
    sm = __import__("difflib").SequenceMatcher(None, script_words, plan_words, autojunk=False)
    cover = sum(b.size for b in sm.get_matching_blocks()) / max(1, len(script_words))
    if cover < 0.97:
        problems.append(f"scene texts cover only {cover:.0%} of the script in order (need 97%)")
    if problems:
        raise StepError("plan_check", "; ".join(problems[:12]), retry=False)

    pts, source = time_points(job, len(plan_words), dur)
    out, w, n_shots = [], 0, 0
    for i, s in enumerate(scenes):
        n = len(words(s["text"]))
        start = at(pts, w)
        end = dur if i == len(scenes) - 1 else at(pts, w + n)
        w += n
        d = max(0.0, end - start)
        k = max(1, math.ceil(d / pace["max_shot_s"])) if d > 0 else 1
        shots = [{"start": round(start + d * j / k, 3), "end": round(start + d * (j + 1) / k, 3)} for j in range(k)]
        for sh in shots:
            sh["dur"] = round(sh["end"] - sh["start"], 3)
        n_shots += k
        out.append({"id": s.get("id", i + 1), "start": round(start, 3), "end": round(end, 3), "dur": round(d, 3),
                    "text": s["text"], "queries": s["queries"], "pop_text": s.get("pop_text") or "",
                    "text_type": s.get("text_type") or ("keyword" if s.get("pop_text") else ""),
                    "pop_sub": s.get("pop_sub") or "", "chapter": s.get("chapter") or "",
                    "visual": s.get("visual") or "", "shots": shots})

    short = [o["id"] for o in out if o["dur"] < 1.2]
    if short:
        raise StepError("plan_check", f"scenes shorter than 1.2 s: {short[:10]} - merge them with a neighbour", retry=False)
    avg = dur / n_shots
    write_json(job / "timeline.json", {"duration": dur, "timing_source": source, "style": a.style, "scenes": out})
    return {"scenes": len(out), "shots": n_shots, "avg_shot_s": round(avg, 2), "duration": round(dur, 2),
            "timing_source": source, "coverage": round(cover, 3)}


def cli():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("check-script"); x.add_argument("--job", required=True); x.add_argument("--minutes", type=float)
    x.add_argument("--voice"); x.add_argument("--speed", type=float, default=1.0)
    x = sp.add_parser("timeline"); x.add_argument("--job", required=True); x.add_argument("--style", required=True)
    a = ap.parse_args()
    return check_script(a) if a.cmd == "check-script" else timeline(a)


if __name__ == "__main__":
    main_wrap(cli)

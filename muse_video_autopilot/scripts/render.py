"""Render the video: one segment per shot, joined, voice + music mixed, checked.

  python3 render.py --job <dir> --style <style> [--music none|file] [--no-text] [--no-qc]

Inputs in <job>: timeline.json, media.json + media/, voice.mp3, optional music.mp3.
Output: <job>/out/video.mp4 (1920x1080, 30 fps, H.264 + AAC, -14 LUFS).

Built for a small CPU: every shot is its own short ffmpeg run, saved as render/seg_NNNN.mp4
with a .ok marker, so a stopped run carries on where it was. Frame counts come from the
timeline (no drift), so picture and voice stay in sync over an hour.
Final checks: video and audio streams present, 1920x1080, length = voice length (+-1 s),
no black stretch over 2 s (unless --no-qc).
"""
import argparse
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS_DIR, StepError, load_style, log, main_wrap, need_tool, probe, read_json, run, write_json  # noqa: E402

FPS = 30
W, H = 1920, 1080
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60",
       "-maxrate", "9M", "-bufsize", "18M"]


def sepia_mixer(s):
    if not s:
        return None
    sep = [[.393, .769, .189], [.349, .686, .168], [.272, .534, .131]]
    m = [[(1 - s) * (1 if i == j else 0) + s * sep[i][j] for j in range(3)] for i in range(3)]
    return ("colorchannelmixer=" + ":".join(f"{c}{d}={m[i][j]:.3f}" for i, c in enumerate("rgb")
                                             for j, d in enumerate("rgb")))


def look_filters(style):
    g = style["grade"]
    f = [f"eq=contrast={g.get('contrast', 1)}:brightness={g.get('brightness', 0)}:"
         f"saturation={g.get('saturation', 1)}:gamma={g.get('gamma', 1)}"]
    sm = sepia_mixer(g.get("sepia", 0))
    if sm:
        f.append(sm)
    if g.get("extra"):
        f.append(g["extra"])
    if g.get("vignette"):
        f.append(f"vignette=angle={g['vignette']}")
    if g.get("grain"):
        f.append(f"noise=alls={int(g['grain'])}:allf=t")
    return f


def color(c):
    c = c.strip()
    return "0x" + c[1:] if c.startswith("#") else c


def text_filter(style, txt_rel, n_frames):
    t = style["text"]
    T1 = min(t.get("show_s", 2.6) + 0.35, n_frames / FPS - 0.2)
    T0 = 0.35
    if T1 - T0 < 1.0:
        return None
    pos = {"lower_left": ("90", "h-th-130"), "center": ("(w-tw)/2", "(h-th)/2"),
           "top_left": ("90", "110"), "lower_center": ("(w-tw)/2", "h-th-140")}[t.get("position", "lower_left")]
    fade = 0.3
    alpha = (f"if(lt(t,{T0}),0,if(lt(t,{T0 + fade}),(t-{T0})/{fade},"
             f"if(lt(t,{T1 - fade}),1,if(lt(t,{T1}),({T1}-t)/{fade},0))))")
    parts = [f"fontfile=fonts/{t['font']}", f"textfile={txt_rel}", f"fontsize={t['size']}",
             f"fontcolor={color(t['color'])}", f"x={pos[0]}", f"y={pos[1]}", f"alpha='{alpha}'"]
    if t.get("box"):
        parts += ["box=1", f"boxcolor={color(t['box'])}", f"boxborderw={t.get('box_pad', 24)}"]
    if t.get("border"):
        parts += [f"borderw={t['border']}", f"bordercolor={color(t.get('border_color', '#000000'))}"]
    return "drawtext=" + ":".join(parts)


def shot_cmd(src, info, n_frames, k, style, txt_rel, fade_d, out_rel):
    D = n_frames / FPS
    look = look_filters(style)
    motion = style["motion"]
    if info["is_image"] or not info["duration"]:
        z = motion.get("zoom", 0.06)
        N = n_frames
        zin = k % 2 == 0
        zexpr = f"1+{z}*on/{N}" if zin else f"{1 + z}-{z}*on/{N}"
        if motion.get("pan") and k % 3 == 2:   # every third still pans across instead
            zexpr = f"{1 + z}"
            xexpr = f"(iw-iw/zoom)*on/{N}"
        else:
            xexpr = "iw/2-(iw/zoom/2)"
        base = (f"scale={int(W * 1.5)}:{int(H * 1.5)}:force_original_aspect_ratio=increase,"
                f"crop={int(W * 1.5)}:{int(H * 1.5)},setsar=1,"
                f"zoompan=z='{zexpr}':x='{xexpr}':y='ih/2-(ih/zoom/2)':d={N}:s={W}x{H}:fps={FPS}")
        inp = ["-i", src]
    else:
        start = 0.5 if info["duration"] > D + 1.5 else 0
        base = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS}"
        inp = ["-ss", str(start), "-stream_loop", "-1", "-i", src]
    chain = [base] + look
    if txt_rel:
        tf = text_filter(style, txt_rel, n_frames)
        if tf:
            chain.append(tf)
    if fade_d > 0 and D > 2 * fade_d + 0.4:
        chain += [f"fade=t=in:st=0:d={fade_d}", f"fade=t=out:st={D - fade_d:.3f}:d={fade_d}"]
    chain.append("format=yuv420p")
    return ["ffmpeg", "-y", "-v", "error", *inp, "-map", "0:v:0", "-vf", ",".join(chain), "-frames:v", str(n_frames),
            "-an", "-dn", "-sn", "-map_metadata", "-1", *ENC, out_rel]


def mix_audio(job, style, music):
    out = job / "render" / "audio.m4a"
    dur = probe(job / "voice.mp3")["duration"]
    norm = "loudnorm=I=-14:TP=-1.5:LRA=11"
    if music:
        vol = style["music"].get("volume_db", -20)
        fc = (f"[0:a]aresample=48000,asplit=2[v1][v2];"
              f"[1:a]aresample=48000,volume={vol}dB,afade=t=in:d=2[m];"
              f"[m][v1]sidechaincompress=threshold=0.04:ratio=5:attack=25:release=500[md];"
              f"[v2][md]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
              f"afade=t=out:st={max(0, dur - 3):.2f}:d=3,{norm}[a]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(job / "voice.mp3"), "-stream_loop", "-1", "-i", str(music),
               "-filter_complex", fc, "-map", "[a]", "-t", f"{dur:.3f}", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out)]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(job / "voice.mp3"), "-af", f"aresample=48000,{norm}",
               "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out)]
    run(cmd, "render_audio", timeout=3600)
    return out


def main(a):
    need_tool("ffmpeg"); need_tool("ffprobe")
    job = Path(a.job).resolve()
    style = load_style(a.style)
    tl = read_json(job / "timeline.json")
    media = read_json(job / "media.json")["shots"]
    rdir = job / "render"
    (rdir / "txt").mkdir(parents=True, exist_ok=True)
    fonts = job / "fonts"
    fonts.mkdir(exist_ok=True)
    fsrc = ASSETS_DIR / "fonts" / style["text"]["font"]
    if not fsrc.exists():
        raise StepError("render", f"font missing: {fsrc}", retry=False)
    if not (fonts / fsrc.name).exists():
        shutil.copy(fsrc, fonts / fsrc.name)

    # frame-exact shot list
    shots, k = [], 0
    for sc in tl["scenes"]:
        for j, sh in enumerate(sc["shots"]):
            sid = f"s{int(sc['id']):04d}_{j}"
            if sid not in media:
                raise StepError("render", f"no media for shot {sid}: run fetch_media.py first", retry=False)
            f0, f1 = round(sh["start"] * FPS), round(sh["end"] * FPS)
            shots.append({"sid": sid, "frames": f1 - f0, "k": k,
                          "text": sc["pop_text"] if (j == 0 and not a.no_text) else ""})
            k += 1
    total_frames = round(tl["duration"] * FPS)
    have = sum(s["frames"] for s in shots)
    if abs(have - total_frames) > 2:
        raise StepError("render", f"shot frames {have} != voice frames {total_frames}: rebuild the timeline", retry=False)

    fade = style["transition"]["dur"] if style["transition"]["type"] == "fade" else 0
    t0, done_now = time.time(), 0
    seg_list = []
    for i, s in enumerate(shots):
        seg = f"render/seg_{i:05d}.mp4"
        seg_list.append(seg)
        ok = job / (seg + ".ok")
        if ok.exists() and (job / seg).exists() and ok.read_text().strip() == str(s["frames"]):
            continue
        if s["frames"] <= 0:
            raise StepError("render", f"shot {s['sid']} has no frames", retry=False)
        src = (job / "media" / media[s["sid"]]["file"]).resolve()
        info = probe(src)
        txt_rel = None
        if s["text"]:
            txt = s["text"].upper() if style["text"].get("uppercase") else s["text"]
            txt_rel = f"render/txt/{s['sid']}.txt"
            (job / txt_rel).write_text(txt, encoding="utf-8")
        cmd = shot_cmd(str(src), info, s["frames"], s["k"], style, txt_rel, fade, seg)
        run_in(job, cmd, "render_shot", timeout=1800)
        got = probe(job / seg)
        if not got["has_video"] or abs(got["vduration"] - s["frames"] / FPS) > 0.1:
            raise StepError("render_shot", f"{seg} is {got['vduration']:.2f}s, expected {s['frames'] / FPS:.2f}s")
        ok.write_text(str(s["frames"]))
        done_now += 1
        if done_now % 10 == 0 or i == len(shots) - 1:
            per = (time.time() - t0) / done_now
            left = sum(1 for x in range(i + 1, len(shots)))
            write_json(job / "state" / "render_progress.json",
                       {"done": i + 1, "total": len(shots), "eta_min": round(per * left / 60, 1)})
            log(f"render {i + 1}/{len(shots)}  ~{per * left / 60:.0f} min left")

    (rdir / "concat.txt").write_text("".join(f"file '{Path(s).name}'\n" for s in seg_list), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(rdir / "concat.txt"),
         "-c", "copy", str(rdir / "video_noaudio.mp4")], "render_join", timeout=3600)

    music = None
    if a.music and a.music != "none":
        music = Path(a.music) if Path(a.music).is_absolute() else job / a.music
        if not music.exists() or not probe(music)["has_audio"]:
            raise StepError("render_audio", f"music file not usable: {music}", retry=False)
    audio = mix_audio(job, style, music)

    out = job / "out"
    out.mkdir(exist_ok=True)
    final = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(rdir / "video_noaudio.mp4"), "-i", str(audio),
         "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", "-shortest", str(final)],
        "render_mux", timeout=3600)

    # ---- checks ----
    p = probe(final)
    voice = probe(job / "voice.mp3")["duration"]
    problems = []
    if not p["has_video"] or not p["has_audio"]:
        problems.append("missing video or audio stream")
    if (p["width"], p["height"]) != (W, H):
        problems.append(f"size {p['width']}x{p['height']}")
    if abs(p["duration"] - voice) > 1.0:
        problems.append(f"length {p['duration']:.1f}s vs voice {voice:.1f}s")
    black = []
    if not a.no_qc:
        err = run_stderr(["ffmpeg", "-v", "info", "-i", str(final), "-an", "-vf",
                          "scale=320:-2,blackdetect=d=2:pix_th=0.06", "-f", "null", "-"], timeout=7200)
        black = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)
        if black:
            problems.append(f"black picture over 2 s at {', '.join(f'{float(s):.0f}s' for s, _ in black[:5])}")
    if problems:
        raise StepError("render_qc", "; ".join(problems), retry=False)
    return {"video": str(final), "duration": round(p["duration"], 2), "size_mb": round(final.stat().st_size / 1e6, 1),
            "shots": len(shots), "render_min": round((time.time() - t0) / 60, 1)}


def run_in(cwd, cmd, step, timeout):
    import subprocess
    log("run: " + " ".join(cmd)[:300])
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise StepError(step, "ffmpeg failed: " + " | ".join((p.stderr or "").strip().splitlines()[-4:]))


def run_stderr(cmd, timeout):
    import subprocess
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return p.stderr or ""


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--style", required=True)
    ap.add_argument("--music", default="none", help="'none' or a file path (relative to the job)")
    ap.add_argument("--no-text", action="store_true")
    ap.add_argument("--no-qc", action="store_true")
    return main(ap.parse_args())


if __name__ == "__main__":
    main_wrap(cli)

"""Animated text graphics, drawn with Pillow and handed to ffmpeg as overlays.

Each item becomes a folder of PNG frames plus an ffconcat list with per-frame durations.
Only frames that look different are written (a 3-second hold is one PNG), so long videos
stay cheap. render.py overlays the list at the item's position and start time.

Kinds:
  pop          scales in with overshoot
  slide_up     rises and fades in
  typewriter   letters type on, with a blinking cursor
  date_stamp   typewriter in a small boxed stamp (years, places, dates)
  lower_third  accent bar wipes in, then the name slides out of it, sub-line under it
  counter      the number in the text counts up from 0
  highlight    text pops in, then a highlighter sweeps behind it
  quote        a quote card: large quote mark, lines fade in one after another
  title        full-screen opening title: darkened frame, line expands, letters close in
  chapter      full-screen chapter card ("CHAPTER 2" + name)
  caption      a caption page: words in 1-2 lines, the word being spoken highlighted
"""
import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from common import ASSETS_DIR

FPS = 30
W, H = 1920, 1080
MARGIN = 110


# ---------- helpers ----------

def rgba(c, a=1.0):
    c = c.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (r, g, b, int(255 * a))


@lru_cache(maxsize=64)
def font(name, size, weight=None):
    f = ImageFont.truetype(str(ASSETS_DIR / "fonts" / name), int(size))
    if weight:
        try:   # names come back as str or bytes depending on the Pillow version
            for n in f.get_variation_names():
                if (n.decode() if isinstance(n, bytes) else n) == weight:
                    f.set_variation_by_name(n)
                    break
        except Exception:
            pass  # static font
    return f


def ease_out_cubic(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_out_back(x, s=1.70158):
    x = max(0.0, min(1.0, x))
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def ease_in_cubic(x):
    x = max(0.0, min(1.0, x))
    return x ** 3


def text_size(f, txt, tracking=0):
    if not txt:
        return 0, 0
    if tracking:
        w = sum(f.getlength(ch) for ch in txt) + tracking * (len(txt) - 1)
    else:
        w = f.getlength(txt)
    asc, desc = f.getmetrics()
    return int(math.ceil(w)), asc + desc


def draw_text(d, xy, txt, f, fill, tracking=0, stroke=0, stroke_fill=None):
    if not tracking:
        d.text(xy, txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
        return
    x, y = xy
    for ch in txt:
        d.text((x, y), ch, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
        x += f.getlength(ch) + tracking


def wrap(txt, f, max_w, tracking=0):
    words, lines, cur = txt.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if text_size(f, t, tracking)[0] <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def with_shadow(img, sh):
    """img RGBA -> img with a soft drop shadow (canvas grows by the blur margin)."""
    if not sh:
        return img, 0
    blur, (ox, oy), a = sh.get("blur", 12), sh.get("offset", [0, 4]), sh.get("alpha", 0.6)
    m = blur * 2 + max(abs(ox), abs(oy))
    out = Image.new("RGBA", (img.width + 2 * m, img.height + 2 * m), (0, 0, 0, 0))
    alpha = img.split()[3].point(lambda v: int(v * a))
    shadow = Image.new("RGBA", img.size, rgba(sh.get("color", "#000000")))
    shadow.putalpha(alpha)
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    layer.paste(shadow, (m + ox, m + oy))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    out.alpha_composite(layer)
    out.alpha_composite(img, (m, m))
    return out, m


# ---------- the base block: text (+ box) as one RGBA image ----------

def text_block(lines, f, color, tracking=0, stroke=0, stroke_color="#000000", box=None, line_gap=0.18,
               align="left", glow=None):
    lh = text_size(f, "Hg")[1]
    gap = int(lh * line_gap)
    widths = [text_size(f, ln, tracking)[0] for ln in lines]
    tw, th = max(widths + [1]), lh * len(lines) + gap * (len(lines) - 1)
    px, py = (box or {}).get("pad", [0, 0]) if box else (0, 0)
    pad = stroke + 2
    img = Image.new("RGBA", (tw + 2 * (px + pad), th + 2 * (py + pad)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if box:
        d.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=box.get("radius", 8),
                            fill=rgba(box["color"], box.get("alpha", 0.6)))
    y = py + pad
    for ln, w in zip(lines, widths):
        x = px + pad + ((tw - w) // 2 if align == "center" else (tw - w) if align == "right" else 0)
        draw_text(d, (x, y), ln, f, rgba(color), tracking, stroke, rgba(stroke_color) if stroke else None)
        y += lh + gap
    if glow:
        g = img.filter(ImageFilter.GaussianBlur(glow.get("blur", 10)))
        tint = Image.new("RGBA", img.size, rgba(glow["color"]))
        tint.putalpha(g.split()[3].point(lambda v: int(v * glow.get("alpha", 0.7))))
        base = Image.new("RGBA", img.size, (0, 0, 0, 0))
        base.alpha_composite(tint)
        base.alpha_composite(img)
        img = base
    return img


# ---------- frame writer ----------

class Frames:
    """Collects frames; identical consecutive states share one PNG."""

    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runs = []       # [file, n_frames]
        self.cache = {}
        self.n = 0

    def add(self, key, make):
        if key in self.cache:
            fn = self.cache[key]
        else:
            fn = f"f{len(self.cache):04d}.png"
            make().save(self.dir / fn, compress_level=1)
            self.cache[key] = fn
        if self.runs and self.runs[-1][0] == fn:
            self.runs[-1][1] += 1
        else:
            self.runs.append([fn, 1])

    def write_list(self):
        lst = self.dir / "list.ffconcat"
        out = ["ffconcat version 1.0"]
        for fn, k in self.runs:
            out += [f"file '{fn}'", f"duration {k / FPS:.6f}"]
        out.append(f"file '{self.runs[-1][0]}'")
        lst.write_text("\n".join(out) + "\n", encoding="utf-8")
        return lst


# ---------- animation envelope ----------

def envelope(t, dur, in_s, out_s, anim_in=True, anim_out=True):
    """-> (pin 0..1 progress of the in-animation, pout 0..1 progress of the out-animation)"""
    pin = 1.0 if not anim_in else (t / in_s if in_s > 0 else 1.0)
    pout = 0.0 if not anim_out else max(0.0, (t - (dur - out_s)) / out_s) if out_s > 0 else 0.0
    return min(1.0, pin), min(1.0, pout)


def place(canvas_w, canvas_h, position, anchor_pad=0):
    """top-left of a canvas of this size for a named position."""
    if position == "center":
        return (W - canvas_w) // 2, (H - canvas_h) // 2
    if position == "lower_left":
        return MARGIN - anchor_pad, H - 150 - canvas_h + anchor_pad
    if position == "top_left":
        return MARGIN - anchor_pad, 100 - anchor_pad
    if position == "lower_center":
        return (W - canvas_w) // 2, H - 150 - canvas_h + anchor_pad
    if position == "mid_left":
        return MARGIN - anchor_pad, int(H * 0.60) - canvas_h // 2
    if position == "upper_center":
        return (W - canvas_w) // 2, 140 - anchor_pad
    if position == "bottom":
        return (W - canvas_w) // 2, int(H * 0.86) - canvas_h // 2
    return (W - canvas_w) // 2, (H - canvas_h) // 2


# ---------- the kinds ----------

def _style_text(g, txt):
    return txt.upper() if g.get("uppercase") else txt


def _main_font(g, scale=1.0):
    return font(g["font"], g["size"] * scale, g.get("weight"))


def k_simple(item, g, fr, mode):
    """pop / slide_up / highlight"""
    f = _main_font(g)
    lines = wrap(_style_text(g, item["text"]), f, W * 0.7, g.get("tracking", 0))
    base = text_block(lines, f, g["color"], g.get("tracking", 0), g.get("stroke", 0), g.get("stroke_color", "#000000"),
                      g.get("box"), align="center" if item["position"] in ("center", "lower_center", "upper_center") else "left",
                      glow=g.get("glow"))
    base, sm = with_shadow(base, g.get("shadow"))
    m = int(max(base.width, base.height) * 0.12) + 50
    cw, ch = base.width + 2 * m, base.height + 2 * m
    hl = rgba(g.get("accent", "#FFD400"), 0.9)
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], g.get("in_s", 0.35), g.get("out_s", 0.25), item.get("anim_in", True), item.get("anim_out", True))
        if mode == "pop":
            s = ease_out_back(pin) if pin < 1 else 1.0
            s = 0.5 + 0.5 * s
            dy = 0
        elif mode == "slide_up":
            s, dy = 1.0, int(46 * (1 - ease_out_cubic(pin)))
        else:  # highlight
            s = 0.7 + 0.3 * ease_out_back(pin) if pin < 1 else 1.0
            dy = 0
        a = min(ease_out_cubic(pin * 1.4), 1.0) * (1 - ease_in_cubic(pout))
        s *= 1 - 0.04 * pout
        sweep = 0.0
        if mode == "highlight":
            sweep = ease_out_cubic((t - g.get("in_s", 0.35) - 0.05) / 0.35)
        key = (round(s, 3), dy, round(a, 2), round(sweep, 2))

        def make(s=s, dy=dy, a=a, sweep=sweep):
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            if sweep > 0:
                d = ImageDraw.Draw(c)
                x0, y0 = m + sm - 10, m + sm + base.height * 0.15
                d.rectangle([x0, y0, x0 + (base.width - 2 * sm + 20) * sweep, m + sm + (base.height - 2 * sm) * 0.95], fill=hl)
            b = base if s == 1 else base.resize((max(1, int(base.width * s)), max(1, int(base.height * s))), Image.LANCZOS)
            if a < 1:
                b = b.copy()
                b.putalpha(b.split()[3].point(lambda v: int(v * a)))
            c.alpha_composite(b, ((cw - b.width) // 2, (ch - b.height) // 2 + dy))
            return c
        fr.add(key, make)
    return cw, ch, m + sm


def k_typewriter(item, g, fr, stamp=False):
    f = font(g.get("stamp_font", g["font"]), g["size"] * (0.62 if stamp else 1.0), g.get("weight"))
    txt = _style_text(g, item["text"])
    box = g.get("stamp_box") if stamp else g.get("box")
    cur_w = max(4, int(f.size * 0.12))           # the cursor is drawn as a bar: fonts lack a cursor glyph
    pad_txt = txt + "  "
    full = text_block([pad_txt], f, g["color"], 0, g.get("stroke", 0), g.get("stroke_color", "#000000"), box)
    full, sm = with_shadow(full, g.get("shadow"))
    cw, ch = full.width + 40, full.height + 40
    n_chars = len(txt)
    type_s = min(1.1, 0.05 * n_chars + 0.15)
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], 0.12, g.get("out_s", 0.25), item.get("anim_in", True), item.get("anim_out", True))
        k = n_chars if not item.get("anim_in", True) else min(n_chars, int(n_chars * max(0, t - 0.1) / type_s))
        cursor = (t < type_s + 0.7) and (int(t * 2.4) % 2 == 0)
        a = ease_out_cubic(pin) * (1 - ease_in_cubic(pout))
        key = (k, cursor, round(a, 2))

        def make(k=k, cursor=cursor, a=a):
            shown = txt[:k] or " "
            img = text_block([shown], f, g["color"], 0, g.get("stroke", 0), g.get("stroke_color", "#000000"), None)
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            px, py = (box.get("pad", [0, 0]) if box else (0, 0))
            if box:   # box at full size from the start, so it doesn't grow letter by letter
                b = text_block([pad_txt], f, g["color"], 0, 0, "#000000", box)
                bx = Image.new("RGBA", b.size, rgba(box["color"], box.get("alpha", 0.6)))
                mask = Image.new("L", b.size, 0)
                ImageDraw.Draw(mask).rounded_rectangle([0, 0, b.width - 1, b.height - 1], radius=box.get("radius", 8), fill=255)
                c.paste(bx, (20 + sm, 20 + sm), mask)
            ox, oy = 20 + sm + px, 20 + sm + py
            c.alpha_composite(img, (ox, oy))
            if cursor:
                cx = ox + 2 + (int(f.getlength(txt[:k])) + 6 if k else 0)
                asc, desc = f.getmetrics()
                ImageDraw.Draw(c).rectangle([cx, oy + 2 + int(asc * 0.18), cx + cur_w, oy + 2 + asc], fill=rgba(g.get("accent", g["color"])))
            if a < 1:
                c.putalpha(c.split()[3].point(lambda v: int(v * a)))
            return c
        fr.add(key, make)
    return cw, ch, 20 + sm


def k_lower_third(item, g, fr):
    lt = g.get("lower_third", {})
    f = font(lt.get("font", g["font"]), lt.get("size", g["size"] * 0.8), lt.get("weight", g.get("weight")))
    fs = font(lt.get("sub_font", g["font"]), lt.get("sub_size", g["size"] * 0.42), lt.get("sub_weight"))
    name = _style_text(g, item["text"])
    sub = item.get("sub") or ""
    tw, th = text_size(f, name)
    sw, sh_ = text_size(fs, sub) if sub else (0, 0)
    padx, pady = 34, 16
    bar_w, bar_h = tw + 2 * padx, th + 2 * pady
    acc_w = 10
    cw, ch = max(bar_w, sw + 2 * padx) + acc_w + 60, bar_h + (sh_ + 18 if sub else 0) + 60
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], 0.6, g.get("out_s", 0.25), item.get("anim_in", True), item.get("anim_out", True))
        wipe = ease_out_cubic(pin / 0.5) if item.get("anim_in", True) else 1.0
        tx = ease_out_cubic((pin - 0.35) / 0.65) if item.get("anim_in", True) else 1.0
        sa = ease_out_cubic((t - 0.45) / 0.3) if item.get("anim_in", True) else 1.0
        out = ease_in_cubic(pout)
        key = (round(wipe, 2), round(tx, 2), round(sa, 2), round(out, 2))

        def make(wipe=wipe, tx=tx, sa=sa, out=out):
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d = ImageDraw.Draw(c)
            x0, y0 = 30 - int(60 * out), 30
            w_now = int((bar_w + acc_w) * wipe)
            if w_now > 0:
                d.rectangle([x0, y0, x0 + w_now, y0 + bar_h], fill=rgba(lt.get("bar", "#0B2545"), lt.get("bar_alpha", 0.92) * (1 - out)))
                d.rectangle([x0, y0, x0 + min(acc_w, w_now), y0 + bar_h], fill=rgba(g.get("accent", "#FFD400"), 1 - out))
            if tx > 0:
                layer = Image.new("RGBA", c.size, (0, 0, 0, 0))
                ImageDraw.Draw(layer).text((x0 + acc_w + padx - int(30 * (1 - tx)), y0 + pady), name, font=f,
                                           fill=rgba(lt.get("color", g["color"]), tx * (1 - out)))
                mask = Image.new("L", c.size, 0)   # text only shows inside the bar
                ImageDraw.Draw(mask).rectangle([x0 + acc_w, y0, x0 + w_now, y0 + bar_h], fill=255)
                c.paste(layer, (0, 0), Image.composite(layer.split()[3], Image.new("L", c.size, 0), mask))
            if sub and sa > 0:
                ImageDraw.Draw(c).text((x0 + acc_w + padx, y0 + bar_h + 10), sub, font=fs,
                                       fill=rgba(lt.get("sub_color", "#FFFFFF"), sa * (1 - out)))
            return c
        fr.add(key, make)
    return cw, ch, 30


NUM_RE = re.compile(r"(\d[\d,]*\.?\d*)")


def k_counter(item, g, fr):
    txt = _style_text(g, item["text"])
    m_ = NUM_RE.search(txt)
    if not m_:
        return k_simple(item, g, fr, "pop")
    raw = m_.group(1)
    target = float(raw.replace(",", ""))
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    commas = "," in raw
    pre, post = txt[:m_.start()], txt[m_.end():]
    f = _main_font(g)
    widest = text_block([pre + raw + post], f, g["color"], g.get("tracking", 0), g.get("stroke", 0), g.get("stroke_color", "#000000"), g.get("box"))
    widest, sm = with_shadow(widest, g.get("shadow"))
    m = 60
    cw, ch = widest.width + 2 * m, widest.height + 2 * m
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], g.get("in_s", 0.35), g.get("out_s", 0.25), item.get("anim_in", True), item.get("anim_out", True))
        v = target * ease_out_cubic(t / 1.0) if item.get("anim_in", True) else target
        s_v = f"{v:,.{decimals}f}" if commas else f"{v:.{decimals}f}"
        s = 0.6 + 0.4 * ease_out_back(pin) if pin < 1 else 1.0
        a = ease_out_cubic(pin * 1.5) * (1 - ease_in_cubic(pout))
        key = (s_v, round(s, 3), round(a, 2))

        def make(s_v=s_v, s=s, a=a):
            b = text_block([pre + s_v + post], f, g["color"], g.get("tracking", 0), g.get("stroke", 0), g.get("stroke_color", "#000000"), g.get("box"))
            b, _ = with_shadow(b, g.get("shadow"))
            if s != 1:
                b = b.resize((max(1, int(b.width * s)), max(1, int(b.height * s))), Image.LANCZOS)
            if a < 1:
                b.putalpha(b.split()[3].point(lambda q: int(q * a)))
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            c.alpha_composite(b, ((cw - b.width) // 2, (ch - b.height) // 2))
            return c
        fr.add(key, make)
    return cw, ch, m + sm


def k_quote(item, g, fr):
    q = g.get("quote", {})
    f = font(q.get("font", g["font"]), q.get("size", g["size"] * 0.72), q.get("weight", g.get("weight")))
    fq = font(q.get("mark_font", g["font"]), q.get("size", g["size"] * 0.72) * 3.2, q.get("weight", g.get("weight")))
    fs = font(q.get("sub_font", "Inter.ttf"), q.get("size", g["size"] * 0.72) * 0.62, q.get("sub_weight", "SemiBold"))
    lines = wrap(item["text"].strip('"“”'), f, W * 0.62)
    lh = text_size(f, "Hg")[1]
    sub_w = text_size(fs, "— " + item.get("sub", ""))[0] if item.get("sub") else 0
    cw = int(min(W * 0.72, max([text_size(f, ln)[0] for ln in lines] + [sub_w]) / 0.8 + 40))
    cw = max(cw, int(W * 0.3))
    ch = int(lh * 1.25 * len(lines) + lh * 2.6 + (lh if item.get("sub") else 0))
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], 0.3, g.get("out_s", 0.3), item.get("anim_in", True), item.get("anim_out", True))
        la = tuple(round(ease_out_cubic((t - 0.25 - 0.28 * k) / 0.35), 2) if item.get("anim_in", True) else 1.0
                   for k in range(len(lines)))
        ma = round(ease_out_cubic(pin), 2)
        out = round(ease_in_cubic(pout), 2)
        sa = round(ease_out_cubic((t - 0.3 - 0.28 * len(lines)) / 0.4), 2) if item.get("anim_in", True) else 1.0
        key = (la, ma, out, sa)

        def make(la=la, ma=ma, out=out, sa=sa):
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d = ImageDraw.Draw(c)
            d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=18, fill=rgba(q.get("card", "#000000"), q.get("card_alpha", 0.55) * ma * (1 - out)))
            d.text((40, -int(lh * 0.35)), "“", font=fq, fill=rgba(g.get("accent", "#FFD400"), ma * (1 - out)))
            y = int(lh * 1.5)
            for ln, a in zip(lines, la):
                if a > 0:
                    d.text((int(cw * 0.1) + int(20 * (1 - a)), y), ln, font=f, fill=rgba(q.get("color", g["color"]), a * (1 - out)))
                y += int(lh * 1.25)
            if item.get("sub") and sa > 0:
                d.text((int(cw * 0.1), y + int(lh * 0.3)), "— " + item["sub"], font=fs, fill=rgba(g.get("accent", "#FFD400"), sa * (1 - out)))
            return c
        fr.add(key, make)
    return cw, ch, 0


def k_card(item, g, fr, chapter=False):
    """full-frame title / chapter card"""
    tc = g.get("title_card", {})
    f = font(tc.get("font", g["font"]), tc.get("size", g["size"] * (1.15 if chapter else 1.35)), tc.get("weight", g.get("weight")))
    fs = font(tc.get("sub_font", g["font"]), tc.get("sub_size", g["size"] * 0.45), tc.get("sub_weight"))
    title = _style_text(g, item["text"]) if tc.get("uppercase", g.get("uppercase")) else item["text"]
    over = ("CHAPTER " + str(item.get("number"))) if chapter and item.get("number") else ""
    sub = item.get("sub") or ""
    lines = wrap(title, f, W * 0.78)
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], 0.9, 0.45, item.get("anim_in", True), item.get("anim_out", True))
        dim = round(ease_out_cubic(pin / 0.4), 2)
        line = round(ease_out_cubic((pin - 0.15) / 0.5), 2)
        track = round(18 * (1 - ease_out_cubic((pin - 0.2) / 0.8)), 1)
        ta = round(ease_out_cubic((pin - 0.2) / 0.6), 2)
        sa = round(ease_out_cubic((t - 0.8) / 0.4), 2) if item.get("anim_in", True) else 1.0
        out = round(ease_in_cubic(pout), 2)
        key = (dim, line, track, ta, sa, out)

        def make(dim=dim, line=line, track=track, ta=ta, sa=sa, out=out):
            c = Image.new("RGBA", (W, H), rgba(tc.get("dim", "#000000"), tc.get("dim_alpha", 0.55) * dim * (1 - out)))
            d = ImageDraw.Draw(c)
            lh = text_size(f, "Hg")[1]
            block_h = lh * len(lines) + int(lh * 0.2) * (len(lines) - 1)
            y = (H - block_h) // 2
            if over:
                ow, oh = text_size(fs, over, 6)
                draw_text(d, ((W - ow) // 2, y - oh - 34), over, fs, rgba(g.get("accent", "#FFD400"), ta * (1 - out)), 6)
            for ln in lines:
                lw, _ = text_size(f, ln, track)
                layer = Image.new("RGBA", (W, lh + 40), (0, 0, 0, 0))
                draw_text(ImageDraw.Draw(layer), ((W - lw) // 2, 10), ln, f, rgba(tc.get("color", g["color"]), ta * (1 - out)), track)
                if g.get("shadow"):
                    sh = layer.split()[3].filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.6))
                    shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
                    shadow.putalpha(sh)
                    c.alpha_composite(shadow, (0, y - 10 + 4))
                c.alpha_composite(layer, (0, y - 10))
                y += lh + int(lh * 0.2)
            lw_ = int(W * 0.34 * line)
            if lw_ > 0:
                d.rectangle([(W - lw_) // 2, y + 18, (W + lw_) // 2, y + 22], fill=rgba(g.get("accent", "#FFD400"), 1 - out))
            if sub and sa > 0:
                sw, _ = text_size(fs, sub)
                d.text(((W - sw) // 2, y + 44), sub, font=fs, fill=rgba(tc.get("sub_color", "#FFFFFF"), sa * (1 - out)))
            return c
        fr.add(key, make)
    return W, H, 0


def k_caption(item, g, fr):
    """item['words'] = [(word, t0, t1)] relative to the item start"""
    cp = g.get("caption", {})
    f = font(cp.get("font", "Inter.ttf"), cp.get("size", 54), cp.get("weight", "Bold"))
    words = item["words"]
    up = cp.get("uppercase", False)
    toks = [w.upper() if up else w for w, _, _ in words]
    space = f.getlength(" ")
    maxw = W * 0.74
    rows, cur, curw = [], [], 0
    for k, tkn in enumerate(toks):
        tw = f.getlength(tkn)
        if cur and curw + space + tw > maxw:
            rows.append(cur)
            cur, curw = [], 0
        curw += (space if cur else 0) + tw
        cur.append(k)
    if cur:
        rows.append(cur)
    lh = text_size(f, "Hg")[1]
    padx, pady = 26, 14
    bw = int(max(sum(f.getlength(toks[k]) for k in r) + space * (len(r) - 1) for r in rows)) + 2 * padx
    bh = lh * len(rows) + 10 * (len(rows) - 1) + 2 * pady
    cw, ch = bw + 80, bh + 80
    box = cp.get("box")
    n = max(1, round(item["dur"] * FPS))
    for i in range(n):
        t = i / FPS
        pin, pout = envelope(t, item["dur"], 0.14, 0.12, item.get("anim_in", True), item.get("anim_out", True))
        act = -1
        for k, (_, t0, t1) in enumerate(words):
            if t0 <= t < max(t1, t0 + 0.05):
                act = k
        if act == -1:
            done = [k for k, (_, t0, _) in enumerate(words) if t0 <= t]
            act = done[-1] if done else -1
        dy = int(18 * (1 - ease_out_cubic(pin)))
        a = round(ease_out_cubic(pin) * (1 - pout), 2)
        key = (act, dy, a)

        def make(act=act, dy=dy, a=a):
            c = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d = ImageDraw.Draw(c)
            if box:
                d.rounded_rectangle([40, 40 + dy, 40 + bw, 40 + bh + dy], radius=box.get("radius", 14),
                                    fill=rgba(box["color"], box.get("alpha", 0.55)))
            y = 40 + pady + dy
            for r in rows:
                rw = sum(f.getlength(toks[k]) for k in r) + space * (len(r) - 1)
                x = 40 + (bw - rw) / 2
                for k in r:
                    tw = f.getlength(toks[k])
                    if k == act and cp.get("hl_box"):
                        d.rounded_rectangle([x - 8, y - 2, x + tw + 8, y + lh + 2], radius=8, fill=rgba(cp["hl_box"], 0.95))
                    col = cp.get("hl_color", "#FFD400") if k == act else cp.get("color", "#FFFFFF")
                    if k > act and cp.get("dim_future", True):
                        col_a = 0.55
                    else:
                        col_a = 1.0
                    d.text((x, y), toks[k], font=f, fill=rgba(col, col_a), stroke_width=cp.get("stroke", 3),
                           stroke_fill=rgba("#000000", 0.9))
                    x += tw + space
                y += lh + 10
            if a < 1:
                c.putalpha(c.split()[3].point(lambda v: int(v * a)))
            return c
        fr.add(key, make)
    return cw, ch, 40


KINDS = {"pop": lambda it, g, fr: k_simple(it, g, fr, "pop"),
         "slide_up": lambda it, g, fr: k_simple(it, g, fr, "slide_up"),
         "highlight": lambda it, g, fr: k_simple(it, g, fr, "highlight"),
         "typewriter": lambda it, g, fr: k_typewriter(it, g, fr, False),
         "date_stamp": lambda it, g, fr: k_typewriter(it, g, fr, True),
         "lower_third": k_lower_third, "counter": k_counter, "quote": k_quote,
         "title": lambda it, g, fr: k_card(it, g, fr, False),
         "chapter": lambda it, g, fr: k_card(it, g, fr, True),
         "caption": k_caption}

DEFAULT_POS = {"title": "center", "chapter": "center", "quote": "center", "caption": "bottom", "lower_third": "lower_left",
               "date_stamp": "top_left", "counter": "center"}


def render_item(item, gfx_style, out_dir):
    """item: {kind, text, sub?, start, dur, position?, anim_in?, anim_out?, words?, number?}
    -> {list, x, y, start, dur}"""
    kind = item["kind"] if item["kind"] in KINDS else "pop"
    item = dict(item)
    item.setdefault("position", gfx_style.get("positions", {}).get(kind) or DEFAULT_POS.get(kind)
                    or gfx_style.get("position", "lower_left"))
    fr = Frames(out_dir)
    cw, ch, pad = KINDS[kind](item, gfx_style, fr)
    x, y = (0, 0) if kind in ("title", "chapter") else place(cw, ch, item["position"], pad)
    return {"list": str(fr.write_list()), "x": int(x), "y": int(y), "start": item["start"], "dur": item["dur"],
            "frames": len(fr.cache)}

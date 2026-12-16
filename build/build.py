#!/usr/bin/env python3
"""Builds the profile README and its SVG cards from profile.json.

    python build/build.py         everything
    python build/build.py --city  only the commit city (what the daily workflow runs)

GitHub strips CSS, scripts and web fonts from READMEs, but it shows SVG images, and an SVG
can carry its own fonts, styles and animations. So every block here is an SVG with
Source Serif 4 and JetBrains Mono embedded (subset), animated with CSS and SMIL.
"""
import base64, datetime, io, json, os, random, re, shutil, sys, urllib.request
from xml.sax.saxutils import escape
from fontTools.ttLib import TTFont
from fontTools import subset
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE_ASSETS = os.environ.get("PROFILE_ASSETS") or os.path.join(ROOT, "assets")
ASSETS = BASE_ASSETS

C = {
    # GitHub dark: the same canvas, borders, text greys and link blue as the page around it
    "panel": "#0d1117", "card": "#161b22", "edge": "#30363d",
    "ink": "#e6edf3", "ink2": "#b1bac4", "muted": "#9198a1", "faint": "#6e7681",
    "accent": "#4493f8", "accent2": "#79c0ff", "grid": "rgba(68,147,248,0.045)",
    # tag colours from GitHub's own palette
    "blue": "#4493f8", "green": "#3fb950", "purple": "#a371f7", "orange": "#f0883e", "gray": "#9198a1",
}

FONT_FILES = {
    ("serif", 400, "normal"): "SourceSerif4-Regular.ttf",
    ("serif", 500, "normal"): "SourceSerif4-Medium.ttf",
    ("serif", 400, "italic"): "SourceSerif4-Italic.ttf",
    ("serif", 500, "italic"): "SourceSerif4-MediumItalic.ttf",
    ("mono", 400, "normal"): "JetBrainsMono-Regular.ttf",
    ("mono", 500, "normal"): "JetBrainsMono-Medium.ttf",
    ("display", 700, "normal"): "SpaceGrotesk-Bold.ttf",   # the name and headings
    ("display", 500, "normal"): "SpaceGrotesk-500.ttf",    # labels
    ("display", 400, "normal"): "SpaceGrotesk-400.ttf",    # small text
}
FAMILY = {
    "serif": "FSerif, 'Source Serif 4', Georgia, serif",
    "mono": "FMono, 'JetBrains Mono', Consolas, monospace",
    "display": "FDisplay, 'Space Grotesk', 'Segoe UI', sans-serif",
}
CHARSET = "".join(chr(c) for c in range(0x20, 0x7F)) + "·→←—–’‘“”…•°×é"


# ---------------------------------------------------------------- themes
# THEME=red rebuilds everything in a red version: every blue and green is turned to red at the same
# lightness and saturation; greys, the flame's oranges and the warm window yellows stay as they are.

import colorsys
THEME = "github"   # set per image set by build_set()


def _redden(m):
    h = m.group(1)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    if ss < 0.12 or not (0.20 <= hh <= 0.75):       # leave neutrals, reds, oranges and yellows alone
        return m.group(0)
    r, g, b = colorsys.hls_to_rgb(0.995, ll, min(1.0, ss * 1.05))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def to_red(svg, name=""):
    svg = re.sub(r"#([0-9a-fA-F]{6})\b", _redden, svg)
    return svg.replace("rgba(68,147,248,", "rgba(255,59,59,")


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(r, g, b):
    return "#%02x%02x%02x" % tuple(round(max(0, min(1, v)) * 255) for v in (r, g, b))


def _luma(h):
    r, g, b = _rgb(h)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


CITY_GREENS = {"0e4429", "006d32", "26a641", "39d353", "aff5b4", "d2f8d2"}

# Less motion for the calmer themes: only the launch, the typing line and the city keep moving.
FREEZE = (".tw,.cloud,.glint,.shoot,.blink,.calm,.sh,.cl,.flick,.gl0,.gl1,.gl2,.rec,.nudge,.run,.drift"
          "{animation:none!important}.shoot{opacity:0!important}.avb{animation:none!important;opacity:1!important}")


def _freeze(svg, name):
    rule = FREEZE + ("" if name == "city.svg" else ".win{animation:none!important}")
    return svg.replace("</style>", rule + "</style>", 1)


def _recolour(svg, fn):
    return re.sub(r"#([0-9a-fA-F]{6})\b", lambda m: fn(m.group(1).lower()), svg)


def _is_green(h):
    hh, ll, ss = colorsys.rgb_to_hls(*_rgb(h))
    return 0.22 <= hh <= 0.45 and ss > 0.25


MONO_FIRE = {"fff8e6", "e3b341", "f0883e", "bd561d", "7a3412", "fff1c2"}


def _keep_light(h, rnd):
    """In the strips: red lights always keep their colour; other bright coloured lights, about one in six."""
    hh, ll, ss = colorsys.rgb_to_hls(*_rgb(h))
    if (hh < 0.03 or hh > 0.96) and ss > 0.3 and ll > 0.25:   # red, including dimmer red windows
        return True
    if ss < 0.45 or ll < 0.35:
        return False
    return rnd.random() < 0.17


def to_mono(svg, name=""):
    """1-bit Mac: every colour becomes a grey of the same brightness, except the contribution greens
    (the city and the emblem), the fire, the blue stack logos, and a few lights in the strips."""
    rnd = random.Random(name)

    def f(h):
        if name in ("city.svg", "hero.svg") and _is_green(h):   # contribution squares: city and the emblem
            return "#" + h
        if name == "hero.svg" and h in MONO_FIRE:                  # the rocket's flame, pad glow, emblem fire
            return "#" + h
        if name == "stack.svg" and h == "4493f8":                  # the stack logos stay blue
            return "#" + h
        if name.startswith("strip-") and _keep_light(h, rnd):       # a few lights keep their colour
            return "#" + h
        if h in ("4493f8", "79c0ff"):                 # the accent becomes plain white
            return "#e6edf3"
        y = _luma(h)
        return _hex(y, y, y * 1.01)
    return _freeze(_recolour(svg, f).replace("rgba(68,147,248,", "rgba(200,200,205,"), name)


PAPER_GREENS = {"0e4429": "#9be9a8", "006d32": "#40c463", "26a641": "#30a14e", "39d353": "#216e39",
                "aff5b4": "#0b4d24", "d2f8d2": "#216e39"}


def to_paper(svg, name=""):
    """Ink on paper: brightness is inverted into greys, one ink-blue accent, and pale light-mode
    greens for the contribution city. The fire and a few strip lights keep their colour."""
    rnd = random.Random(name)

    def f(h):
        if name == "hero.svg" and h in MONO_FIRE:
            return "#" + h
        if name.startswith("strip-") and _keep_light(h, rnd):
            return "#" + h
        if h in ("4493f8", "79c0ff"):
            return "#2b4cf2"
        if name == "city.svg" and _is_green(h):
            if h in PAPER_GREENS:
                return PAPER_GREENS[h]
            hh, ll, ss = colorsys.rgb_to_hls(*_rgb(h))        # shaded faces: same green, flipped pale for paper
            return _hex(*colorsys.hls_to_rgb(hh, max(0.2, min(0.8, 1 - ll)), ss))
        if h == "0d1117":
            return "#fafafa"
        if h == "30363d":
            return "#e4e4e8"
        y = 1 - _luma(h)
        y = 0.12 + 0.86 * y
        return _hex(y, y, y)
    return _freeze(_recolour(svg, f).replace("rgba(68,147,248,", "rgba(43,76,242,"), name)


def to_phosphor(svg, name=""):
    """Amber phosphor: one hue, the brightness of each colour kept."""
    def f(h):
        y = _luma(h)
        if h in ("4493f8", "79c0ff", "e6edf3", "f0f6fc"):
            y = max(y, 0.86)
        r, g, b = colorsys.hls_to_rgb(0.105, min(0.92, y * 0.95), 0.95 if y > 0.06 else 0.4)
        return _hex(r, g, b)
    return _freeze(_recolour(svg, f).replace("rgba(68,147,248,", "rgba(255,176,0,"), name)


THEMES = {"red": to_red, "mono": to_mono, "paper": to_paper, "phosphor": to_phosphor}


# ---------------------------------------------------------------- fonts

class Font:
    def __init__(self, key):
        self.path = os.path.join(HERE, "fonts", FONT_FILES[key])
        tt = TTFont(self.path)
        self.upm = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hmtx = tt["hmtx"].metrics
        self._b64 = None

    def width(self, text, size, ls=0.0):
        units = sum(self.hmtx[self.cmap.get(ord(ch)) or self.cmap[ord("?")]][0] for ch in text)
        return units * size / self.upm + ls * len(text)

    def b64(self):
        if self._b64 is None:
            opts = subset.Options()
            opts.flavor = "woff"
            opts.layout_features = ["kern", "liga"]
            tt = TTFont(self.path)
            sub = subset.Subsetter(opts)
            sub.populate(text=CHARSET)
            sub.subset(tt)
            buf = io.BytesIO()
            tt.flavor = "woff"
            tt.save(buf)
            self._b64 = base64.b64encode(buf.getvalue()).decode()
        return self._b64


FONTS = {k: Font(k) for k in FONT_FILES}


def fnt(fam, weight=400, style="normal"):
    return FONTS[(fam, weight, style)]


def wrap(text, fam, size, maxw, weight=400, ls=0.0):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if fnt(fam, weight).width(trial, size, ls) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def fit(text, fam, size, maxw, weight=400, ls=0.0):
    if fnt(fam, weight).width(text, size, ls) <= maxw:
        return text
    while text and fnt(fam, weight).width(text + "…", size, ls) > maxw:
        text = text[:-1]
    return text.rstrip(" ,.") + "…"


def segments(text):
    return [(part, i % 2 == 1) for i, part in enumerate(text.split("*")) if part]


def image_uri(name, max_w=900, quality=88):
    im = Image.open(os.path.join(HERE, "images", name)).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), im.width / im.height


# ---------------------------------------------------------------- svg writer

class Svg:
    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
        self.parts, self.defs, self.css, self.used = [], [], set(), set()

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, fam="serif", size=16, weight=400, style="normal", fill=C["ink"],
             anchor="start", ls=0.0, upper=False, cls=""):
        self.used.add((fam, weight, style))
        s = s.upper() if upper else s
        a = f'x="{x:.1f}" y="{y:.1f}" class="{fam[0]} {cls}" font-size="{size}" fill="{fill}"'
        a += f' font-weight="{weight}"' if weight != 400 else ""
        a += f' font-style="{style}"' if style != "normal" else ""
        a += f' text-anchor="{anchor}"' if anchor != "start" else ""
        a += f' letter-spacing="{ls}"' if ls else ""
        self.add(f"<text {a}>{escape(s)}</text>")

    def rich(self, x, y, s, size, weight=500, fill=C["ink"], accent=C["accent"]):
        spans = []
        for part, it in segments(s):
            self.used.add(("serif", weight, "italic" if it else "normal"))
            spans.append(f'<tspan font-style="italic" fill="{accent}">{escape(part)}</tspan>' if it else escape(part))
        self.add(f'<text x="{x}" y="{y}" class="s" font-size="{size}" font-weight="{weight}" '
                 f'fill="{fill}" letter-spacing="-0.01em">{"".join(spans)}</text>')

    def panel(self, grid=False, r=12):
        self.add(f'<rect x="0.5" y="0.5" width="{self.w-1}" height="{self.h-1}" rx="{r}" fill="{C["panel"]}" stroke="{C["edge"]}"/>')
        if grid:
            self.defs.append(f'<pattern id="grid" width="16" height="16" patternUnits="userSpaceOnUse">'
                             f'<path d="M16 0H0V16" fill="none" stroke="{C["grid"]}" stroke-width="1"/></pattern>')
            self.add(f'<rect x="1" y="1" width="{self.w-2}" height="{self.h-2}" rx="{r}" fill="url(#grid)"/>')

    def render(self):
        faces = []
        for fam, weight, style in sorted(self.used):
            faces.append(f"@font-face{{font-family:{dict(serif='FSerif', mono='FMono', display='FDisplay')[fam]};font-weight:{weight};"
                         f"font-style:{style};src:url(data:font/woff;base64,{fnt(fam, weight, style).b64()}) format('woff')}}")
        css = "".join(faces) + (
            f".s{{font-family:{FAMILY['serif']};font-optical-sizing:auto;text-rendering:optimizeLegibility}}"
            f".d{{font-family:{FAMILY['display']};text-rendering:optimizeLegibility}}"
            f".m{{font-family:{FAMILY['mono']};font-variant-ligatures:none;font-feature-settings:'liga' 0,'calt' 0}}"
            "*{transform-box:view-box}"
        ) + "".join(sorted(self.css)) + "@media (prefers-reduced-motion:reduce){.a{animation:none!important}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img" '
                f'aria-label="{escape(self.label)}"><title>{escape(self.label)}</title><style>{css}</style>'
                f"<defs>{''.join(self.defs)}</defs>{''.join(self.parts)}</svg>")

    def save(self, name):
        os.makedirs(ASSETS, exist_ok=True)
        path = os.path.join(ASSETS, name)
        out = self.render()
        if THEME in THEMES:
            out = THEMES[THEME](out, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(out)
        print(f"  {os.path.relpath(path, ROOT):<32} {os.path.getsize(path) // 1024:>4} KB")


def typer(s, x, y, prompt, phrases):
    """'$ now building ' then each phrase types itself out, holds, and gives way to the next."""
    size, slot, typing = 14, 3.6, 1.4
    T = slot * len(phrases)
    s.text(x, y, prompt, "mono", size, fill=C["muted"])
    px = x + fnt("mono").width(prompt, size)
    cw = fnt("mono").width("M", size)
    for k, p in enumerate(phrases):
        a, b, t = 100 * k * slot / T, 100 * (k + 1) * slot / T, 100 * (k * slot + typing) / T
        tw = cw * len(p)
        s.css.add(f"@keyframes v{k}{{0%{{opacity:0}}{a:.2f}%{{opacity:1}}{b:.2f}%{{opacity:0}}100%{{opacity:0}}}}"
                  f".v{k}{{opacity:0;animation:v{k} {T}s steps(1,end) infinite}}"
                  f"@keyframes t{k}{{0%{{transform:translateX(0);animation-timing-function:steps(1,end)}}"
                  f"{a:.2f}%{{transform:translateX(0);animation-timing-function:steps({len(p)},end)}}"
                  f"{t:.2f}%{{transform:translateX({tw:.1f}px);animation-timing-function:steps(1,end)}}"
                  f"100%{{transform:translateX({tw:.1f}px)}}}}"
                  f".t{k}{{animation:t{k} {T}s infinite}}")
        s.used.add(("mono", 400, "normal"))
        s.add(f'<g class="a v{k}"><text x="{px:.1f}" y="{y}" class="m" font-size="{size}" fill="{C["accent"]}">{escape(p)}</text>'
              f'<g class="a t{k}"><rect x="{px:.1f}" y="{y-size}" width="{tw+cw*2:.1f}" height="{size+6}" fill="{C["panel"]}"/>'
              f'<rect class="a caret" x="{px+1:.1f}" y="{y-size+2}" width="{cw*0.6:.1f}" height="{size+1}" fill="{C["accent"]}"/></g></g>')
    s.css.add("@keyframes blink{50%{opacity:0}}.caret{animation:blink 1s steps(1) infinite}")
    # reduced motion: show the first phrase, fully typed
    s.css.add(f"@media (prefers-reduced-motion:reduce){{.v0{{opacity:1}}.t0{{transform:translateX({cw*len(phrases[0]):.1f}px)}}}}")


def divider(num, title):
    """A quiet section header: a small mono label and one hairline. Transparent, so it sits on the page."""
    W, H = 1000, 40
    label = f"{num}  ·  {title.upper()}"
    lw = fnt("mono", 500).width(label, 11.5, 1.6)
    s = Svg(W, H, f"{num} · {title}")
    s.used.add(("mono", 500, "normal"))
    s.add(f'<text x="2" y="25" class="m" font-size="11.5" font-weight="500" letter-spacing="1.6" '
          f'fill="{C["muted"]}"><tspan fill="{C["accent"]}">{num}</tspan>  ·  {escape(title.upper())}</text>')
    s.add(f'<line x1="{lw + 22:.1f}" x2="{W}" y1="20.5" y2="20.5" stroke="{C["edge"]}"/>')
    s.save(f"divider-{num}.svg")


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def link_button(l):
    tw = fnt("mono", 500).width(l["label"].upper(), 12, 1.4)
    W, H = int(tw + 64), 44
    s = Svg(W, H, l["label"])
    s.add(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="8" fill="{C["panel"]}" stroke="{C["edge"]}"/>')
    s.add(f'<rect x="20" y="18" width="8" height="8" fill="{C[l["color"]]}"/>')
    s.text(38, 26.5, l["label"], "mono", 12, 500, fill=C["ink"], ls=1.4, upper=True)
    s.save(f"link-{slug(l['label'])}.svg")



# ---------------------------------------------------------------- pixel scenes
# Every scene is pixel art drawn here in code, about things I build: a TVC rocket launch,
# a LiDAR scan, a night skyline, and the Batcave. Pixels are SVG rects (runs merged per row,
# crispEdges), so they stay sharp at any size. Moving parts are separate sprites animated with
# CSS steps(), so they move one pixel at a time like real pixel art.

import numpy as np

BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16

PX = {   # the scene palette: GitHub dark greys, navy night sky, Primer blue, green and orange
    "void": "#0d1117", "night1": "#0f1520", "night2": "#111b2b", "night3": "#132238", "night4": "#162a47",
    "glow": "#1b3358", "hill1": "#111823", "hill2": "#0d131c", "ground": "#0b0f15", "rim": "#1a4a8c",
    "blue": "#4493f8", "blue2": "#1f6feb", "blue3": "#163a6e", "sky": "#79c0ff", "purple": "#a371f7",
    "green": "#3fb950", "green2": "#26a641", "green3": "#196c2e", "green4": "#0e4429",
    "orange": "#f0883e", "orange2": "#bd561d", "yellow": "#d29922", "red": "#f85149",
    "pink": "#79c0ff", "white": "#f0f6fc", "grey": "#9198a1", "grey2": "#484f58", "grey3": "#21262d",
    "steel": "#30363d", "black": "#010409",
}


def mix(a, b, t):
    ca = np.array([int(a[i:i + 2], 16) for i in (1, 3, 5)])
    cb = np.array([int(b[i:i + 2], 16) for i in (1, 3, 5)])
    c = ca * (1 - t) + cb * t
    return "#%02x%02x%02x" % tuple(int(round(v)) for v in c)


class Pix:
    """A grid of colours (or None). Rendered as merged rects at pixel size P."""

    def __init__(self, gw, gh):
        self.gw, self.gh = gw, gh
        self.g = [[None] * gw for _ in range(gh)]

    def set(self, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < self.gw and 0 <= y < self.gh:
            self.g[y][x] = c

    def get(self, x, y):
        return self.g[y][x] if 0 <= x < self.gw and 0 <= y < self.gh else None

    def rect(self, x, y, w, h, c):
        for yy in range(int(y), int(y + h)):
            for xx in range(int(x), int(x + w)):
                self.set(xx, yy, c)

    def sprite(self, x, y, art, cmap):
        for j, row in enumerate(art):
            for i, ch in enumerate(row):
                if ch in cmap:
                    self.set(x + i, y + j, PX.get(cmap[ch], cmap[ch]))

    def sky(self, stops, y0=0, y1=None):
        """Vertical gradient between palette stops, dithered like old games."""
        y1 = self.gh if y1 is None else y1
        n = len(stops) - 1
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0 - 1) * n
            for x in range(self.gw):
                i = min(n, int(t + BAYER[y % 4, x % 4] - 0.5 + 0.5))
                self.set(x, y, PX.get(stops[i], stops[i]))

    def fade(self, l=0.0, r=0.0, t=0.0, b=0.0, seed=1):
        """Dissolve edges into the page: pixels thin out and darken towards the edge."""
        rnd = np.random.default_rng(seed).random((self.gh, self.gw))
        for y in range(self.gh):
            for x in range(self.gw):
                k = 1.0
                if l: k = min(k, (x + 0.5) / (l * self.gw))
                if r: k = min(k, (self.gw - x - 0.5) / (r * self.gw))
                if t: k = min(k, (y + 0.5) / (t * self.gh))
                if b: k = min(k, (self.gh - y - 0.5) / (b * self.gh))
                if k >= 1 or self.g[y][x] is None:
                    continue
                k = max(0.0, k)
                if k < 0.45 * BAYER[y % 4, x % 4] + 0.55 * rnd[y, x]:
                    self.g[y][x] = None
                else:
                    self.g[y][x] = mix(self.g[y][x], C["panel"], (1 - k) * 0.7)

    def svg(self, P, x0=0, y0=0):
        out = []
        for y in range(self.gh):
            x = 0
            row = self.g[y]
            while x < self.gw:
                c = row[x]
                if c is None:
                    x += 1
                    continue
                x1 = x
                while x1 < self.gw and row[x1] == c:
                    x1 += 1
                out.append(f'<rect x="{x0 + x*P:g}" y="{y0 + y*P:g}" width="{(x1-x)*P:g}" height="{P:g}" fill="{c}"/>')
                x = x1
        return "".join(out)


def sprite_svg(art, cmap, P, x0, y0):
    p = Pix(max(len(r) for r in art), len(art))
    p.sprite(0, 0, art, cmap)
    return p.svg(P, x0, y0)


def disc(p, cx, cy, r, colour_at):
    for y in range(int(cy - r - 1), int(cy + r + 2)):
        for x in range(int(cx - r - 1), int(cx + r + 2)):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                c = colour_at(x, y)
                if c:
                    p.set(x, y, c)


def hills(p, base, amp, freq, phase, colour, rim=None):
    for x in range(p.gw):
        top = int(round(base - amp * (0.6 * np.sin(x * freq + phase) + 0.4 * np.sin(x * freq * 2.3 + phase * 1.7))))
        for y in range(max(0, top), p.gh):
            p.set(x, y, colour)
        if rim:
            p.set(x, top, rim)


def stars(s, p, P, x0, y0, n, ymax, seed, twinkle=0.4, xmin=0):
    rnd = np.random.default_rng(seed)
    s.css.add("@keyframes tw{0%,100%{opacity:.15}50%{opacity:1}}.tw{animation:tw 3s steps(4) infinite}")
    out = []
    for _ in range(n):
        x, y = rnd.integers(xmin, p.gw), rnd.integers(0, ymax)
        col = PX["white"] if rnd.random() < 0.7 else PX["pink"]
        if rnd.random() < twinkle:
            out.append(f'<rect class="a tw" style="animation-delay:-{rnd.random()*3:.1f}s;animation-duration:{2+rnd.random()*3:.1f}s" '
                       f'x="{x0+x*P}" y="{y0+y*P}" width="{P}" height="{P}" fill="{col}"/>')
        else:
            p.set(x, y, mix(col, PX["void"], 0.45))
    return "".join(out)


# --- sprites ---------------------------------------------------------------

ROCKET = [
    "...w...",
    "..www..",
    "..www..",
    ".wwwww.",
    ".wwRww.",
    ".wwwww.",
    ".wgwww.",
    ".wwwww.",
    ".wwwww.",
    "RwwwwwR",
    "RRwwwRR",
    "R.sss.R",
]
FLAME = [
    [".rppr.", "..rhr..", "..rpr..", "...r...", "...d..."],
    [".rpppr.", ".rphpr.", "..rpr..", "..rd...", "..d...."],
    [".rpppr.", ".rphpr.", "..rpr..", "...dr..", "....d.."],
]
FLAME_MAP = {"h": "white", "p": "yellow", "r": "orange", "d": "orange2"}
ROCKET_MAP = {"w": "white", "R": "blue", "g": "grey", "s": "grey2"}

BAT = [
    ["b.......b", "bb.....bb", ".bbb.bbb.", "..bbbbb..", "....b...."],
    ["....b....", "..bbbbb..", ".bbbbbbb.", "bb..b..bb", "b.......b"],
]
DRONE = [
    ["ww.....ww", ".g.....g.", ".ggggggg.", "...ggg...", "........."],
    ["-w.....w-", ".g.....g.", ".ggggggg.", "...ggg...", "........."],
]
ROVER = [
    "....RR....",
    ".....g....",
    ".gggggggg.",
    "gggggggggg",
    ".o..o..o..",
]


# --- the name, in a bitmap face like the classic Mac system font (2px stems, square corners) ---

GLYPHS = {
    "L": ["##......"] * 10 + ["########"] * 2,
    "J": ["......##"] * 9 + ["##....##", ".######.", "..####.."],
    "l": ["##"] * 12,
    "e": ["", "", "", "..####..", ".##..##.", "##....##", "##....##", "########", "##......", "##......", ".##...##", "..#####."],
    "k": ["##......"] * 3 + ["##....##", "##...##.", "##..##..", "##.##...", "####....", "##.##...", "##..##..", "##...##.", "##....##"],
    "a": ["", "", "", ".#####.", "##...##", ".....##", ".######", "##...##", "##...##", "##...##", "##..###", ".###.##"],
    "y": ["", "", ""] + ["##....##"] * 7 + ["##...###", ".####.##", "......##", "##...##.", ".#####.."],
    "v": ["", "", ""] + ["##....##"] * 5 + [".##..##.", ".##..##.", "..####..", "...##..."],
    "r": ["", "", "", "##.###.", "####.##", "###....", "##.....", "##.....", "##.....", "##.....", "##.....", "##....."],
    "d": ["......##"] * 3 + [".####.##", "##..####", "##....##", "##....##", "##....##", "##....##", "##....##", "##...###", ".####.##"],
    "h": ["##......"] * 3 + ["##.####.", "####..##", "###...##"] + ["##....##"] * 6,
    "n": ["", "", "", "##.####.", "####..##", "###...##"] + ["##....##"] * 6,
}


def pixel_text(s, x, y_base, text, P, colours, shadow=True):
    """Draws `text` (with *accent* words) from GLYPHS. y_base is the baseline. Returns the width."""
    cx = x
    out_s, out = [], []
    for part, accent in segments(text):
        col, sh = colours[1] if accent else colours[0]
        for ch in part:
            if ch == " ":
                cx += 5 * P
                continue
            g = GLYPHS[ch]
            w = max(len(r) for r in g)
            top = y_base - 12 * P
            for j, row in enumerate(g):
                i = 0
                while i < len(row):
                    if row[i] != "#":
                        i += 1
                        continue
                    k = i
                    while k < len(row) and row[k] == "#":
                        k += 1
                    rx, ry = cx + i * P, top + j * P
                    out.append(f'<rect x="{rx}" y="{ry}" width="{(k-i)*P}" height="{P}" fill="{col}"/>')
                    if shadow:
                        out_s.append(f'<rect x="{rx+P}" y="{ry+P}" width="{(k-i)*P}" height="{P}" fill="{sh}"/>')
                    i = k
            cx += (w + 2) * P
    s.add(f'<g shape-rendering="crispEdges">{"".join(out_s)}{"".join(out)}</g>')
    return cx - x - 2 * P


def pixel_text_width(text, P):
    w = 0
    for ch in text.replace("*", ""):
        w += 5 * P if ch == " " else (max(len(r) for r in GLYPHS[ch]) + 2) * P
    return w - 2 * P


# --- the launch: a blue-hour sky over water, a moon, a launch complex, a rocket that climbs smoothly ---

DUSK = ["#0d1117", "#0e1828", "#102033", "#12283f", "#14304b", "#173957", "#1a4264", "#1e4c72", "#23578a", "#2a64a0"]   # blue hour, GitHub navy to a soft horizon

ROCKET_L = [
    "....w....",
    "...www...",
    "...wwg...",
    "..wwwwg..",
    "..wwwwg..",
    "..wBBBg..",
    "..wwwwg..",
    "..wwBwg..",
    "..wBkBg..",
    "..wwBwg..",
    "..wwwwg..",
    "..wwwwg..",
    "..wwwwg..",
    "..BBBBB..",
    "..wwwwg..",
    "..wwwwg..",
    "..wwwwg..",
    "..wwwwg..",
    ".BwwwwgB.",
    "BBwwwwgBB",
    "BBwwwwgBB",
    "B..sss..B",
    "...sss...",
]
ROCKET_L_MAP = {"w": "#f0f6fc", "g": "#9198a1", "B": "#4493f8", "k": "#0d1117", "s": "#484f58"}
FLAME_L = [
    ["..yoooy..", "..yhhhy..", "...yhy...", "...oyo...", "....o....", "....d...."],
    ["..yoooy..", ".yohhhoy.", "..yohoy..", "...oyo...", "...o.o...", "...d....."],
    ["..yoooy..", "..yhhhy..", "..yohoy..", "...oyo...", "....oo...", ".....d..."],
]
FLAME_L_MAP = {"h": "#fff8e6", "y": "#e3b341", "o": "#f0883e", "d": "#bd561d"}


def launch_scene(s, x0, y0, W, H, P=4):
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    horizon = int(gh * 0.70)          # where the water starts
    shore = horizon + 7                # where the ground starts

    # sky: solid bands with a 2-row ordered dither between them, so the gradient reads clearly
    band = horizon / len(DUSK)
    for y in range(horizon):
        i = min(len(DUSK) - 1, int(y / band))
        frac = y / band - i
        for x in range(gw):
            j = i + 1 if (i + 1 < len(DUSK) and frac > 0.62 and BAYER[y % 4, x % 4] < (frac - 0.62) / 0.38) else i
            p.set(x, y, DUSK[j])

    # a pale full moon, up in the sky, with a few craters
    sx, sy, sr = int(gw * 0.76), int(horizon * 0.40), 10
    craters = {(sx - 3, sy - 2), (sx - 2, sy - 2), (sx - 3, sy - 1), (sx + 3, sy + 3), (sx + 4, sy + 3),
               (sx + 2, sy - 5), (sx - 5, sy + 4), (sx + 6, sy - 1)}

    def moon(x, y):
        if (x, y) in craters:
            return "#a5c8f0"
        t = ((x - sx) + (y - sy)) / (2 * sr) + 0.5      # lit from the top left
        return mix("#f0f6fc", "#bcd6f5", max(0.0, min(1.0, t)))
    # a soft halo: two faint rings that fade outwards
    disc(p, sx, sy, sr + 5, lambda x, y: mix(p.get(x, y) or DUSK[3], "#3a6ea8", 0.16))
    disc(p, sx, sy, sr + 2, lambda x, y: mix(p.get(x, y) or DUSK[3], "#3a6ea8", 0.32))
    disc(p, sx, sy, sr, moon)

    # far mountains, with a lit rim on the sun side
    rnd = np.random.default_rng(6)
    ridge = []
    h_ = horizon - 10
    for x in range(gw):
        h_ += rnd.integers(-1, 2)
        h_ = int(np.clip(h_, horizon - 17, horizon - 4))
        ridge.append(h_)
    ridge = [int(round(np.mean(ridge[max(0, i - 2):i + 3]))) for i in range(gw)]
    for x in range(gw):
        for y in range(ridge[x], horizon):
            p.set(x, y, "#1a2d47")
        p.set(x, ridge[x], "#4a74a8" if x > 0 and ridge[x] <= ridge[x - 1] else "#2c4566")
    # nearer hills on the left, behind the launch site
    for x in range(gw):
        t = 1 - x / (gw * 0.45)
        if t <= 0:
            continue
        top = int(horizon - 2 - 7 * t ** 1.4 + np.sin(x / 5) * 1)
        for y in range(top, horizon):
            p.set(x, y, "#111d2e")
        p.set(x, top, "#203651")

    # water, with the sun's reflection broken into lines
    for y in range(horizon, shore):
        for x in range(gw):
            p.set(x, y, "#0f1b2c" if (y - horizon) % 3 else "#142439")
    refl = []                          # the moon's reflection: tidy lines that shrink with depth
    rows = shore - horizon
    for k, y in enumerate(range(horizon, shore)):
        if k % 2:
            continue
        half = int((sr + 2) * 0.75 * (1 - k / (rows + 1)))
        col = "#f0f6fc" if k < 2 else ("#cae8ff" if k < 5 else "#79c0ff")
        gap = 2 + k // 2
        refl.append((sx - half, y, half - gap, col))
        refl.append((sx + gap, y, half - gap, col))
        if k >= 2:
            refl.append((sx - 1, y, 2, col))

    # ground: dark shore that sinks into the page
    for x in range(gw):
        for y in range(shore, gh):
            p.set(x, y, "#132033" if y < shore + 4 else "#101a29")
        p.set(x, shore, "#22364f")
    # the base breaks into stepped blocks, like contribution squares falling away, not a straight edge
    B = 3                                  # block size, in scene pixels
    brnd = np.random.default_rng(14)
    edge0 = shore + 5
    for bx in range(0, gw, B):
        depth = edge0 + B * int(brnd.choice([0, 1, 1, 2, 2, 3]))
        for y in range(depth, gh):
            for x in range(bx, min(gw, bx + B)):
                p.set(x, y, C["panel"])
        for k in range(1, 3):                # a few loose blocks just under the edge
            if brnd.random() < 0.35 / k:
                yy = depth + (k - 1) * B + (B if brnd.random() < 0.5 else 0)
                for y in range(yy, min(gh, yy + B - 1)):
                    for x in range(bx, min(gw, bx + B - 1)):
                        p.set(x, y, "#16263b" if k == 1 else "#111c2b")

    # launch complex: tower with lattice, gantry arm, pad, hangar, water tower
    tx, pad = 34, shore
    for y in range(pad - 40, pad):
        p.set(tx, y, "#3a4a60"); p.set(tx + 4, y, "#3a4a60")
        if y % 4 == 0:
            p.rect(tx, y, 5, 1, "#3a4a60")
        else:
            p.set(tx + 1 + (y % 4) - 1, y, "#253244")
    p.rect(tx + 5, pad - 33, 7, 1, "#3a4a60")      # gantry arm
    p.rect(tx + 5, pad - 21, 7, 1, "#3a4a60")
    p.rect(tx - 3, pad, 26, 2, "#253244")            # pad
    p.rect(tx + 6, pad - 1, 12, 1, "#3a4a60")
    hx = 62                                           # hangar with lit windows
    p.rect(hx, pad - 9, 16, 9, "#18222f")
    p.rect(hx, pad - 10, 16, 1, "#2a3a50")
    for i in range(hx + 2, hx + 14, 3):
        p.set(i, pad - 6, "#e3b341")
    p.rect(hx + 5, pad - 4, 5, 4, "#111924")
    wx = 18                                           # water tower
    p.rect(wx, pad - 14, 6, 4, "#253244")
    p.set(wx + 1, pad - 10, "#253244"); p.set(wx + 4, pad - 10, "#253244")
    for y in range(pad - 10, pad):
        p.set(wx + 1, y, "#253244"); p.set(wx + 4, y, "#253244")

    star_svg = stars(s, p, P, x0, y0, 42, int(horizon * 0.5), seed=4, twinkle=0.55)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')

    # bright four-point stars
    s.css.add("@keyframes tw{0%,100%{opacity:.15}50%{opacity:1}}.tw{animation:tw 3s steps(4) infinite}")
    for (bx, by) in ((70, 6), (150, 10), (226, 4), (112, 18)):
        s.add(f'<g class="a tw" style="animation-delay:-{bx % 3}s;animation-duration:4s">'
              f'<rect x="{x0+bx*P}" y="{y0+(by-1)*P}" width="{P}" height="{3*P}" fill="#cae8ff"/>'
              f'<rect x="{x0+(bx-1)*P}" y="{y0+by*P}" width="{3*P}" height="{P}" fill="#cae8ff"/></g>')

    # clouds drifting slowly across the glow
    s.css.add("@keyframes cloud{from{transform:translateX(-14px)}to{transform:translateX(14px)}}"
              ".cloud{animation:cloud 24s ease-in-out infinite alternate}")
    for i, (cx_, cy_, ln) in enumerate(((120, int(horizon * 0.55), 46), (175, int(horizon * 0.72), 64), (40, int(horizon * 0.62), 38))):
        c = Pix(ln + 4, 3)
        c.rect(2, 0, ln - 6, 1, "#3d5f8a")
        c.rect(0, 1, ln, 1, "#2c4a6f")
        c.rect(4, 2, ln - 12, 1, "#22395a")
        s.add(f'<g class="a cloud" style="animation-delay:-{i*7}s;animation-duration:{22+i*6}s">{c.svg(P, x0+cx_*P, y0+cy_*P)}</g>')

    # sun glints on the water
    s.css.add("@keyframes glint{0%,100%{opacity:.35}50%{opacity:1}}.glint{animation:glint 2.2s steps(3) infinite}")
    for (rx_, ry_, seg, col) in refl:
        s.add(f'<rect class="a glint" style="animation-delay:-{(rx_*7 % 22)/10:.1f}s" x="{x0+rx_*P}" y="{y0+ry_*P}" '
              f'width="{seg*P}" height="{P}" fill="{col}"/>')

    # lights: tower beacon, pad lamps
    s.css.add("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    s.add(f'<rect class="a blink" x="{x0+(tx+1)*P}" y="{y0+(pad-42)*P}" width="{3*P}" height="{2*P}" fill="#f85149"/>')
    for i, lx in enumerate((tx - 3, tx + 22, hx + 16)):
        s.add(f'<rect class="a blink" style="animation-delay:-{i*0.4:.1f}s" x="{x0+lx*P}" y="{y0+(pad-2)*P}" width="{P}" height="{P}" fill="#e3b341"/>')

    # shooting star now and then
    s.css.add("@keyframes shoot{0%{transform:translate(0,0);opacity:0}2%{opacity:1}9%{transform:translate(-220px,90px);opacity:0}100%{opacity:0}}"
              ".shoot{opacity:0;animation:shoot 12s linear infinite 4s}")
    ssx, ssy = x0 + int(gw * 0.6) * P, y0 + 3 * P
    s.add('<g class="a shoot">' + "".join(
        f'<rect x="{ssx+i*P}" y="{ssy-i*P//2}" width="{P}" height="{P}" fill="{mix("#f0f6fc", DUSK[1], i/6)}"/>' for i in range(6)) + "</g>")

    # the rocket: ignition, smoke, a smooth straight climb that speeds up
    T = 11
    rh = len(ROCKET_L)
    rx = x0 + (tx + 8) * P
    ry = y0 + (pad - rh) * P
    climb = H + rh * P + 60
    s.css.add(
        f"@keyframes lift{{0%,24%{{transform:translateY(0);opacity:1}}78%{{transform:translateY(-{climb}px);opacity:1}}"
        f"78.5%,100%{{transform:translateY(-{climb}px);opacity:0}}}}"
        f".lift{{animation:lift {T}s cubic-bezier(.55,0,.85,.35) infinite}}"
        f"@keyframes ign{{0%,11%{{opacity:0}}12%,78%{{opacity:1}}79%,100%{{opacity:0}}}}.ign{{animation:ign {T}s steps(1) infinite}}"
        "@keyframes fA{0%,32%{opacity:1}33%,100%{opacity:0}}@keyframes fB{0%,32%{opacity:0}33%,65%{opacity:1}66%,100%{opacity:0}}"
        "@keyframes fC{0%,65%{opacity:0}66%,100%{opacity:1}}"
        ".fA{animation:fA .3s steps(1) infinite}.fB{animation:fB .3s steps(1) infinite}.fC{animation:fC .3s steps(1) infinite}"
        f"@keyframes glow{{0%,11%{{opacity:0}}14%,40%{{opacity:.55}}60%,100%{{opacity:0}}}}.glow{{animation:glow {T}s ease-in-out infinite}}"
        f"@keyframes puff{{0%,12%{{opacity:0;transform:scale(.4)}}20%{{opacity:.95}}55%{{opacity:.6;transform:scale(1.25)}}75%,100%{{opacity:0;transform:scale(1.5)}}}}"
        f".puff{{animation:puff {T}s ease-out infinite}}"
        f"@keyframes trail{{0%,27%{{opacity:0}}31%,77%{{opacity:1}}78%,100%{{opacity:0}}}}.trail{{animation:trail {T}s linear infinite}}")
    # pad glow under the engine
    gl = Pix(30, 3)
    gl.rect(4, 0, 22, 1, "#f0883e"); gl.rect(0, 1, 30, 1, "#bd561d"); gl.rect(6, 2, 18, 1, "#7a3412")
    s.add(f'<g class="a glow">{gl.svg(P, rx - 11*P, y0 + (pad - 1)*P)}</g>')
    # smoke clouds billowing out from the pad
    for i, (dx, dy, w_, h_) in enumerate(((-12, -3, 12, 5), (8, -3, 12, 5), (-4, -5, 14, 6))):
        sm = Pix(w_, h_)
        for yy in range(h_):
            inset = abs(yy - h_ // 2)
            sm.rect(inset, yy, w_ - 2 * inset, 1, "#6e7681" if yy < h_ // 2 else "#484f58")
        ox, oy = rx + dx * P, y0 + (pad + dy) * P
        s.add(f'<g class="a puff" style="transform-origin:{ox + w_*P/2:.0f}px {oy + h_*P:.0f}px;animation-delay:{i*0.15:.2f}s">{sm.svg(P, ox, oy)}</g>')
    flames = "".join(f'<g class="a f{k}">{sprite_svg(FLAME_L[i], FLAME_L_MAP, P, rx, ry + rh*P)}</g>' for i, k in enumerate("ABC"))
    trail = "".join(f'<rect x="{rx+(4 + (1 if i % 5 == 2 else 0))*P}" y="{ry+(rh+6+i)*P}" width="{P}" height="{P}" '
                    f'fill="{mix("#8b949e", DUSK[3], i/22)}"/>' for i in range(22))
    s.add(f'<g class="a lift"><g>{sprite_svg(ROCKET_L, ROCKET_L_MAP, P, rx, ry)}'
          f'<g class="a ign">{flames}</g><g class="a trail">{trail}</g></g></g>')
    s.add("</g>")


def lidar_scene(s, x0, y0, W, H, P=5):
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "void", "night1", "night2", "night3"], 0, gh)
    surface = []
    tops = [int(round(gh - 7 - 1.6 * np.sin(x / 9) - np.sin(x / 4.3 + 1))) for x in range(gw)]
    rnd = np.random.default_rng(9)
    for x in range(gw):
        for y in range(tops[x], gh):
            p.set(x, y, PX["ground"])
        surface.append((x, tops[x]))
    for _ in range(9):   # rocks
        rx_, w = rnd.integers(50, gw - 6), rnd.integers(2, 4)
        hgt = rnd.integers(1, 3)
        for i in range(w):
            for j in range(hgt):
                p.set(rx_ + i, tops[rx_ + i] - 1 - j, PX["ground"])
            surface.append((rx_ + i, tops[rx_ + i] - hgt))
    star_svg = stars(s, p, P, x0, y0, 22, gh - 9, seed=12, twinkle=0.3)
    p.fade(l=0.22, r=0.12, t=0.15, b=0.1, seed=3)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    T = 4.0
    s.css.add(f"@keyframes ping{{0%{{opacity:1}}25%{{opacity:.25}}100%{{opacity:.25}}}}.ping{{animation:ping {T}s linear infinite}}"
              f"@keyframes sweep{{from{{transform:translateX(0)}}to{{transform:translateX({W}px)}}}}"
              f".sweep{{animation:sweep {T}s steps({gw}) infinite}}")
    # point cloud: every surface pixel lights up as the scan line passes it
    for (x, y) in surface:
        if x < 34:
            continue
        col = PX["blue"] if (x + y) % 3 else PX["sky"]
        s.add(f'<rect class="a ping" style="animation-delay:{x/gw*T - T:.2f}s" x="{x0+x*P}" y="{y0+(y-1)*P}" '
              f'width="{P}" height="{P}" fill="{col}" opacity=".25"/>')
    beam = "".join(f'<rect x="{x0}" y="{y0+j*P}" width="{P}" height="{P}" fill="{PX["blue"]}" opacity="{0.15+0.6*j/gh:.2f}"/>' for j in range(gh - 4))
    s.add(f'<g class="a sweep">{beam}</g>')
    rx = 40
    s.add(sprite_svg(ROVER, {"R": "red", "g": "grey", "o": "grey2"}, P, x0 + rx * P, y0 + (tops[rx + 4] - len(ROVER)) * P))
    s.add(f'<rect class="a blink" x="{x0+(rx+4)*P}" y="{y0+(tops[rx+4]-len(ROVER))*P}" width="{2*P}" height="{P}" fill="{PX["white"]}"/>')
    s.css.add("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    s.add("</g>")


def skyline_scene(s, x0, y0, W, H, P=5):
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "void", "night1", "night2", "night3", "night4"], 0, gh)
    rnd = np.random.default_rng(21)
    lights, x = [], 0
    while x < gw:
        bw, bh = int(rnd.integers(4, 10)), int(rnd.integers(5, gh - 3))
        col = PX["hill2"] if rnd.random() < 0.5 else "#151b24"
        p.rect(x, gh - bh, bw, bh, col)
        for wy in range(gh - bh + 2, gh - 1, 2):
            for wx in range(x + 1, x + bw - 1, 2):
                r = rnd.random()
                if r < 0.30:
                    c = PX["yellow"] if r < 0.2 else (PX["white"] if r < 0.24 else PX["blue"])
                    if rnd.random() < 0.18:
                        lights.append((wx, wy, c))
                    else:
                        p.set(wx, wy, mix(c, col, 0.25))
        if bh > gh - 8 and bw >= 5:
            p.rect(x + bw // 2, gh - bh - 3, 1, 3, PX["steel"])
            lights.append((x + bw // 2, gh - bh - 4, "antenna"))
        x += bw + int(rnd.integers(0, 2))
    star_svg = stars(s, p, P, x0, y0, 18, 6, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    s.css.add("@keyframes win{0%,100%{opacity:.2}50%{opacity:1}}.win{animation:win 3.4s steps(3) infinite}"
              "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    for (lx, ly, c) in lights:
        if lx < gw * 0.18:
            continue
        if c == "antenna":
            s.add(f'<rect class="a blink" style="animation-delay:-{rnd.random():.2f}s" x="{x0+lx*P}" y="{y0+ly*P}" width="{P}" height="{P}" fill="{PX["red"]}"/>')
        else:
            s.add(f'<rect class="a win" style="animation-delay:-{rnd.random()*3:.1f}s" x="{x0+lx*P}" y="{y0+ly*P}" width="{P}" height="{P}" fill="{c}"/>')
    # a drone crosses the skyline, rotors flickering, red light blinking
    s.css.add(f"@keyframes fly{{from{{transform:translateX(0)}}to{{transform:translateX({W+60}px)}}}}"
              f".fly{{animation:fly 16s steps({(W+60)//P}) infinite}}"
              "@keyframes bob{0%,49%{transform:translateY(0)}50%,100%{transform:translateY(-5px)}}.bob{animation:bob 1.6s steps(1) infinite}"
              "@keyframes rA{0%,49%{opacity:1}50%,100%{opacity:0}}@keyframes rB{0%,49%{opacity:0}50%,100%{opacity:1}}"
              ".rA{animation:rA .2s steps(1) infinite}.rB{animation:rB .2s steps(1) infinite}")
    dx, dy = x0 - 60, y0 + 3 * P
    dmap = {"w": "grey", "-": "grey2", "g": "steel"}
    s.add(f'<g class="a fly"><g class="a bob"><g class="a rA">{sprite_svg(DRONE[0], dmap, P, dx, dy)}</g>'
          f'<g class="a rB">{sprite_svg(DRONE[1], dmap, P, dx, dy)}</g>'
          f'<rect class="a blink" x="{dx+4*P}" y="{dy+4*P}" width="{P}" height="{P}" fill="{PX["green"]}"/></g></g>')
    s.add("</g>")


def batcave_scene(s, x0, y0, W, H, P=5):
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "night1", "night2", "night3", "night4"], 0, gh)
    mx, my, mr = int(gw * 0.42), 15, 11

    def moon(x, y):
        t = ((x - mx) + (y - my)) / (2 * mr) + 0.5
        c = mix(PX["white"], PX["grey"], max(0, min(1, t)))
        if (x, y) in {(mx - 4, my - 2), (mx - 3, my - 2), (mx + 3, my + 4), (mx + 2, my + 5), (mx + 5, my - 4)}:
            c = PX["grey2"]
        return c
    disc(p, mx, my, mr, moon)
    # cliff with a cave mouth on the right
    rnd0 = np.random.default_rng(5)
    for x in range(gw):
        t = (x - gw * 0.58) / (gw * 0.42)
        top = int(gh - 5 - max(0, t) ** 0.55 * (gh - 9) + (rnd0.integers(-1, 2) if t > 0.05 else 0)) if t > 0 else gh - 4
        for y in range(top, gh):
            p.set(x, y, "#161b22" if (x * 7 + y * 3) % 11 else "#1c222b")
        if t > 0:
            p.set(x, top, PX["blue2"])
            p.set(x, top + 1, PX["blue3"])
    cx, cy = int(gw * 0.82), gh - 10
    for y in range(cy - 7, gh - 3):
        for x in range(cx - 9, cx + 10):
            if ((x - cx) / 9.5) ** 2 + ((y - cy) / 7.5) ** 2 <= 1:
                p.set(x, y, PX["black"])
    for rx_ in (cx - 5, cx + 1):           # two server racks inside the cave
        p.rect(rx_, cy - 4, 4, 10, PX["steel"])
        p.rect(rx_ + 1, cy - 3, 2, 8, PX["grey3"])
    p.rect(0, gh - 3, gw, 3, PX["ground"])
    star_svg = stars(s, p, P, x0, y0, 40, gh - 12, seed=8)
    p.fade(l=0.12, r=0.03, t=0.08, b=0.08, seed=9)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    rnd = np.random.default_rng(2)
    s.css.add("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    for k, rx_ in enumerate((cx - 5, cx + 1)):   # rack LEDs, one column per rack
        for j in range(4):
            col = PX["green"] if (j + k) % 3 else PX["white"]
            s.add(f'<rect class="a blink" style="animation-duration:{0.5+rnd.random()*1.5:.1f}s;animation-delay:-{rnd.random():.1f}s" '
                  f'x="{x0+(rx_+1)*P}" y="{y0+(cy-3+j*2)*P}" width="{P}" height="{P}" fill="{col}"/>')
    # bats leave the cave and cross the moon
    s.css.add("@keyframes wA{0%,49%{opacity:1}50%,100%{opacity:0}}@keyframes wB{0%,49%{opacity:0}50%,100%{opacity:1}}"
              ".wA{animation:wA .3s steps(1) infinite}.wB{animation:wB .3s steps(1) infinite}")
    for i in range(4):
        dur = 7 + i * 1.3
        dx_, dy_ = -(gw * 0.8 + i * 6) * P, -(gh * 0.55 - i * 3) * P
        s.css.add(f"@keyframes bat{i}{{0%{{transform:translate(0,0);opacity:0}}6%{{opacity:1}}"
                  f"50%{{transform:translate({dx_*0.5:.0f}px,{dy_*0.8:.0f}px)}}"
                  f"90%{{opacity:1}}100%{{transform:translate({dx_:.0f}px,{dy_:.0f}px);opacity:0}}}}"
                  f".bat{i}{{animation:bat{i} {dur:.1f}s steps({int(dur*8)}) infinite -{i*1.9:.1f}s}}")
        bx, by = x0 + (cx - 4) * P, y0 + (cy - 6) * P
        bmap = {"b": "black"}
        s.add(f'<g class="a bat{i}"><g class="a wA">{sprite_svg(BAT[0], bmap, P, bx, by)}</g>'
              f'<g class="a wB">{sprite_svg(BAT[1], bmap, P, bx, by)}</g></g>')
    s.add("</g>")


def pcb_scene(s, x0, y0, W, H, P=5):
    """A circuit board: an STM32, an IMU and a radio, with signals running along the traces."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, "#0d1117")   # board: near-black with a few faint specks
    rnd = np.random.default_rng(17)
    for _ in range(60):
        p.set(rnd.integers(0, gw), rnd.integers(0, gh), "#131a23")
    trace, pad = "#0e4429", "#196c2e"
    paths = [
        [(0, 4), (40, 4), (44, 8), (70, 8)],
        [(0, 18), (50, 18), (54, 14), (70, 14)],
        [(86, 9), (100, 9), (102, 11), (120, 11)],
        [(86, 13), (110, 13), (114, 17), (156, 17), (162, 11)],
        [(128, 10), (140, 10), (144, 6), (159, 6)],
        [(167, 7), (199, 7)],
        [(128, 13), (176, 13), (180, 17), (199, 17)],
    ]

    def cells(path):
        out = []
        for (ax, ay), (bx, by) in zip(path, path[1:]):
            n = max(abs(bx - ax), abs(by - ay))
            sx, sy = (bx > ax) - (bx < ax), (by > ay) - (by < ay)
            out += [(ax + i * sx, ay + i * sy) for i in range(n)]
        return out + [path[-1]]
    for path in paths:
        for (x, y) in cells(path):
            p.set(x, y, trace)
        for (x, y) in (path[0], path[-1]):
            p.set(x, y, pad)
    for i in range(6, 70, 9):      # vias
        p.set(i, 11, pad)

    def chip(x, y, w, h):
        p.rect(x, y, w, h, "#161b22")
        p.rect(x, y, w, 1, PX["steel"]); p.rect(x, y + h - 1, w, 1, PX["steel"])
        for i in range(x + 1, x + w - 1, 2):
            p.set(i, y - 1, PX["grey2"]); p.set(i, y + h, PX["grey2"])
    chip(70, 5, 16, 12)
    chip(120, 8, 8, 7)
    chip(159, 4, 8, 6)
    p.fade(l=0.25, r=0.06, t=0.12, b=0.12, seed=13)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    for (cx, cy, txt) in ((78, 11.9, "STM32"), (124, 12.6, "IMU"), (163, 7.9, "RF")):
        s.text(x0 + cx * P, y0 + cy * P, txt, "mono", 9 if len(txt) > 3 else 8, 500, fill=C["muted"], ls=1, anchor="middle")
    # signals: each pulse steps along its trace one pixel at a time, with a short fading tail
    for k, path in enumerate(paths):
        cl = cells(path)
        n = len(cl) - 1
        dur = max(1.6, n * 0.045)
        frames = []
        for i, (x, y) in enumerate(cl):
            frames.append(f"{100*i/n:.2f}%{{transform:translate({(x-cl[0][0])*P}px,{(y-cl[0][1])*P}px)}}")
        s.css.add(f"@keyframes sig{k}{{{''.join(frames)}}}"
                  f".sig{k}{{animation:sig{k} {dur:.2f}s steps(1) infinite}}")
        for t, op in ((0, 1), (0.06, 0.5), (0.12, 0.22)):
            s.add(f'<rect class="a sig{k}" style="animation-delay:-{(k*0.37 + t) % dur:.2f}s" '
                  f'x="{x0+cl[0][0]*P}" y="{y0+cl[0][1]*P}" width="{P}" height="{P}" fill="{PX["green"]}" opacity="{op}"/>')
    s.css.add("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    s.add(f'<rect class="a blink" x="{x0+88*P}" y="{y0+4*P}" width="{P}" height="{P}" fill="{PX["green"]}"/>')
    s.add(f'<rect x="{x0+90*P}" y="{y0+4*P}" width="{P}" height="{P}" fill="{PX["white"]}" opacity="0.8"/>')
    s.add("</g>")


def launch_squares(s, x0, y0, W, H, cell=10):
    """The launch, drawn like the avatar: every part is a clean rounded square on a grid."""
    cols, rows = W // cell, H // cell
    sq, rx = cell - 2, 1.6
    g = [[None] * cols for _ in range(rows)]

    def put(c, r, col):
        if 0 <= c < cols and 0 <= r < rows:
            g[r][c] = col

    horizon, shore = 20, 24
    sky = ["#101722", "#111a27", "#121d2c", "#142132", "#152538", "#17293f", "#1a2e46", "#1d344e",
           "#203a56", "#23405e"]
    for r in range(horizon):
        for c in range(cols):
            put(c, r, sky[min(len(sky) - 1, r * len(sky) // horizon)])
    # moon with a soft halo
    mx, my, mr = int(cols * 0.76), 6, 3.6
    for r in range(rows):
        for c in range(cols):
            d = ((c - mx) ** 2 + (r - my) ** 2) ** 0.5
            if d <= mr:
                put(c, r, "#e6edf3" if (c - mx) + (r - my) < 1 else "#c9dcf2")
            elif d <= mr + 1.3 and r < horizon:
                put(c, r, "#27466b")
    put(mx - 1, my - 1, "#b3cbe8"); put(mx + 1, my + 1, "#b3cbe8")
    # mountains
    ridge = [int(round(horizon - 3 - 2.2 * np.sin(c / 7 + 0.5) - 1.3 * np.sin(c / 3.1 + 2))) for c in range(cols)]
    for c in range(cols):
        for r in range(ridge[c], horizon):
            put(c, r, "#1e3452")
        put(c, ridge[c], "#4a74a8")
    # water and shore
    for r in range(horizon, shore):
        for c in range(cols):
            put(c, r, "#0f2036" if r % 2 else "#16304e")
    for r in range(shore, rows):
        for c in range(cols):
            put(c, r, "#0e1520")
    # launch tower and hangar
    tx = 12
    for r in range(8, shore):
        put(tx, r, "#56657c"); put(tx + 1, r, "#3a4a60" if r % 2 else "#56657c")
    put(tx + 2, 11, "#3a4a60"); put(tx + 2, 16, "#3a4a60")
    for c in range(tx - 1, tx + 9):
        put(c, shore - 1, "#2a3646")
    hx = 26
    for r in range(shore - 3, shore):
        for c in range(hx, hx + 7):
            put(c, r, "#2a3646")
    for c in range(hx, hx + 7):
        put(c, shore - 4, "#4a5a72")
    # edges fade into the panel
    for r in range(rows):
        for c in range(cols):
            k = min(1.0, (c + 1) / 6, (cols - c) / 6, (rows - r) / 3)
            if g[r][c] and k < 1:
                g[r][c] = mix(g[r][c], C["panel"], (1 - k) * 0.85)

    out = []
    for r in range(rows):
        for c in range(cols):
            if g[r][c]:
                out.append(f'<rect x="{x0+c*cell+1}" y="{y0+r*cell+1}" width="{sq}" height="{sq}" rx="{rx}" fill="{g[r][c]}"/>')
    s.add(f'<g>{"".join(out)}')

    def square(c, r, col, cls="", style=""):
        a = f' class="a {cls}"' if cls else ""
        st = f' style="{style}"' if style else ""
        return f'<rect{a}{st} x="{x0+c*cell+1}" y="{y0+r*cell+1}" width="{sq}" height="{sq}" rx="{rx}" fill="{col}"/>'

    rnd = np.random.default_rng(5)
    # stars that twinkle
    s.css.add("@keyframes tw{0%,100%{opacity:.2}50%{opacity:1}}.tw{animation:tw 3.2s ease-in-out infinite}")
    stars_ = []
    for _ in range(26):
        c, r = int(rnd.integers(6, cols - 6)), int(rnd.integers(0, 10))
        if ((c - mx) ** 2 + (r - my) ** 2) ** 0.5 < mr + 2:
            continue
        stars_.append(square(c, r, "#cae8ff" if rnd.random() < 0.4 else "#5b7ba3", "tw",
                             f"animation-delay:-{rnd.random()*3.2:.1f}s"))
    s.add("".join(stars_))
    # the moon's reflection shimmering on the water
    s.css.add("@keyframes sh{0%,100%{opacity:.25}50%{opacity:.95}}.sh{animation:sh 2.4s ease-in-out infinite}")
    refl = []
    for i, r in enumerate(range(horizon, shore)):
        for dc in range(-(3 - i), 4 - i):
            if (dc + i) % 2 == 0:
                refl.append(square(mx + dc, r, "#9cc3ee" if i < 2 else "#5b84b5", "sh", f"animation-delay:-{(dc+i)*0.3 % 2.4:.1f}s"))
    s.add("".join(refl))
    # clouds drift one square at a time
    s.css.add(f"@keyframes cl{{from{{transform:translateX(-{cell*3}px)}}to{{transform:translateX({cell*3}px)}}}}"
              f".cl{{animation:cl 18s steps(6) infinite alternate}}")
    for i, (cc, cr, ln) in enumerate(((44, 9, 9), (60, 13, 12), (24, 5, 7))):
        sq_ = "".join(square(cc + k, cr, "#2a4466" if k not in (0, ln - 1) else "#22385a") for k in range(ln))
        s.add(f'<g class="a cl" style="animation-delay:-{i*6}s;animation-duration:{18+i*5}s">{sq_}</g>')
    # lights
    s.css.add("@keyframes bl{0%,49%{opacity:1}50%,100%{opacity:.15}}.bl{animation:bl 1.2s steps(1) infinite}")
    s.add(square(tx, 7, "#f85149", "bl") + square(tx + 1, 7, "#f85149", "bl"))
    s.add("".join(square(hx + 1 + k * 2, shore - 2, "#e3b341") for k in range(3)))

    # the rocket: five squares wide, climbs smoothly, flame flickers, smoke at the pad
    art = ["..w..", ".www.", ".www.", ".wBw.", ".www.", ".BBB.", ".www.", ".www.", "BwwwB", "BwwwB", "B.s.B"]
    cmap = {"w": "#f0f6fc", "B": "#4493f8", "s": "#6e7681"}
    rc, rr = tx + 3, shore - 1 - len(art)
    T = 11
    climb = H + len(art) * cell + 40
    s.css.add(
        f"@keyframes lift{{0%,24%{{transform:translateY(0);opacity:1}}78%{{transform:translateY(-{climb}px);opacity:1}}"
        f"78.5%,100%{{transform:translateY(-{climb}px);opacity:0}}}}"
        f".lift{{animation:lift {T}s cubic-bezier(.55,0,.85,.35) infinite}}"
        f"@keyframes ign{{0%,11%{{opacity:0}}12%,78%{{opacity:1}}79%,100%{{opacity:0}}}}.ign{{animation:ign {T}s steps(1) infinite}}"
        "@keyframes fl1{0%,49%{opacity:1}50%,100%{opacity:.35}}.fl1{animation:fl1 .24s steps(1) infinite}"
        "@keyframes fl2{0%,49%{opacity:.35}50%,100%{opacity:1}}.fl2{animation:fl2 .24s steps(1) infinite}"
        f"@keyframes puff{{0%,12%{{opacity:0}}18%,48%{{opacity:.9}}66%,100%{{opacity:0}}}}.puff{{animation:puff {T}s ease-in-out infinite}}"
        f"@keyframes trail{{0%,27%{{opacity:0}}31%,77%{{opacity:1}}78%,100%{{opacity:0}}}}.trail{{animation:trail {T}s linear infinite}}")
    body = "".join(square(rc + i, rr + j, cmap[ch]) for j, row in enumerate(art) for i, ch in enumerate(row) if ch in cmap)
    flame = (square(rc + 1, rr + len(art), "#e3b341", "fl1") + square(rc + 2, rr + len(art), "#fff1c2", "fl2") +
             square(rc + 3, rr + len(art), "#e3b341", "fl1") + square(rc + 2, rr + len(art) + 1, "#f0883e", "fl1") +
             square(rc + 2, rr + len(art) + 2, "#bd561d", "fl2"))
    trail = "".join(square(rc + 2, rr + len(art) + 3 + k, mix("#6e7681", "#141f2e", k / 10)) for k in range(10))
    s.add(f'<g class="a lift">{body}<g class="a ign">{flame}</g><g class="a trail">{trail}</g></g>')
    puffs = "".join(square(rc + dc, shore - 1 + dr, "#6e7681" if dr == 0 else "#484f58")
                    for dc, dr in ((-2, 0), (-1, 0), (5, 0), (6, 0), (-3, 1), (7, 1), (0, 1), (4, 1)))
    s.add(f'<g class="a puff">{puffs}</g>')
    s.add("</g>")


def stack_scene(s, x0, y0, W, H, P=5):
    """A header for the stack: blocks fall one by one and stack into columns, hold, clear, again."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, "#0d1117")
    for yy in range(1, gh, 4):                 # a faint grid of empty contribution squares behind
        for xx in range(int(gw * 0.26), gw - 1, 4):
            p.rect(xx, yy, 3, 3, "#121821")
    p.rect(int(gw * 0.26), gh - 1, gw - int(gw * 0.26), 1, "#1b2a40")   # the floor
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    rnd = np.random.default_rng(42)
    T = 9.0
    cols = list(range(int(gw * 0.27), gw - 4, 4))
    palette = ["#0e4429", "#006d32", "#26a641", "#39d353", "#1f6feb", "#4493f8"]
    blocks = []
    for c in cols:
        hgt = int(rnd.integers(1, 6))
        for k in range(hgt):
            blocks.append((c, gh - 1 - 4 * (k + 1), k))
    order = rnd.permutation(len(blocks))
    s.css.add(f"@keyframes drop{{0%{{transform:translateY(-{H}px);opacity:0}}1%{{opacity:1}}"
              f"6%{{transform:translateY(0);opacity:1}}82%{{transform:translateY(0);opacity:1}}88%,100%{{transform:translateY(0);opacity:0}}}}"
              f".drop{{opacity:0;animation:drop {T}s cubic-bezier(.5,0,.75,0) infinite both}}"
              "@media (prefers-reduced-motion:reduce){.drop{opacity:1}}")
    out = []
    for rank, idx in enumerate(order):
        c, r, k = blocks[idx]
        col = palette[min(len(palette) - 1, k + int(rnd.integers(0, 3)))]
        d = rank / len(blocks) * 3.6            # blocks land over the first ~3.6 s, in random order
        out.append(f'<rect class="a drop" style="animation-delay:{d:.2f}s" x="{x0+c*P}" y="{y0+r*P}" '
                   f'width="{3*P}" height="{3*P}" rx="2" fill="{col}"/>')
    s.add("".join(out) + "</g>")


def load_icon(slug):
    with open(os.path.join(HERE, "icons", f"{slug}.svg"), encoding="utf-8") as fh:
        return re.search(r'<path d="([^"]+)"', fh.read()).group(1)


def stack(cfg):
    """Just the logos, evenly spaced on the page, each with a small label. They fade in once, then stay."""
    items = cfg["stack"]
    W, H = 1000, 112
    step = W / len(items)
    s = Svg(W, H, "Stack: " + ", ".join(i["label"] for i in items))
    s.css.add("@keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}"
              ".rise{animation:rise .6s cubic-bezier(.2,.7,.2,1) both}")
    size = 40
    for i, it in enumerate(items):
        cx = step * (i + 0.5)
        s.add(f'<g class="a rise" style="animation-delay:{0.15 + i*0.12:.2f}s">'
              f'<path d="{load_icon(it["icon"])}" fill="{it["color"]}" transform="translate({cx - size/2:.1f} 22) scale({size/24:.4f})"/>')
        s.text(cx, 92, it["label"], "display", 13, 500, fill=C["muted"], anchor="middle")
        s.add("</g>")
    s.save("stack.svg")


def terminal_scene(s, x0, y0, W, H, P=5):
    """A shell strip: the tools in the stack, used for real, one command at a time."""
    s.add(f'<rect x="{x0}" y="{y0}" width="{W}" height="{H}" fill="#0d1117"/>')
    for i in range(3):   # window dots, far right
        s.add(f'<circle cx="{x0+W-70+i*16}" cy="{y0+18}" r="4.5" fill="{["#f85149", "#d29922", "#3fb950"][i]}" opacity="0.8"/>')
    s.add(f'<line x1="{x0+220}" x2="{x0+W-24}" y1="{y0+H-18}" y2="{y0+H-18}" stroke="#21262d"/>')
    cmds = ["gcc -O2 -o forgeshell src/*.c", "roslaunch rover bringup.launch",
            "st-flash write firmware.bin 0x8000000", "python3 -m autonav.bench --hz 10", "git push origin main"]
    typer(s, x0 + 220, y0 + H / 2 + 6, "jey@lab:~$ ", cmds)


def scope_scene(s, x0, y0, W, H, P=5):
    """An oscilloscope: a signal sweeping across a green phosphor grid."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, "#0d1117")
    gx0 = int(gw * 0.24)
    for x in range(gx0, gw, 10):
        for y in range(0, gh):
            if y % 2 == 0:
                p.set(x, y, "#0f2a1a")
    for y in range(1, gh, 5):
        for x in range(gx0, gw):
            if x % 2 == 0:
                p.set(x, y, "#0f2a1a")
    mid = gh // 2
    for x in range(gx0, gw):
        p.set(x, mid, "#13361f")
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    L = gw - gx0
    clip = f"scope{x0}"
    s.defs.append(f'<clipPath id="{clip}"><rect x="{x0+gx0*P}" y="{y0}" width="{L*P}" height="{H}"/></clipPath>')
    trace = Pix(2 * L, gh)
    prev = None
    for x in range(2 * L):
        t = 2 * np.pi * x / L
        v = 0.55 * np.sin(3 * t) + 0.25 * np.sin(7 * t + 1) + (0.35 if (x // (L // 6)) % 2 else -0.35) * 0.5
        y = int(round(mid - v * (gh / 2 - 3)))
        lo, hi = (y, y) if prev is None else (min(prev, y), max(prev, y))
        for yy in range(lo, hi + 1):
            trace.set(x, yy, "#39d353")
        prev = y
    s.css.add(f"@keyframes sweep{x0}{{to{{transform:translateX(-{L*P}px)}}}}.sw{x0}{{animation:sweep{x0} 6s linear infinite}}")
    s.defs.append('<filter id="phos" x="-5%" y="-50%" width="110%" height="200%"><feGaussianBlur stdDeviation="2.2"/></filter>')
    tr = trace.svg(P, x0 + gx0 * P, y0)
    s.add(f'<g clip-path="url(#{clip})"><g class="a sw{x0}"><g opacity="0.55" filter="url(#phos)">{tr}</g>{tr}</g></g>')
    s.text(x0 + W - 24, y0 + 22, "CH1  2V/div  1ms", "mono", 10, 500, fill="#26a641", ls=1.2, anchor="end")
    s.add("</g>")


def keys_scene(s, x0, y0, W, H, P=5):
    """A row of keycaps, pressed one after another, as if someone is typing."""
    s.add(f'<rect x="{x0}" y="{y0}" width="{W}" height="{H}" fill="#0d1117"/>')
    keys = list("JEY") + [" "] + list("BUILDS")
    kx0, kw, gap = x0 + 230, 58, 10
    T = 4.4
    s.css.add(f"@keyframes press{{0%,100%{{transform:translateY(0)}}4%{{transform:translateY(4px)}}10%{{transform:translateY(0)}}}}"
              f".press{{animation:press {T}s ease-out infinite}}"
              f"@keyframes lite{{0%,100%{{opacity:0}}4%{{opacity:1}}14%{{opacity:0}}}}.lite{{opacity:0;animation:lite {T}s ease-out infinite}}")
    for i, k in enumerate(keys):
        if k == " ":
            continue
        x = kx0 + i * (kw + gap)
        y = y0 + (H - kw) / 2
        d = i * 0.28
        s.add(f'<rect x="{x}" y="{y+6}" width="{kw}" height="{kw}" rx="8" fill="#010409"/>')
        s.add(f'<g class="a press" style="animation-delay:{d:.2f}s">'
              f'<rect x="{x}" y="{y}" width="{kw}" height="{kw}" rx="8" fill="#21262d" stroke="#30363d"/>'
              f'<rect x="{x+5}" y="{y+4}" width="{kw-10}" height="{kw-14}" rx="6" fill="#2d333b"/>'
              f'<rect class="a lite" style="animation-delay:{d:.2f}s" x="{x+5}" y="{y+4}" width="{kw-10}" height="{kw-14}" rx="6" fill="#1f6feb"/>')
        s.text(x + kw / 2, y + kw / 2 + 3, k, "mono", 16, 500, fill="#e6edf3", anchor="middle")
        s.add("</g>")


def drone_scene(s, x0, y0, W, H, P=5):
    """A drone flies a waypoint mission; each waypoint lights as it passes."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, "#0d1117")
    for y in range(2, gh, 4):
        for x in range(int(gw * 0.24), gw, 4):
            p.set(x, y, "#141b24")
    wps = [(52, 14), (78, 7), (104, 15), (130, 8), (156, 14), (182, 7)]
    for (ax, ay), (bx, by) in zip(wps, wps[1:]):          # dotted path between waypoints
        n = max(abs(bx - ax), abs(by - ay))
        for i in range(0, n, 2):
            p.set(round(ax + (bx - ax) * i / n), round(ay + (by - ay) * i / n), "#1f3a5f")
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    T = 8.0
    seg = [((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 for (ax, ay), (bx, by) in zip(wps, wps[1:])]
    tot = sum(seg)
    stops, acc = [], 0.0
    span = 80.0                                           # the flight takes 80% of the loop
    for i, (wx, wy) in enumerate(wps):
        pct = span * acc / tot
        stops.append(f"{pct:.2f}%{{transform:translate({(wx-wps[0][0])*P}px,{(wy-wps[0][1])*P}px);opacity:1}}")
        if i < len(seg):
            acc += seg[i]
    stops.append(f"{span+6:.0f}%,100%{{transform:translate({(wps[-1][0]-wps[0][0])*P}px,{(wps[-1][1]-wps[0][1])*P}px);opacity:0}}")
    s.css.add(f"@keyframes mission{{{''.join(stops)}}}.mission{{animation:mission {T}s linear infinite}}"
              "@keyframes rA{0%,49%{opacity:1}50%,100%{opacity:0}}@keyframes rB{0%,49%{opacity:0}50%,100%{opacity:1}}"
              ".rA{animation:rA .16s steps(1) infinite}.rB{animation:rB .16s steps(1) infinite}"
              "@keyframes bl{0%,49%{opacity:1}50%,100%{opacity:.15}}.bl{animation:bl 1s steps(1) infinite}")
    acc = 0.0
    for i, (wx, wy) in enumerate(wps):                     # waypoint markers flash when reached
        pct = span * acc / tot
        if i < len(seg):
            acc += seg[i]
        s.css.add(f"@keyframes wp{i}{{0%,{max(0,pct-0.1):.2f}%{{fill:#1f3a5f}}{pct+0.5:.2f}%,{span+6:.0f}%{{fill:#39d353}}{span+8:.0f}%,100%{{fill:#1f3a5f}}}}"
                  f".wp{i}{{animation:wp{i} {T}s steps(1) infinite}}")
        s.add(f'<rect class="a wp{i}" x="{x0+(wx-1)*P}" y="{y0+(wy-1)*P}" width="{3*P}" height="{3*P}" rx="2" fill="#1f3a5f"/>')
    dx, dy = x0 + (wps[0][0] - 4) * P, y0 + (wps[0][1] - 3) * P
    dmap = {"w": "#9198a1", "-": "#484f58", "g": "#56657c"}
    s.add(f'<g class="a mission"><g class="a rA">{sprite_svg(DRONE[0], dmap, P, dx, dy)}</g>'
          f'<g class="a rB">{sprite_svg(DRONE[1], dmap, P, dx, dy)}</g>'
          f'<rect class="a bl" x="{dx+4*P}" y="{dy+4*P}" width="{P}" height="{P}" fill="#3fb950"/></g>')
    s.add("</g>")


def orbit_scene(s, x0, y0, W, H, P=5):
    """After the launch: a satellite glides over a planet's curved horizon; a ground dish pings it."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, "#0d1117")
    pcx, pcy, pr = gw * 0.62, gh + 150, 162
    for y in range(gh):
        for x in range(gw):
            d = ((x - pcx) ** 2 + (y - pcy) ** 2) ** 0.5
            if d <= pr:
                p.set(x, y, "#132a45" if d > pr - 2 else ("#0f2036" if d > pr - 6 else "#0c1828"))
            elif d <= pr + 2:
                p.set(x, y, "#1f6feb" if d <= pr + 1 else "#163a6e")
    rnd = np.random.default_rng(8)
    s.css.add("@keyframes tw{0%,100%{opacity:.2}50%{opacity:1}}.tw{animation:tw 3s steps(4) infinite}")
    st = []
    for _ in range(34):
        x, y = int(rnd.integers(int(gw * 0.24), gw)), int(rnd.integers(0, gh))
        if ((x - pcx) ** 2 + (y - pcy) ** 2) ** 0.5 > pr + 4:
            st.append(f'<rect class="a tw" style="animation-delay:-{rnd.random()*3:.1f}s" x="{x0+x*P}" y="{y0+y*P}" width="{P}" height="{P}" fill="#cae8ff"/>')
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{"".join(st)}')
    # the satellite follows an arc above the horizon
    orb = pr + 9
    T = 12.0
    pts = []
    for k in range(21):
        ang = np.radians(-118 + k * 56 / 20)
        pts.append((pcx + orb * np.cos(ang), pcy + orb * np.sin(ang)))
    sx0, sy0 = pts[0]
    frames = "".join(f"{k*5}%{{transform:translate({(x-sx0)*P:.1f}px,{(y-sy0)*P:.1f}px)}}" for k, (x, y) in enumerate(pts))
    s.css.add(f"@keyframes orbit{{{frames}}}.orbit{{animation:orbit {T}s linear infinite}}")
    sat = ["bb.w.bb", "bbwwwbb", "bb.w.bb"]
    s.add(f'<g class="a orbit">{sprite_svg(sat, {"b": "#4493f8", "w": "#e6edf3"}, P, x0 + (sx0 - 3) * P, y0 + (sy0 - 1) * P)}</g>')
    # a ground dish on the horizon, pinging
    ang = np.radians(-78)
    gx, gy = pcx + pr * np.cos(ang), pcy + pr * np.sin(ang)
    s.add(sprite_svg([".www.", "..w..", ".www."], {"w": "#9198a1"}, P, x0 + (gx - 2) * P, y0 + (gy - 3) * P))
    s.css.add("@keyframes ping{0%{transform:scale(.2);opacity:.9}100%{transform:scale(1.6);opacity:0}}.ping{animation:ping 2.4s ease-out infinite}")
    for i in range(2):
        s.add(f'<circle class="a ping" style="transform-origin:{x0+gx*P:.0f}px {y0+(gy-3)*P:.0f}px;animation-delay:{i*1.2}s" '
              f'cx="{x0+gx*P:.0f}" cy="{y0+(gy-3)*P:.0f}" r="22" fill="none" stroke="#39d353" stroke-width="2"/>')
    s.add("</g>")


def racks_scene(s, x0, y0, W, H, P=5):
    """The Batcave Cloud: server racks with blinking LEDs and bouncing activity bars."""
    s.add(f'<rect x="{x0}" y="{y0}" width="{W}" height="{H}" fill="#0d1117"/>')
    rnd = np.random.default_rng(12)
    s.css.add("@keyframes led{0%,49%{opacity:1}50%,100%{opacity:.15}}.led{animation:led 1s steps(1) infinite}"
              "@keyframes bar{0%,100%{transform:scaleY(.25)}50%{transform:scaleY(1)}}.bar{animation:bar 1.2s ease-in-out infinite}")
    rx0, rw, gap = x0 + 236, 170, 14
    for r in range(4):
        rx = rx0 + r * (rw + gap)
        s.add(f'<rect x="{rx}" y="{y0+10}" width="{rw}" height="{H-20}" rx="6" fill="#161b22" stroke="#30363d"/>')
        for u in range(4):
            uy = y0 + 18 + u * 21
            s.add(f'<rect x="{rx+8}" y="{uy}" width="{rw-16}" height="15" rx="3" fill="#0d1117"/>')
            for k in range(4):
                col = "#3fb950" if rnd.random() < 0.7 else "#4493f8"
                s.add(f'<rect class="a led" style="animation-duration:{0.4+rnd.random()*1.6:.2f}s;animation-delay:-{rnd.random():.2f}s" '
                      f'x="{rx+14+k*9}" y="{uy+5}" width="5" height="5" rx="1" fill="{col}"/>')
            for k in range(8):
                bx = rx + 62 + k * 11
                s.add(f'<rect class="a bar" style="transform-origin:{bx}px {uy+12}px;animation-duration:{0.7+rnd.random()*1.3:.2f}s;'
                      f'animation-delay:-{rnd.random():.2f}s" x="{bx}" y="{uy+3}" width="6" height="9" rx="1" fill="#26a641" opacity=".85"/>')
    s.text(x0 + W - 24, y0 + H - 4, "batcave-cloud · 4 nodes up", "mono", 9.5, 500, fill="#26a641", ls=1, anchor="end")


SKY = ["void", "void", "night1", "night2", "night3", "night4"]   # the skyline strip's sky, shared


def _lights(s, x0, y0, P, lights, rnd):
    s.css.add("@keyframes win{0%,100%{opacity:.2}50%{opacity:1}}.win{animation:win 3.4s steps(3) infinite}"
              "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    for (lx, ly, c, kind) in lights:
        cls = "blink" if kind == "blink" else "win"
        dur = f"animation-duration:{0.5+rnd.random()*1.5:.2f}s;" if kind == "blink" else ""
        s.add(f'<rect class="a {cls}" style="{dur}animation-delay:-{rnd.random()*3:.1f}s" x="{x0+lx*P}" y="{y0+ly*P}" '
              f'width="{P}" height="{P}" fill="{c}"/>')


def orbit2_scene(s, x0, y0, W, H, P=5):
    """Orbit, in the skyline style: the night side of a planet with city lights, a satellite crossing."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    rnd = np.random.default_rng(8)
    pcx, pcy, pr = gw * 0.6, gh + 120, 128
    lights = []
    for y in range(gh):
        for x in range(gw):
            d = ((x - pcx) ** 2 + (y - pcy) ** 2) ** 0.5
            if d <= pr:
                p.set(x, y, "#0e1a2a" if d < pr - 2 else "#163a6e")
                if d < pr - 3 and rnd.random() < 0.05:                 # city lights on the night side
                    if rnd.random() < 0.3:
                        lights.append((x, y, PX["yellow"], "win"))
                    else:
                        p.set(x, y, mix(PX["yellow"], "#0e1a2a", 0.55))
            elif d <= pr + 1.5:
                p.set(x, y, PX["blue2"])                                  # thin atmosphere
            elif d <= pr + 3:
                p.set(x, y, mix(PX["blue3"], p.get(x, y) or PX["void"], 0.4))
    star_svg = stars(s, p, P, x0, y0, 30, gh - 6, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    _lights(s, x0, y0, P, lights, rnd)
    orb, T, pts = pr + 8, 14.0, []
    for k in range(41):
        ang = np.radians(-122 + k * 64 / 40)
        pts.append((pcx + orb * np.cos(ang), pcy + orb * np.sin(ang)))
    sx0, sy0 = pts[0]
    frames = "".join(f"{k*2.5:.1f}%{{transform:translate({round(x-sx0)*P}px,{round(y-sy0)*P}px)}}" for k, (x, y) in enumerate(pts))
    s.css.add(f"@keyframes orbit2{{{frames}}}.orbit2{{animation:orbit2 {T}s steps(1) infinite}}")
    sat = ["bb.w.bb", "bbwwwbb", "bb.w.bb"]
    s.add(f'<g class="a orbit2">{sprite_svg(sat, {"b": "blue", "w": "white"}, P, x0 + round(sx0 - 3) * P, y0 + round(sy0 - 1) * P)}'
          f'<rect class="a blink" x="{x0+round(sx0)*P}" y="{y0+round(sy0-2)*P}" width="{P}" height="{P}" fill="{PX["green"]}"/></g>')
    s.add("</g>")


def cave_racks_scene(s, x0, y0, W, H, P=5):
    """The Batcave Cloud, in the skyline style: racks glowing inside a cave, a bat now and then."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "night1", "night1", "night2", "night2", "night3"], 0, gh)
    rnd = np.random.default_rng(12)
    for x in range(gw):                                   # rocky ceiling with stalactites
        t = int(2 + 1.5 * np.sin(x / 6) + rnd.integers(0, 2))
        if rnd.random() < 0.12:
            t += int(rnd.integers(2, 5))
        for y in range(0, t):
            p.set(x, y, PX["hill2"])
        p.set(x, t, "#1a2433")
    for x in range(gw):                                   # floor
        for y in range(gh - 3, gh):
            p.set(x, y, PX["hill2"])
        p.set(x, gh - 3, "#1a2433")
    lights = []
    rx = int(gw * 0.3)
    while rx < gw - 8:                                    # racks
        rw, rh = 7, gh - 9
        top = gh - 3 - rh
        p.rect(rx, top, rw, rh, "#161b22")
        p.rect(rx, top, rw, 1, PX["steel"])
        for u in range(top + 2, gh - 4, 2):
            p.rect(rx + 1, u, rw - 2, 1, "#0d1117")
            for k in range(rx + 1, rx + rw - 1, 2):
                if rnd.random() < 0.6:
                    c = PX["green"] if rnd.random() < 0.7 else PX["blue"]
                    if rnd.random() < 0.45:
                        lights.append((k, u, c, "blink"))
                    else:
                        p.set(k, u, mix(c, "#0d1117", 0.5))
        rx += rw + int(rnd.integers(3, 6))
    p.fade(l=0.25, r=0.1, t=0.0, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    _lights(s, x0, y0, P, lights, rnd)
    s.css.add(f"@keyframes batfly{{0%{{transform:translate(0,0);opacity:0}}5%{{opacity:1}}45%{{transform:translate({W*0.35:.0f}px,-15px)}}"
              f"90%{{opacity:1}}100%{{transform:translate({W*0.75:.0f}px,5px);opacity:0}}}}"
              ".batfly{animation:batfly 9s steps(60) infinite 2s;opacity:0}"
              "@keyframes wA{0%,49%{opacity:1}50%,100%{opacity:0}}@keyframes wB{0%,49%{opacity:0}50%,100%{opacity:1}}"
              ".wA{animation:wA .3s steps(1) infinite}.wB{animation:wB .3s steps(1) infinite}")
    bx, by = x0 + int(gw * 0.22) * P, y0 + 7 * P
    s.add(f'<g class="a batfly"><g class="a wA">{sprite_svg(BAT[0], {"b": "grey2"}, P, bx, by)}</g>'
          f'<g class="a wB">{sprite_svg(BAT[1], {"b": "grey2"}, P, bx, by)}</g></g>')
    s.add("</g>")


def workbench_scene(s, x0, y0, W, H, P=5):
    """A workbench at night: a monitor with scrolling code, a scope trace, a soldering iron's smoke."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    desk = gh - 4
    for x in range(gw):
        for y in range(desk, gh):
            p.set(x, y, PX["hill2"])
        p.set(x, desk, "#22364f")
    mx, mw, mh = int(gw * 0.42), 30, 13                   # monitor
    p.rect(mx, desk - mh - 3, mw, mh, "#21262d")
    p.rect(mx + 1, desk - mh - 2, mw - 2, mh - 2, "#0a1220")
    p.rect(mx + mw // 2 - 1, desk - 3, 3, 3, "#21262d")
    sx, sw = int(gw * 0.7), 16                            # oscilloscope
    p.rect(sx, desk - 9, sw, 9, "#30363d")
    p.rect(sx + 1, desk - 8, 10, 7, "#0c1f14")
    for k in range(4):
        p.set(sx + 12 + (k % 2) * 2, desk - 7 + (k // 2) * 3, PX["grey2"])
    ix = int(gw * 0.3)                                    # soldering stand
    p.rect(ix, desk - 1, 6, 1, PX["steel"])
    p.rect(ix + 2, desk - 6, 1, 5, PX["grey2"])
    p.rect(ix + 3, desk - 7, 3, 1, PX["grey"])
    lx = int(gw * 0.88)                                   # desk lamp
    p.rect(lx, desk - 1, 5, 1, PX["steel"]); p.rect(lx + 2, desk - 9, 1, 8, PX["steel"])
    p.rect(lx - 2, desk - 10, 6, 2, PX["grey2"])
    star_svg = stars(s, p, P, x0, y0, 14, 5, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    # code lines scrolling up the screen
    clip = "mon"
    s.defs.append(f'<clipPath id="{clip}"><rect x="{x0+(mx+1)*P}" y="{y0+(desk-mh-2)*P}" width="{(mw-2)*P}" height="{(mh-2)*P}"/></clipPath>')
    rnd = np.random.default_rng(3)
    lines = []
    for i in range(2 * (mh - 2)):
        if i % 2:
            continue
        ind = int(rnd.integers(0, 4)) * 2
        ln = int(rnd.integers(4, mw - 6 - ind))
        col = [PX["blue"], PX["green"], PX["grey"], PX["yellow"]][int(rnd.integers(0, 4))]
        lines.append(f'<rect x="{x0+(mx+2+ind)*P}" y="{y0+(desk-mh-1+i)*P}" width="{ln*P}" height="{P}" fill="{col}" opacity=".85"/>')
    s.css.add(f"@keyframes code{{to{{transform:translateY(-{(mh-2)*P}px)}}}}.code{{animation:code 6s steps({mh-2}) infinite}}")
    s.add(f'<g clip-path="url(#{clip})"><g class="a code">{"".join(lines)}</g></g>')
    # scope trace and solder smoke
    tr = Pix(20, 7)
    for i in range(20):
        tr.set(i, int(3 + 2.4 * np.sin(i / 1.6)), PX["green"])
    s.defs.append(f'<clipPath id="scp"><rect x="{x0+(sx+1)*P}" y="{y0+(desk-8)*P}" width="{10*P}" height="{7*P}"/></clipPath>')
    s.css.add(f"@keyframes tr{{to{{transform:translateX(-{10*P}px)}}}}.tr{{animation:tr 1.6s steps(10) infinite}}"
              "@keyframes smoke{0%{transform:translateY(0);opacity:.8}100%{transform:translateY(-30px);opacity:0}}.smoke{animation:smoke 2.6s linear infinite}"
              "@keyframes glow{0%,100%{opacity:.35}50%{opacity:.6}}.glw{animation:glow 3s ease-in-out infinite}")
    s.add(f'<g clip-path="url(#scp)"><g class="a tr">{tr.svg(P, x0+(sx+1)*P, y0+(desk-8)*P)}</g></g>')
    for i in range(3):
        s.add(f'<rect class="a smoke" style="animation-delay:{i*0.85:.2f}s" x="{x0+(ix+5+(i%2))*P}" y="{y0+(desk-9)*P}" width="{P}" height="{P}" fill="{PX["grey"]}"/>')
    s.add(f'<polygon class="a glw" points="{x0+(lx-2)*P},{y0+(desk-8)*P} {x0+(lx+4)*P},{y0+(desk-8)*P} {x0+(lx+9)*P},{y0+desk*P} {x0+(lx-7)*P},{y0+desk*P}" fill="{PX["yellow"]}" opacity=".35"/>')
    s.add("</g>")


def radar_scene(s, x0, y0, W, H, P=5):
    """A tracking dish on a hill sweeps the sky; blips light up as the beam passes."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    hills(p, gh - 4, 3, 0.05, 1.0, PX["hill1"], PX["blue3"])
    hills(p, gh - 1, 2, 0.09, 3.0, PX["hill2"], None)
    dx, dy = int(gw * 0.5), gh - 9                         # dish on a mast
    p.rect(dx, dy, 1, 6, PX["steel"]); p.rect(dx - 2, dy + 5, 5, 1, PX["steel"])
    for i, row in enumerate(["w.....w", ".w...w.", "..www.."]):
        for j, ch in enumerate(row):
            if ch == "w":
                p.set(dx - 3 + j, dy - 3 + i, PX["grey"])
    star_svg = stars(s, p, P, x0, y0, 20, gh - 8, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    cx, cy = x0 + dx * P + 2, y0 + (dy - 2) * P
    T = 5.0
    s.css.add(f"@keyframes sweep2{{0%{{transform:rotate(-80deg)}}50%{{transform:rotate(80deg)}}100%{{transform:rotate(-80deg)}}}}"
              f".sweep2{{animation:sweep2 {T}s ease-in-out infinite}}")
    s.add(f'<g class="a sweep2" style="transform-origin:{cx}px {cy}px">'
          f'<polygon points="{cx},{cy} {cx-28},{cy-220} {cx+28},{cy-220}" fill="{PX["blue"]}" opacity=".16"/>'
          f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy-220}" stroke="{PX["sky"]}" stroke-width="2" opacity=".55"/></g>')
    rnd = np.random.default_rng(4)
    s.css.add("@keyframes blip{0%,100%{opacity:0}8%{opacity:1}30%{opacity:0}}.blip{animation:blip 2.5s linear infinite}")
    for _ in range(7):
        bx, by = int(rnd.integers(int(gw * 0.3), int(gw * 0.9))), int(rnd.integers(1, gh - 10))
        ang = np.degrees(np.arctan2(bx * P + x0 - cx, cy - (by * P + y0)))
        frac = (ang + 80) / 160 * 0.5                    # when the beam (going right) crosses it
        s.add(f'<rect class="a blip" style="animation-delay:{frac*T:.2f}s" x="{x0+bx*P}" y="{y0+by*P}" width="{P}" height="{P}" fill="{PX["green"]}"/>')
    s.add("</g>")


def rover_night_scene(s, x0, y0, W, H, P=5):
    """A rover crossing rough ground at night; its LiDAR sweeps and the terrain lights up behind the beam."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    tops = [int(round(gh - 6 - 1.8 * np.sin(x / 8) - np.sin(x / 3.7 + 1))) for x in range(gw)]
    rnd = np.random.default_rng(9)
    for x in range(gw):
        for y in range(tops[x], gh):
            p.set(x, y, PX["hill2"])
        p.set(x, tops[x], PX["blue3"])
    for _ in range(10):                                    # rocks
        rx_ = int(rnd.integers(int(gw * 0.3), gw - 4))
        p.rect(rx_, tops[rx_] - 1, 2, 1, PX["hill1"])
    star_svg = stars(s, p, P, x0, y0, 22, gh - 9, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    T = 4.0
    s.css.add(f"@keyframes ping2{{0%{{opacity:1}}30%{{opacity:.15}}100%{{opacity:.15}}}}.ping2{{animation:ping2 {T}s linear infinite}}"
              f"@keyframes sweep3{{from{{transform:translateX(0)}}to{{transform:translateX({int(gw*0.7)*P}px)}}}}"
              f".sweep3{{animation:sweep3 {T}s steps({int(gw*0.7)}) infinite}}")
    for x in range(int(gw * 0.3), gw):
        frac = (x - gw * 0.3) / (gw * 0.7)
        s.add(f'<rect class="a ping2" style="animation-delay:{frac*T - T:.2f}s" x="{x0+x*P}" y="{y0+(tops[x]-1)*P}" '
              f'width="{P}" height="{P}" fill="{PX["blue"] if x % 3 else PX["sky"]}" opacity=".15"/>')
    beam = "".join(f'<rect x="{x0+int(gw*0.3)*P}" y="{y0+j*P}" width="{P}" height="{P}" fill="{PX["blue"]}" opacity="{0.1+0.5*j/gh:.2f}"/>'
                   for j in range(3, gh - 4))
    s.add(f'<g class="a sweep3">{beam}</g>')
    rx = int(gw * 0.26)
    s.add(sprite_svg(ROVER, {"R": "blue", "g": "grey", "o": "grey2"}, P, x0 + rx * P, y0 + (tops[rx + 4] - len(ROVER)) * P))
    s.css.add("@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.1}}.blink{animation:blink 1.2s steps(1) infinite}")
    s.add(f'<rect class="a blink" x="{x0+(rx+4)*P}" y="{y0+(tops[rx+4]-len(ROVER))*P}" width="{2*P}" height="{P}" fill="{PX["green"]}"/>')
    s.add("</g>")


def observatory_scene(s, x0, y0, W, H, P=5):
    """An observatory on a ridge at night; its slit glows and a telescope tracks slowly across the sky."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    hills(p, gh - 5, 3, 0.045, 1.4, PX["hill1"], PX["blue3"])
    hills(p, gh - 1, 2, 0.09, 3.5, PX["hill2"], None)
    ox, oy, r = int(gw * 0.62), gh - 9, 7                  # dome
    for y in range(oy - r, oy + 1):
        for x in range(ox - r, ox + r + 1):
            if (x - ox) ** 2 + (y - oy) ** 2 <= r * r:
                p.set(x, y, "#2a3646" if x < ox else "#212b38")
    p.rect(ox - r - 1, oy, 2 * r + 3, 5, "#1b2430")
    p.rect(ox - 1, oy - r, 2, r, "#0b1624")                # the slit
    for k in range(3):
        p.set(ox - r + 2 + k * 5, oy + 2, PX["yellow"])
    star_svg = stars(s, p, P, x0, y0, 34, gh - 10, seed=31, twinkle=0.55, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    s.css.add("@keyframes slit{0%,100%{opacity:.35}50%{opacity:.8}}.slit{animation:slit 4s ease-in-out infinite}"
              "@keyframes track{0%,100%{transform:rotate(-14deg)}50%{transform:rotate(14deg)}}.track{animation:track 12s ease-in-out infinite}")
    s.add(f'<rect class="a slit" x="{x0+(ox-1)*P}" y="{y0+(oy-r)*P}" width="{2*P}" height="{r*P}" fill="{PX["blue"]}" opacity=".5"/>')
    cx, cy = x0 + ox * P, y0 + (oy - 2) * P
    s.add(f'<g class="a track" style="transform-origin:{cx}px {cy}px">'
          f'<rect x="{cx-P/2}" y="{cy-9*P}" width="{P}" height="{7*P}" fill="{PX["grey"]}"/>'
          f'<line x1="{cx}" y1="{cy-9*P}" x2="{cx}" y2="{cy-60*P}" stroke="{PX["sky"]}" stroke-width="1" opacity=".18"/></g>')
    s.add("</g>")


def dishes_scene(s, x0, y0, W, H, P=5):
    """A row of radio dishes on a plain, turning together; a signal pulses down from a satellite overhead."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    ground = gh - 3
    p.rect(0, ground, gw, 3, PX["hill2"]); p.rect(0, ground, gw, 1, PX["blue3"])
    star_svg = stars(s, p, P, x0, y0, 28, gh - 10, seed=31, twinkle=0.5, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    s.css.add("@keyframes turn{0%,100%{transform:rotate(-18deg)}50%{transform:rotate(18deg)}}.turn{animation:turn 9s ease-in-out infinite}"
              "@keyframes pulse{0%{transform:translateY(0);opacity:0}10%{opacity:1}80%{opacity:1}100%{transform:translateY(55px);opacity:0}}"
              ".pulse{animation:pulse 2.2s linear infinite}")
    dish = ["w.......w", ".w.....w.", "..wwwww.."]
    xs = [int(gw * f) for f in (0.34, 0.48, 0.62, 0.76, 0.9)]
    for i, dx in enumerate(xs):
        s.add(f'<rect x="{x0+dx*P}" y="{y0+(ground-5)*P}" width="{P}" height="{5*P}" fill="{PX["steel"]}"/>')
        cx, cy = x0 + dx * P + P / 2, y0 + (ground - 5) * P
        s.add(f'<g class="a turn" style="transform-origin:{cx}px {cy}px;animation-delay:-{i*0.25:.2f}s">'
              f'{sprite_svg(dish, {"w": "grey"}, P, x0 + (dx - 4) * P, y0 + (ground - 8) * P)}</g>')
    sx = x0 + int(gw * 0.62) * P
    s.add(sprite_svg(["bb.w.bb", "bbwwwbb", "bb.w.bb"], {"b": "blue", "w": "white"}, P, sx - 3 * P, y0 + 1 * P))
    for i in range(3):
        s.add(f'<rect class="a pulse" style="animation-delay:{i*0.73:.2f}s" x="{sx}" y="{y0+5*P}" width="{P}" height="{2*P}" fill="{PX["green"]}"/>')
    s.add("</g>")


CALM = ("@keyframes calm{0%,70%,100%{opacity:1}80%,90%{opacity:.25}}.calm{animation:calm 4.5s ease-in-out infinite}")


def _calm_leds(s, x0, y0, P, leds, rnd):
    s.css.add(CALM)
    for (lx, ly, c) in leds:
        s.add(f'<rect class="a calm" style="animation-delay:-{rnd.random()*4.5:.1f}s;animation-duration:{4+rnd.random()*3:.1f}s" '
              f'x="{x0+lx*P}" y="{y0+ly*P}" width="{P}" height="{P}" fill="{c}"/>')


def _rack(p, rx, top, bottom, rnd, leds, blink_share=0.05, rw=7):
    p.rect(rx, top, rw, bottom - top, "#161b22")
    p.rect(rx, top, rw, 1, PX["steel"])
    for u in range(top + 2, bottom - 1, 2):
        p.rect(rx + 1, u, rw - 2, 1, "#0d1117")
        for k in range(rx + 1, rx + rw - 1, 2):
            if rnd.random() < 0.55:
                c = PX["green"] if rnd.random() < 0.75 else PX["blue"]
                if rnd.random() < blink_share:
                    leds.append((k, u, c))
                else:
                    p.set(k, u, mix(c, "#0d1117", 0.45))


def servers_room_scene(s, x0, y0, W, H, P=5):
    """Server racks in a dark room. Still, apart from a few LEDs that blink slowly."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "night1", "night1", "night2", "night2", "night3"], 0, gh)
    floor = gh - 3
    p.rect(0, floor, gw, 3, PX["hill2"]); p.rect(0, floor, gw, 1, "#1a2433")
    rnd, leds = np.random.default_rng(12), []
    rx = int(gw * 0.3)
    while rx < gw - 8:
        _rack(p, rx, 5, floor, rnd, leds)
        rx += 7 + int(rnd.integers(3, 6))
    p.fade(l=0.25, r=0.1, t=0.0, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    _calm_leds(s, x0, y0, P, leds, rnd)
    s.add("</g>")


def datacenter_scene(s, x0, y0, W, H, P=5):
    """A low data centre under the night sky: cooling units on the roof, a few lit windows, one slow beacon."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    ground = gh - 2
    p.rect(0, ground, gw, 2, PX["hill2"])
    bx, bw, bt = int(gw * 0.34), int(gw * 0.56), ground - 9
    p.rect(bx, bt, bw, ground - bt, "#151b24")
    p.rect(bx, bt, bw, 1, "#22364f")
    rnd, leds = np.random.default_rng(5), []
    for k in range(bx + 4, bx + bw - 6, 9):            # rooftop cooling units
        p.rect(k, bt - 2, 6, 2, "#1d2633")
        p.set(k + 1, bt - 2, "#2a3646"); p.set(k + 4, bt - 2, "#2a3646")
    for wy in (bt + 3, bt + 6):                         # a band of windows, mostly dark
        for wx in range(bx + 2, bx + bw - 2, 3):
            if rnd.random() < 0.35:
                r_ = rnd.random()
                c = PX["blue"] if r_ < 0.5 else (PX["green"] if r_ < 0.75 else PX["red"])
                if rnd.random() < 0.06:
                    leds.append((wx, wy, c))
                else:
                    p.set(wx, wy, mix(c, "#151b24", 0.5))
    p.rect(bx + bw - 3, bt - 6, 1, 4, PX["steel"])      # mast
    star_svg = stars(s, p, P, x0, y0, 16, 8, seed=31, twinkle=0.0, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    _calm_leds(s, x0, y0, P, leds + [(bx + bw - 3, bt - 7, PX["red"])], rnd)
    s.add("</g>")


def rack_close_scene(s, x0, y0, W, H, P=5):
    """Close on a single long rack run: faceplates, cable bundle, LEDs mostly steady."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(["void", "night1", "night1", "night2", "night2", "night2"], 0, gh)
    rnd, leds = np.random.default_rng(21), []
    x = int(gw * 0.27)
    while x < gw - 2:                                   # one long rack run, units edge to edge
        _rack(p, x, 1, gh - 1, rnd, leds, blink_share=0.03, rw=12)
        p.rect(x + 11, 1, 1, gh - 2, "#0b0f15")
        x += 12
    for y in range(3, gh - 2, 4):                       # cable bundle along the left edge of the run
        p.set(int(gw * 0.27) - 1, y, PX["blue3"])
    p.fade(l=0.25, r=0.06, t=0.0, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    _calm_leds(s, x0, y0, P, leds, rnd)
    s.add("</g>")


def _planet(p, gw, gh, pcx, pcy, pr, rnd, lights):
    for y in range(gh):
        for x in range(gw):
            d = ((x - pcx) ** 2 + (y - pcy) ** 2) ** 0.5
            if d <= pr:
                p.set(x, y, "#0e1a2a" if d < pr - 2 else "#163a6e")
                if lights is not None and d < pr - 3 and rnd.random() < 0.04:
                    p.set(x, y, mix(PX["yellow"], "#0e1a2a", 0.55))
            elif d <= pr + 1.5:
                p.set(x, y, PX["blue2"])
            elif d <= pr + 3:
                p.set(x, y, mix(PX["blue3"], p.get(x, y) or PX["void"], 0.4))


SAT = ["bb.w.bb", "bbwwwbb", "bb.w.bb"]


def sat_drift_scene(s, x0, y0, W, H, P=5):
    """A satellite drifts very slowly over the curve of a planet; nothing else moves."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    rnd = np.random.default_rng(8)
    _planet(p, gw, gh, gw * 0.6, gh + 120, 128, rnd, lights=True)
    star_svg = stars(s, p, P, x0, y0, 26, gh - 6, seed=31, twinkle=0.0, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    s.css.add(f"@keyframes drift2{{from{{transform:translateX(0)}}to{{transform:translateX({int(gw*0.25)*P}px)}}}}"
              f".drift2{{animation:drift2 40s steps({int(gw*0.25)}) infinite alternate}}")
    sx, sy = x0 + int(gw * 0.42) * P, y0 + 3 * P
    s.add(f'<g class="a drift2">{sprite_svg(SAT, {"b": "blue", "w": "white"}, P, sx, sy)}</g>')
    s.add("</g>")


def sat_hold_scene(s, x0, y0, W, H, P=5):
    """A satellite holds station above the horizon. Only its small light blinks, slowly."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    rnd = np.random.default_rng(3)
    _planet(p, gw, gh, gw * 0.5, gh + 200, 205, rnd, lights=None)
    big = ["bbb..w..bbb", "bbbbwwwbbbb", "bbb..w..bbb"]
    sx, sy = int(gw * 0.64), 4
    p.sprite(sx, sy, big, {"b": "blue", "w": "white"})
    star_svg = stars(s, p, P, x0, y0, 22, gh - 7, seed=31, twinkle=0.0, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    _calm_leds(s, x0, y0, P, [(sx + 5, sy - 1, PX["green"])], rnd)
    s.add("</g>")


def sat_station_scene(s, x0, y0, W, H, P=5):
    """A ground dish on a quiet plain points up at a satellite that crosses the sky very slowly."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.sky(SKY, 0, gh)
    hills(p, gh - 3, 2, 0.05, 1.0, PX["hill2"], PX["blue3"])
    dx, dy = int(gw * 0.36), gh - 9
    p.rect(dx, dy, 1, 6, PX["steel"]); p.rect(dx - 2, dy + 5, 5, 1, PX["steel"])
    p.sprite(dx - 3, dy - 3, ["w.....w", ".w...w.", "..www.."], {"w": "grey"})
    star_svg = stars(s, p, P, x0, y0, 24, gh - 9, seed=31, twinkle=0.0, xmin=int(gw * 0.22))
    p.fade(l=0.25, r=0.1, t=0.2, seed=5)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}{star_svg}')
    s.css.add(f"@keyframes cross{{from{{transform:translateX(0)}}to{{transform:translateX({int(gw*0.4)*P}px)}}}}"
              f".cross{{animation:cross 50s steps({int(gw*0.4)}) infinite alternate}}")
    s.add(f'<g class="a cross">{sprite_svg(SAT, {"b": "blue", "w": "white"}, P, x0 + int(gw * 0.48) * P, y0 + 3 * P)}</g>')
    s.add("</g>")


BOARD = "#0f1a14"          # dark solder-mask green-black, sits close to the page colour
TRACE, PAD = "#1d3b2a", "#2b5a3e"


def _trace(p, pts, col=TRACE):
    cells = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        n = max(abs(bx - ax), abs(by - ay))
        sx, sy = (bx > ax) - (bx < ax), (by > ay) - (by < ay)
        cells += [(ax + i * sx, ay + i * sy) for i in range(n)]
    cells.append(pts[-1])
    for (x, y) in cells:
        p.set(x, y, col)
    return cells


def _slow_pulse(s, x0, y0, P, cells, k, dur, delay):
    n = len(cells) - 1
    frames = "".join(f"{100*i/n:.2f}%{{transform:translate({(x-cells[0][0])*P}px,{(y-cells[0][1])*P}px)}}" for i, (x, y) in enumerate(cells))
    s.css.add(f"@keyframes cp{k}{{{frames}}}.cp{k}{{animation:cp{k} {dur}s steps(1) infinite}}")
    s.add(f'<rect class="a cp{k}" style="animation-delay:{delay}s" x="{x0+cells[0][0]*P}" y="{y0+cells[0][1]*P}" '
          f'width="{P}" height="{P}" fill="{PX["green"]}"/>')


def chip_close_scene(s, x0, y0, W, H, P=5):
    """One big QFP chip, close up, traces fanning out to the edges. One slow signal at a time."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, BOARD)
    cx, cw, ch = int(gw * 0.56), 22, 14
    top = (gh - ch) // 2
    lanes = []
    for i in range(3):                                      # traces left and right of the chip
        y = top + 3 + i * 4
        lanes.append(_trace(p, [(cx - 2, y), (cx - 14 - i * 3, y), (cx - 18 - i * 3, y - 2 + i * 2), (int(gw * 0.26), y - 2 + i * 2)]))
        lanes.append(_trace(p, [(cx + cw + 1, y), (cx + cw + 12 + i * 2, y), (cx + cw + 15 + i * 2, y + 2 - i * 2), (gw - 1, y + 2 - i * 2)]))
    p.rect(cx, top, cw, ch, "#161b22")                     # the package
    p.rect(cx, top, cw, 1, PX["steel"])
    for i in range(cx + 1, cx + cw - 1, 2):                # pins
        p.set(i, top - 1, PX["grey2"]); p.set(i, top + ch, PX["grey2"])
    for j in range(top + 1, top + ch - 1, 2):
        p.set(cx - 1, j, PX["grey2"]); p.set(cx + cw, j, PX["grey2"])
    p.set(cx + 2, top + 2, PX["grey2"])                    # pin-1 dot
    for k in range(8):                                     # decoupling caps
        p.rect(int(gw * 0.36) + k * 13, gh - 3, 2, 1, "#3a4a60")
    p.fade(l=0.25, r=0.06, t=0.1, b=0.1, seed=13)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    s.text(x0 + (cx + cw / 2) * P, y0 + (top + ch / 2 + 1.2) * P, "STM32", "mono", 11, 500, fill=C["muted"], ls=1.5, anchor="middle")
    for k, (lane, d) in enumerate(((lanes[0], 0), (lanes[3], 3.5))):
        _slow_pulse(s, x0, y0, P, lane, k, 7, d)
    s.add("</g>")


def board_top_scene(s, x0, y0, W, H, P=5):
    """A board seen from above: MCU, crystal, caps, a header and one status LED. Almost still."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, BOARD)
    for y in (3, gh - 4):                                  # silkscreen edge lines
        for x in range(int(gw * 0.26), gw - 2, 2):
            p.set(x, y, "#1f2b24")
    mx = int(gw * 0.42)
    p.rect(mx, 6, 14, 10, "#161b22"); p.rect(mx, 6, 14, 1, PX["steel"])
    for i in range(mx + 1, mx + 13, 2):
        p.set(i, 5, PX["grey2"]); p.set(i, 16, PX["grey2"])
    _trace(p, [(mx + 14, 9), (mx + 24, 9), (mx + 27, 6), (mx + 40, 6)])
    _trace(p, [(mx + 14, 13), (mx + 30, 13), (mx + 33, 16), (mx + 58, 16)])
    _trace(p, [(mx - 1, 11), (int(gw * 0.27), 11)])
    xx = mx + 41                                           # crystal
    p.rect(xx, 4, 6, 4, "#2a3646"); p.rect(xx + 1, 5, 4, 2, "#3a4a60")
    for k in range(5):                                     # caps and resistors
        p.rect(mx + 20 + k * 4, 2 if k % 2 else 18, 2, 1, "#5a4630" if k % 2 else "#3a4a60")
    hx = gw - 22                                           # pin header
    for k in range(8):
        p.rect(hx + k * 2, 9, 1, 1, PX["grey"]); p.rect(hx + k * 2, 12, 1, 1, PX["grey"])
    p.rect(hx - 1, 8, 17, 1, "#1f2b24"); p.rect(hx - 1, 13, 17, 1, "#1f2b24")
    p.fade(l=0.25, r=0.05, t=0.1, b=0.1, seed=13)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    s.text(x0 + (mx + 7) * P, y0 + 12.2 * P, "MCU", "mono", 10, 500, fill=C["muted"], ls=1.5, anchor="middle")
    s.css.add(CALM)
    lx = mx + 60
    s.add(f'<rect x="{x0+lx*P}" y="{y0+15*P}" width="{2*P}" height="{2*P}" fill="#1c2a22"/>'
          f'<rect class="a calm" style="animation-duration:5s" x="{x0+lx*P+1}" y="{y0+15*P+1}" width="{2*P-2}" height="{2*P-2}" fill="{PX["green"]}"/>')
    s.add("</g>")


def pcb_calm_scene(s, x0, y0, W, H, P=5):
    """The original circuit board, slowed right down: one signal at a time, a steady LED."""
    gw, gh = W // P, H // P
    p = Pix(gw, gh)
    p.rect(0, 0, gw, gh, BOARD)
    paths = [[(0, 4), (40, 4), (44, 8), (70, 8)], [(0, 18), (50, 18), (54, 14), (70, 14)],
             [(86, 9), (100, 9), (102, 11), (120, 11)], [(86, 13), (110, 13), (114, 17), (156, 17), (162, 11)],
             [(128, 10), (140, 10), (144, 6), (159, 6)], [(167, 7), (199, 7)], [(128, 13), (176, 13), (180, 17), (199, 17)]]
    cl = [_trace(p, pt) for pt in paths]

    def chip(x, y, w, h):
        p.rect(x, y, w, h, "#161b22"); p.rect(x, y, w, 1, PX["steel"])
        for i in range(x + 1, x + w - 1, 2):
            p.set(i, y - 1, PX["grey2"]); p.set(i, y + h, PX["grey2"])
    chip(70, 5, 16, 12); chip(120, 8, 8, 7); chip(159, 4, 8, 6)
    p.fade(l=0.25, r=0.06, t=0.12, b=0.12, seed=13)
    s.add(f'<g shape-rendering="crispEdges">{p.svg(P, x0, y0)}')
    for (cx, cy, txt) in ((78, 11.9, "STM32"), (124, 12.6, "IMU"), (163, 7.9, "RF")):
        s.text(x0 + cx * P, y0 + cy * P, txt, "mono", 9 if len(txt) > 3 else 8, 500, fill=C["muted"], ls=1, anchor="middle")
    for k, (i, d) in enumerate(((3, 0), (6, 4))):
        _slow_pulse(s, x0, y0, P, cl[i], 10 + k, 8, d)
    s.add("</g>")


SCENES = {"launch": launch_scene, "lidar": lidar_scene, "skyline": skyline_scene, "batcave": batcave_scene, "pcb": pcb_scene, "launch_squares": launch_squares, "stack": stack_scene, "terminal": terminal_scene, "scope": scope_scene, "keys": keys_scene, "drone": drone_scene, "orbit": orbit_scene, "racks": racks_scene, "orbit2": orbit2_scene, "cave_racks": cave_racks_scene, "workbench": workbench_scene, "radar": radar_scene, "rover_night": rover_night_scene, "observatory": observatory_scene, "dishes": dishes_scene, "servers_room": servers_room_scene, "datacenter": datacenter_scene, "rack_close": rack_close_scene, "sat_drift": sat_drift_scene, "sat_hold": sat_hold_scene, "sat_station": sat_station_scene, "chip_close": chip_close_scene, "board_top": board_top_scene, "pcb_calm": pcb_calm_scene}


import numpy as np

# ---------------------------------------------------------------- ascii avatar scanner

RAMP = " .,:;-=+*#%@"


def ascii_scanner(s, cfg, x, y, cols=48, rows=18):
    av = cfg["avatar"]
    im = Image.open(os.path.join(HERE, "images", av["image"])).convert("L").crop(tuple(av["crop"]))
    im = im.resize((cols, rows), Image.BOX)
    g = (np.asarray(im) / 255.0) ** 0.8
    size, cw, lh = 10, 6.0, 10
    bw, bh = cols * cw + 24, rows * lh + 60
    s.add(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="8" fill="{C["panel"]}" fill-opacity="0.96" stroke="{C["edge"]}"/>')
    for (cx, cy, dx, dy) in [(x, y, 1, 1), (x + bw, y, -1, 1), (x, y + bh, 1, -1), (x + bw, y + bh, -1, -1)]:
        s.add(f'<path d="M{cx+dx*4} {cy+dy*18} V{cy+dy*4} H{cx+dx*18}" fill="none" stroke="{C["accent"]}" stroke-width="1.6"/>')
    s.text(x + 16, y + 22, av.get("label", "Scan_01 · avatar"), "mono", 10, 500, fill=C["muted"], ls=1.4, upper=True)
    s.text(x + bw - 16, y + 22, "Live", "mono", 10, 500, fill=C["accent"], ls=1.4, anchor="end", upper=True)
    s.add(f'<circle class="a rec" cx="{x+bw-52}" cy="{y+18.5}" r="3" fill="{C["accent"]}"/>')
    ax, ay = x + 12, y + 34
    colors = [(0.62, C["ink"]), (0.38, "#79c0ff"), (0.0, "#1f6feb")]
    s.used.add(("mono", 400, "normal"))
    glitch_rows = {int(rows * 0.3): 0, int(rows * 0.5): 1, int(rows * 0.7): 2}
    lines = []
    for r in range(rows):
        spans, cur, run = [], None, ""
        for c in range(cols):
            v = g[r, c]
            ch = RAMP[min(len(RAMP) - 1, int(v * len(RAMP)))]
            col = next(cc for th, cc in colors if v >= th)
            if col != cur and run:
                spans.append(f'<tspan fill="{cur}">{escape(run)}</tspan>')
                run = ""
            cur = col
            run += ch
        spans.append(f'<tspan fill="{cur}">{escape(run)}</tspan>')
        t = (f'<text x="{ax}" y="{ay + (r+1)*lh - 2}" class="m" font-size="{size}" xml:space="preserve" '
             f'style="white-space:pre">{"".join(spans)}</text>')
        if r in glitch_rows:
            t = f'<g class="a gl{glitch_rows[r]}">{t}</g>'
        lines.append(t)
    s.defs.append(f'<clipPath id="reveal"><rect class="a rv" x="{ax-6}" y="{ay}" width="{cols*cw+12}" height="{rows*lh}" '
                  f'style="transform-origin:{ax}px {ay}px"/></clipPath>')
    s.defs.append('<filter id="glow" x="-10%" y="-200%" width="120%" height="500%"><feGaussianBlur stdDeviation="2.5"/></filter>')
    s.add(f'<g clip-path="url(#reveal)"><g class="a flick">{"".join(lines)}</g></g>')
    span = rows * lh
    s.add(f'<g class="a scan" style="--h:{span}px">'
          f'<rect x="{ax-4}" y="{ay-10}" width="{cols*cw+8}" height="12" fill="{C["accent"]}" opacity="0.10"/>'
          f'<rect x="{ax-4}" y="{ay}" width="{cols*cw+8}" height="2" fill="{C["accent"]}" opacity="0.9" filter="url(#glow)"/>'
          f'<rect x="{ax-4}" y="{ay}" width="{cols*cw+8}" height="1" fill="#cae8ff"/></g>')
    s.text(x + 16, y + bh - 12, f"{cols} × {rows}  ·  {cfg['username']}", "mono", 10, fill=C["faint"], ls=1.2, upper=True)
    s.css.add(f"@keyframes rv{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}"
              f".rv{{animation:rv 1.8s steps({rows}) both}}"
              f"@keyframes scan{{0%{{transform:translateY(0);opacity:1}}55%{{transform:translateY(var(--h));opacity:1}}"
              f"56%,100%{{transform:translateY(var(--h));opacity:0}}}}"
              f".scan{{animation:scan 4.2s linear infinite}}"
              "@keyframes flick{0%,90%,94%,100%{opacity:1}91%{opacity:.55}92%{opacity:.9}93%{opacity:.7}}"
              ".flick{animation:flick 5.3s linear infinite}"
              "@keyframes gl{0%,92%,100%{transform:translateX(0)}93%{transform:translateX(7px)}95%{transform:translateX(-4px)}96%{transform:translateX(0)}}"
              ".gl0{animation:gl 5.1s steps(1) infinite}.gl1{animation:gl 6.7s steps(1) infinite -2s}.gl2{animation:gl 7.9s steps(1) infinite -4s}"
              "@keyframes rec{50%{opacity:.2}}.rec{animation:rec 1.4s steps(1) infinite}")
    return bw, bh


# ---------------------------------------------------------------- hero, strips, projects

# ---------------------------------------------------------------- contribution-square avatar and name
# Both are made of GitHub contribution squares (rounded 2px, the five contribution greens).
# The avatar builds square by square, holds, clears and builds again. The name starts as a random
# contribution graph, then the right squares light up and spell it.

SQ_EMPTY = "#161b22"
SQ_GREENS = ["#0e4429", "#006d32", "#26a641", "#39d353"]

BLOCK = {   # 5x7 block letters
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
}


def square_avatar(s, cfg, x, y, n=40, cell=6.4):
    av = cfg["avatar"]
    im = Image.open(os.path.join(HERE, "images", av["image"])).convert("L").crop(tuple(av["square_crop"]))
    g = np.asarray(im.resize((n, n), Image.BOX)) / 255.0
    g = np.clip(g / max(1e-6, g.max()), 0, 1) ** 0.7          # stretch so the brightest part is full green
    rnd = np.random.default_rng(23)
    T = 9.0
    sq = cell - 1.2
    s.css.add(f"@keyframes avb{{0%{{opacity:0}}4%{{opacity:1}}78%{{opacity:1}}84%,100%{{opacity:0}}}}"
              f".avb{{opacity:0;animation:avb {T}s steps(2) infinite}}"
              "@media (prefers-reduced-motion:reduce){.avb{opacity:1}}")
    base, lit = [], []
    for r in range(n):
        for c in range(n):
            px, py = x + c * cell, y + r * cell
            base.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{sq:.1f}" height="{sq:.1f}" rx="1.2" fill="{SQ_EMPTY}"/>')
            v = g[r, c]
            if v < 0.16:
                continue
            lvl = min(3, int((v - 0.16) / 0.84 * 4.4))
            d = rnd.random() * 2.2 + (r / n) * 0.6      # builds roughly top to bottom, a little random
            lit.append(f'<rect class="a avb" style="animation-delay:{d:.2f}s" x="{px:.1f}" y="{py:.1f}" '
                       f'width="{sq:.1f}" height="{sq:.1f}" rx="1.2" fill="{SQ_GREENS[lvl]}"/>')
    # fire: flames made of the same squares rise from the top edge of the emblem, flickering slowly
    tops = {}
    for c in range(n):
        rows_ = [r for r in range(n) if g[r, c] >= 0.16]
        if rows_:
            tops[c] = min(rows_)
    fire_cols = ["#fff1c2", "#e3b341", "#f0883e", "#bd561d"]
    s.css.add("@keyframes fire{0%,100%{opacity:1}40%{opacity:.35}60%{opacity:.9}}.fire{animation:fire 1.6s ease-in-out infinite}")
    flames = []
    for c, top in tops.items():
        if rnd.random() < 0.25:
            continue
        h = int(rnd.integers(1, 5))
        for k in range(1, h + 1):
            r = top - k
            if r < 0:
                break
            col = fire_cols[min(3, k - 1 + (1 if rnd.random() < 0.3 else 0))]
            px, py = x + c * cell, y + r * cell
            flames.append(f'<rect class="a fire" style="animation-delay:-{rnd.random()*1.6:.2f}s;animation-duration:{1.2+rnd.random()*1.2:.2f}s" '
                          f'x="{px:.1f}" y="{py:.1f}" width="{sq:.1f}" height="{sq:.1f}" rx="1.2" fill="{col}"/>')
    s.add(f'<g>{"".join(base)}{"".join(lit)}{"".join(flames)}</g>')
    return n * cell


def square_name(s, text, x, y, cols, rows=9, cell=22):
    T = 8.0
    sq = cell - 4
    rnd = np.random.default_rng(31)
    on = set()
    cx = max(1, (cols - (6 * len(text) - 1)) // 2)     # centred in the grid
    for ch in text:
        for j, row in enumerate(BLOCK[ch]):
            for i, b in enumerate(row):
                if b == "#":
                    on.add((cx + i, 1 + j))
        cx += 6
    s.css.add(f"@keyframes nrnd{{0%{{opacity:0}}6%,30%{{opacity:1}}40%,100%{{opacity:0}}}}"
              f".nrnd{{opacity:0;animation:nrnd {T}s ease-in-out infinite}}"
              f"@keyframes nlit{{0%,30%{{opacity:0}}36%,86%{{opacity:1}}92%,100%{{opacity:0}}}}"
              f".nlit{{opacity:0;animation:nlit {T}s ease-in-out infinite}}"
              "@media (prefers-reduced-motion:reduce){.nlit{opacity:1}.nrnd{opacity:0}}")
    base, noise, lit = [], [], []
    for r in range(rows):
        for c in range(cols):
            px, py = x + c * cell, y + r * cell
            base.append(f'<rect x="{px}" y="{py}" width="{sq}" height="{sq}" rx="2" fill="{SQ_EMPTY}"/>')
            if rnd.random() < 0.55:          # a random contribution graph to start from
                lvl = rnd.choice([0, 0, 0, 1, 1, 2, 3])
                noise.append(f'<rect class="a nrnd" style="animation-delay:{rnd.random()*0.5:.2f}s" x="{px}" y="{py}" '
                             f'width="{sq}" height="{sq}" rx="2" fill="{SQ_GREENS[lvl]}"/>')
            if (c, r) in on:                 # then the name lights up, left to right
                col = SQ_GREENS[3] if rnd.random() < 0.8 else SQ_GREENS[2]
                lit.append(f'<rect class="a nlit" style="animation-delay:{c*0.04:.2f}s" x="{px}" y="{py}" '
                           f'width="{sq}" height="{sq}" rx="2" fill="{col}"/>')
    s.add(f'<g>{"".join(base)}{"".join(noise)}{"".join(lit)}</g>')
    return rows * cell


def hero(cfg):
    h = cfg["hero"]
    W, H = 1000, 590
    s = Svg(W, H, f'{cfg["name"]}. ' + " ".join(h["typing"]))
    s.panel()
    s.defs.append(f'<clipPath id="panel"><rect x="1" y="1" width="{W-2}" height="290" rx="12"/></clipPath>')
    s.add('<g clip-path="url(#panel)">')   # the banner stays inside its own frame
    SCENES[h["scene"]](s, 0, 0, W, 290)
    s.add("</g>")
    # one row under the banner: the avatar in contribution squares, and the name beside it
    y0 = 310
    side = square_avatar(s, cfg, 40, y0)
    x = 40 + side + 36
    # the name, in Space Grotesk Bold
    size = 58
    while fnt("display", 700).width(h["name_line"].replace("*", ""), size, -0.02 * size) > W - x - 40:
        size -= 1
    spans = "".join(f'<tspan fill="{C["accent"] if it else C["ink"]}">{escape(t)}</tspan>' for t, it in segments(h["name_line"]))
    s.used.add(("display", 700, "normal"))
    s.add(f'<text x="{x}" y="{y0 + 122}" class="d" font-size="{size}" font-weight="700" letter-spacing="{-0.02*size:.2f}">{spans}</text>')
    s.add(f'<line x1="{x}" x2="{W-40}" y1="{y0 + 154}" y2="{y0 + 154}" stroke="{C["edge"]}"/>')
    typer(s, x, y0 + 200, h["prompt"], h["typing"])
    s.text(x, y0 + side - 4, h["meta"], "display", 13, fill=C["muted"])
    s.save("hero.svg")


def strip(name, title, spec, H=110):
    """A section header: a pixel scene, with the section's name set plainly over its dark left edge."""
    W = 1000
    s = Svg(W, H, title)
    SCENES[spec](s, 0, 0, W, H)
    s.text(4, H / 2 + 8, title, "display", 24, 700, fill=C["ink"], ls=-0.4)
    s.save(name)


def project_card(cfg, p, i):
    W, H = 490, 176
    s = Svg(W, H, f'{p["name"]}: {p["blurb"]}')
    s.add(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="{C["panel"]}" stroke="{C["edge"]}"/>')
    # a short red segment runs along the top edge now and then
    s.css.add("@keyframes run{0%{transform:translateX(0);opacity:0}8%{opacity:1}40%{transform:translateX(var(--d));opacity:1}"
              "46%,100%{transform:translateX(var(--d));opacity:0}}.run{animation:run 6s cubic-bezier(.45,0,.55,1) infinite}"
              "@keyframes nudge{0%,70%,100%{transform:translateX(0)}80%{transform:translateX(5px)}}"
              ".nudge{animation:nudge 4s ease-in-out infinite}")
    s.add(f'<rect class="a run" style="--d:{W-100}px;animation-delay:-{i*2.5}s" x="20" y="0" width="60" height="2" fill="{C["accent"]}"/>')
    s.text(24, 38, f"{i:02d}", "mono", 11.5, 500, fill=C["accent"], ls=1.2)
    x = W - 24
    for tag, col in reversed(p["tags"]):
        cw = fnt("mono", 500).width(tag.upper(), 10, 1) + 20
        x -= cw
        s.add(f'<rect x="{x:.1f}" y="22" width="{cw:.1f}" height="22" rx="11" fill="none" stroke="{C[col]}" stroke-opacity="0.65"/>')
        s.text(x + 10, 37, tag, "mono", 10, 500, fill=C[col], ls=1, upper=True)
        x -= 6
    s.text(24, 82, p["name"], "serif", 28, 500, fill=C["ink"], ls=-0.3)
    y = 110
    for line in wrap(p["blurb"], "serif", 15.5, W - 48)[:2]:
        s.text(24, y, line, "serif", 15.5, fill=C["ink2"])
        y += 23
    s.add(f'<line x1="24" x2="{W-24}" y1="{H-40}" y2="{H-40}" stroke="{C["edge"]}"/>')
    s.text(24, H - 16, fit(f'{cfg["username"]}/{p["repo"]}', "mono", 10.5, W - 150, ls=0.4), "mono", 10.5, fill=C["faint"], ls=0.4)
    s.used.add(("mono", 500, "normal"))
    s.add(f'<text class="m a nudge" style="animation-delay:-{i*0.7}s" x="{W-24}" y="{H-16}" font-size="11" font-weight="500" '
          f'letter-spacing="1.3" fill="{C["accent"]}" text-anchor="end">OPEN →</text>')
    s.save(f"project-{i}.svg")


def more_row(cfg):
    m = cfg["more"]
    W, H = 1000, 60
    s = Svg(W, H, "More projects: " + ", ".join(m["items"]))
    s.add(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="none" stroke="{C["edge"]}" stroke-dasharray="4 4"/>')
    s.text(24, 34.5, "Also", "mono", 10.5, 500, fill=C["muted"], ls=1.6, upper=True)
    x = 76
    for it in m["items"]:
        cw = fnt("mono").width(it, 11.5) + 22
        s.add(f'<rect x="{x:.1f}" y="18" width="{cw:.1f}" height="24" rx="12" fill="{C["card"]}" stroke="{C["edge"]}"/>')
        s.text(x + 11, 34, it, "mono", 11.5, fill=C["ink2"])
        x += cw + 8
    s.css.add("@keyframes nudge{0%,70%,100%{transform:translateX(0)}80%{transform:translateX(5px)}}"
              ".nudge{animation:nudge 4s ease-in-out infinite}")
    s.used.add(("mono", 500, "normal"))
    s.add(f'<text class="m a nudge" x="{W-24}" y="34.5" font-size="11" font-weight="500" letter-spacing="1.3" '
          f'fill="{C["accent"]}" text-anchor="end">ALL REPOSITORIES →</text>')
    s.save("project-more.svg")


# ---------------------------------------------------------------- commit city

def fetch_calendar(login):
    req = urllib.request.Request(f"https://github.com/users/{login}/contributions",
                                 headers={"User-Agent": "profile-readme-builder"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    counts = {}
    for m in re.finditer(r'<tool-tip[^>]*for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)</tool-tip>', html):
        n = re.match(r"(\d+)", m.group(2))
        counts[m.group(1)] = int(n.group(1)) if n else 0
    days = []
    for m in re.finditer(r'data-date="([\d-]+)"\s+id="(contribution-day-component-(\d+)-(\d+))"\s+data-level="(\d)"', html):
        date, cid, dow, wk, lvl = m.groups()
        days.append({"date": date, "dow": int(dow), "week": int(wk), "level": int(lvl), "count": counts.get(cid, 0)})
    if not days:
        raise SystemExit("Could not read the contribution calendar.")
    return days


CITY = ["#0e4429", "#006d32", "#26a641", "#39d353", "#aff5b4"]


def shade(hexc, f):
    c = np.array([int(hexc[i:i + 2], 16) for i in (1, 3, 5)]) * f
    return "#%02x%02x%02x" % tuple(int(min(255, v)) for v in c)


def city(cfg, days):
    U, V = np.array([15.0, 5.0]), np.array([-14.0, 7.0])
    weeks = max(d["week"] for d in days) + 1
    peak = max(1, max(d["count"] for d in days))
    total = sum(d["count"] for d in days)
    best = max(days, key=lambda d: d["count"])
    maxh, W = 120, 1000
    ox = (W - (weeks * U[0] - 7 * V[0])) / 2 - 7 * V[0]
    oy = 40 + maxh
    H = int(oy + weeks * U[1] + 7 * V[1] + 60)
    s = Svg(W, H, f"Commit city: {total} contributions in the last year, one building per day.")
    s.panel()
    s.text(36, 52, f"{total:,} contributions in the last year, one building per day.", "display", 15, 500, fill=C["ink2"])
    for i, col in enumerate(CITY):
        s.add(f'<rect x="{W-36-(5-i)*16}" y="42" width="10" height="10" rx="2" fill="{col}"/>')
    O = np.array([ox, oy])
    pts = lambda arr: " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in arr)
    rnd = np.random.default_rng(3)
    s.css.add("@keyframes rise{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
              ".rise{animation:rise .7s cubic-bezier(.2,.7,.2,1) both}"
              "@keyframes win{0%,100%{opacity:.15}50%{opacity:.95}}.win{animation:win 3s ease-in-out infinite}"
              "@keyframes glint{0%,100%{opacity:0}5%{opacity:.5}14%{opacity:0}}.glint{opacity:0;animation:glint 7s linear infinite}"
              "@keyframes drive{from{transform:translate(0,0)}to{transform:translate(var(--dx),var(--dy))}}"
              ".car{animation:drive linear infinite}")
    tiles = []
    for d in days:
        P = O + d["week"] * U + d["dow"] * V
        g = 0.12
        tiles.append((d, P + g * U + g * V, P + (1 - g) * U + g * V, P + (1 - g) * (U + V), P + g * U + (1 - g) * V))
    # ground first, then traffic in the streets, then buildings back to front
    for d, a, b, c, e in tiles:
        s.add(f'<polygon points="{pts([a, b, c, e])}" fill="#161b22"/>')
    s.defs.append('<filter id="hl" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="1.6"/></filter>')
    span = weeks * U
    for street in (1, 3, 5, 7):
        for j in range(2):
            P0 = O + street * V - U
            dur = 11 + rnd.random() * 8
            col = "#f0f6fc" if (street + j) % 2 else C["accent"]
            s.add(f'<g class="a car" style="--dx:{span[0]+2*U[0]:.0f}px;--dy:{span[1]+2*U[1]:.0f}px;'
                  f'animation-duration:{dur:.1f}s;animation-delay:-{rnd.random()*dur:.1f}s">'
                  f'<circle cx="{P0[0]:.1f}" cy="{P0[1]:.1f}" r="3.2" fill="{col}" opacity="0.6" filter="url(#hl)"/>'
                  f'<circle cx="{P0[0]:.1f}" cy="{P0[1]:.1f}" r="1.4" fill="#fff4e0"/></g>')
    for d, a, b, c, e in sorted(tiles, key=lambda t: (t[0]["week"] + t[0]["dow"], t[0]["week"])):
        if d["count"] == 0:
            continue
        h = 6 + (maxh - 6) * (d["count"] / peak) ** 0.65
        col = CITY[4] if d["count"] == peak else CITY[min(3, max(0, d["level"] - 1))]
        up = np.array([0, -h])
        base_y, cx = (a[1] + c[1]) / 2, (a[0] + c[0]) / 2
        delay = 0.15 + d["week"] * 0.025 + d["dow"] * 0.01
        s.add(f'<g class="a rise" style="transform-origin:{cx:.1f}px {base_y:.1f}px;animation-delay:{delay:.2f}s">')
        s.add(f'<polygon points="{pts([b, c, c+up, b+up])}" fill="{shade(col, .72)}"/>')
        s.add(f'<polygon points="{pts([e, c, c+up, e+up])}" fill="{shade(col, .5)}"/>')
        s.add(f'<polygon points="{pts([a+up, b+up, c+up, e+up])}" fill="{shade(col, 1.1)}"/>')
        # a wave of light keeps rolling across the rooftops, west to east
        s.add(f'<polygon class="a glint" style="animation-delay:{d["week"]*0.06 + d["dow"]*0.03:.2f}s" '
              f'points="{pts([a+up, b+up, c+up, e+up])}" fill="#fff"/>')
        if h > 26:
            for wy in range(10, int(h) - 6, 9):
                for t in (0.3, 0.65):
                    q = b + (c - b) * t + np.array([0, -wy])
                    tw = rnd.random() < 0.3
                    cls = f' class="a win" style="animation-delay:-{rnd.random()*3:.1f}s"' if tw else ""
                    s.add(f'<rect{cls} x="{q[0]-1.2:.1f}" y="{q[1]-2:.1f}" width="2.4" height="3" fill="#d2f8d2" opacity="{0.8 if tw else 0.3}"/>')
        s.add("</g>")
    last = None
    for d in days:
        if d["dow"] == 0:
            m = d["date"][:7]
            if m != last and last is not None:
                P = O + d["week"] * U + 7.9 * V
                s.text(P[0], P[1] + 6, datetime.date.fromisoformat(d["date"]).strftime("%b"), "mono", 10, fill=C["muted"], ls=1, upper=True)
            last = m
    s.text(W - 36, H - 22, f"Rebuilt daily from github.com/{cfg['username']}", "display", 12, fill=C["faint"], anchor="end")
    s.save("city.svg")


# ---------------------------------------------------------------- footer + readme

def footer(cfg):
    """A wordless closing scene."""
    W, H = 1000, 170
    s = Svg(W, H, "The Batcave: bats fly out of a cave past a red moon, server lights blinking inside.")
    s.panel(grid=False)
    s.defs.append(f'<clipPath id="panel"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="12"/></clipPath>')
    s.add('<g clip-path="url(#panel)">')
    SCENES[cfg["footer"]["scene"]](s, 0, 0, W, H)
    s.add("</g>")
    s.save("footer.svg")


# theme setting -> which image sets to build. "auto" builds both: GitHub shows the dark set to visitors
# in dark mode and the light set to visitors in light mode.
THEME_SETS = {"auto": [("dark", "mono"), ("light", "paper")], "mono": [("", "mono")], "paper": [("", "paper")],
              "github": [("", "github")], "red": [("", "red")]}


def img(cfg, name, alt):
    sets = THEME_SETS[cfg.get("theme", "github")]
    if len(sets) == 1:
        return f'<img src="assets/{name}" width="100%" alt="{escape(alt)}">'
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}">'
            f'<source media="(prefers-color-scheme: light)" srcset="assets/light/{name}">'
            f'<img src="assets/dark/{name}" width="100%" alt="{escape(alt)}"></picture>')


def readme(cfg):
    n = cfg["name"]
    parts = [
        img(cfg, "hero.svg", f"{n}. Currently building: {', '.join(cfg['hero']['typing'])}."),
        img(cfg, "strip-stack.svg", "Stack"),
        img(cfg, "stack.svg", "Stack: " + ", ".join(i["label"] for i in cfg["stack"])),
        img(cfg, "strip-city.svg", "Commit city"),
        img(cfg, "city.svg", "Commit city: my contribution graph as an isometric city, one building per day, rebuilt daily"),
    ]
    return "<!-- Generated by build/build.py from build/profile.json. Edit those, not this file. -->\n\n" + "\n\n".join(parts) + "\n"


def preview(md):
    html = re.sub(r"<!--.*?-->", "", md, flags=re.S).replace('src="assets/', 'src="../assets/').replace('srcset="assets/', 'srcset="../assets/')
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Profile preview</title><style>
body{{margin:0;font:14px -apple-system,Segoe UI,sans-serif;background:#0d1117;color:#e6edf3}}
.bar{{position:sticky;top:0;z-index:1;padding:10px 16px;background:#0d1117;border-bottom:1px solid #3d444d}}
.box{{max-width:880px;margin:24px auto;border:1px solid #3d444d;border-radius:6px;padding:24px 32px}}
.box p{{margin:0 0 16px}} .box img{{max-width:100%;vertical-align:middle}} .box>img,.box>a>img{{display:block;margin:0 0 16px}}
</style></head><body><div class="bar">preview / README.md</div><div class="box">{html}</div></body></html>"""


def build_set(cfg, folder, theme, city_only=False):
    global ASSETS, THEME
    ASSETS = os.path.join(BASE_ASSETS, folder) if folder else BASE_ASSETS
    THEME = theme
    if city_only:
        city(cfg, fetch_calendar(cfg["username"]))
        return
    os.makedirs(ASSETS, exist_ok=True)
    for name in os.listdir(ASSETS):
        if name.endswith(".svg"):
            os.remove(os.path.join(ASSETS, name))
    hero(cfg)
    st = cfg["strips"]
    strip("strip-stack.svg", "Stack", st[0])
    strip("strip-city.svg", "Commit city", st[1])
    stack(cfg)
    city(cfg, fetch_calendar(cfg["username"]))


def main():
    with open(os.path.join(HERE, "profile.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    if os.environ.get("THEME"):                      # an explicit THEME overrides the profile, for previews
        cfg["theme"] = os.environ["THEME"]
    sets = THEME_SETS[cfg.get("theme", "github")]
    if "--city" in sys.argv:
        for folder, theme in sets:
            build_set(cfg, folder, theme, city_only=True)
        return
    print(f"Building assets (theme: {cfg.get('theme', 'github')}):")
    keep = {f for f, _ in sets if f}
    for name in os.listdir(BASE_ASSETS) if os.path.isdir(BASE_ASSETS) else []:   # clear sets no longer used
        path = os.path.join(BASE_ASSETS, name)
        if os.path.isdir(path) and name not in keep:
            shutil.rmtree(path)
        elif name.endswith(".svg") and keep:
            os.remove(path)
    for folder, theme in sets:
        build_set(cfg, folder, theme)
    md = readme(cfg)
    if BASE_ASSETS == os.path.join(ROOT, "assets"):
        with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8") as fh:
            fh.write(md)
    with open(os.path.join(HERE, "preview.html"), "w", encoding="utf-8") as fh:
        fh.write(preview(md))
    print("  README.md and build/preview.html written")


if __name__ == "__main__":
    main()

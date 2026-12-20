"""Builds the animated repository art from the moon cub and the mark.

The cub's drawing and animation live in design/avatars/C-moon-cub.html and the mark in assets/logo.svg.
Edit those, then run this from the repository root:  python3 -I design/build_art.py

Writes assets/banner.svg and assets/moods.svg, and design/social-preview.svg (the still that
assets/social-preview.png is rendered from). To make the PNGs, with any Chromium and rsvg-convert:
  <chromium> --headless --force-prefers-reduced-motion --screenshot=assets/social-preview.png \
      --window-size=1280,640 design/social-preview.svg
  rsvg-convert -w 1024 -h 1024 assets/logo.svg -o assets/icon.png
"""
import pathlib
import re
import xml.etree.ElementTree as ET

SOURCE = pathlib.Path("design/avatars/C-moon-cub.html")
MARK = pathlib.Path("assets/logo.svg")
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
FONT = 'ui-sans-serif, -apple-system, "Segoe UI", Helvetica, Arial, sans-serif'

MOODS = ["off", "resting", "dreaming", "awake", "saving", "trouble"]
LABELS = {"off": "Off", "resting": "Resting", "dreaming": "Reviewing", "awake": "Something for you",
          "saving": "Saving", "trouble": "Needs a look"}
ASLEEP = {"av-look", "av-mouth-smile", "av-mouth-worry", "av-brows", "av-tail-back", "av-chin-shade",
          "av-gift", "av-gift-sparks", "av-toss", "av-trail", "av-knot", "av-sweat"}
SITTING = {"av-eyes-shut", "av-mouth-w", "av-tail-front", "av-zs", "av-orbit-pose"}
# Parts a mood never shows, removed from its copy so the files stay small.
UNUSED = {
    "off": ASLEEP | {"av-orbit-pose", "av-zs"},
    "resting": ASLEEP | {"av-orbit-pose"},
    "dreaming": ASLEEP | {"av-zs"},
    "awake": SITTING | {"av-mouth-worry", "av-brows", "av-toss", "av-trail", "av-knot", "av-sweat"},
    "saving": SITTING | {"av-mouth-worry", "av-brows", "av-gift", "av-gift-sparks", "av-knot", "av-sweat"},
    "trouble": SITTING | {"av-mouth-smile", "av-gift", "av-gift-sparks", "av-toss", "av-trail"},
}
# The banner leaves out the jar (the card stands in for it) and the far stars, which would land
# beside the words or at the card's edge.
BANNER_UNUSED = {"av-jar-pose", "av-jar-shadow", "av-sky"}


def dim(hex_colour):
    """The source dims the switched-off cub with filter: saturate(.28) brightness(.6). A filter cannot
    reach one cub out of six in a single image, so the same maths is applied to its colours."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    s = .28
    out = (
        (.213 + .787 * s) * r + (.715 - .715 * s) * g + (.072 - .072 * s) * b,
        (.213 - .213 * s) * r + (.715 + .285 * s) * g + (.072 - .072 * s) * b,
        (.213 - .213 * s) * r + (.715 - .715 * s) * g + (.072 + .928 * s) * b,
    )
    return "#" + "".join(f"{max(0, min(255, round(c * .6))):02X}" for c in out)


def read_source():
    src = SOURCE.read_text()
    css = max(re.findall(r'^<style id="avatar-css">\n(.*?)</style>', src, re.S | re.M), key=len)
    root = re.search(r'^<div class="av av-[a-z]+"[^>]*>\s*<svg', src, re.M)
    svg = src[src.index("<svg", root.start()):src.index("</svg>", root.start()) + len("</svg>")]
    assert "<script" not in svg and not re.search(r"\son[a-z]+=", svg), "the drawing must carry no script"
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    values = dict(re.findall(r"--(av-[a-z-]+):\s*([^;]+);", re.search(r"\.av \{(.*?)\n\}", css, re.S).group(1)))
    return css, svg, values


def resolve(text, values):
    return re.sub(r"var\(--(av-[a-z-]+)\)", lambda m: values.get(m.group(1), m.group(0)), text)


def clean_css(css, values):
    """The avatar's styles, cut down to what a still image file needs: no variables, no transitions,
    no pointer reactions, and nothing that addresses the HTML wrapper."""
    css = re.sub(r"\.av \{.*?\n\}", "", css, count=1, flags=re.S)
    assert ".av *, .av svg {" in css, "the reduced-motion rule has changed shape"
    css = css.replace(".av *, .av svg {", ".av * {")
    css = re.sub(r"\.av svg \{.*?\}", "", css, flags=re.S)
    css = re.sub(r"\s*transition(-[a-z]+)*:[^;}]*;?", "", css)
    css = "\n".join(line.strip() for line in css.splitlines() if line.strip()
                    and not re.search(r":hover|:active|\.av-paused|^\.av-off svg|^\.av-c-", line.strip()))
    css = re.sub(r"[^{}]+\{\s*\}", "\n", css)  # rules that held only a transition are now empty
    return resolve(css, values)


def off_paint(css, dimmed):
    """Paint set by class (face, fur outline, toes) for the switched-off cub."""
    rules = re.findall(r"^(\.av-(?:f-face|s-face|s-fur|toes)) \{([^}]*var\([^}]*)\}", css, re.M)
    return "\n".join(f".av-off {sel} {{{resolve(body, dimmed)}}}" for sel, body in rules)


def cub_parts(css, svg, values, suffix=""):
    """Returns (defs, body) as SVG text with every colour written out. With a suffix, every id and
    reference carries it, so a second palette can sit in the same file."""
    stops = dict(re.findall(r"^\.(av-c-[a-z-]+) \{ stop-color: var\(--(av-[a-z-]+)\); \}", css, re.M))
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)
    svg = re.sub(r'class="(av-c-[a-z-]+)"', lambda m: f'stop-color="{values[stops[m.group(1)]]}"', svg)
    svg = resolve(svg, values)
    assert "var(--" not in svg, "a colour variable was left unresolved"
    if suffix:
        svg = re.sub(r'id="(av-[a-z-]+)"', rf'id="\1{suffix}"', svg)
        svg = re.sub(r'#(av-[a-z-]+)', rf'#\1{suffix}', svg)
    root = ET.fromstring(svg)
    defs = root.find(f"{{{SVG_NS}}}defs")
    root.remove(defs)
    # the jar's contact shadow has no class in the source; name it so a copy can leave the jar out
    for el in root:
        if el.tag.endswith("ellipse") and el.get("cx") == "264":
            el.set("class", "av-jar-shadow")
    return defs, root


def strip(el, unwanted):
    for child in list(el):
        if unwanted & set((child.get("class") or "").split()):
            el.remove(child)
        else:
            strip(child, unwanted)


def to_text(el):
    for node in el.iter():
        node.text = (node.text or "").strip() or None
        node.tail = None
    return ET.tostring(el, encoding="unicode").replace(f' xmlns="{SVG_NS}"', "")


def cub(root, mood, x, y, scale, extra_unused=frozenset()):
    copy = ET.fromstring(ET.tostring(root))
    strip(copy, UNUSED[mood] | set(extra_unused))
    inner = "".join(to_text(child) for child in copy)
    return f'<g class="av av-{mood}" transform="translate({x} {y}) scale({scale})">{inner}</g>'


def mark(x, y, size):
    text = re.sub(r"<!--.*?-->", "", MARK.read_text(), flags=re.S)
    inner = text[text.index(">", text.index("<svg")) + 1:text.rindex("</svg>")]
    inner = re.sub(r"<title>.*?</title>", "", inner, flags=re.S)
    return f'<g transform="translate({x} {y}) scale({size / 256})">{inner.strip()}</g>'


def lines(x, y, step, rows, **attrs):
    extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    spans = "".join(f'<tspan x="{x}" y="{y + i * step}">{row}</tspan>' for i, row in enumerate(rows))
    return f"<text{extra}>{spans}</text>"


GROUND = """<linearGradient id="bn-ground" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{w}" y2="{h}">
<stop offset="0" stop-color="#1F2059"/><stop offset=".5" stop-color="#121330"/><stop offset="1" stop-color="#0C0D1E"/>
</linearGradient>"""

SCENE_CSS = """
text { font-family: FONT; }
.bn-card { transform-origin: 984px 253px; animation: bn-card 720ms cubic-bezier(.34, 1.56, .64, 1) 250ms backwards; }
.bn-save { transform-origin: 832px 360px; animation: bn-save 3.2s cubic-bezier(.37, 0, .63, 1) infinite; }
.bn-ring { transform-origin: 832px 360px; opacity: 0; animation: bn-ring 3.2s cubic-bezier(.16, 1, .3, 1) infinite; }
@keyframes bn-card { from { transform: translateY(16px) scale(.975); } }
@keyframes bn-save { 0%, 28%, 100% { transform: none; } 12% { transform: scale(1.045); } }
@keyframes bn-ring { 0%, 6% { opacity: 0; transform: none; } 12% { opacity: .55; } 46%, 100% { opacity: 0; transform: scale(1.2, 1.5); } }
@media (prefers-reduced-motion: reduce) { .bn-card, .bn-save, .bn-ring { animation: none; } }
""".replace("FONT", FONT)


def scene(root, dy=0, k=1):
    """The banner's picture: mark, name and line on the left, the cub offering its find, the card to review."""
    card = f"""<g class="bn-card" filter="url(#bn-lift)">
<rect x="744" y="96" width="480" height="314" rx="22" fill="#1D1E52"/>
<rect x="744.5" y="96.5" width="479" height="313" rx="21.5" fill="none" stroke="#BDBDFF" stroke-opacity=".2"/>
{lines(772, 148, 36, ["The user only takes", "client calls on Tuesdays", "and Thursdays."], font_size=28, font_weight=600, fill="#F6F5FD")}
{lines(772, 258, 28, ["Mar 3, 2026, you said:", "“from now on I only take client", "calls on Tuesdays and Thursdays”"], font_size=21, fill="#B9BAD6")}
<rect class="bn-ring" x="772" y="336" width="120" height="48" rx="13" fill="none" stroke="#F0C36B" stroke-width="2"/>
<g class="bn-save"><rect x="772" y="336" width="120" height="48" rx="13" fill="url(#bn-gold)"/>
<text x="832" y="367" text-anchor="middle" font-size="20" font-weight="700" fill="#2A2450">Save</text></g>
<rect x="904.75" y="336.75" width="104.5" height="46.5" rx="12.25" fill="none" stroke="#BDBDFF" stroke-opacity=".38" stroke-width="1.5"/>
<text x="957" y="367" text-anchor="middle" font-size="20" font-weight="600" fill="#D4D5EC">Skip</text>
</g>"""

    def grow(x, y, inner):
        """Enlarges one part of the picture about its own anchor, for the taller link preview."""
        return inner if k == 1 else f'<g transform="translate({x} {y}) scale({k}) translate({-x} {-y})">{inner}</g>'

    left = f"""{mark(64, 96, 76)}
<text x="158" y="154" font-size="60" font-weight="700" letter-spacing="-1.4" fill="#FFFDF6">Morpheus</text>
{lines(64, 236, 40, ["Hermes re-reads your", "conversations once a day", "and asks before it", "remembers anything."], font_size=30, font_weight=500, fill="#E8E8F2")}"""
    right = f"""<text x="746" y="78" font-size="21" font-weight="600" fill="#E8E8F2">To review</text>
{card}"""
    return f"""<g transform="translate(0 {dy})">
{grow(64, 233, left)}
{grow(587, 240, cub(root, "awake", 395, 96, 1.2, BANNER_UNUSED))}
{grow(1224, 240, right)}
</g>"""


SCENE_DEFS = """<linearGradient id="bn-gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F7D488"/><stop offset="1" stop-color="#EDB957"/></linearGradient>
<filter id="bn-lift" x="-10%" y="-10%" width="120%" height="135%" color-interpolation-filters="sRGB">
<feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#070818" flood-opacity=".22"/>
<feDropShadow dx="0" dy="4" stdDeviation="4" flood-color="#070818" flood-opacity=".18"/>
<feDropShadow dx="0" dy="8" stdDeviation="8" flood-color="#070818" flood-opacity=".14"/>
<feDropShadow dx="0" dy="16" stdDeviation="16" flood-color="#070818" flood-opacity=".1"/>
</filter>"""

BANNER_LABEL = ("Morpheus. Hermes re-reads your conversations once a day and asks before it remembers anything. "
                "A cub in a nightcap, wide awake, holds up a gold star beside a card to review. The card says: "
                "The user only takes client calls on Tuesdays and Thursdays, with the quote it came from "
                "and two buttons, Save and Skip.")


def document(width, height, label, css, defs, body):
    return (f'<svg xmlns="{SVG_NS}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" aria-label="{label}">\n<title>{label}</title>\n<style>{css}</style>\n'
            f'<defs>{defs}</defs>\n{body}\n</svg>\n')


def build():
    css, svg, values = read_source()
    styles = clean_css(css, values)
    defs, root = cub_parts(css, svg, values)
    cub_defs = "".join(to_text(child) for child in defs)

    ground = GROUND.format(w=1280, h=466)
    frame = ('<rect width="1280" height="{h}" rx="{rx}" fill="url(#bn-ground)"/>'
             '<rect x=".75" y=".75" width="1278.5" height="{h2}" rx="{rx2}" fill="none" stroke="#BDBDFF" stroke-opacity=".16" stroke-width="1.5"/>')
    banner = document(1280, 466, BANNER_LABEL, styles + SCENE_CSS, ground + SCENE_DEFS + cub_defs,
                      frame.format(h=466, h2=464.5, rx=30, rx2=29.25) + scene(root))
    pathlib.Path("assets/banner.svg").write_text(banner)

    # the link preview is a still of the same picture on a 2:1 full-bleed ground
    social = document(1280, 640, BANNER_LABEL, styles + SCENE_CSS, GROUND.format(w=1280, h=640) + SCENE_DEFS + cub_defs,
                      '<rect width="1280" height="640" fill="url(#bn-ground)"/>' + scene(root, 87, 1.1))
    pathlib.Path("design/social-preview.svg").write_text(social)

    dimmed = {k: (dim(v) if re.fullmatch(r"#[0-9A-Fa-f]{6}", v) else v) for k, v in values.items()}
    off_defs, off_root = cub_parts(css, svg, dimmed, "-off")
    cells = []
    for i, mood in enumerate(MOODS):
        cx = 1280 / 6 * (i + .5)
        source = off_root if mood == "off" else root
        cells.append(cub(source, mood, round(cx - 105.6, 1), 40, .66))
        cells.append(f'<text x="{round(cx, 1)}" y="249" text-anchor="middle" font-size="20" font-weight="600" fill="#E8E8F2">{LABELS[mood]}</text>')
    label = "The six moods of the Morpheus cub: " + ", ".join(LABELS[m] for m in MOODS) + "."
    moods = document(1280, 300, label, styles + off_paint(css, dimmed) + f"\ntext {{ font-family: {FONT}; }}\n",
                     GROUND.format(w=1280, h=300) + cub_defs + "".join(to_text(c) for c in off_defs),
                     frame.format(h=300, h2=298.5, rx=30, rx2=29.25) + "\n".join(cells))
    pathlib.Path("assets/moods.svg").write_text(moods)

    for name in ("assets/banner.svg", "assets/moods.svg"):
        text = pathlib.Path(name).read_text()
        assert "<script" not in text and "foreignObject" not in text and "@import" not in text and "http" not in text.replace(SVG_NS, "")
        assert len(text.encode()) < 150_000, f"{name} is over 150 KB"
        print(f"{name}: {len(text.encode()) / 1000:.0f} KB")


if __name__ == "__main__":
    build()

"""Logo Wavhunt : génère les pistes (concepts.html) à partir d'une seule géométrie.

Lettrage maison (pas de police) : chaque lettre est un tracé centré, épaisseur 15 sur une hauteur de capitale de 100,
coupé net entre y=0 et y=100. W, Λ et V partagent la même pente : « WAV » se lit comme une onde triangulaire.

    python branding/build.py              # SVG, PNG (16 → 512 px), wavhunt.ico, logo de l'app
    python branding/build.py --concepts   # la planche des trois pistes (concepts.html)
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
ACID, FG, DIM = "#C6FF3D", "#ECECF1", "#62626F"
STROKE = 15


def pl(pts) -> str:
    return "M" + " L".join(f"{x:g},{y:g}" for x, y in pts)


# (largeur, tracé) — pente des diagonales : 20 en x pour 100 en y ; les extrémités dépassent la bande puis sont coupées
LETTERS = {
    "W": (88, pl([(0, -20), (24, 100), (44, 0), (64, 100), (88, -20)])),
    "A": (48, pl([(0, 120), (24, 0), (48, 120)])),          # Λ : sans barre, parallèle au W
    "V": (48, pl([(0, -20), (24, 100), (48, -20)])),
    "H": (64, "M7.5,-20 V120 M56.5,-20 V120 M7.5,49 H56.5"),
    "U": (64, "M7.5,-20 V68 A24.5,24.5 0 0 0 56.5,68 V-20"),
    "N": (64, "M7.5,120 V0 L56.5,100 V-20"),
    "T": (60, "M0,7.5 H60 M30,0 V120"),
}
# position de chaque lettre (x de départ) : W-Λ-V espacés pour que les jambages restent parallèles tous les 40
X0 = {"W": 0, "A": 100, "V": 160, "H": 226, "U": 308, "N": 390, "T": 470}
WORD_W = 530


def wordmark(wav=ACID, hunt=FG, uid="wm") -> str:
    """Mot-symbole en coordonnées « lettrage » (0..530 × 0..100)."""
    def letter(ch, color):
        w, d = LETTERS[ch]
        return f'<path transform="translate({X0[ch]},0)" d="{d}" stroke="{color}"/>'
    return (f'<clipPath id="{uid}"><rect x="-20" y="0" width="{WORD_W + 40}" height="100"/></clipPath>'
            f'<g clip-path="url(#{uid})" fill="none" stroke-width="{STROKE}" stroke-linejoin="miter" stroke-miterlimit="10">'
            + "".join(letter(c, wav) for c in "WAV") + "".join(letter(c, hunt) for c in "HUNT") + "</g>")


def tile(uid: str) -> str:
    return (f'<defs><linearGradient id="{uid}g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1A1A20"/>'
            f'<stop offset="1" stop-color="#09090B"/></linearGradient>'
            f'<radialGradient id="{uid}r" cx=".5" cy=".52" r=".42"><stop offset="0" stop-color="{ACID}" stop-opacity=".16"/>'
            f'<stop offset="1" stop-color="{ACID}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="{uid}t"><rect x="16" y="16" width="480" height="480" rx="112"/></clipPath></defs>'
            f'<rect x="16" y="16" width="480" height="480" rx="112" fill="url(#{uid}g)"/>'
            f'<rect x="16" y="16" width="480" height="480" rx="112" fill="url(#{uid}r)"/>'
            f'<rect x="17" y="17" width="478" height="478" rx="111" fill="none" stroke="#fff" stroke-opacity=".08" stroke-width="2"/>')


def w_mark(uid, scale, cx, cy, color=ACID, stroke=STROKE, tails=False) -> str:
    """Le W seul (88×100), centré en (cx, cy). tails : l'onde continue en fin de part et d'autre."""
    w, d = LETTERS["W"]
    tx, ty = cx - w * scale / 2, cy - 100 * scale / 2
    tail = ""
    if tails:  # l'onde s'éteint de part et d'autre : le W en est le pic
        amp = [0.62, 0.38, 0.22, 0.12, 0.06, 0.03, 0]
        pts = [(84 + 20 * (i + 1), 50 + (50 if i % 2 == 0 else -50) * a) for i, a in enumerate(amp)]
        right = pl([(84, 0)] + pts)
        left = pl([(88 - x, y) for x, y in reversed(pts)] + [(4, 0)])
        tail = (f'<g clip-path="url(#{uid}t)"><g transform="translate({tx:g},{ty:g}) scale({scale:g})" fill="none" '
                f'stroke="{FG}" stroke-opacity=".3" stroke-width="5" stroke-linejoin="round">'
                f'<path d="{left}"/><path d="{right}"/></g></g>')
    return (tail + f'<clipPath id="{uid}b"><rect x="-300" y="0" width="700" height="100"/></clipPath>'
            f'<g transform="translate({tx:g},{ty:g}) scale({scale:g})" clip-path="url(#{uid}b)">'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{stroke}" stroke-linejoin="miter" stroke-miterlimit="10"/></g>')


def icon_viseur(uid="a") -> str:
    br = ('M120,190 V120 H190 M322,120 H392 V190 M392,322 V392 H322 M190,392 H120 V322')
    return (tile(uid) + f'<path d="{br}" fill="none" stroke="{FG}" stroke-opacity=".85" stroke-width="22"/>'
            + w_mark(uid, 1.9, 256, 258, stroke=17))


def icon_onde(uid="b") -> str:
    return tile(uid) + w_mark(uid, 1.95, 256, 258, stroke=17, tails=True)


def icon_barres(uid="c") -> str:
    xs, hs = [148, 202, 256, 310, 364], [96, 188, 0, 188, 96]
    bars = "".join(f'<line x1="{x}" y1="{256 - h / 2:g}" x2="{x}" y2="{256 + h / 2:g}"/>' for x, h in zip(xs, hs) if h)
    arrow = 'M256,138 V352 M196,296 L256,356 L316,296'
    return (tile(uid) + f'<g stroke="{FG}" stroke-opacity=".85" stroke-width="30" stroke-linecap="round">{bars}</g>'
            f'<path d="{arrow}" fill="none" stroke="{ACID}" stroke-width="34" stroke-linecap="round" stroke-linejoin="round"/>')


def svg(inner, vb="0 0 512 512", size=None, extra="") -> str:
    s = f' width="{size}" height="{size}"' if size else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}"{s}{extra}>{inner}</svg>'


def lockup(icon_fn, uid, dark=True) -> str:
    fg = FG if dark else "#0B0B0E"
    return (f'<div class="lock {"dk" if dark else "lt"}">{svg(icon_fn(uid + "i"), size=56)}'
            f'{svg(wordmark(ACID if dark else "#5C8A00", fg, uid + "w"), vb=f"-10 -10 {WORD_W + 20} 120", extra=" height=\"30\"")}</div>')


CONCEPTS = [
    ("A", "Viseur", icon_viseur,
     "Le W (l'onde) pris dans un viseur : tu cibles le fichier HQ. Le plus « chasse », lisible et sobre."),
    ("B", "Onde", icon_onde,
     "Le W est un morceau d'onde triangulaire attrapé dans le flux : l'idée « j'extrais le bon fichier du stream ». "
     "Le plus musical."),
    ("C", "Télécharger", icon_barres,
     "Forme d'onde + flèche de téléchargement : le plus explicite, mais le plus banal (pas de W)."),
]


def board() -> str:
    cards = []
    for key, name, fn, desc in CONCEPTS:
        sizes = "".join(f'<figure>{svg(fn(f"{key}{s}"), size=s)}<figcaption>{s}</figcaption></figure>'
                        for s in (96, 48, 32, 24, 16))
        cards.append(f'''<section class="card"><header><b>{key}</b><h2>{name}</h2></header>
          <div class="hero">{svg(fn(key + "h"), size=220)}<div class="sizes">{sizes}</div></div>
          <p>{desc}</p>{lockup(fn, key + "d")}{lockup(fn, key + "l", dark=False)}
          <div class="side">{svg(fn(key + "s"), size=34)}<span>{svg(wordmark(ACID, FG, key + "sw"), vb=f"-10 -10 {WORD_W + 20} 120", extra=' height="17"')}</span>
            <small>Synchro 22/11/2026</small></div></section>''')
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Wavhunt — pistes de logo</title>
<style>
:root{{color-scheme:dark}}
body{{margin:0;background:#09090B;color:#ECECF1;font:14px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;padding:36px 28px 60px}}
h1{{font-size:22px;margin:0 0 4px}} .sub{{color:#9494A3;margin:0 0 26px;max-width:820px}}
.wm{{background:#131317;border:1px solid #212128;border-radius:14px;padding:30px;margin-bottom:26px}}
.wm svg{{display:block;width:min(560px,100%);height:auto}}
.wm p{{color:#9494A3;margin:14px 0 0;max-width:760px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:20px}}
.card{{background:#131317;border:1px solid #212128;border-radius:14px;padding:20px}}
.card header{{display:flex;align-items:center;gap:10px;margin-bottom:12px}}
.card header b{{display:grid;place-items:center;width:26px;height:26px;border-radius:7px;background:#C6FF3D;color:#0A0A0B;font-size:13px}}
.card h2{{font-size:17px;margin:0}}
.hero{{display:flex;gap:16px;align-items:flex-end;flex-wrap:wrap}}
.sizes{{display:flex;gap:10px;align-items:flex-end}} figure{{margin:0;text-align:center}}
figcaption{{font:11px "Cascadia Mono",Consolas,monospace;color:#62626F;margin-top:4px}}
.card p{{color:#9494A3;font-size:13px;margin:14px 0}}
.lock{{display:flex;align-items:center;gap:14px;padding:14px 16px;border-radius:10px;margin-top:10px}}
.lock.dk{{background:#09090B;border:1px solid #212128}} .lock.lt{{background:#F4F4F6}}
.side{{display:grid;grid-template-columns:auto 1fr;column-gap:10px;align-items:center;margin-top:10px;padding:14px;background:#0D0D10;border:1px solid #212128;border-radius:10px;width:220px}}
.side span{{line-height:0}} .side small{{grid-column:2;color:#62626F;font-size:11px}}
</style></head><body>
<h1>Wavhunt — pistes de logo</h1>
<p class="sub">Trois pistes pour l'icône, un seul mot-symbole. Chaque icône est montrée en grand, aux tailles réelles de Windows
(barre des tâches 24–32 px, onglet 16 px), à côté du nom, sur fond sombre et clair, puis dans l'en-tête de la barre latérale de l'app.</p>
<div class="wm">{svg(wordmark(), vb=f"-10 -10 {WORD_W + 20} 120")}
<p>Lettrage dessiné pour l'occasion. Le W, le Λ et le V ont la même pente et le même écart : « WAV » forme une onde
triangulaire (celle de la TB-303). « HUNT » reste droit et neutre. Couleur : l'accent acid de l'app.</p></div>
<div class="grid">{"".join(cards)}</div></body></html>'''


# ───────────────────────── fichiers définitifs (piste B · Onde) ─────────────────────────

def icon_small(uid="s", color=ACID) -> str:
    """≤ 32 px : le W seul, plus gros et plus épais (l'onde fine disparaîtrait)."""
    return tile(uid) + w_mark(uid, 3.1, 256, 258, color=color, stroke=21)


WM_VB = "-4 0 538 100"  # emprise exacte du mot-symbole


def lockup_svg(dark=True) -> str:
    wav, hunt = (ACID, FG) if dark else ("#4D7C0F", "#0B0B0E")
    return svg(f'{icon_onde("k")}<g transform="translate(600,181) scale(1.5)">{wordmark(wav, hunt, "kw")}</g>',
               vb="0 0 1420 512")


def app_logo_html() -> str:
    """Logo de la barre latérale de l'app : la couleur suit l'accent choisi dans les Paramètres."""
    s = icon_small("lg").replace(f'stroke="{ACID}"', 'style="stroke:var(--primary)"')
    s = s.replace(f'stop-color="{ACID}"', 'style="stop-color:var(--primary)"')
    s = s.replace('stroke-opacity=".08" stroke-width="2"', 'stroke-opacity=".1" stroke-width="10"')
    wm = wordmark(ACID, FG, "lgw").replace(f'stroke="{ACID}"', 'style="stroke:var(--primary)"').replace(
        f'stroke="{FG}"', 'style="stroke:var(--fg)"')
    return (f'<svg class="logo" viewBox="0 0 512 512" aria-hidden="true">{s}</svg>\n'
            f'<svg class="wordmark" viewBox="{WM_VB}" role="img" aria-label="Wavhunt">{wm}</svg>')


def rasterize(out: Path):
    """PNG (16 → 512) et .ico : rendu exact des SVG par Edge sans interface, puis réduction par Pillow."""
    import shutil, subprocess, tempfile
    from PIL import Image
    edge = shutil.which("msedge") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    tmp = Path(tempfile.mkdtemp(prefix="wavhunt-"))
    renders = {}
    for name, body, px in (("full", icon_onde("r"), 1024), ("small", icon_small("r"), 512)):
        page = tmp / f"{name}.html"
        page.write_text(f'<!doctype html><html><body style="margin:0;background:transparent">'
                        f'{svg(body, size=px)}</body></html>', encoding="utf-8")
        png = tmp / f"{name}.png"
        subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                        f"--user-data-dir={tmp / 'profil'}", "--force-device-scale-factor=1",
                        "--default-background-color=00000000", f"--window-size={px},{px}",
                        f"--screenshot={png}", page.as_uri()], check=True, timeout=90,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        im = Image.open(png).convert("RGBA")
        assert im.size == (px, px), f"rendu {name} : {im.size}"
        renders[name] = im
    (out / "png").mkdir(exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256, 512]
    imgs = {}
    for s in sizes:
        src = renders["small" if s <= 32 else "full"]
        imgs[s] = src.resize((s, s), Image.LANCZOS)
        imgs[s].save(out / "png" / f"wavhunt-{s}.png", optimize=True)
    ico = [16, 24, 32, 48, 64, 128, 256]
    imgs[256].save(out / "wavhunt.ico", format="ICO", sizes=[(s, s) for s in ico],
                   append_images=[imgs[s] for s in ico if s != 256])
    shutil.rmtree(tmp, ignore_errors=True)


def export():
    files = {
        "wavhunt-icon.svg": svg(icon_onde("i")),
        "wavhunt-icon-small.svg": svg(icon_small("i")),
        "wavhunt-wordmark.svg": svg(wordmark(), vb=WM_VB),
        "wavhunt-wordmark-light.svg": svg(wordmark("#4D7C0F", "#0B0B0E"), vb=WM_VB),
        "wavhunt-lockup.svg": lockup_svg(True),
        "wavhunt-lockup-light.svg": lockup_svg(False),
    }
    for name, text in files.items():
        (HERE / name).write_text(text + "\n", encoding="utf-8")
    rasterize(HERE)
    (HERE / "app-logo.html").write_text(app_logo_html() + "\n", encoding="utf-8")
    print("écrit :", ", ".join(files), "+ png/, wavhunt.ico, app-logo.html")


if __name__ == "__main__":
    import sys
    if "--concepts" in sys.argv:
        (HERE / "concepts.html").write_text(board(), encoding="utf-8")
        print("concepts.html écrit")
    else:
        export()

"""Compare un nouveau caractère à des caractères de référence, en local.

Installation : python -m pip install fonttools pillow
Exemple      : python controle_glyphe.py police-modifiee.otf U+E000 --refs HOEno0
Produit      : planche.png et mesures.txt (dans le dossier courant)
"""
import argparse
import sys
from statistics import median

from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

p = argparse.ArgumentParser()
p.add_argument("police")
p.add_argument("code", help="code du nouveau caractère, ex. U+E000")
p.add_argument("--refs", default="HOEno0", help="caractères proches servant de référence")
a = p.parse_args()

font = TTFont(a.police)
cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
new = chr(int(a.code.upper().replace("U+", ""), 16))
if ord(new) not in cmap:
    sys.exit(f"{a.code} est absent de la police.")
refs = [c for c in a.refs if ord(c) in cmap and c != new]
if not refs:
    sys.exit("Aucun caractère de référence présent dans la police.")
upm = font["head"].unitsPerEm


def measure(char):
    glyph = glyphs[cmap[ord(char)]]
    pen = BoundsPen(glyphs)
    glyph.draw(pen)
    if pen.bounds is None:
        sys.exit(f"Le caractère U+{ord(char):04X} est vide.")
    x0, y0, x1, y1 = pen.bounds
    # Rendu à 1 pixel = 1 millième de cadratin
    f = ImageFont.truetype(a.police, 1000)
    img = Image.new("L", (3000, 2400), 0)
    ImageDraw.Draw(img).text((800, 1600), char, font=f, fill=255, anchor="ls")
    img = img.crop(img.getbbox()).point(lambda v: 255 if v > 127 else 0)
    w, h = img.size
    px = img.load()
    runs = {"h": [], "v": []}
    for axis, outer, inner in (("h", h, w), ("v", w, h)):
        for i in range(0, outer, 3):
            n = 0
            for j in range(inner + 1):
                on = j < inner and px[(j, i) if axis == "h" else (i, j)]
                if on:
                    n += 1
                elif n:
                    runs[axis].append(n * upm / 1000)
                    n = 0
    density = sum(img.histogram()[128:]) / (w * h)
    return {
        "bas": y0, "haut": y1, "largeur dessin": x1 - x0, "chasse": glyph.width,
        "approche G": x0, "approche D": glyph.width - x1,
        "trait horiz. médian": median(runs["h"]), "trait vert. médian": median(runs["v"]),
        "noir %": 100 * density,
    }


data = {c: measure(c) for c in [new] + refs}
lines = [f"Unités par cadratin : {upm}"]
for tag, attr in (("hauteur capitales", "sCapHeight"), ("hauteur d'x", "sxHeight")):
    v = getattr(font["OS/2"], attr, 0) if "OS/2" in font else 0
    if v:
        lines.append(f"{tag} : {v}")
lines.append(f"\n{'mesure':22}{'NOUVEAU':>9}{'réf. min':>10}{'réf. max':>10}")
for key in data[new]:
    values = [data[c][key] for c in refs]
    v, lo, hi = data[new][key], min(values), max(values)
    flag = "" if lo - 0.01 * upm <= v <= hi + 0.01 * upm else "  <- à vérifier"
    lines.append(f"{key:22}{v:9.0f}{lo:10.0f}{hi:10.0f}{flag}")
lines.append(f"\nRéférences : {''.join(refs)}")
report = "\n".join(lines)
open("mesures.txt", "w", encoding="utf-8").write(report)
print(report)

# Planche : le nouveau caractère entre les références, à plusieurs tailles
sheet = Image.new("RGB", (1600, 900), "white")
d = ImageDraw.Draw(sheet)
sample = "".join(r + new + r + " " for r in refs[:4])
y = 30
for size in (160, 96, 48, 24, 16, 12):
    f = ImageFont.truetype(a.police, size)
    y += int(size * 1.1)
    d.text((70, y), sample, font=f, fill="black", anchor="ls")
    d.text((8, y), str(size), font=ImageFont.load_default(), fill="gray", anchor="ls")
    y += int(size * 0.35) + 8
sheet.crop((0, 0, 1600, y + 20)).save("planche.png")
print("\nFichiers créés : planche.png et mesures.txt")

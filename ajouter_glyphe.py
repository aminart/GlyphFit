"""Ajoute un caractère dessiné en SVG à une police .ttf ou .otf (non variable).

Installation : python -m pip install fonttools skia-pathops
Exemple      : python ajouter_glyphe.py police.otf symbole.svg U+20BF police-modifiee.otf
"""
import argparse
import os
import sys

import pathops
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import SVGPath
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

p = argparse.ArgumentParser()
p.add_argument("police")
p.add_argument("svg")
p.add_argument("code", help="code Unicode, ex. U+20BF")
p.add_argument("sortie")
p.add_argument("--hauteur", type=float, help="hauteur en unités (défaut : hauteur des capitales)")
p.add_argument("--base", type=float, default=0, help="position du bas du dessin (0 = ligne de base)")
p.add_argument("--marge", type=float, help="espace à gauche (défaut : 5 %% du cadratin)")
p.add_argument("--marge-droite", type=float, help="espace à droite (défaut : comme à gauche)")
p.add_argument("--graisse", type=float, default=0,
               help="variation d'épaisseur des traits en unités (négatif pour affiner)")
p.add_argument("--inclinaison", type=float, default=0,
               help="inclinaison en degrés, positive vers la droite (italique)")
p.add_argument("--largeur", type=float, default=100,
               help="largeur du dessin en %% (100 = proportions d'origine)")
p.add_argument("--ouverture", type=float, default=0,
               help="agrandissement des blancs intérieurs en unités (négatif pour les réduire)")
a = p.parse_args()
if not -45 <= a.inclinaison <= 45:
    sys.exit("L'inclinaison doit être comprise entre -45 et 45 degrés.")
if not 30 <= a.largeur <= 300:
    sys.exit("La largeur doit être comprise entre 30 et 300 %.")

if os.path.abspath(a.police) == os.path.abspath(a.sortie):
    sys.exit("La sortie doit être un nouveau fichier : l'original n'est jamais écrasé.")

# Les boîtes des glyphes existants ne sont pas recalculées : cela les décalerait parfois
font = TTFont(a.police, recalcBBoxes=False)
font.ensureDecompiled()
if "fvar" in font:
    sys.exit("Police variable : non gérée par ce script.")
if "glyf" not in font and "CFF " not in font:
    sys.exit("Format de contours non géré.")
if "CFF " in font and hasattr(font["CFF "].cff.topDictIndex[0], "ROS"):
    sys.exit("Police CFF de type CID : non gérée par ce script.")

cp = int(a.code.upper().replace("U+", ""), 16)
if cp in font.getBestCmap():
    sys.exit(f"{a.code} existe déjà dans cette police.")
name = f"uni{cp:04X}" if cp <= 0xFFFF else f"u{cp:X}"
if name in font.getGlyphOrder():
    sys.exit(f"Un glyphe nommé {name} existe déjà.")

# Lecture du SVG et correction du sens des tracés (les trous restent des trous)
shape = pathops.Path()
SVGPath(a.svg).draw(shape.getPen())
shape.fillType = pathops.FillType.EVEN_ODD
shape = pathops.simplify(shape, clockwise=False)

bounds = BoundsPen(None)
shape.draw(bounds)
if bounds.bounds is None:
    sys.exit("Aucun tracé trouvé dans le SVG (convertissez textes et contours en tracés).")
x0, y0, x1, y1 = bounds.bounds

upm = font["head"].unitsPerEm
cap = getattr(font["OS/2"], "sCapHeight", 0) if "OS/2" in font else 0
height = a.hauteur or cap or 0.7 * upm
margin = a.marge if a.marge is not None else 0.05 * upm
s = height / (y1 - y0)
if a.graisse:
    # La hauteur finale reste celle demandée : le dessin est mis à l'échelle avant décalage
    if abs(a.graisse) >= 0.8 * height:
        sys.exit("Variation d'épaisseur trop forte pour cette hauteur.")
    s = (height - a.graisse) / (y1 - y0)
    band = pathops.Path(shape)
    band.stroke(abs(a.graisse) / s, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
    band.convertConicsToQuads()
    operation = pathops.PathOp.UNION if a.graisse > 0 else pathops.PathOp.DIFFERENCE
    shape = pathops.simplify(pathops.op(shape, band, operation), clockwise=False)
    bounds = BoundsPen(None)
    shape.draw(bounds)
    if bounds.bounds is None:
        sys.exit("Traits trop affinés : le dessin disparaît.")
    x0, y0, x1, y1 = bounds.bounds
    s = height / (y1 - y0)
if a.ouverture:
    # Les trous sont les contours tournant en sens inverse du plus grand contour
    from fontTools.pens.areaPen import AreaPen
    from fontTools.pens.recordingPen import RecordingPen
    record = RecordingPen()
    shape.draw(record)
    contours, current = [], []
    for op, args in record.value:
        current.append((op, args))
        if op in ("closePath", "endPath"):
            contours.append(current)
            current = []
    def area(contour):
        pen = AreaPen()
        for op, args in contour:
            getattr(pen, op)(*args)
        return pen.value
    areas = [area(c) for c in contours]
    main = max(areas, key=abs) if areas else 0
    holes = pathops.Path()
    for contour, value in zip(contours, areas):
        if value * main < 0:
            pen = holes.getPen()
            for op, args in contour:
                getattr(pen, op)(*args)
    if not contours or not any(v * main < 0 for v in areas):
        sys.exit("Ouverture des blancs : ce dessin n'a pas de blanc intérieur.")
    band = pathops.Path(holes)
    band.stroke(abs(a.ouverture) / s, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
    band.convertConicsToQuads()
    operation = pathops.PathOp.DIFFERENCE if a.ouverture > 0 else pathops.PathOp.UNION
    shape = pathops.simplify(pathops.op(shape, band, operation), clockwise=False)
    bounds = BoundsPen(None)
    shape.draw(bounds)
    if bounds.bounds is None:
        sys.exit("Ouverture trop forte : le dessin disparaît.")
    x0, y0, x1, y1 = bounds.bounds
    s = height / (y1 - y0)
sx = s * a.largeur / 100
right = a.marge_droite if a.marge_droite is not None else margin
# L'axe vertical du SVG est inversé par rapport à celui des polices ; l'inclinaison
# se fait autour de la ligne de base, comme pour une italique
import math
slant = math.tan(math.radians(a.inclinaison))
ty = a.base + y1 * s
transform = (sx, 0, -slant * s, -s, -x0 * sx + slant * ty, ty)
placed = BoundsPen(None)
shape.draw(TransformPen(placed, transform))
bx0, _, bx1, _ = placed.bounds
# Décalage pour que la marge gauche se mesure sur le dessin final
transform = transform[:4] + (transform[4] + margin - bx0, ty)
drawn = bx1 - bx0
width = round(drawn + margin + right)
if width < 0:
    sys.exit("Les marges donnent une largeur négative.")

order = list(font.getGlyphOrder())
if "glyf" in font:
    pen = TTGlyphPen(None)
    # reverse_direction=False : le miroir vertical donne déjà le sens horaire TrueType
    shape.draw(TransformPen(Cu2QuPen(pen, max_err=upm / 1000, reverse_direction=False), transform))
    glyph = pen.glyph()
    font["glyf"][name] = glyph
    font.setGlyphOrder(order + [name])
    font["glyf"].glyphOrder = order + [name]
    glyph.recalcBounds(font["glyf"])
    lsb = glyph.xMin
else:
    top = font["CFF "].cff.topDictIndex[0]
    cs = top.CharStrings
    pen = T2CharStringPen(width, None)
    # Le miroir vertical inverse le sens : on le rétablit (anti-horaire en CFF)
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.reverseContourPen import ReverseContourPen
    shape.draw(TransformPen(ReverseContourPen(pen), transform))
    private = top.Private
    # Largeur encodée relativement à nominalWidthX
    pen._width = None if width == getattr(private, "defaultWidthX", 0) else width - getattr(private, "nominalWidthX", 0)
    char = pen.getCharString(private, top.GlobalSubrs)
    if cs.charStringsAreIndexed:
        cs.charStringsIndex.append(char)
        cs.charStrings[name] = len(cs.charStringsIndex) - 1
    else:
        cs.charStrings[name] = char
    if name not in top.charset:
        top.charset.append(name)
    font.setGlyphOrder(order + [name])
    lsb = round(margin)

font["hmtx"][name] = (width, lsb)

# Mise à jour des limites globales pour le seul nouveau glyphe
xmin, ymin = int((margin) // 1), int((a.base) // 1)
xmax, ymax = round(margin + drawn) + 1, round(a.base + height) + 1
head, hhea = font["head"], font["hhea"]
head.xMin, head.yMin = min(head.xMin, xmin), min(head.yMin, ymin)
head.xMax, head.yMax = max(head.xMax, xmax), max(head.yMax, ymax)
hhea.advanceWidthMax = max(hhea.advanceWidthMax, width)
hhea.minLeftSideBearing = min(hhea.minLeftSideBearing, xmin)
hhea.minRightSideBearing = min(hhea.minRightSideBearing, width - xmax)
hhea.xMaxExtent = max(hhea.xMaxExtent, xmax)
hhea.numberOfHMetrics = len(order) + 1
if "glyf" in font:
    maxp = font["maxp"]
    maxp.maxPoints = max(maxp.maxPoints, len(getattr(glyph, "coordinates", [])))
    maxp.maxContours = max(maxp.maxContours, glyph.numberOfContours)
if "vmtx" in font:
    font["vmtx"][name] = (upm, 0)
font["maxp"].numGlyphs = len(order) + 1

tables = [t for t in font["cmap"].tables if t.isUnicode() and t.format in (4, 12)]
if cp > 0xFFFF and not any(t.format == 12 for t in tables):
    t12 = CmapSubtable.newSubtable(12)
    t12.platformID, t12.platEncID, t12.language = 3, 10, 0
    t12.cmap = dict(font.getBestCmap())
    font["cmap"].tables.append(t12)
    tables.append(t12)
added = False
for t in tables:
    if t.format == 12 or cp <= 0xFFFF:
        t.cmap[cp] = name
        added = True
if not added:
    sys.exit("Aucune table de correspondance Unicode compatible.")

# Tables devenues invalides après modification (la signature numérique est perdue)
for tag in ("DSIG", "hdmx", "LTSH"):
    if tag in font:
        del font[tag]

font.save(a.sortie)
print(f"OK : {a.code} ajouté (largeur {width}) dans {a.sortie}")

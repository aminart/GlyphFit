"""Polices d'essai fabriquées à la volée (aucune police réelle dans le dépôt). Sans dépendance à pytest."""
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

CHARS = "HENOZInouxz0145789"
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 70 100">'
       '<path fill-rule="evenodd" d="M0 0H70V100H0Z M16 16H54V84H16Z"/></svg>')


def _draw(pen, char, cff):
    """Capitales et chiffres : 700 de haut ; minuscules : 500. Un trou pour les formes rondes."""
    h = 500 if char.islower() else 700
    outer = [(60, 0), (60, h), (540, h), (540, 0)]
    inner = [(150, 90), (450, 90), (450, h - 90), (150, h - 90)]
    if cff:  # CFF : contour extérieur anti-horaire, trou horaire
        outer, inner = outer[::-1], inner[::-1]
    for contour in [outer] + ([inner] if char in "OoO0896" else []):
        pen.moveTo(contour[0])
        for p in contour[1:]:
            pen.lineTo(p)
        pen.closePath()


def build(path, cff=False, italic=0.0):
    names = [".notdef"] + [f"g{ord(c):04X}" for c in CHARS]
    fb = FontBuilder(1000, isTTF=not cff)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"g{ord(c):04X}" for c in CHARS})
    if cff:
        charstrings = {}
        for n in names:
            pen = T2CharStringPen(600, None)
            if n != ".notdef":
                _draw(pen, chr(int(n[1:], 16)), True)
            charstrings[n] = pen.getCharString()
        fb.setupCFF("Essai-Regular", {"FullName": "Essai"}, charstrings, {})
    else:
        glyphs = {}
        for n in names:
            pen = TTGlyphPen(None)
            if n != ".notdef":
                _draw(pen, chr(int(n[1:], 16)), False)
            glyphs[n] = pen.glyph()
        fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({n: (600, 60) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Essai", "styleName": "Italic" if italic else "Regular"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200,
                sCapHeight=700, sxHeight=500)
    fb.setupPost(italicAngle=italic)
    fb.save(str(path))
    return path

"""Contrôle de cohérence d'un caractère ajouté, comparé à des caractères de référence."""
from statistics import median

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

EM = 400  # taille de rendu pour l'analyse, en pixels


def render(path, char, size, threshold=127):
    font = ImageFont.truetype(path, size)
    img = Image.new("L", (size * 4, size * 3), 0)
    ImageDraw.Draw(img).text((size, size * 2), char, font=font, fill=255, anchor="ls")
    box = img.getbbox()
    if not box:
        return Image.new("L", (1, 1), 0)
    return img.crop(box).point(lambda v: 255 if v > threshold else 0)


def ink_stats(img):
    """Épaisseur de trait typique (en pixels) et proportion de noir."""
    w, h = img.size
    data = img.tobytes()
    thick = [0] * (w * h)

    def scan(start, step, count):
        first = None
        for j in range(count + 1):
            on = j < count and data[start + j * step]
            if on and first is None:
                first = j
            elif not on and first is not None:
                n = j - first
                for k in range(first, j):
                    i = start + k * step
                    thick[i] = min(thick[i], n) if thick[i] else n
                first = None

    for y in range(h):
        scan(y * w, 1, w)
    for x in range(w):
        scan(x, w, h)
    # En chaque point noir : la plus courte des traversées horizontale et verticale
    ink = [t for t in thick if t]
    return (median(ink) if ink else 0), len(ink) / (w * h)


def holes(img, min_area):
    """Nombre de blancs fermés (contreformes) d'au moins min_area pixels."""
    w, h = img.width + 2, img.height + 2
    canvas = Image.new("L", (w, h), 0)
    canvas.paste(img, (1, 1))
    data = bytearray(canvas.tobytes())

    def fill(start):
        stack, area = [start], 0
        data[start] = 255
        while stack:
            i = stack.pop()
            area += 1
            x = i % w
            for j, ok in ((i - 1, x > 0), (i + 1, x < w - 1), (i - w, i >= w), (i + w, i < w * (h - 1))):
                if ok and not data[j]:
                    data[j] = 255
                    stack.append(j)
        return area

    fill(0)
    return sum(1 for i in range(w * h) if not data[i] and fill(i) >= min_area)


def fingerprint(font, name, glyphs):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return pen.value, font["hmtx"][name]


def integrity(original, modified, code):
    a, b = TTFont(original), TTFont(modified)
    ga, gb = a.getGlyphSet(), b.getGlyphSet()
    problems = []
    lost = [n for n in a.getGlyphOrder() if n not in gb]
    if lost:
        problems.append(f"{len(lost)} glyphe(s) disparu(s)")
    changed = sum(1 for n in a.getGlyphOrder()
                  if n in gb and fingerprint(a, n, ga) != fingerprint(b, n, gb))
    if changed:
        problems.append(f"{changed} glyphe(s) modifié(s)")
    before, after = a.getBestCmap(), b.getBestCmap()
    if any(after.get(k) != v for k, v in before.items()) or set(after) - set(before) != {code}:
        problems.append("correspondances Unicode différentes")
    for tag in ("GSUB", "GPOS", "GDEF", "kern"):
        if (tag in a) != (tag in b):
            problems.append(f"table {tag} différente")
    return problems


def check(original, modified, codepoint, refs):
    font = TTFont(modified)
    cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
    upm = font["head"].unitsPerEm
    refs = [c for c in dict.fromkeys(refs) if ord(c) in cmap and ord(c) != codepoint]
    results = []

    def add(title, ok, detail, advice="", **data):
        results.append({"title": title, "status": "ok" if ok else "warn",
                        "detail": detail, "advice": "" if ok else advice, "data": data})

    def measure(char):
        name = cmap[ord(char)]
        pen = BoundsPen(glyphs)
        glyphs[name].draw(pen)
        if pen.bounds is None:
            return None
        x0, y0, x1, y1 = pen.bounds
        img = render(modified, char, EM)
        stroke, density = ink_stats(img)
        width = glyphs[name].width
        return {"bottom": y0, "top": y1, "width": width, "draw": x1 - x0, "left": x0, "right": width - x1,
                "stroke": stroke * upm / EM, "density": 100 * density, "img": img}

    new = measure(chr(codepoint))
    data = [m for m in map(measure, refs) if m]
    if new is None or not data:
        raise ValueError("Impossible de comparer : caractère vide ou références absentes.")

    def span(key):
        values = [m[key] for m in data]
        return min(values), max(values), median(values)

    tol = 0.02 * upm
    for key, title, setting in (("bottom", "Alignement bas", "Position verticale"),
                                ("top", "Alignement haut", "Hauteur")):
        lo, hi, mid = span(key)
        v = new[key]
        delta = mid - v
        if key == "bottom":
            advice = f"Déplacez « {setting} » d'environ {delta:+.0f}, puis revérifiez le haut."
        else:
            advice = f"Changez « {setting} » d'environ {delta:+.0f}."
        add(title, lo - tol <= v <= hi + tol,
            f"{v:.0f} (références : {lo:.0f} à {hi:.0f})", advice,
            key=key, value=v, mid=mid, spread=(hi - lo) / upm)

    lo, hi, mid = span("stroke")
    v = new["stroke"]
    add("Épaisseur des traits", 0.85 * mid <= v <= 1.15 * mid,
        f"environ {v:.0f} (références : {lo:.0f} à {hi:.0f})",
        f"{'Diminuez' if v > mid else 'Augmentez'} « Épaisseur des traits » d'environ "
        f"{abs(mid - v):.0f} (cible : {mid:.0f}).",
        key="stroke", value=v, mid=mid)

    lo, hi, mid = span("density")
    v = new["density"]
    add("Densité de noir", lo - 8 <= v <= hi + 8,
        f"{v:.0f} % (références : {lo:.0f} à {hi:.0f} %)",
        "Augmentez « Ouverture des blancs » ou diminuez l'épaisseur." if v > mid
        else "Augmentez l'épaisseur ou réduisez « Ouverture des blancs ».",
        key="density", value=v, mid=mid, upm=upm)

    lo, hi, mid = span("width")
    v = new["width"]
    add("Largeur occupée", 0.8 * lo <= v <= 1.2 * hi,
        f"{v:.0f} (références : {lo:.0f} à {hi:.0f})",
        f"{'Réduisez' if v > mid else 'Augmentez'} « Largeur du dessin » (cible : {mid:.0f} au total).",
        key="width", value=v, mid=mid, draw=new["draw"])

    values = [m[k] for m in data for k in ("left", "right")]
    lo, hi, mid = min(values), max(values), median(values)
    low, high = lo - 0.02 * upm, hi + 0.02 * upm
    add("Approches (blancs latéraux)", all(low <= new[k] <= high for k in ("left", "right")),
        f"gauche {new['left']:.0f}, droite {new['right']:.0f} (références : {lo:.0f} à {hi:.0f})",
        f"Réglez les marges signalées vers {mid:.0f}.",
        key="margin", mid=mid,
        off=[side for side, k in (("margin", "left"), ("margin_right", "right"))
             if not low <= new[k] <= high])

    big = holes(new["img"], (EM * 0.03) ** 2)
    if big:
        # Seuil élevé : un blanc gris clair reste perçu comme ouvert
        small = holes(render(modified, chr(codepoint), 16, 190), 1)
        # Si des références se bouchent aussi, la perte vient de la taille et non du dessin
        shared = False
        for char, m in zip(refs, data):
            n = holes(m["img"], (EM * 0.03) ** 2)
            if n and holes(render(modified, char, 16, 190), 1) < n:
                shared = True
        detail = f"{big} en grand, {small} à 16 px (rendu sans optimisation système)"
        if small < big and shared:
            detail += " ; des références se bouchent aussi, à juger sur la planche"
        add("Contreformes à 16 px", small >= big or shared, detail,
            "Augmentez « Ouverture des blancs » ou simplifiez le dessin.", key="holes", upm=upm)

    problems = integrity(original, modified, codepoint)
    add("Reste de la police", not problems,
        "; ".join(problems) or "contours, largeurs et correspondances inchangés",
        "Ne diffusez pas ce fichier avant d'avoir compris l'écart.", key="integrity")
    return results


def overlay(current, proposed, codepoint, path):
    """Superpose les deux dessins : noir commun, rouge actuel seul, bleu proposition seule."""
    size, char = 600, chr(codepoint)
    fonts = [ImageFont.truetype(p, size) for p in (current, proposed)]
    boxes = [f.getbbox(char, anchor="ls") for f in fonts]
    cap_font = TTFont(current)
    cap = getattr(cap_font["OS/2"], "sCapHeight", 0) if "OS/2" in cap_font else 0
    cap = (cap or 0.7 * cap_font["head"].unitsPerEm) * size / cap_font["head"].unitsPerEm
    left = min(0, *(b[0] for b in boxes)) - 40
    right = max(b[2] for b in boxes) + 40
    top = min(-cap, *(b[1] for b in boxes)) - 40
    bottom = max(0, *(b[3] for b in boxes)) + 40
    dims = (int(right - left), int(bottom - top))
    masks = []
    for font in fonts:
        mask = Image.new("1", dims, 0)
        ImageDraw.Draw(mask).text((-left, -top), char, font=font, fill=1, anchor="ls")
        masks.append(mask)
    image = Image.new("RGB", dims, "white")
    draw = ImageDraw.Draw(image)
    for y in (-top, -top - cap):
        draw.line([(0, y), (dims[0], y)], fill=(185, 190, 200))
    a, b = (m.convert("L") for m in masks)
    image.paste((200, 40, 40), mask=a)
    image.paste((35, 90, 215), mask=b)
    both = Image.composite(a, Image.new("L", dims, 0), b)
    image.paste((20, 20, 20), mask=both)
    image.save(path)
    # Part des points noirs qui diffèrent entre les deux dessins, en pourcentage
    ink = changed = 0
    for x, y in zip(a.tobytes(), b.tobytes()):
        if x or y:
            ink += 1
            changed += x != y
    return 100 * changed / ink if ink else 0.0


def figma_svg(path, codepoint):
    """SVG du caractère tel qu'il est dans la police, à l'échelle d'un texte de taille 1000."""
    font = TTFont(path)
    glyphs = font.getGlyphSet()
    name = font.getBestCmap()[codepoint]
    k = 1000 / font["head"].unitsPerEm
    bounds = BoundsPen(glyphs)
    glyphs[name].draw(bounds)
    x0, y0, x1, y1 = bounds.bounds
    pen = SVGPathPen(glyphs)
    glyphs[name].draw(TransformPen(pen, (k, 0, 0, -k, -x0 * k, y1 * k)))
    w, h = round((x1 - x0) * k, 2), round((y1 - y0) * k, 2)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}"><path fill="#000" d="{pen.getCommands()}"/></svg>')


def reference_stroke(path, refs):
    """Épaisseur de trait typique des caractères de référence d'une police, en unités."""
    font = TTFont(path)
    cmap, upm = font.getBestCmap(), font["head"].unitsPerEm
    values = [ink_stats(render(path, c, EM))[0] for c in dict.fromkeys(refs) if ord(c) in cmap]
    values = [v for v in values if v]
    return median(values) * upm / EM if values else None


def count_warnings(results):
    return sum(r["status"] == "warn" for r in results)


def suggest_settings(results):
    """Réglages (hauteur, position, marges, épaisseur) qui corrigeraient les alertes."""
    by_key = {r["data"].get("key"): r for r in results}
    bottom, top, margin = by_key["bottom"], by_key["top"], by_key["margin"]
    settings, notes = {}, []
    vertical = [r for r in (bottom, top) if r["status"] == "warn"]
    if vertical:
        # Des références de hauteurs très différentes ne donnent pas de cible fiable
        if any(r["data"]["spread"] > 0.08 for r in vertical):
            notes.append("Pas de hauteur proposée : les références ont des hauteurs différentes. "
                         "Choisissez dans « Il doit s'accorder avec » un seul type de caractère.")
        else:
            low = bottom["data"]["mid" if bottom["status"] == "warn" else "value"]
            high = top["data"]["mid" if top["status"] == "warn" else "value"]
            if high > low:
                settings.update(height=round(high - low), base=round(low))
    # Seul le côté hors plage est corrigé, pour respecter une dissymétrie voulue
    for side in margin["data"]["off"]:
        settings[side] = round(margin["data"]["mid"])
    stroke = by_key["stroke"]
    if stroke["status"] == "warn":
        delta = round(stroke["data"]["mid"] - stroke["data"]["value"])
        if delta:
            settings["weight_delta"] = delta
    width = by_key["width"]
    if width["status"] == "warn" and width["data"]["draw"] > 0:
        d = width["data"]
        target = d["mid"] - (d["value"] - d["draw"])
        if target > 0:
            settings["width_factor"] = target / d["draw"]
    # Blancs : ouverture si les contreformes se bouchent, ou noir excessif à épaisseur correcte
    density, holes_check = by_key["density"], by_key.get("holes")
    step = round(0.015 * density["data"]["upm"])
    if holes_check and holes_check["status"] == "warn":
        settings["open_delta"] = step
    elif density["status"] == "warn" and stroke["status"] == "ok" and holes_check:
        settings["open_delta"] = step if density["data"]["value"] > density["data"]["mid"] else -step
    return settings, notes


def redraw_advice(results):
    """Retouches de dessin que les réglages ne peuvent pas faire."""
    by_key = {r["data"].get("key"): r for r in results}
    advice = []

    def percent(key):
        d = by_key[key]["data"]
        return round(100 * (d["mid"] / d["value"] - 1)) if d["value"] else 0

    if by_key["stroke"]["status"] == "warn":
        p = percent("stroke")
        change = (f"multipliez leur épaisseur par environ {1 + p / 100:.1f}" if p > 60 else
                  f"{'épaississez' if p > 0 else 'affinez'}-les d'environ {abs(p)} %")
        advice.append(f"Traits : {change} avec le curseur « Épaisseur des traits » ou dans Figma.")
    if by_key["density"]["status"] == "warn":
        d = by_key["density"]["data"]
        action = ("agrandissez les blancs intérieurs ou affinez" if d["value"] > d["mid"]
                  else "ajoutez de la matière ou épaississez")
        advice.append(f"Noir : {action} (actuel {d['value']:.0f} %, typique {d['mid']:.0f} %).")
    if by_key["width"]["status"] == "warn":
        p = percent("width")
        advice.append(f"Largeur : {'élargissez' if p > 0 else 'resserrez'} le dessin d'environ {abs(p)} % "
                      "avec le curseur « Largeur du dessin » ou dans Figma.")
    if "holes" in by_key and by_key["holes"]["status"] == "warn":
        advice.append("Petites tailles : augmentez « Ouverture des blancs » ou supprimez des détails.")
    if by_key["integrity"]["status"] == "warn":
        advice.append("Reste de la police : écart détecté, ne diffusez pas le fichier.")
    return advice


def as_text(results, refs):
    warn = sum(r["status"] == "warn" for r in results)
    lines = ["Contrôle de cohérence", f"Références : {refs}",
             f"{warn} point(s) à vérifier sur {len(results)} critères", ""]
    for r in results:
        lines.append(f"[{'OK' if r['status'] == 'ok' else 'À VÉRIFIER'}] {r['title']} : {r['detail']}")
        if r["advice"]:
            lines.append(f"    Piste : {r['advice']}")
    lines += ["", "Non contrôlé : style, terminaisons, courbes, inclinaison, équilibre optique, crénage."]
    return "\n".join(lines)

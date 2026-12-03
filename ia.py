"""Connexion facultative à une IA avec vision (API au format OpenAI, dont Ollama)."""
import base64
import json
import os
import re
import ssl
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

import sys

# Dossier où l'app garde .env et certificats : à côté de l'exe une fois empaquetée
APP_DIR = (Path(sys.executable).parent if getattr(sys, "frozen", False)
           else Path(__file__).resolve().parent)
APP_ID = "glyphfit"
ENV_FILE = Path(os.environ.get("ATELIER_ENV") or APP_DIR / ".env")
LOOPBACK = ("127.0.0.1", "localhost", "::1")
COMPANY, OLLAMA = "API entreprise", "Ollama (sur ce poste)"
# nom utilisé ici -> autres noms acceptés (fichier .env ou variables d'environnement)
NAMES = {"API_BASE": ("OPENAI_API_BASE", "OPENAI_BASE_URL"),
         "API_KEY": ("ATELIER_IA_CLE", "OPENAI_API_KEY"),
         "CA_BUNDLE": ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"),
         "API_MODEL": (), "OLLAMA_MODEL": (), "SANS_PROXY": ()}

SYSTEM = """Tu es dessinateur de caractères. Tu évalues un nouveau caractère ajouté à une police.
Sur la planche, il est placé entre des caractères de référence, à plusieurs tailles.
L'intention de la personne prime sur la ressemblance avec les références : un écart voulu n'est pas un défaut.
Les mesures sont en unités de la police et sont plus fiables que ton estimation visuelle.
N'invente rien. Si l'image ne permet pas de juger un point, dis-le.
Réponds en français, uniquement avec cet objet JSON :
{"avis": "3 phrases maximum",
 "reglages": {"hauteur": null, "position": null, "marge_gauche": null, "marge_droite": null},
 "retouches": ["retouche concrète à faire dans Figma"]}
Dans "reglages", mets un nombre entier en unités de la police pour chaque valeur à changer, sinon null.
hauteur : hauteur de la forme. position : distance entre la ligne de base et le bas de la forme."""

# nom dans la réponse -> (nom dans l'application, minimum, maximum en cadratins)
SETTINGS = {"hauteur": ("height", 0.05, 1.5), "position": ("base", -0.5, 1.2),
            "marge_gauche": ("margin", -0.2, 0.5), "marge_droite": ("margin_right", -0.2, 0.5)}


def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and not name.startswith("#"):
                name = re.sub(r"[ -]+", "_", name.removeprefix("export ").strip()).upper()
                values[name] = value.strip().strip("\"'")
    return values


def settings():
    """Le fichier .env de l'application prime sur les variables d'environnement."""
    stored = read_env()
    environ = {k.upper(): v for k, v in os.environ.items()}
    result = {}
    for name, others in NAMES.items():
        found = ((source is environ, n, source.get(n)) for source in (stored, environ) for n in (name, *others))
        hit = next(((env, n, v.strip()) for env, n, v in found if v and v.strip()), None)
        result[name] = hit[2] if hit else ""
        if name == "CA_BUNDLE":
            result["_bundle_var"] = hit[1] if hit and hit[0] else ""
    return result


def studiodock():
    """Connexion et modèle que Studio Dock attribue à GlyphFit, ou None."""
    try:
        import studiodock_ia
        return studiodock_ia.pour_app(APP_ID)
    except Exception:
        return None


def public_settings():
    """Ce que la page peut connaître : jamais la clé."""
    s = settings()
    sd = studiodock()
    return {"base": s["API_BASE"], "model": s["API_MODEL"], "bundle": s["CA_BUNDLE"],
            "ollama": s["OLLAMA_MODEL"], "noproxy": s["SANS_PROXY"] == "1",
            "has_key": bool(s["API_KEY"]), "profiles": public_profiles(),
            "bundle_source": "env" if s["_bundle_var"] else "", "bundle_var": s["_bundle_var"],
            "studiodock": {"name": sd.connexion.name, "model": sd.model,
                           "host": urlsplit(sd.connexion.api_base).netloc} if sd else None}


def save(form):
    current, stored = settings(), read_env()
    values = {"API_BASE": form.get("base", ""), "API_MODEL": form.get("model", ""),
              "CA_BUNDLE": form.get("bundle", ""), "OLLAMA_MODEL": form.get("ollama", ""),
              "SANS_PROXY": "1" if form.get("noproxy") else ""}
    values = {k: str(v).strip().strip("\"'") for k, v in values.items()}
    key = str(form.get("key", "")).strip().strip("\"'")
    if any(c in v for v in (*values.values(), key) for c in "\r\n\0"):
        raise ValueError("Une valeur contient un retour à la ligne.")
    if values["API_BASE"]:
        check_url(values["API_BASE"])
    # Une clé enregistrée n'est jamais réutilisée vers une autre adresse
    if not key and stored.get("API_KEY"):
        if values["API_BASE"].rstrip("/") != current["API_BASE"].rstrip("/"):
            raise ValueError("L'adresse a changé : saisissez à nouveau la clé.")
        key = stored["API_KEY"]
    values["API_KEY"] = key
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in values.items() if v), encoding="utf-8")


def profiles():
    s = settings()
    found = []
    if s["API_BASE"]:
        found.append({"nom": COMPANY, "url": s["API_BASE"], "modele": s["API_MODEL"],
                      "cle": s["API_KEY"], "certificat": s["CA_BUNDLE"],
                      "proxy": "aucun" if s["SANS_PROXY"] == "1" else "systeme"})
    elif (sd := studiodock()) is not None:
        # Ordre de la suite : .env de l'app, puis Studio Dock
        found.append({"nom": f"{sd.connexion.name} (Studio Dock)", "url": sd.connexion.api_base,
                      "modele": sd.model, "cle": sd.connexion.api_key,
                      "certificat": sd.connexion.ca_bundle, "proxy": "systeme"})
    if s["OLLAMA_MODEL"]:
        found.append({"nom": OLLAMA, "url": "http://127.0.0.1:11434/v1",
                      "modele": s["OLLAMA_MODEL"]})
    return found


def public_profiles():
    return [{"name": p["nom"], "host": urlsplit(p["url"]).netloc,
             "local": urlsplit(p["url"]).hostname in LOOPBACK} for p in profiles()]


def check_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOOPBACK):
        raise ValueError("L'adresse doit commencer par https:// (http:// réservé à ce poste).")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Une redirection pourrait envoyer la clé et les images ailleurs
    def redirect_request(self, *args, **kwargs):
        return None


def load_ca(context, value):
    """Charge un certificat .crt, .cer ou .pem, en texte (PEM) ou binaire (DER)."""
    value = (value or "").strip().strip("\"'")
    if value:
        path = Path(os.path.expandvars(value)).expanduser()
        files = [path if path.is_absolute() else APP_DIR / path]
        if not files[0].is_file():
            raise ValueError(f"CA bundle introuvable : {files[0]}")
    else:
        # Sans chemin indiqué : les certificats posés à côté de l'application
        files = sorted(f for f in APP_DIR.iterdir()
                       if f.suffix.lower() in (".crt", ".cer") and f.is_file())
    for file in files:
        try:
            data = file.read_bytes()
            if b"-----BEGIN" in data:
                start = data.index(b"-----BEGIN")
                context.load_verify_locations(cadata=data[start:].decode("ascii", "ignore"))
            else:
                context.load_verify_locations(cadata=data)
        except (OSError, ssl.SSLError, ValueError) as e:
            raise ValueError(f"Certificat illisible ({file.name}) : {e}")


def request(profile, path, payload=None, timeout=600):
    base = profile["url"].strip().rstrip("/").removesuffix("/chat/completions")
    check_url(base)
    url = base + path
    parts = urlsplit(url)
    local = parts.hostname in LOOPBACK
    # Charge les certificats du système (dont le magasin Windows)
    context = ssl.create_default_context()
    if parts.scheme == "https":
        load_ca(context, profile.get("certificat"))
    proxy = profile.get("proxy", "systeme")
    handlers = [NoRedirect(), urllib.request.HTTPSHandler(context=context)]
    if local or proxy == "aucun":
        handlers.append(urllib.request.ProxyHandler({}))
    elif proxy != "systeme":
        handlers.append(urllib.request.ProxyHandler({"https": proxy}))
    headers = {"Content-Type": "application/json"}
    key = profile.get("cle")
    if key and not local:
        headers["Authorization"] = f"Bearer {key.strip()}"
    body = None if payload is None else json.dumps(payload).encode()
    try:
        with urllib.request.build_opener(*handlers).open(
                urllib.request.Request(url, body, headers), timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        hints = {401: "clé absente ou refusée", 403: "accès refusé", 404: "adresse ou nom de modèle inconnu"}
        detail = e.read(300).decode("utf-8", "replace")
        raise ValueError(f"L'IA répond {e.code} ({hints.get(e.code, 'erreur')}). {detail}")
    except urllib.error.URLError as e:
        reason = str(e.reason)
        if "CERTIFICATE" in reason.upper():
            raise ValueError(f"Certificat refusé. Vérifiez le chemin du CA bundle. Détail : {reason}")
        raise ValueError(f"IA injoignable : {reason}")
    except TimeoutError:
        raise ValueError("L'IA n'a pas répondu à temps.")
    except json.JSONDecodeError:
        raise ValueError("Réponse inattendue : l'adresse est-elle bien au format OpenAI ?")


def call(profile, messages, max_tokens=None):
    if not profile.get("modele"):
        raise ValueError("Indiquez le nom du modèle dans les réglages de l'IA.")
    payload = {"model": profile["modele"], "messages": messages, "temperature": 0.2, "stream": False}
    if max_tokens:
        payload["max_tokens"] = max_tokens
    try:
        answer = request(profile, "/chat/completions", payload)
    except ValueError as e:
        # Certaines API refusent une longueur trop grande : on réessaie sans
        if max_tokens and "max_tokens" in str(e):
            payload.pop("max_tokens")
            answer = request(profile, "/chat/completions", payload)
        else:
            raise
    try:
        return answer["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("Réponse inattendue : l'adresse est-elle bien au format OpenAI ?")


def test():
    """Vérifie l'adresse, la clé et le certificat en demandant la liste des modèles."""
    found = profiles()
    if not found:
        raise ValueError("Renseignez API_base, ou un modèle Ollama.")
    answer = request(found[0], "/models", timeout=30)
    try:
        return sorted(str(m["id"]) for m in answer["data"])
    except (KeyError, TypeError):
        raise ValueError("Connexion établie, mais la liste des modèles est illisible.")


SYSTEM_SVG = """Tu es dessinateur de caractères. On te donne le SVG d'un caractère, la planche où il est
placé entre des caractères de la police, des mesures et des retouches demandées.
Applique uniquement les retouches demandées. Conserve l'identité du signe, le viewBox et tout le reste.
Réponds uniquement avec le code SVG complet :
- de préférence des éléments <path> remplis en noir ;
- aucun texte, image, masque, dégradé ni fond ;
- les traits sont des formes fermées, sans superposition ;
- les trous sont des sous-chemins du même path, avec fill-rule="evenodd" ;
- le moins de points possible, courbes lisses.
La taille, la position et les marges sont réglées par l'application : agrandir, déplacer ou changer
le viewBox n'a aucun effet. Pour toute retouche, modifie les coordonnées des tracés eux-mêmes.
Exemple : pour épaissir un trait, éloigne ses deux bords ; pour un trou, rapproche ses bords."""


RAW_FILE = APP_DIR / "derniere-reponse-ia.txt"
SHAPES = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line"}
IGNORED = {"title", "desc", "metadata", "defs", "style"}
INHERITED = ("fill", "stroke", "stroke-width", "fill-rule", "opacity", "fill-opacity",
             "stroke-linejoin", "stroke-linecap")


def _matrix(text):
    """Transformation SVG (matrix, translate, scale, rotate, skewX, skewY) en matrice affine."""
    import math
    m = (1, 0, 0, 1, 0, 0)

    def mul(a, b):
        return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
                a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
                a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])
    for name, args in re.findall(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", args)]
        if name == "matrix" and len(v) == 6:
            t = tuple(v)
        elif name == "translate" and v:
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate" and v:
            r = math.radians(v[0])
            t = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3:
                t = mul(mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX" and v:
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY" and v:
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = mul(m, t)
    return m


def _num(value, default=0.0):
    found = re.match(r"\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)", str(value or ""))
    return float(found.group(1)) if found else default


def _shape_d(tag, e):
    """Forme simple en tracé « d »."""
    g = lambda k, d=0.0: _num(e.get(k), d)
    if tag == "path":
        return e.get("d", "")
    if tag == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        rx = g("rx", None) if e.get("rx") else None
        ry = g("ry", None) if e.get("ry") else None
        rx, ry = rx if rx is not None else (ry or 0), ry if ry is not None else (rx or 0)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if w <= 0 or h <= 0:
            return ""
        if not rx or not ry:
            return f"M{x} {y}H{x + w}V{y + h}H{x}Z"
        return (f"M{x + rx} {y}H{x + w - rx}A{rx} {ry} 0 0 1 {x + w} {y + ry}V{y + h - ry}"
                f"A{rx} {ry} 0 0 1 {x + w - rx} {y + h}H{x + rx}A{rx} {ry} 0 0 1 {x} {y + h - ry}"
                f"V{y + ry}A{rx} {ry} 0 0 1 {x + rx} {y}Z")
    if tag in ("circle", "ellipse"):
        cx, cy = g("cx"), g("cy")
        rx = g("r") if tag == "circle" else g("rx")
        ry = g("r") if tag == "circle" else g("ry")
        if rx <= 0 or ry <= 0:
            return ""
        return (f"M{cx - rx} {cy}A{rx} {ry} 0 1 0 {cx + rx} {cy}"
                f"A{rx} {ry} 0 1 0 {cx - rx} {cy}Z")
    if tag in ("polygon", "polyline"):
        pts = re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", e.get("points", ""))
        pairs = [f"{pts[i]} {pts[i + 1]}" for i in range(0, len(pts) - 1, 2)]
        if len(pairs) < 2:
            return ""
        return "M" + "L".join(pairs) + ("Z" if tag == "polygon" else "")
    if tag == "line":
        return f"M{g('x1')} {g('y1')}L{g('x2')} {g('y2')}"
    return ""


def _style(e, inherited):
    attrs = dict(inherited)
    for k in INHERITED:
        if e.get(k) is not None:
            attrs[k] = e.get(k)
    for part in (e.get("style") or "").split(";"):
        k, sep, v = part.partition(":")
        if sep and k.strip() in INHERITED:
            attrs[k.strip()] = v.strip()
    return attrs


def _paint(value):
    """« ink » (noir ou couleur), « white » (sert à creuser) ou None."""
    v = (value or "").strip().lower().replace(" ", "")
    if v in ("", "none", "transparent") or v.startswith("url("):
        return None
    if v in ("white", "#fff", "#ffffff", "#ffff", "#ffffffff", "rgb(255,255,255)"):
        return "white"
    return "ink"


def clean_svg(text):
    """Convertit le SVG de l'IA en un seul tracé rempli : formes, contours, transformations
    et formes blanches (qui creusent) sont pris en compte. Refuse textes, images et liens."""
    import pathops
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path.parser import parse_path
    text = re.sub(r"(?s)^.*</think>", "", text or "")
    found = re.search(r"(?s)<svg\b.*</svg>", text)
    if not found:
        if re.search(r"<svg\b", text):
            raise ValueError("La réponse de l'IA est coupée avant la fin du SVG. "
                             "Demandez une retouche plus simple, ou réessayez.")
        raise ValueError("L'IA a répondu sans code SVG.")
    source = found.group(0)
    if len(source) > 300_000 or "<!DOCTYPE" in source or "<!ENTITY" in source:
        raise ValueError("SVG proposé refusé (trop volumineux ou contenu interdit).")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as e:
        raise ValueError(f"Le SVG renvoyé par l'IA est mal formé ({e}).")
    ink, holes, count = pathops.Path(), pathops.Path(), 0

    def add(target, path):
        return pathops.op(target, path, pathops.PathOp.UNION)

    def walk(element, matrix, inherited):
        nonlocal ink, holes, count
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in IGNORED:
            return
        if tag not in SHAPES and tag not in ("svg", "g"):
            raise ValueError(f"Le SVG de l'IA contient un élément <{tag}> qui ne peut pas "
                             "devenir un caractère (texte, image, dégradé…). Réessayez.")
        m = matrix
        if element is not root:
            t = _matrix(element.get("transform"))
            m = (m[0] * t[0] + m[2] * t[1], m[1] * t[0] + m[3] * t[1],
                 m[0] * t[2] + m[2] * t[3], m[1] * t[2] + m[3] * t[3],
                 m[0] * t[4] + m[2] * t[5] + m[4], m[1] * t[4] + m[3] * t[5] + m[5])
        attrs = _style(element, inherited)
        if _num(attrs.get("opacity"), 1) == 0:
            return
        if tag in SHAPES:
            d = _shape_d(tag, element)
            if not d.strip():
                return
            outline = pathops.Path()
            try:
                parse_path(d, TransformPen(outline.getPen(), m))
            except Exception:
                raise ValueError("Le SVG de l'IA contient un tracé illisible. Réessayez.")
            fill = _paint(attrs.get("fill", "#000")) if tag not in ("line", "polyline") or \
                attrs.get("fill") else None
            if _num(attrs.get("fill-opacity"), 1) == 0:
                fill = None
            if fill:
                filled = pathops.Path(outline)
                filled.fillType = (pathops.FillType.EVEN_ODD if attrs.get("fill-rule") == "evenodd"
                                   else pathops.FillType.WINDING)
                filled = pathops.simplify(filled)
                if fill == "white":
                    holes = add(holes, filled)
                else:
                    ink = pathops.op(add(ink, filled), holes, pathops.PathOp.DIFFERENCE)
                count += 1
            stroke = _paint(attrs.get("stroke"))
            width = _num(attrs.get("stroke-width"), 1) * abs(m[0] * m[3] - m[1] * m[2]) ** 0.5
            if stroke and width > 0:
                band = pathops.Path(outline)
                caps = {"round": pathops.LineCap.ROUND_CAP, "square": pathops.LineCap.SQUARE_CAP}
                joins = {"round": pathops.LineJoin.ROUND_JOIN, "bevel": pathops.LineJoin.BEVEL_JOIN}
                band.stroke(width, caps.get(attrs.get("stroke-linecap"), pathops.LineCap.BUTT_CAP),
                            joins.get(attrs.get("stroke-linejoin"), pathops.LineJoin.MITER_JOIN), 4)
                band.convertConicsToQuads()
                band = pathops.simplify(band)
                if stroke == "white":
                    holes = add(holes, band)
                else:
                    ink = add(ink, band)
                count += 1
            return
        for child in element:
            walk(child, m, attrs)

    walk(root, (1, 0, 0, 1, 0, 0), {})
    # Une forme blanche dessinée par-dessus creuse ce qui est dessous
    ink = pathops.simplify(pathops.op(ink, holes, pathops.PathOp.DIFFERENCE), clockwise=False)
    pen = SVGPathPen(None)
    ink.draw(pen)
    d = pen.getCommands()
    if not count or not d:
        raise ValueError("Le SVG de l'IA ne contient aucune forme visible.")
    x0, y0, x1, y1 = ink.bounds
    w, h = round(x1 - x0, 3) or 1, round(y1 - y0, 3) or 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.3f} {y0:.3f} {w} {h}">'
            f'<path fill-rule="evenodd" d="{d}"/></svg>')


def png_part(data):
    return {"type": "image_url",
            "image_url": {"url": "data:image/png;base64," + base64.b64encode(data).decode()}}


def ask_svg(name, sheet, context_text, svg):
    profile = next((p for p in profiles() if p["nom"] == name), None)
    if not profile:
        raise ValueError("IA non configurée.")
    if len(svg) > 100_000:
        raise ValueError("Votre SVG est trop volumineux pour l'IA : simplifiez-le dans Figma.")
    answer = call(profile, [
        {"role": "system", "content": SYSTEM_SVG},
        {"role": "user", "content": [
            {"type": "text", "text": context_text + "\n\nSVG actuel :\n" + svg},
            png_part(sheet)]}], max_tokens=8000)
    try:
        RAW_FILE.write_text(answer or "", encoding="utf-8")
    except OSError:
        pass
    try:
        return clean_svg(answer)
    except ValueError as e:
        raise ValueError(f"{e} Réponse complète de l'IA : {RAW_FILE.name}, dans le dossier de l'application.")


def parse(text, upm):
    text = re.sub(r"(?s)^.*</think>", "", text or "")
    start = text.find("{")
    try:
        data = json.JSONDecoder().raw_decode(text[start:])[0] if start >= 0 else None
        assert isinstance(data, dict)
    except (ValueError, AssertionError):
        # Réponse hors format : on la montre telle quelle, sans réglages
        return {"opinion": text.strip()[:3000] or "Réponse vide.", "settings": {}, "redraw": [],
                "ignored": ["Réponse hors format : aucun réglage repris."]}
    settings, ignored = {}, []
    raw = data.get("reglages") if isinstance(data.get("reglages"), dict) else {}
    for label, (key, low, high) in SETTINGS.items():
        v = raw.get(label)
        if v is None:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool) and low * upm <= v <= high * upm:
            settings[key] = round(v)
        else:
            ignored.append(f"Valeur ignorée pour {label} : {str(v)[:40]}")
    redraw = data.get("retouches") if isinstance(data.get("retouches"), list) else []
    return {"opinion": str(data.get("avis", ""))[:3000], "settings": settings,
            "redraw": [str(x)[:500] for x in redraw[:10]], "ignored": ignored}


def ask(name, sheet, context_text, upm):
    profile = next((p for p in profiles() if p["nom"] == name), None)
    if not profile:
        raise ValueError("IA non configurée.")
    image = "data:image/png;base64," + base64.b64encode(sheet).decode()
    return parse(call(profile, [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": [{"type": "text", "text": context_text},
                                     {"type": "image_url", "image_url": {"url": image}}]}]), upm)

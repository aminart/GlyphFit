"""GlyphFit : ajouter un caractère à une police et vérifier qu'il s'y intègre.

Application de la suite Studio Dock (contrat commun : --port, --no-browser, --version, GET /health).
Lancement : python app.py
"""
import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median

# Exe sans console : pas de sortie standard, on l'envoie nulle part
for _stream in ("stdout", "stderr"):
    if getattr(sys, _stream) is None:
        setattr(sys, _stream, open(os.devnull, "w", encoding="utf-8"))

if sys.argv[1:2] == ["--run-script"]:
    import runpy
    _script = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / sys.argv[2]
    sys.argv = [str(_script), *sys.argv[3:]]
    runpy.run_path(str(_script), run_name="__main__")
    sys.exit(0)

try:
    import pathops  # noqa: F401  (utilisé par ajouter_glyphe.py)
    import PIL  # noqa: F401
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
except ImportError as e:
    sys.exit(f"Bibliothèque manquante ({e.name}). Lancez :\n"
             "python -m pip install fonttools skia-pathops pillow")

FROZEN = getattr(sys, "frozen", False)
# Fichiers livrés avec l'app (dans l'exe : dossier temporaire de PyInstaller)
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_ID, APP_NAME, DEFAULT_PORT = "glyphfit", "GlyphFit", 8130
VERSION = (HERE / "VERSION").read_text(encoding="utf-8").strip() if (HERE / "VERSION").exists() else "0.0.0"
sys.path.insert(0, str(HERE))
import coherence  # noqa: E402
import ia  # noqa: E402
PORT = DEFAULT_PORT
MAX_BODY = 80 * 1024 * 1024
UNCHANGED = 0.5  # en dessous (% des points noirs), deux dessins sont jugés identiques


def run(script, args, cwd):
    # Dans l'exe, sys.executable est l'exe lui-même : il relance le script demandé (--run-script)
    cmd = [sys.executable, "--run-script", script, *args] if FROZEN else [sys.executable, str(HERE / script), *args]
    r = subprocess.run(cmd, cwd=cwd,
                       capture_output=True, encoding="utf-8", errors="replace", timeout=120,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode:
        lines = r.stderr.strip().splitlines()
        raise ValueError(lines[-1] if lines else "Échec du traitement.")
    return r.stdout


def safe_name(name):
    name = re.sub(r"[^\w .-]", "_", Path(name.replace("\\", "/")).name).strip(" .")
    if Path(name).suffix.lower() not in (".ttf", ".otf"):
        raise ValueError("Seuls les fichiers .ttf et .otf sont acceptés.")
    return name


def number(value):
    return None if value in (None, "") else float(value)


def high_preset(font, cap):
    """Réglages d'un signe placé en hauteur, d'après les exposants de la police."""
    cmap, glyphs, upm = font.getBestCmap(), font.getGlyphSet(), font["head"].unitsPerEm
    for group in ("¹²³", "°ªº"):
        found = []
        for char in group:
            if ord(char) not in cmap:
                continue
            glyph, pen = glyphs[cmap[ord(char)]], BoundsPen(glyphs)
            glyph.draw(pen)
            if pen.bounds:
                x0, y0, x1, y1 = pen.bounds
                found.append((char, y1 - y0, y0, x0, glyph.width - x1))
        if found:
            height, base, left, right = (round(median(f[i] for f in found)) for i in range(1, 5))
            return {"refs": "".join(f[0] for f in found), "height": height, "base": base,
                    "margin": left, "margin_right": right}
    height = round(0.45 * cap)
    return {"refs": "", "height": height, "base": cap - height,
            "margin": round(0.04 * upm), "margin_right": round(0.04 * upm)}


def info(req):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / safe_name(req["name"])
        src.write_bytes(base64.b64decode(req["data"]))
        try:
            f = TTFont(src)
            f["head"], f["cmap"]
        except Exception:
            raise ValueError("fichier illisible : ce n'est pas une police .ttf ou .otf valide")
        with f:
            os2 = f["OS/2"] if "OS/2" in f else None
            cap = getattr(os2, "sCapHeight", 0) or round(0.7 * f["head"].unitsPerEm)
            # Angle d'italique de la police : négatif quand elle penche à droite
            angle = -float(getattr(f["post"], "italicAngle", 0) or 0) if "post" in f else 0.0
            return {"upm": f["head"].unitsPerEm, "cap": cap, "high": high_preset(f, cap),
                    "italic": round(angle, 2),
                    "version": f"{f['head'].fontRevision:.3f}",
                    "variable": "fvar" in f}


def set_version(path, version):
    if not re.fullmatch(r"\d{1,4}\.\d{1,3}", version):
        raise ValueError("Version attendue au format 1.001")
    f = TTFont(path, recalcBBoxes=False)
    f["head"].fontRevision = float(version)
    for rec in f["name"].names:
        if rec.nameID == 5:
            rec.string = f"Version {version}"
    f.save(path)


def build(item, req, tmp):
    """Produit la police modifiée, la planche et les mesures d'une graisse."""
    tmp.mkdir()
    name = safe_name(item["name"])
    src, svg = tmp / ("source-" + name), tmp / "symbole.svg"
    out = tmp / name
    src.write_bytes(base64.b64decode(item["data"]))
    if not item.get("svg"):
        raise ValueError("Aucun SVG pour cette police.")
    svg.write_text(item["svg"], encoding="utf-8")
    code = req["code"].strip().upper()
    if not re.fullmatch(r"U\+[0-9A-F]{4,6}", code) or int(code[2:], 16) > 0x10FFFF:
        raise ValueError("Code attendu au format U+E000")
    args = [str(src), str(svg), code, str(out)]
    for flag, key in (("--hauteur", "height"), ("--base", "base"), ("--marge", "margin"),
                      ("--marge-droite", "margin_right"),
                      ("--graisse", "weight"), ("--inclinaison", "slant"),
                      ("--largeur", "width_pct"), ("--ouverture", "open")):
        v = number(item.get(key))
        if v is not None:
            if key == "height" and v <= 0:
                raise ValueError("La hauteur doit être positive.")
            args.append(f"{flag}={v}")
    run("ajouter_glyphe.py", args, tmp)
    if req.get("version"):
        set_version(out, req["version"].strip())
    refs = req.get("refs") or "HOEno0"
    run("controle_glyphe.py", [str(out), code, f"--refs={refs}"], tmp)
    checks = coherence.check(str(src), str(out), int(code[2:], 16), refs)
    return name, out.read_bytes(), (tmp / "planche.png").read_bytes(), \
        (tmp / "mesures.txt").read_text(encoding="utf-8"), checks


def optimise(req, checks, tmp):
    """Essaie les réglages proposés et ne les retient que s'ils réduisent les alertes."""
    item, current, best = dict(req["item"]), checks, None
    before = coherence.count_warnings(checks)
    _, notes = coherence.suggest_settings(checks)
    for attempt in range(3):
        settings, _ = coherence.suggest_settings(current)
        if "weight_delta" in settings:
            limit = 0.08 * info(req["item"])["upm"]
            weight = (number(item.get("weight")) or 0) + settings.pop("weight_delta")
            settings["weight"] = round(max(-limit, min(limit, weight)))
        if "width_factor" in settings:
            pct = (number(item.get("width_pct")) or 100) * settings.pop("width_factor")
            settings["width_pct"] = round(max(30, min(200, pct)))
        if "open_delta" in settings:
            limit = 0.05 * info(req["item"])["upm"]
            opening = (number(item.get("open")) or 0) + settings.pop("open_delta")
            settings["open"] = round(max(-limit, min(limit, opening)))
        if not settings:
            break
        item.update(settings)
        current = build(item, req, tmp / f"essai{attempt}")[4]
        after = coherence.count_warnings(current)
        if after < (best["after"] if best else before):
            changed = {k: item[k] for k in ("height", "base", "margin", "margin_right", "weight",
                                                 "width_pct", "open", "slant")
                       if item.get(k) != req["item"].get(k)}
            best = {"settings": changed, "after": after, "checks": current}
    final = best["checks"] if best else checks
    return {"before": before, "after": best["after"] if best else before,
            "settings": best["settings"] if best else {},
            "redraw": coherence.redraw_advice(final), "notes": notes}


def preview(req):
    req = {**req, "version": ""}  # la version ne sert qu'à l'export
    with tempfile.TemporaryDirectory() as tmp:
        _, font, sheet, report, checks = build(req["item"], req, Path(tmp) / "a")
        b64 = lambda b: base64.b64encode(b).decode()
        return {"font": b64(font), "sheet": b64(sheet), "report": report, "checks": checks,
                "figma": coherence.figma_svg(str(Path(tmp) / "a" / safe_name(req["item"]["name"])),
                                             int(req["code"].strip()[2:], 16)),
                "optim": optimise(req, checks, Path(tmp))}


def ia_config(req):
    return ia.public_settings()


def ia_save(req):
    ia.save(req)
    result = ia.public_settings()
    if req.get("test"):
        try:
            result["models"] = ia.test()
        except ValueError as e:
            result["test_error"] = str(e)
    return result


def ia_advice(req):
    """Demande un avis à l'IA, puis mesure les réglages qu'elle propose."""
    req = {**req, "version": ""}  # la version ne sert qu'à l'export
    with tempfile.TemporaryDirectory() as tmp:
        _, _, sheet, report, checks = build(req["item"], req, Path(tmp) / "a")
        upm = info(req["item"])["upm"]
        item = req["item"]
        context = "\n".join([
            "Intention : " + (str(req.get("intention", "")).strip()[:2000] or "non précisée"),
            "Réglages actuels (auto = valeur par défaut) : " + ", ".join(
                f"{label} {item.get(key) or 'auto'}" for label, (key, _, _) in ia.SETTINGS.items()),
            report, coherence.as_text(checks, req.get("refs") or "HOEno0")])
        answer = ia.ask(req.get("profile"), sheet, context, upm)
        answer["before"] = answer["after"] = coherence.count_warnings(checks)
        if answer["settings"]:
            try:
                tested = build({**item, **answer["settings"]}, req, Path(tmp) / "b")[4]
                answer["after"] = coherence.count_warnings(tested)
            except ValueError as e:
                answer["settings"] = {}
                answer["ignored"].append(f"Réglages proposés inapplicables : {e}")
        return answer


def ia_svg(req):
    """Demande un SVG corrigé à l'IA et le compare au dessin actuel."""
    req = {**req, "version": ""}  # la version ne sert qu'à l'export
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        item = req["item"]
        name, _, sheet, report, checks = build(item, req, tmp / "a")
        wanted = [str(x)[:500] for x in req.get("retouches", [])][:10]
        extra = str(req.get("extra", "")).strip()[:1000]
        if not wanted and not extra:
            raise ValueError("Cochez au moins une retouche ou écrivez une consigne.")
        context = "\n".join([
            "Intention : " + (str(req.get("intention", "")).strip()[:2000] or "non précisée"),
            "Retouches demandées :", *(f"- {x}" for x in wanted + ([extra] if extra else [])),
            "", report, coherence.as_text(checks, req.get("refs") or "HOEno0")])
        code = int(req["code"].strip()[2:], 16)
        old = str(tmp / "a" / name)
        # Un second essai si l'IA renvoie un dessin identique
        for attempt in (1, 2):
            svg = ia.ask_svg(req.get("profile"), sheet, context, item.get("svg", ""))
            folder = tmp / f"essai{attempt}"
            try:
                _, _, new_sheet, _, new_checks = build({**item, "svg": svg}, req, folder)
            except Exception as e:
                raise ValueError(f"Le SVG proposé est inutilisable : {e}. Réessayez.")
            new = str(folder / name)
            difference = coherence.overlay(old, new, code, tmp / "overlay.png")
            if difference >= UNCHANGED:
                break
            context += ("\n\nATTENTION : ta réponse précédente donnait exactement le même dessin. "
                        "Modifie les coordonnées des tracés pour appliquer les retouches.")
        b64 = lambda b: base64.b64encode(b).decode()
        return {"svg": svg, "difference": difference, "unchanged": difference < UNCHANGED,
                "figma": coherence.figma_svg(new, code),
                "overlay": b64((tmp / "overlay.png").read_bytes()),
                "sheets": [b64(sheet), b64(new_sheet)], "checks": [checks, new_checks]}


def specimen_page(fonts, code, version, refs):
    """Page autonome (polices intégrées) pour vérifier et faire valider le caractère."""
    import html
    char = chr(int(code[2:], 16))
    esc = html.escape
    faces, blocks = [], []
    for i, (name, data) in enumerate(fonts):
        fmt = "opentype" if name.lower().endswith(".otf") else "truetype"
        faces.append(f"@font-face{{font-family:'g{i}';src:url(data:font/{fmt};base64,"
                     f"{base64.b64encode(data).decode()}) format('{fmt}')}}")
        sample = " ".join(f"{r}{char}{r}" for r in refs[:5])
        blocks.append(f"""<section><h2>{esc(name)}</h2>
<p class="big" style="font-family:g{i}">{esc(char)}</p>
<p style="font-family:g{i};font-size:48px">{esc(sample)}</p>
<p style="font-family:g{i};font-size:24px">{esc(sample)}</p>
<p style="font-family:g{i};font-size:16px">{esc(sample)} — 16 px</p>
<p style="font-family:g{i};font-size:12px">{esc(sample)} — 12 px</p>
<p class="edit" contenteditable="true" style="font-family:g{i}">Texte libre : modifiez-moi. {esc(char)}</p></section>""")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Page de test {esc(code)} · GlyphFit</title><style>{''.join(faces)}
body{{margin:0;padding:32px;font:15px/1.5 Roboto,Arial,sans-serif;color:#1b1d2a;background:#f5f6f9}}
main{{max-width:1100px;margin:0 auto;display:grid;gap:24px}}
section,header{{background:#fff;border:1px solid #e2e4ec;border-radius:14px;padding:24px}}
h1{{margin:0 0 8px;font-size:28px}}h2{{margin:0 0 12px;font-size:17px}}p{{margin:8px 0}}
.big{{font-size:160px;line-height:1;margin:0}}
.edit{{font-size:28px;padding:8px;border:1px dashed #a9afc4;border-radius:8px}}
code{{background:#eef0fb;padding:2px 6px;border-radius:6px}}
ol{{margin:8px 0;padding-left:20px}}
</style></head><body><main>
<header><h1>Page de test du caractère {esc(code)}</h1>
<p>Préparée avec GlyphFit · version de la police {esc(version or "inchangée")} · {len(fonts)} graisse(s). Les polices sont intégrées à cette page : elle
s'ouvre sur n'importe quel poste, sans rien installer.</p>
<p>À valider : même hauteur et même graisse que les caractères voisins, rien qui « saute » à l'œil dans le texte.</p>
<p><strong>Taper le caractère :</strong></p>
<ol><li>Word et Outlook : tapez <code>{esc(code[2:])}</code> puis <kbd>Alt + X</kbd>.</li>
<li>Partout : copiez-le ici <code style="font-family:g0;font-size:20px">{esc(char)}</code>, puis épinglez-le avec <kbd>Win + V</kbd>.</li>
<li>Le texte doit être composé avec cette police : sinon, un carré vide s'affiche.</li></ol></header>
{''.join(blocks)}
</main></body></html>"""


def stems(req):
    """Épaisseur de référence de chaque graisse, pour reporter l'épaisseur proportionnellement."""
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for item in req["items"]:
            path = Path(tmp) / safe_name(item["name"])
            path.write_bytes(base64.b64decode(item["data"]))
            out[item["name"]] = coherence.reference_stroke(str(path), req.get("refs") or "HOEno0")
    return out


def export(req):
    buf = io.BytesIO()
    code = req["code"].strip().upper()
    note = ["Livraison de police", "", f"Caractère ajouté : {code}",
            f"Version : {req.get('version') or 'inchangée'}", "Fichiers :"]
    seen, specimen = set(), []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, item in enumerate(req["items"]):
            try:
                name, font, sheet, report, checks = build(item, req, Path(tmp) / str(i))
            except ValueError as e:
                raise ValueError(f"{item['name']} : {e}")
            if name.lower() in seen:
                raise ValueError(f"Deux polices portent le nom {name}.")
            seen.add(name.lower())
            z.writestr(f"polices/{name}", font)
            specimen.append((name, font))
            if req.get("woff2"):
                try:
                    import brotli  # noqa: F401
                except ImportError:
                    raise ValueError("Pour la version web (.woff2), installez d'abord le module brotli : "
                                     "python -m pip install brotli")
                web = TTFont(io.BytesIO(font))
                web.flavor = "woff2"
                out = io.BytesIO()
                web.save(out)
                z.writestr(f"polices/web/{Path(name).stem}.woff2", out.getvalue())
            z.writestr(f"controle/{name}/planche.png", sheet)
            z.writestr(f"controle/{name}/mesures.txt", report)
            z.writestr(f"controle/{name}/symbole.svg", item["svg"])
            z.writestr(f"controle/{name}/coherence.txt",
                       coherence.as_text(checks, req.get("refs") or "HOEno0"))
            warnings = sum(c["status"] == "warn" for c in checks)
            settings = ", ".join(f"{label} {item.get(k) or ({'weight': 0, 'open': 0, 'width_pct': 100, 'slant': 0}.get(k, 'auto'))}" for label, k in
                                 (("hauteur", "height"), ("base", "base"),
                                  ("marge gauche", "margin"), ("marge droite", "margin_right"),
                                  ("épaisseur", "weight"), ("largeur %", "width_pct"),
                                  ("ouverture", "open"), ("inclinaison °", "slant")))
            note.append(f"- {name} ({settings}) : {warnings} point(s) de cohérence à vérifier")
        note += ["", "page-de-test.html : à ouvrir dans un navigateur pour vérifier et faire valider.",
                 "saisie/ : façons de taper le caractère (si l'option est cochée).",
                 "", "Limites : aucun crénage créé pour le nouveau caractère ;",
                 "signature numérique supprimée si elle existait.",
                 "À faire : test d'installation et validation typographique."]
        z.writestr("note-de-livraison.txt", "\n".join(note))
        if req.get("keys", True):
            hexa = code[2:]
            z.writestr(f"saisie/raccourci-{hexa}.ahk",
                       "; GlyphFit : tape le caractère " + code + " avec Alt + Maj + G\r\n"
                       "; Nécessite AutoHotkey v2 (https://www.autohotkey.com). Double-cliquez sur ce fichier pour l'activer.\r\n"
                       "#Requires AutoHotkey v2.0\r\n"
                       "!+g::Send \"{U+" + hexa + "}\"\r\n")
            z.writestr("saisie/comment-taper-le-caractere.txt", "\r\n".join([
                f"Taper le caractère {code}", "",
                "Le texte doit être composé avec la police livrée : sinon, un carré vide s'affiche.", "",
                f"Word, Outlook, WordPad : tapez {hexa} puis Alt + X.",
                "Partout sous Windows : copiez le caractère depuis page-de-test.html, puis épinglez-le",
                "  dans le presse-papiers (Win + V) pour le retrouver à tout moment.",
                f"Raccourci Alt + Maj + G : installez AutoHotkey v2, puis ouvrez raccourci-{hexa}.ahk.",
                "  Pour l'activer au démarrage, placez-le dans le dossier shell:startup.",
                "Office : Fichier > Options > Vérification > Options de correction automatique,",
                "  remplacer par exemple ::glyphe par le caractère (copié-collé).",
                "Mac : Réglages Système > Clavier > Remplacements de texte, même principe."]))
        z.writestr("page-de-test.html", specimen_page(specimen, code, req.get("version") or "",
                                                       req.get("refs") or "HOEno0"))
    return {"zip": base64.b64encode(buf.getvalue()).decode()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def send(self, status, body, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # Aucune ressource externe : la page ne peut parler qu'à ce serveur local
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; img-src data:")
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # la page a abandonné la demande (bouton Arrêter, rechargement)

    def do_GET(self):
        if self.path == "/health":
            # Contrat Studio Dock : répond dès que le serveur tourne, même sans IA configurée
            body = json.dumps({"status": "ok", "app": APP_ID, "name": APP_NAME, "version": VERSION}).encode()
            return self.send(200, body, "application/json")
        if not self.local() or self.path != "/":
            return self.send(404, b"", "text/plain")
        self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        route = {"/info": info, "/preview": preview, "/export": export,
                 "/ia-config": ia_config, "/ia": ia_advice,
                 "/ia-save": ia_save, "/ia-svg": ia_svg,
                 "/stems": stems}.get(self.path)
        # L'en-tête dédié empêche un autre site web d'appeler l'application
        if not self.local() or not route or self.headers.get("X-Atelier") != "1":
            return self.send(403, b"", "text/plain")
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size > MAX_BODY:
                raise ValueError("Fichiers trop volumineux.")
            result, status = route(json.loads(self.rfile.read(size))), 200
        except Exception as e:
            result, status = {"error": str(e) or type(e).__name__}, 400
        self.send(status, json.dumps(result).encode(), "application/json")


def health_of(port):
    """Réponse de /health sur ce port, ou None."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return json.load(r)
    except Exception:
        return None


def main():
    import argparse
    p = argparse.ArgumentParser(prog=APP_NAME, description="Ajouter un caractère à une police.")
    p.add_argument("--port", type=int, default=None, help=f"port local (défaut {DEFAULT_PORT})")
    p.add_argument("--no-browser", "--sans-navigateur", action="store_true", help="ne pas ouvrir le navigateur")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    args = p.parse_args()
    global PORT
    PORT = args.port or DEFAULT_PORT
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        other = health_of(PORT)
        if other and other.get("app") == APP_ID:
            print(f"{APP_NAME} tourne déjà : {url}")
            if not args.no_browser:
                webbrowser.open(url)
            sys.exit(0)
        if args.port:
            print(f"Le port {PORT} est déjà pris par une autre application.", file=sys.stderr)
            sys.exit(2)  # contrat Studio Dock : port imposé, jamais de repli silencieux
        # Lancée seule (double-clic) : un port libre
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        PORT = server.server_address[1]
        url = f"http://127.0.0.1:{PORT}/"
    print(f"{APP_NAME} {VERSION} : {url}\nCtrl+C pour arrêter.")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

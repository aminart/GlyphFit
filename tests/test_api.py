"""API locale : en-tête obligatoire, aperçu, export complet."""
import base64
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

import pytest

import app


@pytest.fixture
def serveur():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    app.PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{app.PORT}"
    srv.shutdown()


def appel(base, chemin, corps, entete=True):
    h = {"Content-Type": "application/json"}
    if entete:
        h["X-Atelier"] = "1"
    req = urllib.request.Request(base + chemin, json.dumps(corps).encode(), h)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def test_refus_sans_en_tete(serveur):
    with pytest.raises(urllib.error.HTTPError) as e:
        appel(serveur, "/info", {}, entete=False)
    assert e.value.code == 403


def test_apercu_et_export(serveur, ttf, italic, svg):
    items = []
    for f in (ttf, italic):
        data = base64.b64encode(f.read_bytes()).decode()
        info = appel(serveur, "/info", {"name": f.name, "data": data})
        items.append({"name": f.name, "data": data, "svg": svg.read_text()})
    assert info["italic"] == 12.0
    commun = {"code": "U+E000", "refs": "HENOZ"}
    apercu = appel(serveur, "/preview", {**commun, "item": items[0]})
    assert len(apercu["checks"]) == 8 and apercu["sheet"]
    r = appel(serveur, "/export", {**commun, "version": "1.234", "items": items, "woff2": True, "keys": True})
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(r["zip"])))
    noms = z.namelist()
    for attendu in ("polices/Essai-Regular.ttf", "polices/web/Essai-Regular.woff2", "page-de-test.html",
                    "saisie/raccourci-E000.ahk", "note-de-livraison.txt"):
        assert attendu in noms
    assert "GlyphFit" in z.read("page-de-test.html").decode()

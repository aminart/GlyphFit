import subprocess
import sys

import pytest
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont

import coherence
from conftest import ROOT


def ajouter(src, svg, out, *options):
    return subprocess.run([sys.executable, str(ROOT / "ajouter_glyphe.py"), str(src), str(svg), "U+E000", str(out),
                           *options], capture_output=True, text=True)


@pytest.mark.parametrize("police", ["ttf", "otf"])
def test_ajout_sans_toucher_au_reste(police, request, svg, tmp_path):
    src = request.getfixturevalue(police)
    avant = src.read_bytes()
    out = tmp_path / f"sortie{src.suffix}"
    r = ajouter(src, svg, out, "--hauteur=700")
    assert r.returncode == 0, r.stderr
    assert src.read_bytes() == avant, "l'original ne doit jamais être modifié"
    font = TTFont(out)
    assert 0xE000 in font.getBestCmap()
    assert coherence.integrity(str(src), str(out), 0xE000) == []
    glyphs = font.getGlyphSet()
    pen = BoundsPen(glyphs)
    glyphs[font.getBestCmap()[0xE000]].draw(pen)
    assert round(pen.bounds[3] - pen.bounds[1]) == 700


def test_code_deja_pris(ttf, svg, tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "ajouter_glyphe.py"), str(ttf), str(svg), "U+0048",
                        str(tmp_path / "x.ttf")], capture_output=True, text=True)
    assert r.returncode != 0 and "existe déjà" in r.stderr


def test_inclinaison_italique(italic, svg, tmp_path):
    droit, penche = tmp_path / "droit.ttf", tmp_path / "penche.ttf"
    assert ajouter(italic, svg, droit).returncode == 0
    assert ajouter(italic, svg, penche, "--inclinaison=12").returncode == 0

    def largeur(p):
        f = TTFont(p)
        g = f.getGlyphSet()
        pen = BoundsPen(g)
        g[f.getBestCmap()[0xE000]].draw(pen)
        return pen.bounds[2] - pen.bounds[0]
    assert largeur(penche) > largeur(droit) + 50


def test_formes(ttf, svg, tmp_path):
    for opt in ("--graisse=30", "--graisse=-10", "--largeur=80", "--ouverture=20"):
        r = ajouter(ttf, svg, tmp_path / "f.ttf", opt)
        assert r.returncode == 0, (opt, r.stderr)


def test_controle_de_coherence(ttf, svg, tmp_path):
    out = tmp_path / "s.ttf"
    assert ajouter(ttf, svg, out, "--hauteur=700", "--marge=60").returncode == 0
    resultats = coherence.check(str(ttf), str(out), 0xE000, "HENOZ")
    cles = {r["data"].get("key"): r["status"] for r in resultats}
    assert cles["bottom"] == "ok" and cles["top"] == "ok" and cles["integrity"] == "ok"
    assert "Contrôle de cohérence" in coherence.as_text(resultats, "HENOZ")

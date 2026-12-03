import base64
import json

import pytest

import ia


def test_svg_de_l_ia_normalise():
    out = ia.clean_svg('```svg\n<svg viewBox="0 0 100 100"><rect x="10" y="10" width="80" height="80"/>'
                       '<circle cx="50" cy="50" r="20" fill="white"/></svg>\n```')
    assert out.startswith("<svg") and "<path" in out and "<rect" not in out


@pytest.mark.parametrize("bad", ["rien", "<svg><text>A</text></svg>", "<svg><image href='x'/></svg>",
                                 "<svg viewBox='0 0 1 1'><path d='M0 0H1"])
def test_svg_refuse(bad):
    with pytest.raises(ValueError):
        ia.clean_svg(bad)


def test_modele_de_studio_dock(tmp_path, monkeypatch):
    dossier = tmp_path / "ia"
    dossier.mkdir()
    (dossier / "connexions.json").write_text(json.dumps({
        "format": 1, "default": {"connection": "c1", "model": "qwen-vl"}, "apps": {},
        "connections": [{"id": "c1", "name": "Passerelle", "provider": "openai", "api_base": "https://ia.exemple/v1",
                         "api_key": {"scheme": "plain", "data": base64.b64encode(b"secret").decode()},
                         "models": ["qwen-vl"]}]}), encoding="utf-8")
    monkeypatch.setenv("STUDIODOCK_IA", str(dossier))
    monkeypatch.setattr(ia, "ENV_FILE", tmp_path / "vide.env")
    for var in ("API_BASE", "OPENAI_API_BASE", "OPENAI_BASE_URL", "OLLAMA_MODEL"):
        monkeypatch.delenv(var, raising=False)
    profils = ia.profiles()
    assert profils[0]["url"] == "https://ia.exemple/v1" and profils[0]["cle"] == "secret"
    public = ia.public_settings()
    assert public["studiodock"]["model"] == "qwen-vl" and "secret" not in json.dumps(public)

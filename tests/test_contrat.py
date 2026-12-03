"""Contrat de Studio Dock : --version, /health, port imposé pris → code 2."""
import json
import socket
import subprocess
import sys
import time
import urllib.request

from conftest import ROOT

APP = str(ROOT / "app.py")


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_version():
    r = subprocess.run([sys.executable, APP, "--version"], capture_output=True, text=True)
    version = (ROOT / "VERSION").read_text().strip()
    assert r.returncode == 0 and r.stdout.strip() == f"GlyphFit {version}"


def test_health_et_port_pris():
    port = port_libre()
    srv = subprocess.Popen([sys.executable, APP, "--port", str(port), "--no-browser"])
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                    health = json.load(r)
                break
            except OSError:
                time.sleep(0.2)
        assert health == {"status": "ok", "app": "glyphfit", "name": "GlyphFit",
                          "version": (ROOT / "VERSION").read_text().strip()}
        # Déjà lancée : pas d'erreur
        r = subprocess.run([sys.executable, APP, "--port", str(port), "--no-browser"], capture_output=True, timeout=30)
        assert r.returncode == 0
    finally:
        srv.terminate()
        srv.wait()

def test_port_impose_pris_par_une_autre_app():
    with socket.socket() as autre:
        autre.bind(("127.0.0.1", 0))
        autre.listen()
        port = autre.getsockname()[1]
        r = subprocess.run([sys.executable, APP, "--port", str(port), "--no-browser"], capture_output=True, timeout=30)
        assert r.returncode == 2

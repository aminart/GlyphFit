"""Fixtures des tests."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from polices import SVG, build  # noqa: E402,F401


@pytest.fixture
def ttf(tmp_path):
    return build(tmp_path / "Essai-Regular.ttf")


@pytest.fixture
def otf(tmp_path):
    return build(tmp_path / "Essai-Regular.otf", cff=True)


@pytest.fixture
def italic(tmp_path):
    return build(tmp_path / "Essai-Italic.ttf", italic=-12.0)


@pytest.fixture
def svg(tmp_path):
    p = tmp_path / "symbole.svg"
    p.write_text(SVG, encoding="utf-8")
    return p

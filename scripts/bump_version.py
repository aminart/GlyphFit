"""Prépare une nouvelle version de GlyphFit.

    python scripts/bump_version.py 1.1.0        # numéro explicite
    python scripts/bump_version.py patch|minor|major

Met à jour le fichier VERSION (source unique) et transforme la section « Non publié » du CHANGELOG en section
datée. Ne commit rien : la release se publie à la fusion de la PR qui change VERSION (workflow Release).
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
UNRELEASED = "## [Non publié]"


def next_version(current: str, wanted: str) -> str:
    match = SEMVER.match(current)
    if not match:
        raise SystemExit(f"Version actuelle illisible dans VERSION : {current!r}")
    major, minor, patch = map(int, match.groups())
    if wanted == "major":
        return f"{major + 1}.0.0"
    if wanted == "minor":
        return f"{major}.{minor + 1}.0"
    if wanted == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if not SEMVER.match(wanted):
        raise SystemExit(f"Numéro invalide : {wanted!r} (attendu : X.Y.Z, patch, minor ou major)")
    if tuple(map(int, wanted.split("."))) <= (major, minor, patch):
        raise SystemExit(f"{wanted} n'est pas supérieure à la version actuelle {current}")
    return wanted


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    version = next_version(VERSION_FILE.read_text(encoding="utf-8").strip(), sys.argv[1])
    log = CHANGELOG.read_text(encoding="utf-8")
    if UNRELEASED not in log:
        raise SystemExit("Section « Non publié » absente du CHANGELOG.")
    head, rest = log.split(UNRELEASED, 1)
    if not rest.split("\n## [", 1)[0].strip():
        raise SystemExit("Rien sous « Non publié » : décrivez les changements avant de publier.")
    CHANGELOG.write_text(f"{head}{UNRELEASED}\n\n## [{version}] — {dt.date.today().isoformat()}{rest}",
                         encoding="utf-8")
    VERSION_FILE.write_text(version + "\n", encoding="utf-8")
    print(f"Version {version} prête : vérifiez le CHANGELOG, puis ouvrez une PR.")


if __name__ == "__main__":
    main()

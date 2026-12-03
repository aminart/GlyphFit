# Fabrication de GlyphFit.exe avec PyInstaller : build_exe.bat (ou pyinstaller --noconfirm GlyphFit.spec).
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

VERSION = Path(SPECPATH, "VERSION").read_text(encoding="utf-8").strip()
try:  # version affichée dans Propriétés › Détails de l'exe
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
    )
except ImportError:
    version_info = None
else:
    _numeros = tuple(int(p) for p in VERSION.split("-")[0].split(".")) + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=_numeros[:4], prodvers=_numeros[:4]),
        kids=[
            StringFileInfo([StringTable("040C04B0", [
                StringStruct("ProductName", "GlyphFit"),
                StringStruct("FileDescription", "GlyphFit"),
                StringStruct("ProductVersion", VERSION),
                StringStruct("FileVersion", VERSION),
                StringStruct("OriginalFilename", "GlyphFit.exe"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x040C, 1200])]),
        ],
    )

datas = [(os.path.join(SPECPATH, f), ".") for f in ("index.html", "ajouter_glyphe.py", "controle_glyphe.py", "VERSION")]
hidden = collect_submodules("fontTools") + ["pathops", "brotli", "coherence", "ia", "studiodock_ia"]

a = Analysis([os.path.join(SPECPATH, "app.py")], pathex=[SPECPATH], datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "matplotlib", "IPython", "numpy", "pandas"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="GlyphFit",
          icon=os.path.join(SPECPATH, "icone", "glyphfit.ico"), version=version_info, console=True, upx=False)

# PyInstaller specification for Estimator.exe. Build from the repository root:
#   cd ui && npm ci && npm run build && cd ..
#   pyinstaller core/packaging/estimator.spec --noconfirm
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).resolve().parents[1]

datas = [
    (str(root / "rules"), "rules"),
    (str(root / "docs" / "domain" / "field_help.csv"), "domain"),
    (str(root / "docs" / "domain" / "domain_catalogue_fields.csv"), "domain"),
    (str(root / "ui" / "dist"), "ui_dist"),
    (str(root / "core" / "src" / "estimator" / "engine" / "grammar.lark"), "estimator/engine"),
]
datas += collect_data_files("pint")
datas += collect_data_files("lark")

a = Analysis(
    [str(root / "core" / "packaging" / "run_estimator.py")],
    pathex=[str(root / "core" / "src")],
    datas=datas,
    hiddenimports=collect_submodules("uvicorn") + ["estimator.imports", "openpyxl"],
    excludes=["tkinter", "matplotlib", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="Estimator",
    console=False,
    icon=str(root / "core" / "packaging" / "estimator.ico") if sys.platform == "win32" else None,
    version=str(root / "core" / "packaging" / "version.txt") if sys.platform == "win32" else None,
    upx=False,
)

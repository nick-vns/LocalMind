# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from runpy import run_path

version = run_path(str(Path(SPECPATH) / "localmind" / "__init__.py"))["__version__"]

analysis = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
    datas=[(str(Path(SPECPATH) / "localmind/ui/assets/settings.png"), "localmind/ui/assets")],
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    exclude_binaries=True,
    name="LocalMind",
    console=False,
    strip=False,
    upx=False,
    target_arch="arm64",
)
distribution = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="LocalMind",
)
app = BUNDLE(
    distribution,
    name="LocalMind.app",
    bundle_identifier="local.localmind.desktop",
    version=version,
    info_plist={
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
    },
)

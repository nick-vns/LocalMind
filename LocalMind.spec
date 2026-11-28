# -*- mode: python ; coding: utf-8 -*-

analysis = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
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
    version="0.1.0",
    info_plist={
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
    },
)

import sys

mac = sys.platform == 'darwin'
analysis = Analysis(['run_dictor.py'], hiddenimports=['_cffi_backend'])
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [], exclude_binaries=True, name='Dictor', console=False,
    entitlements_file='macos-entitlements.plist' if mac else None,
)
app_dir = COLLECT(exe, analysis.binaries, analysis.datas, name='Dictor')
if mac:
    app = BUNDLE(
        app_dir,
        name='Диктофон.app',
        bundle_identifier='com.mdosuzhev.dictor',
        version='0.2.2',
        info_plist={
            'CFBundleDisplayName': 'Диктофон',
            'NSMicrophoneUsageDescription': 'Доступ к микрофону нужен для записи вашего голоса.',
        },
    )

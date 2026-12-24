import sys

from PyInstaller.utils.hooks.qt import pyside6_library_info

mac = sys.platform == 'darwin'
permissions = pyside6_library_info.collect_plugins('permissions') if mac else []
if mac and not any('microphone' in source.lower() for source, _ in permissions):
    raise SystemExit('Qt microphone permission plugin was not found')

analysis = Analysis(['run_dictor.py'], binaries=permissions, hiddenimports=['_cffi_backend'])
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name='Dictor', console=False)
app_dir = COLLECT(exe, analysis.binaries, analysis.datas, name='Dictor')
if mac:
    app = BUNDLE(
        app_dir,
        name='Диктофон.app',
        bundle_identifier='com.mdosuzhev.dictor',
        version='0.1.0',
        info_plist={
            'CFBundleDisplayName': 'Диктофон',
            'NSMicrophoneUsageDescription': 'Доступ к микрофону нужен для записи вашего голоса.',
        },
    )

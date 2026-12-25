import sys
from pathlib import Path
from PySide6.QtGui import QIcon

from PySide6.QtWidgets import QApplication

from .window import DictorWindow
from . import diagnostics
from .updates import VERSION


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.mdosuzhev.dictor")
    app = QApplication(sys.argv[:1])
    app.setApplicationName('Dictor')
    app.setApplicationDisplayName('Диктофон')
    app.setOrganizationName('Dictor')
    app.setStyle('Fusion')
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent.parent / "Dictor.png")))
    handler = diagnostics.start(VERSION)
    if sys.argv[1:] == ['--smoke-test']:
        from .smoke import run
        return run(app)
    window = DictorWindow()
    window.setWindowIcon(app.windowIcon())
    window.show()
    if handler is None:
        window._status('Не удалось создать logs рядом с Dictor.exe. Проверьте права на запись.', error=True)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())


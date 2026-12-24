import sys

from PySide6.QtWidgets import QApplication

from .window import DictorWindow


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName('Dictor')
    app.setApplicationDisplayName('Диктофон')
    app.setOrganizationName('Dictor')
    app.setStyle('Fusion')
    if sys.argv[1:] == ['--smoke-test']:
        from .smoke import run
        return run(app)
    window = DictorWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

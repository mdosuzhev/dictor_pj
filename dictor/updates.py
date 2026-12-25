"""Public release checks. No credentials, arbitrary URLs or silent installs."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import ssl
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler

import certifi
from PySide6.QtCore import QThread, Signal, QUrl, QProcess, QStandardPaths
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout

VERSION = '0.2.4'
REPO = 'mdosuzhev/dictor_pj'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
ASSETS = {'win32': 'Dictor-Windows-x64-Setup.exe', 'darwin': 'Dictor-macOS-arm64.dmg'}


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    name: str
    size: int
    digest: str


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, url):
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc not in (
                'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'):
            raise ValueError('Unexpected redirect')
        return super().redirect_request(req, fp, code, msg, headers, url)


def request(url):
    context = ssl.create_default_context(cafile=certifi.where())
    opener = build_opener(SafeRedirect(), HTTPSHandler(context=context))
    return opener.open(Request(url, headers={'User-Agent': 'Dictor/' + VERSION}), timeout=20)


def latest(platform):
    with request(API) as response:
        data = json.loads(response.read(2_000_000))
    tag = data['tag_name']
    if data['draft'] or data['prerelease'] or not re.fullmatch(r'v\d{1,5}\.\d{1,5}\.\d{1,5}', tag):
        raise ValueError('Invalid tag')
    if tuple(map(int, tag[1:].split('.'))) <= tuple(map(int, VERSION.split('.'))):
        return None
    name = ASSETS[platform]
    expected = f'https://github.com/{REPO}/releases/download/{tag}/{name}'
    asset, = [a for a in data['assets'] if a['name'] == name]
    if (asset['browser_download_url'] != expected or asset['state'] != 'uploaded'
            or not 0 < asset['size'] <= 500 * 1024 * 1024
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', asset.get('digest') or '')):
        raise ValueError('Unverified asset')
    return Release(tag[1:], expected, name, asset['size'], asset['digest'][7:])


def verified(path, release):
    if path.is_symlink() or path.stat().st_size != release.size:
        return False
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest() == release.digest


def download(release, folder, progress, cancelled):
    folder.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(dir=folder)) / release.name
    partial = target.with_suffix('.part')
    try:
        with request(release.url) as response, partial.open('xb') as file:
            while block := response.read(128 * 1024):
                if cancelled():
                    raise InterruptedError()
                if file.tell() + len(block) > release.size:
                    raise ValueError('Size mismatch')
                file.write(block)
                progress(file.tell() * 100 // release.size)
        if not verified(partial, release):
            raise ValueError('SHA-256 mismatch')
        return partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)


def failure(error):
    if isinstance(error, HTTPError):
        if error.code in (401, 404):
            return 'GitHub не открыл доступ к выпуску. Проверьте доступность репозитория.'
        if error.code in (403, 429):
            return 'GitHub ограничил запросы. Повторите позже.'
    if isinstance(error, (ValueError, TypeError, KeyError)):
        return 'Не удалось проверить данные выпуска или SHA-256. Установка отменена.'
    return 'Не удалось получить обновление. Проверьте сеть и свободное место.'


class Worker(QThread):
    progress = Signal(int)

    def run(self):
        try:
            if self.release:
                self.result = download(self.release, self.folder, self.progress.emit,
                                       self.isInterruptionRequested)
            else:
                self.result = latest(sys.platform)
        except Exception as error:
            self.error = failure(error)


class Updates(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Обновления Dictor')
        self.setMinimumWidth(370)
        self.release = self.path = self.worker = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Установлено · Dictor ' + VERSION))
        self.message = QLabel(wordWrap=True)
        self.progress = QProgressBar()
        self.action = QPushButton()
        self.action.clicked.connect(self._action)
        self.cancel = QPushButton('Закрыть')
        self.cancel.clicked.connect(self.reject)
        self.action.setAutoDefault(False)
        self.cancel.setDefault(True)
        for widget in (self.message, self.progress, self.action, self.cancel):
            layout.addWidget(widget)
        self._action()

    def reject(self):
        if self.worker:
            self.cancelled = True
            self.worker.requestInterruption()
            self.message.setText('Отменяю запрос…')
            return
        super().reject()

    def _action(self):
        if self.path:
            try:
                if not verified(self.path, self.release):
                    raise ValueError()
                if sys.platform == 'win32':
                    started, _ = QProcess.startDetached(str(self.path), [])
                else:
                    started = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))
                if not started:
                    raise OSError()
            except (OSError, ValueError):
                self.message.setText('Не удалось проверить или запустить файл. Скачайте его заново.')
                self.path = None
                self.action.setText('Скачать')
                return
            self.accept()
            return
        self.cancelled = False
        self.message.setText('Загружаю и проверяю SHA-256…' if self.release else 'Проверяю GitHub…')
        self.progress.setRange(0, 100 if self.release else 0)
        self.progress.setValue(0)
        self.progress.show()
        self.action.hide()
        self.cancel.setText('Отменить')
        worker = self.worker = Worker(self)
        worker.release = self.release
        worker.error = None
        worker.folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)) / 'updates'
        worker.progress.connect(self.progress.setValue)
        worker.finished.connect(self._finished)
        worker.start()

    def _finished(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self.progress.hide()
        self.cancel.setText('Закрыть')
        if self.cancelled:
            self.reject()
            return
        if worker.error:
            self.message.setText(worker.error)
            self.action.setText('Повторить')
        elif self.release:
            self.path = worker.result
            self.message.setText(f'Dictor {self.release.version} · SHA-256 проверен. '
                                 'Приложение закроется. ' + ('Замените Диктофон в Applications.'
                                 if sys.platform == 'darwin' else 'Продолжите установку в Setup.'))
            self.action.setText('Открыть DMG' if sys.platform == 'darwin' else 'Запустить установку')
        elif worker.result:
            self.release = worker.result
            self.message.setText(f'Доступна версия {self.release.version} · {self.release.size/1048576:.1f} МБ')
            self.action.setText('Скачать обновление')
        else:
            self.message.setText('Установлена последняя версия.')
            return
        self.action.show()

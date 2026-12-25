from pathlib import Path
from PySide6.QtCore import Qt, QThread, QStandardPaths, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout)

from .transcribe import CUDA, MODELS, Cancelled, InvalidCache, has_cuda, save_text, transcribe
from .trash import identity
from .diagnostics import log, failure


class Job(QThread):
    progress = Signal(str, int)

    def __init__(self, parent, *args):
        super().__init__(parent)
        self.args = args
        self.result = None
        self.error = ''
        self.invalid = None

    def run(self):
        try:
            self.result = transcribe(*self.args, self.progress.emit, self.isInterruptionRequested)
            log.info('transcription.finished has_text=%s', bool(self.result))
        except Cancelled:
            log.info('transcription.cancelled')
            self.error = 'Расшифровка отменена.'
        except InvalidCache as exc:
            self.invalid = exc.spec
            self.error = str(exc)
            failure('transcription.cache', exc)
        except RuntimeError as exc:
            failure('transcription.failed', exc)
            self.error = str(exc)
        except Exception as exc:
            failure('transcription.failed', exc)
            self.error = 'Не удалось распознать речь. Проверьте файл, установку и свободное место.'


class Transcript(QDialog):
    def __init__(self, parent, path, combo):
        super().__init__(parent)
        self.path = path
        self.original = identity(path, path.parent)
        self.cache = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation)) / 'whisper'
        self.job = None
        self.unusable = set()
        self.cancelled = False
        self.setWindowTitle('Расшифровка')
        self.resize(510, 450)
        layout = QVBoxLayout(self)
        title = QLabel(path.name, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        title.setToolTip(str(path))
        layout.addWidget(title)
        layout.addWidget(QLabel('Распознавание на компьютере. Аудио никуда не отправляется.', wordWrap=True))
        row = QHBoxLayout()
        self.model = combo()
        self.model.setAccessibleName('Модель Whisper')
        self.model.addItems(list(MODELS))
        self.language = combo()
        self.language.addItem('Русский', 'ru')
        self.language.addItem('Авто', 'auto')
        self.language.setAccessibleName('Язык речи')
        row.addWidget(self.model, 1)
        row.addWidget(self.language)
        layout.addLayout(row)
        self.gpu = QCheckBox('Ускорение NVIDIA · при ошибке используется CPU')
        self.gpu.setVisible(has_cuda())
        layout.addWidget(self.gpu)
        self.info = QLabel(wordWrap=True)
        layout.addWidget(self.info)
        self.start = QPushButton()
        self.start.clicked.connect(self._start)
        layout.addWidget(self.start)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText('Здесь появится текст. Проверьте имена и слова на фоне шума.')
        self.editor.setAccessibleName('Текст расшифровки')
        layout.addWidget(self.editor)
        actions = QHBoxLayout()
        self.copy = QPushButton('Копировать')
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.editor.toPlainText()))
        self.save = QPushButton('Сохранить .txt')
        self.save.clicked.connect(self._save)
        self.dismiss = QPushButton('Закрыть')
        self.dismiss.clicked.connect(self.reject)
        for button in (self.start, self.copy, self.save, self.dismiss):
            button.setAutoDefault(False)
        for button in (self.copy, self.save, self.dismiss):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.model.currentIndexChanged.connect(self._configure)
        self.gpu.toggled.connect(self._configure)
        self.editor.textChanged.connect(self._buttons)
        self._configure()
        self._buttons()

    def _configure(self):
        items = [MODELS[self.model.currentText()]]
        if self.gpu.isChecked():
            items.append(CUDA)
        self.downloads = []
        for spec in items:
            try:
                if spec not in self.unusable and (self.cache / spec[0]).stat().st_size == spec[1]:
                    continue
            except OSError:
                pass
            self.downloads.append(spec)
        self.info.setText('Модель · %.0f МБ' % (items[0][1]/1e6) +
                          ('   ·   CUDA 460 МБ, временно ещё 730 МБ' if self.gpu.isChecked() else '   ·   CPU'))
        size = sum(item[1] for item in self.downloads)
        self.start.setText(f'Скачать {size/1e6:.0f} МБ и расшифровать' if size else 'Расшифровать локально')

    def _buttons(self):
        available = bool(self.editor.toPlainText().strip()) and not self.job
        self.copy.setEnabled(available)
        self.save.setEnabled(available)

    def _start(self):
        if self.job:
            return
        if self.editor.document().isModified() and not self._discard():
            return
        self.cancelled = False
        self.job = Job(self, self.path, self.original, self.cache, MODELS[self.model.currentText()],
                       self.language.currentData(), self.gpu.isChecked(), tuple(self.downloads))
        self.job.progress.connect(self._progress)
        self.job.finished.connect(self._finished)
        self._busy(True)
        self.job.start()

    def _busy(self, busy):
        for control in (self.start, self.model, self.gpu, self.language):
            control.setEnabled(not busy)
        self.editor.setReadOnly(busy)
        self.progress.setVisible(busy)
        self.dismiss.setText('Отмена' if busy else 'Закрыть')
        self._buttons()

    def _progress(self, message, percent):
        if not self.cancelled:
            self.status.setText(message)
            self.progress.setRange(0, 0 if percent < 0 else 100)
            self.progress.setValue(max(0, percent))

    def _finished(self):
        job, self.job = self.job, None
        self._busy(False)
        if job.invalid:
            self.unusable.add(job.invalid)
        elif job.result is not None:
            self.unusable.difference_update(self.downloads)
        self._configure()
        if self.cancelled:
            self.status.setText('Расшифровка отменена.')
        elif job.error:
            self.status.setText(job.error)
        elif job.result:
            self.editor.setPlainText(job.result)
            self.editor.document().setModified(True)
            self.status.setText('Готово. Шум и имена могут привести к ошибкам, проверьте текст.')
        else:
            self.status.setText('Речь не обнаружена.')
        job.deleteLater()

    def _save(self):
        path = self.path.with_suffix('.txt')
        try:
            if identity(self.path, self.path.parent) != self.original:
                raise OSError()
            try:
                save_text(path, self.editor.toPlainText())
            except FileExistsError:
                if QMessageBox.question(self, 'Заменить текстовый файл?', f'Заменить файл {path.name}?',
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return
                save_text(path, self.editor.toPlainText(), overwrite=True)
        except OSError as exc:
            failure('transcript.save', exc)
            self.status.setText('Не удалось сохранить файл. Скопируйте текст и проверьте папку.')
            return
        self.editor.document().setModified(False)
        self.status.setText(f'Сохранено рядом с записью · {path.name}')

    def _discard(self):
        return QMessageBox.question(self, 'Несохранённый текст', 'Отказаться от несохранённого текста?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def reject(self):
        if self.job:
            self.cancelled = True
            self.job.requestInterruption()
            self.status.setText('Отменяю…')
            return
        if not self.editor.document().isModified() or self._discard():
            super().reject()

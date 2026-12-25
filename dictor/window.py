from pathlib import Path
import sys
from time import monotonic

import miniaudio
from PySide6.QtCore import QPointF, QRectF, QSettings, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QInputDialog, QMessageBox, QSlider, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from .updates import Updates, VERSION
from .voice import Voice
from .plugins import Plugins
from .transcript_ui import Transcript
from .rename import destination, rename_take
from .trash import identity, recycle
from .themes import stylesheet, caption
from .audio import Monitor, AudioSystem, CaptureUnavailable, Player, Recording
from .files import BITRATE, FORMATS, RATE
from .recordings import RecordingsPanel

if sys.platform == 'darwin':
    from AVFoundation import (
        AVAuthorizationStatusAuthorized, AVAuthorizationStatusNotDetermined,
        AVCaptureDevice, AVMediaTypeAudio,
    )


def styled(widget, key, value):
    if widget.property(key) != value:
        widget.setProperty(key, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


class ChevronBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self.palette().text().color())
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        x, y = self.width() - 13, self.height() / 2
        middle = QPointF(x, y + 2)
        painter.drawLine(QPointF(x - 3, y - 1), middle)
        painter.drawLine(middle, QPointF(x + 3, y - 1))


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.level = 0.0
        self.setFixedHeight(10)
        self.setAccessibleName('Уровень микрофона')

    def set_level(self, level):
        self.level = max(level ** 0.55, self.level * 0.73) if level else self.level * 0.73
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        count, gap = 30, 3
        width = (self.width() - gap * (count - 1)) / count
        active = round(self.level * count)
        for index in range(count):
            color = '#ff967f' if index >= 27 else '#f7cd8a' if index >= 23 else '#64907a'
            painter.setBrush(QColor(color if index < active else ('#534c43' if self.window().dark else '#e5dac9')))
            painter.drawRoundedRect(QRectF(index * (width + gap), 0, width, self.height()), 2, 2)


class DictorWindow(QWidget):
    permission_answered = Signal(bool)

    def __init__(self, audio=None, settings=None, *, ask_permission=True):
        super().__init__()
        self.audio = audio or AudioSystem()
        self.settings = settings if settings is not None else QSettings()
        self.ask_permission = ask_permission and sys.platform == 'darwin'
        self.preview = None
        self.monitor = Monitor()
        self.request_preview = False
        self.recording = None
        self.player = Player(self.audio)
        self.permission_pending = False
        self.permission_answered.connect(self._permission_answer, Qt.ConnectionType.QueuedConnection)
        self.closing = False
        self.microphones = {}
        self.preferred_mic = self.settings.value('microphone/id', '', str)
        self.preferred_name = self.settings.value('microphone/name', '', str)
        documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        default_folder = Path(documents or Path.home()) / 'Диктофон'
        self.folder = Path(self.settings.value('folder', str(default_folder), str) or default_folder)
        self.setObjectName('window')
        self.setWindowTitle('Диктофон')
        self.setMinimumWidth(680)
        self.resize(770, 490)
        self.dark = self.settings.value('dark', False, bool)
        self._layout()
        self._apply_theme()
        self.recordings.set_folder(self.folder)
        self._update_folder()
        self._refresh_microphones()
        self._update_controls()
        self.tick = QTimer(self, interval=40)
        self.tick.timeout.connect(self._tick)
        self.tick.start()
        self.record_button.setFocus()

    def _layout(self):
        columns = QHBoxLayout(self)
        columns.setContentsMargins(18, 18, 18, 18)
        columns.setSpacing(18)

        self.recordings = RecordingsPanel()
        self.recordings.timeline.requested.connect(self._seek)
        self.transcript = None
        self.recordings.transcribe_button.clicked.connect(self._transcribe)
        self.recordings.rename_button.clicked.connect(self._rename_take)
        self.recordings.delete_button.clicked.connect(self._delete_take)
        self.recordings.play_button.clicked.connect(self._toggle_playback)
        self.recordings.stop_button.clicked.connect(self._stop_playback)
        self.recordings.play_requested.connect(self._play_recording)
        self.recordings.selection_changed.connect(self._update_playback_controls)
        columns.addWidget(self.recordings, 2)

        layout = QVBoxLayout()
        layout.setSpacing(12)
        columns.addLayout(layout, 3)
        heading = QHBoxLayout()
        title = QLabel('Диктофон', objectName='title')
        shortcut = QLabel('F9  ·  запись / стоп')
        shortcut.setProperty('muted', True)
        heading.addWidget(title)
        heading.addStretch()
        heading.addWidget(shortcut)
        self.theme = QPushButton()
        self.theme.clicked.connect(self._toggle_theme)
        heading.addWidget(self.theme)
        layout.addLayout(heading)

        console = QFrame(objectName='console')
        console_layout = QVBoxLayout(console)
        console_layout.setContentsMargins(15, 13, 15, 14)
        console_layout.setSpacing(7)
        self.state = QLabel('Готов к записи', objectName='state', alignment=Qt.AlignmentFlag.AlignCenter)
        self.clock = QLabel('00:00', objectName='clock', alignment=Qt.AlignmentFlag.AlignCenter)
        self.clock.setAccessibleName('Таймер записи')
        self.meter = Meter()
        console_layout.addWidget(self.state)
        console_layout.addWidget(self.clock)
        console_layout.addWidget(self.meter)
        layout.addWidget(console)

        self.record_button = QPushButton('●  Записать', objectName='record')
        self.record_button.clicked.connect(self.toggle_recording)
        layout.addWidget(self.record_button)
        hotkey = QShortcut(QKeySequence('F9'), self)
        hotkey.setAutoRepeat(False)
        hotkey.activated.connect(self.toggle_recording)

        settings_row = QHBoxLayout()
        settings_row.setSpacing(8)
        input_column = QVBoxLayout()
        input_column.setSpacing(5)
        self.mic_box = ChevronBox()
        self.mic_box.setMinimumWidth(100)
        self.mic_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mic_box.setAccessibleName('Микрофон')
        self.mic_box.currentIndexChanged.connect(self._store_microphone)
        refresh = self.refresh_button = QPushButton('↻', toolTip='Обновить список микрофонов')
        refresh.setAccessibleName('Обновить список микрофонов')
        refresh.setFixedWidth(35)
        refresh.clicked.connect(self._refresh_microphones)
        mic_row = QHBoxLayout()
        mic_row.addWidget(self.mic_box, 1)
        mic_row.addWidget(refresh)
        input_column.addWidget(QLabel('Микрофон'))
        input_column.addLayout(mic_row)
        settings_row.addLayout(input_column, 1)
        format_column = QVBoxLayout()
        format_column.setSpacing(5)
        self.format_box = ChevronBox()
        self.format_box.setAccessibleName('Формат')
        self.format_box.setMinimumWidth(87)
        for extension in FORMATS:
            self.format_box.addItem(extension.upper(), extension)
        self.format_box.setItemData(0, 'PCM · 48 кГц · 16 бит · моно', Qt.ItemDataRole.ToolTipRole)
        self.format_box.setItemData(1, f'MP3 · {BITRATE} кбит/с · моно', Qt.ItemDataRole.ToolTipRole)
        self.format_box.setCurrentIndex(max(0, self.format_box.findData(self.settings.value('format', 'wav', str))))
        self.format_box.currentIndexChanged.connect(self._store_format)
        format_column.addWidget(QLabel('Формат'))
        format_column.addWidget(self.format_box)
        settings_row.addLayout(format_column)
        layout.addLayout(settings_row)
        voice = QHBoxLayout()
        self.plugins = Plugins(self, ChevronBox)
        self.plugins.hide()
        self.plugins.closed.connect(lambda: self.plugin_button.setChecked(False))
        self.plugins.changed.connect(self._effects_changed)
        self.listen = QPushButton('🎧  Слышать себя')
        self.listen.setCheckable(True)
        self.listen.clicked.connect(self._listen)
        voice.addWidget(self.listen)
        layout.addLayout(voice)
        hint = QLabel('Чтобы избежать свиста, используйте наушники.')
        hint.setProperty('muted', True)
        layout.addWidget(hint)
        output = QHBoxLayout()
        self.output = ChevronBox()
        self.output.setAccessibleName('Выход наушников')
        self.output.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        output.addWidget(self.output, 1)
        self.output.currentIndexChanged.connect(
            lambda index: self.listen.setEnabled(index >= 0 and not self.permission_pending))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName('Громкость наушников')
        self.volume.setRange(0, 100)
        self.volume.setValue(20)
        self.volume.valueChanged.connect(self._volume)
        output.addWidget(self.volume)
        layout.addLayout(output)

        folder_column = QVBoxLayout()
        folder_column.setSpacing(5)
        folder_column.addWidget(QLabel('Папка сохранения'))
        folder_row = QHBoxLayout()
        self.folder_label = QLabel(objectName='folder', textFormat=Qt.TextFormat.PlainText)
        self.folder_label.setAccessibleName('Папка сохранения')
        self.folder_label.setMinimumWidth(80)
        self.folder_button = QPushButton('Выбрать…')
        self.folder_button.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(self.folder_button)
        folder_column.addLayout(folder_row)
        layout.addLayout(folder_column)

        actions = QHBoxLayout()
        self.open_button = QPushButton('Открыть папку')
        self.open_button.clicked.connect(self._open_folder)
        updates = self.updates_button = QPushButton('Проверить обновления')
        updates.setToolTip('Dictor ' + VERSION)
        updates.clicked.connect(self._updates)
        actions.addWidget(updates)
        actions.addStretch()
        actions.addWidget(self.open_button)
        layout.addLayout(actions)
        self.plugin_button = QPushButton('Добавить плагины')
        self.plugin_button.setCheckable(True)
        self.plugin_button.toggled.connect(self._show_plugins)
        layout.addWidget(self.plugin_button)

        self.status = QLabel(objectName='status', wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.status.setMinimumHeight(36)
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.status)

    def _status(self, message, *, error=False):
        self.status.setText(message)
        styled(self.status, 'error', error)

    def _update_folder(self):
        path = str(self.folder)
        self.folder_label.setToolTip(path)
        width = self.folder_label.width() - 23
        self.folder_label.setText(self.folder_label.fontMetrics().elidedText(path, Qt.TextElideMode.ElideMiddle, max(70, width)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'folder_label'):
            self._update_folder()

    def _store_format(self):
        self.settings.setValue('format', self.format_box.currentData())
        self.settings.sync()

    def _store_microphone(self):
        self.preferred_mic = self.mic_box.currentData() or ''
        microphone = self.microphones.get(self.preferred_mic)
        self.mic_box.setToolTip(self.mic_box.currentText())
        self.preferred_name = microphone.name if microphone else ''
        self.settings.setValue('microphone/id', self.preferred_mic)
        self.settings.setValue('microphone/name', self.preferred_name)
        self.settings.sync()

    def _toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue('dark', self.dark)
        self._apply_theme()

    def _apply_theme(self):
        self.theme.setText('Светлая' if self.dark else 'Тёмная')
        self.theme.setToolTip('Сменить тему')
        self.setStyleSheet(stylesheet(self.dark))
        caption(self, self.dark)
        if self.plugins.isVisible():
            caption(self.plugins, self.dark)

    def _show_plugins(self, show):
        if show:
            area = self.screen().availableGeometry()
            frame = self.frameGeometry()
            x = min(frame.right()+8, area.right()-self.plugins.width()-8)
            height = min(self.height(), area.height()-64)
            self.plugins.resize(self.plugins.width(), height)
            self.plugins.move(max(area.left(), x), max(area.top(), min(frame.top(), area.bottom()-height-48)))
            caption(self.plugins, self.dark)
        self.plugins.setVisible(show)
        self._effects_changed()

    def _effects_changed(self):
        config = self.plugins.config()
        count = len(config)
        label = 'Скрыть плагины' if self.plugin_button.isChecked() else 'Добавить плагины'
        self.plugin_button.setText(f'{label} · {count}' if count else label)
        if self.preview and self.preview_config != config:
            self.preview_config = config
            self.preview.voice = Voice(config)

    def _updates(self):
        if self.recording or self.permission_pending:
            return
        dialog = Updates(self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            self.close()
        dialog.deleteLater()

    def _volume(self, value):
        self.monitor.volume = value / 100

    def _listen(self, checked):
        if not checked:
            self._mute()
            return
        if self.recording:
            self._open_output()
        else:
            self._authorize(True)

    def _open_output(self):
        try:
            self.monitor.start(self.audio, self.output.currentData())
        except Exception:
            self._mute()
            self._status('Не удалось подключить наушники.', error=True)
            return False
        self.listen.setText('🎧  Выключить')
        self._update_controls()
        return True

    def _stop_preview(self):
        if self.preview:
            self.preview.stop()
            self.preview.thread.join()
            self.preview = None
            self.meter.set_level(0)

    def _mute(self):
        self._stop_preview()
        self.monitor.stop()
        self.listen.setChecked(False)
        self.listen.setText('🎧  Слышать себя')
        self._update_controls()

    def _refresh_microphones(self):
        if not self.monitor.device:
            old = self.output.currentData()
            self.output.clear()
            try:
                for out in self.audio.microphones(outputs=True):
                    self.output.addItem(out.name, out)
            except miniaudio.MiniaudioError:
                pass
            if old:
                selected = next((i for i in range(self.output.count())
                                 if self.output.itemData(i).key == old.key), -1)
                self.output.setCurrentIndex(selected)
            self.listen.setEnabled(self.output.currentIndex() >= 0 and not self.permission_pending)
        try:
            microphones = self.audio.microphones()
        except miniaudio.MiniaudioError:
            microphones = []
        self.microphones = {mic.key: mic for mic in microphones}
        self.mic_box.blockSignals(True)
        self.mic_box.clear()
        self.mic_box.addItem('По умолчанию', '')
        for mic in microphones:
            self.mic_box.addItem(mic.name, mic.key)
        if self.preferred_mic and self.preferred_mic not in self.microphones:
            self.mic_box.addItem(f'{self.preferred_name} (отключён)', self.preferred_mic)
        self.mic_box.setCurrentIndex(max(0, self.mic_box.findData(self.preferred_mic)))
        self.mic_box.blockSignals(False)
        self.mic_box.setToolTip(self.mic_box.currentText())
        if not microphones:
            self._status('Микрофон не найден. Подключите его и обновите список.', error=True)
        elif self.preferred_mic and self.preferred_mic not in self.microphones:
            self._status('Выбранный микрофон отключён. Подключите его или выберите другой.', error=True)
        elif self.status.property('error'):
            self._status('')

    def _choose_folder(self):
        start = self.folder if self.folder.is_dir() else self.folder.parent
        selected = QFileDialog.getExistingDirectory(self, 'Папка для записей', str(start))
        if not selected or self.folder == Path(selected):
            return
        self._stop_playback()
        self.folder = Path(selected)
        self.settings.setValue('folder', selected)
        self.settings.sync()
        self._update_folder()
        self.recordings.set_folder(self.folder)
        self._status('')

    def _open_folder(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._status('Не удалось открыть папку. Выберите доступную папку сохранения.', error=True)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))):
            self._status('Не удалось открыть папку сохранения.', error=True)

    def toggle_recording(self):
        if self.recording is not None:
            self.recording.stop()
            self._update_controls()
            return
        if self.permission_pending:
            return
        self._authorize(False)

    def _authorize(self, preview):
        self.request_preview = preview
        if self.ask_permission:
            status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)
            if status == AVAuthorizationStatusNotDetermined:
                self.permission_pending = True
                self._update_controls()
                AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                    AVMediaTypeAudio, self.permission_answered.emit,
                )
                return
            if status != AVAuthorizationStatusAuthorized:
                self._permission_error()
                return
        self._start_recording()

    def _permission_answer(self, allowed):
        self.permission_pending = False
        if self.closing:
            return
        self._update_controls()
        if allowed:
            self._start_recording()
        else:
            self._permission_error()

    def _permission_error(self):
        self._mute()
        self._status('Разрешите «Диктофону» доступ в Системных настройках → '
                     'Конфиденциальность и безопасность → Микрофон.', error=True)

    def _start_recording(self):
        self._stop_preview()
        self._refresh_microphones()
        if not self.microphones or (self.preferred_mic and self.preferred_mic not in self.microphones):
            self._mute()
            return
        self.player.stop()
        if self.request_preview:
            if self.output.currentIndex() < 0:
                self._mute()
                self._status('Выберите выход наушников.', error=True)
                return
            if self._open_output():
                self.preview_config = self.plugins.config()
                self.preview = Recording(self.audio, self.microphones.get(self.preferred_mic),
                                         None, '', self.plugins.config(), self.monitor)
                self.preview.start()
            return
        self.clock.setText('00:00')
        self._status('')
        self.recording = Recording(self.audio, self.microphones.get(self.preferred_mic),
                                   self.folder, self.format_box.currentData(),
                                   self.plugins.config(), self.monitor)
        self.recording.start()
        self._update_controls()

    def _seek(self, frame):
        try:
            self.player.seek(frame)
        except (OSError, miniaudio.MiniaudioError):
            self._status('Не удалось перейти к этому месту записи.', error=True)
        self.recordings.progress(self.player)

    def _confirm_delete(self, path):
        box = QMessageBox(self)
        box.setWindowTitle('Записи')
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText('Переместить запись в корзину?')
        box.setInformativeText(str(path))
        trash = box.addButton('В корзину', QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton('Отмена', QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() == trash

    def _transcribe(self):
        if self.transcript:
            self.transcript.showNormal()
            self.transcript.raise_()
            self.transcript.activateWindow()
            return
        path = self.recordings.selected
        if self.recording or self.permission_pending or not path:
            return
        try:
            self.transcript = Transcript(self, path, ChevronBox)
        except OSError:
            self._status('Не удалось открыть запись.', error=True)
            return
        self.transcript.finished.connect(self._transcript_closed)
        self.transcript.show()
        self._update_controls()

    def _transcript_closed(self):
        self.transcript.deleteLater()
        self.transcript = None
        self._update_controls()

    def _rename_take(self):
        source = self.recordings.selected
        if not source or self.recording or self.permission_pending:
            return
        dialog = QInputDialog(self)
        dialog.setWindowTitle('Переименовать запись')
        dialog.setTextValue(source.stem)
        dialog.setOkButtonText('Переименовать')
        dialog.setCancelButtonText('Отмена')
        dialog.setMinimumWidth(360)
        message = f'Новое имя без расширения {source.suffix}'
        try:
            original = identity(source, self.folder)
            while True:
                dialog.setLabelText(message)
                if not dialog.exec():
                    return
                if self.recording or self.permission_pending or source != self.recordings.selected:
                    return
                try:
                    target = destination(source, dialog.textValue())
                    break
                except FileExistsError:
                    message = 'Такое имя уже занято. Выберите другое.'
                except ValueError as error:
                    message = str(error)
        except OSError:
            self._status('Не удалось проверить запись. Проверьте доступ к папке.', error=True)
            self.recordings.refresh()
            return
        finally:
            dialog.deleteLater()
        if target.name == source.name:
            return

        resume = self.player.path == source and self.player.finish_at is None
        if self.player.path == source:
            frame, paused = self.player.position, self.player.paused
            self._stop_playback()
        selected = source
        try:
            rename_take(source, target, self.folder, original)
            selected = target
            self._status('Запись переименована.')
        except FileExistsError:
            self._status('Такое имя уже занято.', error=True)
        except OSError:
            self._status('Не удалось переименовать запись. Проверьте файл и доступ к папке.', error=True)
        self.recordings.refresh(select=selected)
        if resume:
            try:
                if selected is target or identity(source, self.folder) == original:
                    self.player.play(selected, frame=frame, paused=paused)
            except (OSError, miniaudio.MiniaudioError):
                self._status('Не удалось продолжить прослушивание записи.', error=True)
        self._update_playback_controls()

    def _delete_take(self):
        path = self.recordings.selected
        if not path or self.recording or self.permission_pending:
            return
        try:
            before = identity(path, self.folder)
            if not self._confirm_delete(path):
                return
            if self.recording or self.permission_pending or path != self.recordings.selected:
                return
            if self.player.path == path:
                self._stop_playback()
            if before != identity(path, self.folder):
                raise OSError('Changed during confirmation')
            recycle(path)
            self._status('Запись перемещена в корзину.')
        except Exception:
            self._status('Не удалось переместить запись в корзину. Проверьте файл и доступ к корзине.', error=True)
        self.recordings.refresh()

    def _toggle_playback(self):
        path = self.recordings.selected
        if path is not None and path == self.player.path:
            self.player.toggle_pause()
            self._update_playback_controls()
        elif path is not None:
            self._play_recording(path)

    def _play_recording(self, path):
        if self.preview:
            self._mute()
        if self.recording is not None or self.permission_pending:
            return
        try:
            if path != self.player.path:
                self.player.play(path)
                if self.status.property('error'):
                    self._status('')
            elif self.player.paused:
                self.player.toggle_pause()
        except (OSError, miniaudio.MiniaudioError):
            self._status('Не удалось прослушать запись. Проверьте файл и устройство вывода.', error=True)
        self._update_playback_controls()

    def _stop_playback(self):
        self.player.stop()
        self._update_playback_controls()

    def _tick(self):
        if self.monitor.failed.is_set() and self.monitor.device:
            self._mute()
            self._status('Наушники отключены.', error=True)
        if self.preview:
            self.meter.set_level(self.preview.level)
            if self.preview.result is not None:
                self._mute()
                self._status('Микрофон недоступен.', error=True)
        recording = self.recording
        if recording is not None:
            seconds = recording.frames // RATE
            self.clock.setText(f'{seconds // 60:02d}:{seconds % 60:02d}')
            self.meter.set_level(recording.level if recording.started else 0)
            self._update_record_button()
            if recording.result is not None:
                self.recording = None
                self._mute()
                self._finish_recording(recording.result)
                self._update_controls()
                if self.closing:
                    self.close()
        elif not self.preview and self.meter.level:
            self.meter.set_level(0)
        if self.player.path:
            self.recordings.progress(self.player)
        if (self.player.finish_at is not None and monotonic() >= self.player.finish_at
                and not self.recordings.timeline.isSliderDown()):
            if self.player.error:
                self._status('Воспроизведение прервано. Проверьте устройство вывода.', error=True)
            self._stop_playback()

    def _finish_recording(self, result):
        if result.path:
            self.recordings.refresh(select=result.path)
            prefix = 'Запись прервана. Сохранено: ' if result.interrupted else 'Сохранено: '
            self._status(prefix + result.path.name, error=result.interrupted)
        elif isinstance(result.error, CaptureUnavailable):
            message = 'Нет сигнала с микрофона. Проверьте подключение и разрешение на доступ.'
            if sys.platform == 'win32':
                message += ' В Windows включите доступ для классических приложений.'
            self._status(message, error=True)
        elif result.error:
            self._status('Не удалось сохранить запись. Проверьте доступ к папке и свободное место.', error=True)
        else:
            self._status('Запись слишком короткая. Ничего не сохранено.')

    def _update_record_button(self):
        recording = self.recording
        stopping = recording is not None and recording.stop_requested.is_set()
        text, state = '●  Записать', 'Готов к записи'
        if self.permission_pending:
            text, state = 'Доступ к микрофону…', 'Ожидание разрешения'
        elif self.monitor.device and recording is None:
            state = '🎧  Прослушивание без записи'
        elif stopping:
            text, state = 'Сохраняю…', 'Сохранение'
        elif recording is not None:
            text = '■  Остановить'
            state = '●  Идёт запись' if recording.started else 'Подключаю микрофон…'
        if self.record_button.text() != text:
            self.record_button.setText(text)
        if self.state.text() != state:
            self.state.setText(state)
        styled(self.record_button, 'active', recording is not None)
        styled(self.state, 'active', recording is not None and recording.started and not stopping)
        self.record_button.setEnabled(not stopping and not self.permission_pending)

    def _update_controls(self):
        busy = self.recording is not None or self.permission_pending
        self._update_record_button()
        for control in (self.mic_box, self.format_box, self.refresh_button, self.folder_button):
            control.setEnabled(not busy)
        active = self.monitor.device is not None
        self.output.setEnabled(not active and not self.permission_pending)
        self.listen.setEnabled(not self.permission_pending and self.output.currentIndex() >= 0)
        self.updates_button.setEnabled(not busy and not self.transcript)
        self.plugins.setEnabled(not busy)
        self.mic_box.setEnabled(not busy and not active)
        self.refresh_button.setEnabled(not busy and not active)
        self._update_playback_controls()

    def _update_playback_controls(self):
        self.recordings.progress(self.player)
        self.recordings.sync_playback(
            self.player.path, self.player.paused,
            self.recording is not None or self.permission_pending,
        )

        if self.transcript:
            self.recordings.transcribe_button.setText('Открыть расшифровку')
            if self.recordings.selected == self.transcript.path:
                self.recordings.rename_button.setEnabled(False)
                self.recordings.delete_button.setEnabled(False)
        else:
            self.recordings.transcribe_button.setText('Расшифровать')

    def closeEvent(self, event):
        if self.transcript and not self.transcript.close():
            event.ignore()
            return
        self.closing = True
        self._mute()
        if self.recording is not None:
            self.recording.stop()
            self._update_controls()
            event.ignore()
            return
        self.player.stop()
        super().closeEvent(event)


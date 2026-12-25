from os.path import isdir
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QSlider, QSizePolicy, QStackedWidget, QVBoxLayout,
)

from .files import RATE, recording_files

PATH_ROLE = Qt.ItemDataRole.UserRole


def timestamp(frames):
    minutes, seconds = divmod(frames // RATE, 60)
    return f'{minutes:02d}:{seconds:02d}'


class Timeline(QSlider):
    requested = Signal(int)

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setAccessibleName('Позиция воспроизведения')
        self.setRange(0, 1000000)
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.peaks = ()
        self.duration = 0
        self.valueChanged.connect(self._change)

    def _change(self):
        if not self.isSliderDown() and self.duration:
            self.requested.emit(self.frame())

    def frame(self):
        return self.value() * self.duration // self.maximum()

    def _locate(self, event):
        ratio = (event.position().x() - 4) / max(1, self.width() - 8)
        self.setValue(round(self.maximum() * ratio))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._locate(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._locate(event)

    def mouseReleaseEvent(self, event):
        if self.isSliderDown() and event.button() == Qt.MouseButton.LeftButton:
            self._locate(event)
            self.setSliderDown(False)
            self._change()

    def paintEvent(self, event):
        p = QPainter(self)
        color = self.palette().color(QPalette.ColorRole.WindowText)
        w, y = self.width() - 8, self.height() // 2
        x = round(w * self.value() / self.maximum())
        for px in range(0, w, 3):
            amplitude = self.peaks[px * len(self.peaks) // w] if self.peaks else 0.
            height = max(1, round(amplitude * (y-4)))
            color.setAlpha(210 if px < x else 85)
            p.fillRect(px+4, y-height, 2, 2*height, color)
        color.setAlpha(255)
        p.fillRect(x+3, 2, 2, self.height()-4, color)
        if self.hasFocus():
            p.setPen(color)
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 5, 5)


class RecordingsPanel(QFrame):
    selection_changed = Signal()
    play_requested = Signal(object)

    def __init__(self):
        super().__init__(objectName='recordings')
        self.setMinimumWidth(226)
        self.folder = None
        self._paths = []
        self._playback_state = ''
        self._playing_name = ''
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _: self.refresh())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 13, 13, 13)
        layout.setSpacing(9)
        layout.addWidget(QLabel('Записи', objectName='recordings-title'))

        self.list = QListWidget(objectName='recording-list')
        self.list.setAccessibleName('Записи в выбранной папке')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.setUniformItemSizes(True)
        self.list.currentItemChanged.connect(lambda *_: self.selection_changed.emit())
        self.list.itemActivated.connect(lambda item: self.play_requested.emit(item.data(PATH_ROLE)))
        self.empty = QLabel('В этой папке пока нет записей', objectName='recordings-empty',
                            alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.content = QStackedWidget()
        self.content.addWidget(self.list)
        self.content.addWidget(self.empty)
        layout.addWidget(self.content, 1)

        self.state = QLabel(objectName='playback-state', textFormat=Qt.TextFormat.PlainText)
        self.state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.state.setMinimumHeight(self.state.fontMetrics().height() * 2 + 4)
        layout.addWidget(self.state)

        self.timeline = Timeline()
        self.time = QLabel('00:00   /   00:00', alignment=Qt.AlignmentFlag.AlignCenter)
        self.timeline.valueChanged.connect(self._show_time)
        layout.addWidget(self.timeline)
        layout.addWidget(self.time)
        actions = QHBoxLayout()
        actions.setSpacing(7)
        self.play_button = QPushButton('Воспроизвести')
        self.stop_button = QPushButton('Стоп')
        self.stop_button.setAccessibleName('Остановить воспроизведение')
        actions.addWidget(self.play_button, 1)
        actions.addWidget(self.stop_button)
        layout.addLayout(actions)
        self.delete_button = QPushButton('В корзину')
        self.delete_button.setToolTip('Переместить выбранную запись в корзину')
        manage = QHBoxLayout()
        self.rename_button = QPushButton('Переименовать')
        self.rename_button.setShortcut('F2')
        self.rename_button.setToolTip('Переименовать выбранную запись (F2)')
        manage.addWidget(self.rename_button, 1)
        manage.addWidget(self.delete_button)
        layout.addLayout(manage)
        self.transcribe_button = QPushButton('Расшифровать')
        layout.addWidget(self.transcribe_button)

    def _show_time(self):
        bar = self.timeline
        self.time.setText(f'{timestamp(bar.frame())}   /   {timestamp(bar.duration)}')

    def progress(self, player):
        bar = self.timeline
        bar.duration = player.duration
        bar.peaks = player.wave.peaks if player.wave else ()
        if not bar.isSliderDown():
            with QSignalBlocker(bar):
                bar.setValue(round(player.position * bar.maximum() / max(1, player.duration)))
            self._show_time()
        bar.setSingleStep(max(1, RATE * bar.maximum() // max(RATE, bar.duration)))
        bar.update()

    @property
    def selected(self) -> Path | None:
        item = self.list.currentItem()
        return item.data(PATH_ROLE) if item is not None else None

    def set_folder(self, folder: Path) -> None:
        self.folder = folder
        self.refresh()

    def refresh(self, select: Path | None = None) -> None:
        current = self.selected
        try:
            paths = recording_files(self.folder)
            self.empty.setText('В этой папке пока нет записей')
        except OSError:
            paths = []
            self.empty.setText('Не удалось прочитать папку')
        self._watch_folder()
        self.content.setCurrentWidget(self.list if paths else self.empty)

        if (paths == self._paths and (select is None or select == current)
                and all(a.name == b.name for a, b in zip(paths, self._paths))):
            return
        self._paths = paths
        selected = select if select in paths else current
        with QSignalBlocker(self.list):
            self.list.clear()
            for path in paths:
                item = QListWidgetItem(path.name)
                item.setData(PATH_ROLE, path)
                item.setToolTip(path.name)
                self.list.addItem(item)
            if paths:
                self.list.setCurrentRow(paths.index(selected) if selected in paths else 0)
        self.selection_changed.emit()

    def _watch_folder(self) -> None:
        # Watch the parent until the default recordings folder exists, or while it is missing.
        existing = next((str(path) for path in (self.folder, *self.folder.parents) if isdir(path)), None)
        watched = self._watcher.directories()
        if existing not in watched:
            if watched:
                self._watcher.removePaths(watched)
            if existing is not None:
                self._watcher.addPath(existing)

    def sync_playback(self, path: Path | None, paused: bool, busy: bool) -> None:
        selected = self.selected
        label = 'Воспроизвести'
        if path is not None and path == selected:
            label = 'Продолжить' if paused else 'Пауза'
        self.play_button.setText(label)
        self.play_button.setEnabled(not busy and selected is not None)
        self.stop_button.setEnabled(path is not None)
        self.list.setEnabled(not busy)
        self.transcribe_button.setEnabled(not busy and selected is not None)
        self.rename_button.setEnabled(not busy and selected is not None)
        self.delete_button.setEnabled(not busy and selected is not None)
        self.timeline.setEnabled(path is not None)
        if path is None:
            self.timeline.setSliderDown(False)
        self._playback_state = 'Остановлено' if selected is not None else ''
        self._playing_name = path.name if path is not None else ''
        if path is not None:
            self._playback_state = 'Пауза' if paused else 'Воспроизведение'
        self.state.setToolTip(self._playing_name)
        self.state.setAccessibleName(' '.join(filter(None, (self._playback_state, self._playing_name))))
        self._render_state()

    def _render_state(self) -> None:
        text = self._playback_state
        if self._playing_name:
            name = self.state.fontMetrics().elidedText(
                self._playing_name, Qt.TextElideMode.ElideMiddle, self.state.width(),
            )
            text += '\n' + name
        self.state.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render_state()


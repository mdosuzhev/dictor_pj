from os.path import isdir
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout,
)

from .files import recording_files

PATH_ROLE = Qt.ItemDataRole.UserRole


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

        actions = QHBoxLayout()
        actions.setSpacing(7)
        self.play_button = QPushButton('Воспроизвести')
        self.stop_button = QPushButton('Стоп')
        self.stop_button.setAccessibleName('Остановить воспроизведение')
        actions.addWidget(self.play_button, 1)
        actions.addWidget(self.stop_button)
        layout.addLayout(actions)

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

        if paths == self._paths and (select is None or select == current):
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

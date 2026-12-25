import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback
from unittest.mock import patch
import wave

import miniaudio
from PySide6.QtCore import QPoint, QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from .audio import AudioSystem
from .files import RATE
from .recordings import PATH_ROLE
from .window import DictorWindow


def wait_for(condition):
    while not condition():
        yield


def check_window(window, folder, alternate):
    panel = window.recordings

    def items():
        return [panel.list.item(index).data(PATH_ROLE) for index in range(panel.list.count())]

    assert not items()
    assert not panel.play_button.isEnabled()
    assert not panel.rename_button.isEnabled() and not panel.transcribe_button.isEnabled()
    assert window.microphones
    window.mic_box.setCurrentIndex(1)
    assert not window.listen.isChecked() and window.plugins.preset.currentIndex() == 0
    with patch.object(window.audio, 'playback', side_effect=miniaudio.MiniaudioError('offline')):
        window.listen.click()
        assert not window.listen.isChecked() and not window.preview and not window.monitor.device
    window.listen.click()
    assert window.listen.isChecked() and window.preview
    window.listen.click()
    assert not window.listen.isChecked() and not window.preview and not window.monitor.device
    assert not window.plugins.isVisible()
    assert not window.windowIcon().isNull()
    window.theme.click()
    size = window.size()
    window.plugin_button.click()
    assert window.size() == size
    assert window.plugins.isVisible()
    window.plugins.preset.setCurrentIndex(2)
    window.listen.click()
    assert window.preview and window.monitor.device, window.status.text()
    yield from wait_for(lambda: window.preview.frames > 1000)
    window.plugins.switches['eq'].click()
    window.plugins.sliders['eq'][1].setValue(4)
    assert window.preview_config['eq'] == (0, 4, 0)
    window.plugins.resets['eq'].click()
    assert window.preview_config['eq'] == (0, 0, 0)
    window.plugins.switches['eq'].click()
    assert 'eq' not in window.preview_config
    window.plugin_button.click()
    assert not window.plugins.isVisible()
    assert not items() and 'без записи' in window.state.text()
    window.volume.setValue(30)
    assert window.monitor.volume == .3
    recorded = []
    for index, extension in enumerate(('wav', 'mp3')):
        window.format_box.setCurrentIndex(index)
        if index == 0:
            window.record_button.click()
        else:
            QTest.keyClick(window, Qt.Key.Key_F9)
        assert window.recording is not None, window.status.text()
        assert not panel.rename_button.isEnabled() and not panel.transcribe_button.isEnabled()
        assert not window.plugins.isEnabled() and not panel.delete_button.isEnabled()
        if index == 1:
            window.listen.click()
            assert window.monitor.device
            window.listen.click()
            assert not window.monitor.device and window.recording
        yield from wait_for(lambda: window.recording is None or window.recording.frames >= RATE)
        assert window.recording is not None, window.status.text()
        if index == 0:
            QTest.keyClick(window, Qt.Key.Key_F9)
        else:
            window.record_button.click()
        yield from wait_for(lambda: window.recording is None)
        assert not window.monitor.device and not window.preview
        path = panel.selected
        assert path is not None and path.suffix == '.' + extension, window.status.text()
        assert path.name.startswith(f'Запись {index + 1} ')
        assert path.parent == folder
        recorded.append(path)
        assert items() == recorded[::-1]

    wav_path, mp3_path = recorded
    with wave.open(str(wav_path), 'rb') as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (RATE, 1, 2)
    mp3 = miniaudio.mp3_get_file_info(str(mp3_path))
    assert (mp3.sample_rate, mp3.nchannels) == (RATE, 1)

    # Select an earlier take in the list and open it with the pointer.
    position = panel.list.visualItemRect(panel.list.item(1)).center()
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, pos=position)
    QTest.mouseDClick(panel.list.viewport(), Qt.MouseButton.LeftButton, pos=position)
    assert panel.selected == wav_path
    assert window.player.path == wav_path and window.player.device is not None
    yield
    panel.play_button.click()
    assert window.player.paused and panel.state.text().startswith('Пауза')
    bar = panel.timeline
    assert bar.isEnabled() and bar.duration >= RATE
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.rect().center())
    assert .46 < window.player.position / bar.duration < .54 and window.player.paused
    assert '/' in panel.time.text()
    paused_at = window.player.position
    with patch.object(QInputDialog, 'exec', return_value=1):
        # Real keyboard interaction is tested separately. Keep headless CI deterministic.
        with patch.object(QInputDialog, 'textValue', return_value='Звук 1'):
            panel.rename_button.click()
    wav_path = folder / 'Звук 1.wav'
    assert panel.selected == wav_path and window.player.path == wav_path
    assert window.player.position == paused_at and window.player.paused
    resume_at = monotonic() + 1.25
    yield from wait_for(lambda: monotonic() >= resume_at)
    assert window.player.path == wav_path and window.player.paused
    panel.play_button.click()
    assert not window.player.paused and panel.state.text().startswith('Воспроизведение')
    yield from wait_for(lambda: window.player.path is None)

    panel.list.setCurrentRow(0)
    panel.play_button.click()
    assert window.player.path == mp3_path
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=bar.rect().center())
    dest = QPoint(bar.width() // 4, 12)
    QTest.mouseMove(bar, dest)
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=dest)
    assert .19 < window.player.position / bar.duration < .42 and not window.player.paused
    panel.stop_button.click()
    assert window.player.path is None and not panel.stop_button.isEnabled()
    panel.play_button.click()
    assert window.player.path == mp3_path

    with patch.object(QInputDialog, 'exec', return_value=1), patch.object(QInputDialog, 'textValue', return_value='Речь 2'):
        panel.rename_button.click()
    mp3_path = folder / 'Речь 2.mp3'
    assert panel.selected == mp3_path and window.player.path == mp3_path and not window.player.paused
    panel.transcribe_button.click()
    transcript = window.transcript
    assert transcript and not panel.delete_button.isEnabled()
    assert window.record_button.isEnabled()
    with patch('dictor.transcript_ui.transcribe', return_value='Локальный текст'):
        transcript.start.click()
        yield from wait_for(lambda: transcript.job is None)
    assert transcript.editor.toPlainText() == 'Локальный текст'
    transcript.editor.setPlainText('Правка')
    transcript.save.click()
    text_path = mp3_path.with_suffix('.txt')
    assert text_path.read_text(encoding='utf-8') == 'Правка'
    transcript.editor.setPlainText('Вторая правка')
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No):
        transcript.save.click()
    assert text_path.read_text(encoding='utf-8') == 'Правка'
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
        transcript.save.click()
    assert text_path.read_text(encoding='utf-8') == 'Вторая правка'
    transcript.close()
    assert panel.rename_button.isEnabled()
    if fixture := os.getenv('DICTOR_ASR_TEST'):
        speech = folder / 'Тест речи.wav'
        shutil.copyfile(Path(fixture) / 'jfk.wav', speech)
        panel.refresh(select=speech)
        panel.transcribe_button.click()
        transcript = window.transcript
        transcript.cache = Path(fixture)
        transcript.model.setCurrentText('Base · быстро')
        transcript.language.setCurrentIndex(1)
        assert not transcript.downloads
        transcript.start.click()
        yield from wait_for(lambda: transcript.job is None)
        assert 'country' in transcript.editor.toPlainText().lower(), transcript.status.text()
        transcript.save.click()
        assert 'country' in speech.with_suffix('.txt').read_text(encoding='utf-8').lower()
        transcript.close()
    alternate_path = alternate / 'Ранее записанный дубль.MP3'
    shutil.copyfile(mp3_path, alternate_path)
    with patch.object(QFileDialog, 'getExistingDirectory', return_value=str(alternate)):
        window.folder_button.click()
    assert items() == [alternate_path] and panel.selected == alternate_path
    assert window.player.path is None
    panel.play_button.click()
    assert window.player.path == alternate_path

    external_path = alternate / 'Дубль, добавленный снаружи.wav'
    shutil.copyfile(wav_path, external_path)
    yield from wait_for(lambda: external_path in items())
    assert panel.selected == alternate_path
    assert window.player.path == alternate_path
    panel.stop_button.click()
    disposable = alternate / 'Временный дубль.wav'
    shutil.copyfile(wav_path, disposable)
    panel.refresh(select=disposable)
    with patch.object(window, '_confirm_delete', return_value=False):
        panel.delete_button.click()
        assert disposable.exists()
    with patch.object(window, '_confirm_delete', return_value=True):
        with patch('dictor.window.recycle', side_effect=OSError()):
            panel.delete_button.click()
            assert disposable.exists()
        panel.play_button.click()
        assert window.player.path == disposable
        if os.environ.get('DICTOR_TEST_TRASH') == '1':
            panel.delete_button.click()
        else:
            with patch('dictor.window.recycle', side_effect=lambda path: path.rename(folder/'trashed.wav')):
                panel.delete_button.click()
        assert not window.player.path and not disposable.exists()
        assert set(items()) == {alternate_path, external_path}


def run(app):
    if sys.platform == 'darwin':
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
        assert AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio) in range(4)

    # The null backend supplies silence and opens no microphone or speakers.
    with TemporaryDirectory() as workdir:
        folder = Path(workdir) / 'Дубли для теста'
        alternate = Path(workdir) / 'Вторая папка'
        alternate.mkdir()
        settings = QSettings(str(Path(workdir) / 'settings.ini'), QSettings.Format.IniFormat)
        settings.setValue('folder', str(folder))
        audio = AudioSystem([miniaudio.Backend.NULL])
        window = DictorWindow(audio, settings, ask_permission=False)
        window.show()
        scenario = check_window(window, folder, alternate)
        done = object()
        deadline = monotonic() + (110 if os.getenv('DICTOR_ASR_TEST') else 20)

        def advance():
            try:
                assert monotonic() < deadline, f'Smoke test timeout: {window.status.text()}'
                if next(scenario, done) is not done:
                    return
                restored = DictorWindow(audio, settings, ask_permission=False)
                assert restored.dark == window.dark
                assert restored.folder == alternate
                assert restored.recordings.list.count() == 2
                assert restored.format_box.currentData() == 'mp3'
                assert restored.preferred_mic == window.preferred_mic
                restored.close()
            except Exception:
                if sys.stderr is not None:
                    traceback.print_exc()
                if window.recording is not None:
                    window.recording.stop()
                    window.recording.thread.join(timeout=3)
                timer.stop()
                window.close()
                app.exit(1)
                return
            timer.stop()
            window.close()
            app.exit(0)

        timer = QTimer(interval=60)
        timer.timeout.connect(advance)
        timer.start()
        return app.exec()


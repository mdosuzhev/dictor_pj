from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback
import wave

import miniaudio
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest

from .audio import AudioSystem
from .files import RATE
from .window import DictorWindow


def run(app):
    if sys.platform == 'darwin':
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
        assert AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio) in range(4)
    # The null backend supplies silence and opens no microphone or speakers.
    with TemporaryDirectory() as workdir:
        folder = Path(workdir) / 'Дубли для теста'
        settings = QSettings(str(Path(workdir) / 'settings.ini'), QSettings.Format.IniFormat)
        settings.setValue('folder', str(folder))
        audio = AudioSystem([miniaudio.Backend.NULL])
        window = DictorWindow(audio, settings, ask_permission=False)
        window.show()
        deadline = monotonic() + 15
        step = 0
        expected_suffixes = ['.wav', '.mp3']

        def advance():
            nonlocal step
            try:
                assert monotonic() < deadline, f'Timeout at smoke step {step}: {window.status.text()}'
                index, action = divmod(step, 4)
                if index == len(expected_suffixes):
                    timer.stop()
                    restored = DictorWindow(audio, settings, ask_permission=False)
                    assert restored.folder == folder
                    assert restored.last == window.last
                    assert restored.format_box.currentData() == 'mp3'
                    assert restored.preferred_mic == window.preferred_mic
                    restored.close()
                    window.close()
                    app.exit(0)
                    return
                if action == 0:
                    assert window.microphones
                    window.mic_box.setCurrentIndex(1)
                    window.format_box.setCurrentIndex(index)
                    if index == 0:
                        window.record_button.click()
                    else:
                        QTest.keyClick(window, Qt.Key.Key_F9)
                    assert window.recording is not None, window.status.text()
                elif action == 1:
                    assert window.recording is not None, window.status.text()
                    if window.recording.frames < RATE // 5:
                        return
                    if index == 0:
                        QTest.keyClick(window, Qt.Key.Key_F9)
                    else:
                        window.record_button.click()
                elif action == 2:
                    if window.recording is not None:
                        return
                    path = window.last
                    assert path and path.suffix == expected_suffixes[index], window.status.text()
                    assert path.name.startswith(f'Запись {index + 1} ')
                    assert path.parent == folder
                    if path.suffix == '.wav':
                        with wave.open(str(path), 'rb') as wav:
                            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (RATE, 1, 2)
                    else:
                        info = miniaudio.mp3_get_file_info(str(path))
                        assert (info.sample_rate, info.nchannels) == (RATE, 1)
                    window.play_button.click()
                    assert window.player.device is not None, window.status.text()
                else:
                    if window.player.device is not None:
                        return
                step += 1
            except Exception:
                timer.stop()
                if sys.stderr is not None:
                    traceback.print_exc()
                if window.recording is not None:
                    window.recording.stop()
                    window.recording.thread.join(timeout=3)
                window.close()
                app.exit(1)

        timer = QTimer(interval=60)
        timer.timeout.connect(advance)
        timer.start()
        return app.exec()

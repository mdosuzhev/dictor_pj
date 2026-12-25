from dataclasses import dataclass
from datetime import date
from array import array
from collections import deque
from contextlib import nullcontext
import hashlib

from .voice import Voice
from pathlib import Path
import queue
import sys
import threading
from time import monotonic

import miniaudio
import numpy as np

from .files import CHANNELS, RATE, SAMPLE_WIDTH, TakeWriter


@dataclass(frozen=True)
class Microphone:
    key: str
    name: str
    device_id: object


class AudioSystem:
    def __init__(self, backends=None):
        if backends is None:
            backends = {
                'win32': [miniaudio.Backend.WASAPI],
                'darwin': [miniaudio.Backend.COREAUDIO],
            }.get(sys.platform, [miniaudio.Backend.PULSEAUDIO, miniaudio.Backend.ALSA])
        self.backends = backends

    def microphones(self, *, outputs=False) -> list[Microphone]:
        api = miniaudio.Devices(self.backends)
        devices = api.get_playbacks() if outputs else api.get_captures()
        microphones = []
        for item in devices:
            identity = bytes(miniaudio.ffi.buffer(item['id']))
            if sys.platform == 'win32':
                identity = identity[:128].decode('utf-16-le', errors='surrogatepass').split('\0')[0]
                identity = identity.encode('utf-16-le', errors='surrogatepass')
            else:
                identity = identity.split(b'\0', 1)[0]
            key = hashlib.sha256(identity).hexdigest()
            microphones.append(Microphone(key, item['name'], item['id']))
        return microphones

    def capture(self, microphone: Microphone | None):
        return miniaudio.CaptureDevice(
            input_format=miniaudio.SampleFormat.SIGNED16, nchannels=CHANNELS,
            sample_rate=RATE, buffersize_msec=10, backends=self.backends,
            device_id=microphone.device_id if microphone else None, app_name='Dictor',
        )

    def playback(self, output=None):
        return miniaudio.PlaybackDevice(
            output_format=miniaudio.SampleFormat.SIGNED16, nchannels=CHANNELS,
            sample_rate=RATE, device_id=output.device_id if output else None,
            buffersize_msec=10 if output else 40, backends=self.backends, app_name='Dictor',
        )


@dataclass(frozen=True)
class RecordingResult:
    path: Path | None = None
    interrupted: bool = False
    error: Exception | None = None


class CaptureUnavailable(Exception):
    pass


class Monitor:
    def __init__(self):
        self.device = None
        self.volume = .2
        self.failed = threading.Event()

    def start(self, audio, output):
        self.stop()
        self.failed.clear()
        self.queue = deque(maxlen=3)
        stream = self._stream()
        next(stream)
        self.device = audio.playback(output)
        self.device.stop_callback = self.failed.set
        try:
            self.device.start(stream)
        except Exception:
            self.stop()
            raise

    def stop(self):
        if self.device:
            self.device.stop_callback = None
            self.device.close()
            self.device = None

    def feed(self, samples):
        if self.device:
            self.queue.append(samples)

    def _stream(self):
        pending = array('h')
        count = yield
        while True:
            while len(pending) < count and self.queue:
                pending.extend(self.queue.popleft())
            volume = self.volume
            data = array('h', (int(x * volume) for x in pending[:count]))
            del pending[:count]
            count = yield data.tobytes().ljust(count * SAMPLE_WIDTH, bytes(1))


class Recording:
    def __init__(self, audio: AudioSystem, microphone: Microphone | None,
                 folder: Path | None, file_format: str, preset='Без обработки', monitor=None):
        self.voice = Voice(preset)
        self.monitor = monitor
        self.audio = audio
        self.microphone = microphone
        self.folder = folder
        self.file_format = file_format
        self.day = date.today()
        self.stop_requested = threading.Event()
        self.device_stopped = threading.Event()
        self.overrun = threading.Event()
        self.packets = queue.Queue(maxsize=128)
        self.started = False
        self.level = 0.0
        self.frames = 0
        self.result = None
        self.thread = threading.Thread(target=self._run, name='dictor-capture')

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_requested.set()

    def _samples(self):
        while True:
            samples = yield
            if not self.stop_requested.is_set() and not self.overrun.is_set() and samples:
                try:
                    self.packets.put_nowait(samples)
                except queue.Full:
                    self.overrun.set()

    def _run(self) -> None:
        try:
            self.result = self._record()
        except Exception as error:
            self.result = RecordingResult(error=error)

    def _record(self) -> RecordingResult:
        context = TakeWriter(self.folder, self.day, self.file_format) if self.folder else nullcontext()
        with context as writer:
            if self.stop_requested.is_set():
                return RecordingResult()
            try:
                device = self.audio.capture(self.microphone)
            except miniaudio.MiniaudioError as error:
                raise CaptureUnavailable(*error.args) from error
            with device:
                if self.stop_requested.is_set():
                    return RecordingResult()
                device.stop_callback = self.device_stopped.set
                samples = self._samples()
                next(samples)
                try:
                    device.start(samples)
                except miniaudio.MiniaudioError as error:
                    raise CaptureUnavailable(*error.args) from error
                self.started = True
                interrupted = self._capture_packets(writer)
            while not self.packets.empty():
                self._write(writer, self.packets.get_nowait())
            if writer is None:
                return RecordingResult(interrupted=interrupted)
            self._deliver(writer, self.voice.finish())
            if interrupted and not writer.frames:
                raise CaptureUnavailable()
            return RecordingResult(writer.finish(), interrupted)

    def _capture_packets(self, writer: TakeWriter) -> bool:
        last_packet = monotonic()
        while not self.stop_requested.is_set():
            if self.device_stopped.is_set() or self.overrun.is_set():
                return True
            try:
                samples = self.packets.get(timeout=0.05)
            except queue.Empty:
                if monotonic() - last_packet > 2.5:
                    return True
            else:
                last_packet = monotonic()
                self._write(writer, samples)
        return self.overrun.is_set() or self.device_stopped.is_set()

    def _write(self, writer: TakeWriter, samples) -> None:
        self._deliver(writer, self.voice.process(samples))

    def _deliver(self, writer, samples):
        if not len(samples):
            return
        if self.monitor:
            self.monitor.feed(samples)
        if writer:
            writer.write(samples.tobytes())
        self.frames += len(samples)
        self.level = max(max(samples), -min(samples)) / 32768


class Waveform(threading.Thread):
    """Bounded memory overview. Never decode the whole take into RAM."""
    def __init__(self, path, frames):
        super().__init__(daemon=True)
        self.path = path
        self.frames = frames
        self.cancel = threading.Event()
        self.peaks = ()

    def run(self):
        try:
            decoder = miniaudio.stream_file(str(self.path), nchannels=1, sample_rate=RATE,
                                            frames_to_read=16384)
            try:
                bins = np.zeros(512, dtype=np.int32)
                offset = 0
                for chunk in decoder:
                    if self.cancel.is_set():
                        return
                    samples = np.frombuffer(chunk, dtype=np.int16).astype(np.int32)
                    indices = (np.arange(len(samples), dtype=np.int64) + offset) * len(bins) // self.frames
                    np.maximum.at(bins, indices.clip(max=len(bins)-1), np.abs(samples))
                    offset += len(samples)
                self.peaks = tuple(np.sqrt(bins / max(1, bins.max())))
            finally:
                decoder.close()
        except (OSError, miniaudio.MiniaudioError):
            pass  # Seeking still works without an overview.


class Player:
    def __init__(self, audio: AudioSystem):
        self.audio = audio
        self.position = self.duration = 0
        self.wave = None
        self.lock = threading.Lock()
        self.path = None
        self.device = None
        self.decoder = None
        self.paused = False
        self.finish_at = None
        self.error = None

    def play(self, path: Path, *, frame=0, paused=False) -> None:
        self.stop()
        self.error = None
        try:
            info = miniaudio.get_file_info(str(path))
            self.duration = max(1, round(info.duration * RATE))
            self.position = min(max(0, frame), self.duration - 1)
            self.paused = paused
            self.decoder = miniaudio.stream_file(str(path), nchannels=CHANNELS, sample_rate=RATE,
                                                  seek_frame=self.position)
            self.path = path
            self.device = self.audio.playback()
            self.device.stop_callback = self._device_stopped
            stream = self._samples()
            next(stream)
            self.device.start(stream)
            self.wave = Waveform(path, self.duration)
            self.wave.start()
        except Exception:
            self.stop()
            raise

    def seek(self, frame):
        if self.path is None or self.error:
            return
        frame = min(max(0, frame), self.duration - 1)
        decoder = miniaudio.stream_file(str(self.path), nchannels=CHANNELS, sample_rate=RATE,
                                        seek_frame=frame)
        with self.lock:
            old, self.decoder = self.decoder, decoder
            self.position = frame
            self.finish_at = None
        old.close()

    def _device_stopped(self) -> None:
        self.error = miniaudio.MiniaudioError('Output device stopped')
        self.finish_at = monotonic()

    def toggle_pause(self) -> None:
        if self.path is not None and self.finish_at is None:
            self.paused = not self.paused

    def _samples(self):
        count = yield
        while True:
            with self.lock:
                samples = bytes(count * CHANNELS * SAMPLE_WIDTH)
                if not self.paused and self.finish_at is None:
                    try:
                        samples = self.decoder.send(count)
                        self.position = min(self.duration, self.position + len(samples) // CHANNELS)
                    except StopIteration:
                        self.finish_at = monotonic() + 0.15
                    except miniaudio.MiniaudioError as error:
                        self.error = error
                        self.finish_at = monotonic()
            count = yield samples

    def stop(self) -> None:
        if self.wave:
            self.wave.cancel.set()
            if self.wave.ident is not None:
                self.wave.join(timeout=.3)
            self.wave = None
        if self.device is not None:
            self.device.stop_callback = None
            self.device.close()
            self.device = None
        if self.decoder is not None:
            self.decoder.close()
            self.decoder = None
        self.path = None
        self.position = self.duration = 0
        self.paused = False
        self.finish_at = None


from datetime import date
import errno
from pathlib import Path
import re
import shutil
import stat
from tempfile import NamedTemporaryFile
import wave

import lameenc
from PySide6.QtCore import QLockFile

RATE = 48_000
CHANNELS = 1
SAMPLE_WIDTH = 2
BITRATE = 128
FORMATS = ('wav', 'mp3')
TAKE_NAME = re.compile(r'Запись ([0-9]{1,60}) (\d{4}-\d{2}-\d{2})\.(wav|mp3)', re.IGNORECASE)


def recording_files(folder: Path) -> list[Path]:
    recordings = []
    try:
        for path in folder.iterdir():
            if path.suffix.lower()[1:] not in FORMATS:
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                recordings.append((info.st_mtime_ns, path))
    except FileNotFoundError:
        return []
    recordings.sort(key=lambda item: (-item[0], item[1].name.casefold(), item[1].name))
    return [path for _, path in recordings]


def next_number(folder: Path, day: date) -> int:
    numbers = (
        int(match[1]) for item in folder.iterdir()
        if (match := TAKE_NAME.fullmatch(item.name)) and match[2] == day.isoformat()
    )
    return max(numbers, default=0) + 1


def publish_take(source: Path, day: date, file_format: str) -> Path:
    lock = QLockFile(str(source.parent / '.dictor-save.lock'))
    if not lock.tryLock(3000):
        raise OSError('Не удалось получить доступ к папке для сохранения.')
    try:
        number = next_number(source.parent, day)
        while True:
            target = source.parent / f'Запись {number} {day.isoformat()}.{file_format}'
            try:
                _publish(source, target)
                return target
            except FileExistsError:
                number += 1
    finally:
        lock.unlock()


def _publish(source: Path, target: Path) -> None:
    try:
        target.hardlink_to(source)
        return
    except OSError as error:
        unsupported = error.errno in {errno.ENOSYS, errno.ENOTSUP, errno.EPERM, errno.EACCES}
        if not unsupported and getattr(error, 'winerror', None) not in {1, 50}:
            raise

    # Some removable drives (including exFAT) do not have hard links.
    with source.open('rb') as original:
        output = target.open('xb')
        try:
            with output:
                shutil.copyfileobj(original, output)
        except OSError:
            target.unlink(missing_ok=True)
            raise


class TakeWriter:
    def __init__(self, folder: Path, day: date, file_format: str):
        if file_format not in FORMATS:
            raise ValueError(f'Unsupported format: {file_format}')
        self.folder = folder
        self.day = day
        self.file_format = file_format
        self.frames = 0
        self.temp = None
        self.wave = None
        self.encoder = None

    def __enter__(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.temp = NamedTemporaryFile(mode='w+b', prefix='.dictor-', suffix='.part',
                                       dir=self.folder, delete=False)
        try:
            if self.file_format == 'wav':
                self.wave = wave.open(self.temp, 'wb')
                self.wave.setparams((CHANNELS, SAMPLE_WIDTH, RATE, 0, 'NONE', ''))
            else:
                self.encoder = lameenc.Encoder()
                self.encoder.set_in_sample_rate(RATE)
                self.encoder.set_out_sample_rate(RATE)
                self.encoder.set_channels(CHANNELS)
                self.encoder.set_bit_rate(BITRATE)
                self.encoder.set_quality(2)
        except Exception:
            self.temp.close()
            Path(self.temp.name).unlink(missing_ok=True)
            raise
        return self

    def write(self, data: bytes) -> None:
        if len(data) % SAMPLE_WIDTH:
            raise ValueError('Incomplete PCM sample')
        if self.wave is not None:
            self.wave.writeframesraw(data)
        else:
            self.temp.write(self.encoder.encode(data))
        self.frames += len(data) // SAMPLE_WIDTH

    def finish(self) -> Path | None:
        if not self.frames:
            return None
        if self.wave is not None:
            self.wave.close()
            self.wave = None
        else:
            self.temp.write(self.encoder.flush())
        self.temp.close()
        return publish_take(Path(self.temp.name), self.day, self.file_format)

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            if self.wave is not None:
                self.wave.close()
        finally:
            try:
                self.temp.close()
            finally:
                Path(self.temp.name).unlink(missing_ok=True)

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import errno
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import miniaudio

from dictor.files import RATE, TakeWriter, publish_take


class TakeTests(unittest.TestCase):
    def setUp(self):
        workdir = TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.folder = Path(workdir.name)
        self.day = date(2026, 12, 24)
        self.pcm = b'\x11\x00' * (RATE // 4)

    def write(self, file_format, day=None):
        with TakeWriter(self.folder, day or self.day, file_format) as take:
            take.write(self.pcm)
            return take.finish()

    def test_formats_numbering_and_no_overwrite(self):
        existing = self.folder / 'Запись 1 2026-12-24.mp3'
        existing.write_bytes(b'old')
        wav = self.write('wav')
        mp3 = self.write('mp3')
        self.assertEqual(wav.name, 'Запись 2 2026-12-24.wav')
        self.assertEqual(mp3.name, 'Запись 3 2026-12-24.mp3')
        self.assertEqual(existing.read_bytes(), b'old')
        self.assertEqual(self.write('mp3', date(2026, 12, 25)).name, 'Запись 1 2026-12-25.mp3')
        with wave.open(str(wav), 'rb') as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (RATE, 1, 2))
            self.assertEqual(audio.readframes(audio.getnframes()), self.pcm)
        info = miniaudio.mp3_get_file_info(str(mp3))
        self.assertEqual((info.sample_rate, info.nchannels), (RATE, 1))
        self.assertGreater(info.duration, 0.2)
        decoded = miniaudio.stream_file(str(mp3), nchannels=1, sample_rate=RATE)
        try:
            self.assertGreater(sum(map(len, decoded)), RATE // 5)
        finally:
            decoded.close()

    def test_empty_take_leaves_no_files(self):
        for file_format in ('wav', 'mp3'):
            with TakeWriter(self.folder, self.day, file_format) as take:
                self.assertIsNone(take.finish())
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_parallel_saves_share_the_counter(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.write, ['wav', 'mp3']))
        self.assertEqual({path.stem for path in results}, {'Запись 1 2026-12-24', 'Запись 2 2026-12-24'})

    def test_drive_without_hardlinks_still_saves(self):
        original = self.folder / '.test.part'
        original.write_bytes(b'original')
        with patch.object(Path, 'hardlink_to', side_effect=OSError(errno.ENOTSUP, 'no hardlinks')):
            final = publish_take(original, self.day, 'wav')
        self.assertEqual(final.read_bytes(), b'original')


if __name__ == '__main__':
    unittest.main()

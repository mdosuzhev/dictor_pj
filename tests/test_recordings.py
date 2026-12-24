from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from dictor.files import recording_files


class RecordingListTests(unittest.TestCase):
    def test_lists_only_wav_and_mp3_in_the_selected_folder_newest_first(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            old = folder / 'Дубль 1.wav'
            new = folder / 'Правка.MP3'
            for path in (old, new, folder / '.dictor.part', folder / 'Сценарий.txt'):
                path.touch()
            os.utime(old, (30, 30))
            os.utime(new, (60, 60))
            nested = folder / 'Экспорт.wav'
            nested.mkdir()
            (nested / 'Другой дубль.wav').touch()

            self.assertEqual(recording_files(folder), [new, old])
            self.assertEqual(recording_files(folder / 'Ещё нет'), [])

            os.utime(old, (90, 90))
            self.assertEqual(recording_files(folder), [old, new])

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import hashlib
import wave

from dictor.rename import destination, rename_take
from dictor.trash import identity
from dictor import transcribe as asr


class TakeTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'Мои дубли'
        self.root.mkdir()
        self.source = self.root / 'Речь.WAV'
        with wave.open(str(self.source), 'wb') as wav:
            wav.setparams((1, 2, 48000, 0, 'NONE', ''))
            wav.writeframes(bytes(96000))
        self.original = identity(self.source, self.root)

    def test_names(self):
        for bad in ('', ' ', '.', '..', 'test ', 'a.', 'a/b', 'a\\b', 'a|b', 'a:b', 'a?', '*',
                    'con', 'nul.word', 'com1', 'LPT¹', 'aux', '<a>', '"a"', 'a.mp3', 'a'*252):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                destination(self.source, bad)
        dest = destination(self.source, 'Новый дубль.wav')
        self.assertEqual(dest.name, 'Новый дубль.WAV')
        dest.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            destination(self.source, 'новый Дубль')
        with self.assertRaises(OSError):
            rename_take(self.source, dest, self.root, self.original)
        self.assertEqual(dest.read_bytes(), b'keep')
        self.assertTrue(self.source.exists())

    def test_changed_source(self):
        self.source.write_bytes(b'changed')
        with self.assertRaises(OSError):
            rename_take(self.source, destination(self.source, 'Новый'), self.root, self.original)
        self.assertEqual(self.source.read_bytes(), b'changed')

    def test_save(self):
        txt = self.source.with_suffix('.txt')
        asr.save_text(txt, 'Текст')
        with self.assertRaises(FileExistsError):
            asr.save_text(txt, 'Другой')
        self.assertEqual(txt.read_text(encoding='utf-8'), 'Текст')
        asr.save_text(txt, 'Правка', True)
        self.assertEqual(txt.read_text(encoding='utf-8'), 'Правка')

    def test_download_and_cancel(self):
        spec = ('model.bin', 4, hashlib.sha256(b'abcd').hexdigest())
        def fetch(cancel, allow=True):
            return asr.ensure_file(self.root, asr.MODEL_ROOT, spec, lambda *a: None, cancel, allow)
        with patch('urllib.request.urlopen') as request:
            with self.assertRaises(RuntimeError):
                fetch(lambda: False, False)
            request.assert_not_called()
            request.return_value = BytesIO(b'xxxx')
            with self.assertRaises(RuntimeError):
                fetch(lambda: False)
            self.assertFalse((self.root / 'model.bin').exists())
            request.return_value = BytesIO(b'abcd')
            with self.assertRaises(asr.Cancelled):
                fetch(iter([False, True]).__next__)
            request.return_value = BytesIO(b'abcd')
            self.assertEqual(fetch(lambda: False).read_bytes(), b'abcd')
            request.reset_mock()
            fetch(lambda: False, False)
            request.assert_not_called()

    def test_cpu_fallback(self):
        def check(exe, work, model, lang, gpu, report, cancel):
            if gpu:
                raise RuntimeError('no GPU')
            with wave.open(str(work / 'input.wav')) as wav:
                self.assertEqual((wav.getframerate(), wav.getnchannels()), (16000, 1))
            return 'Пример'
        with patch.object(asr, 'ensure_file', return_value=self.root / 'dummy'), \
             patch.object(asr, 'gpu_cli'), patch.object(asr, 'recognize', side_effect=check) as calls:
            result = asr.transcribe(self.source, self.original, self.root, next(iter(asr.MODELS.values())),
                                    'ru', True, (), lambda *a: None, lambda: False)
        self.assertEqual(result, 'Пример')
        self.assertEqual(calls.call_count, 2)

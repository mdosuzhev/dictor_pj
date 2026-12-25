from io import BytesIO
from pathlib import Path
import hashlib
import ssl
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from dictor import diagnostics as diag
from dictor import transcribe as asr


class DiagnosticTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'Личная папка'
        self.root.mkdir()
        self.handler = diag.start('test', self.root)
        self.addCleanup(self.handler.close)
        self.addCleanup(diag.log.removeHandler, self.handler)
        self.path = self.root / 'logs' / 'dictor.log'

    def fetch(self, **kwargs):
        spec = ('model.bin', 4, hashlib.sha256(b'test').hexdigest())
        with patch('urllib.request.urlopen', **kwargs), self.assertRaises(RuntimeError):
            asr.ensure_file(self.root, asr.MODEL_ROOT, spec, lambda *_: None, lambda: False, True)
        return self.path.read_text(encoding='utf-8')

    def test_http_and_privacy(self):
        error = HTTPError('https://huggingface.co/private?token=SECRET', 403, 'PRIVATE', {}, None)
        data = self.fetch(side_effect=error)
        self.assertIn('stage=download.connect', data)
        self.assertIn('http=403 host=huggingface.co', data)
        for word in ('Личная папка', 'SECRET', 'PRIVATE', '/private', 'token='):
            self.assertNotIn(word, data)

    def test_tls_and_read_timeout(self):
        error = URLError(ssl.SSLCertVerificationError(1, 'PRIVATE'))
        data = self.fetch(side_effect=error)
        self.assertIn('SSLCertVerificationError', data)
        self.assertNotIn('PRIVATE', data)

        class Broken(BytesIO):
            def read(self, n):
                if self.tell():
                    raise TimeoutError('PRIVATE')
                return b'' if not n else super().read(n)
        data = self.fetch(return_value=Broken(b'ab'))
        self.assertIn('stage=download.read bytes=2', data)
        self.assertIn('type=TimeoutError', data)

    def test_disk_and_integrity(self):
        with patch.object(asr.tempfile, 'NamedTemporaryFile', side_effect=OSError(28, 'SECRET')):
            data = self.fetch()
        self.assertIn('download.tempfile type=OSError errno=28', data)
        self.assertNotIn('SECRET', data)
        self.assertIn('stage=download.size', self.fetch(return_value=BytesIO(b'x')))
        self.assertIn('stage=download.sha256', self.fetch(return_value=BytesIO(b'xxxx')))
        self.assertFalse((self.root / 'model.bin').exists())

    def test_rotation(self):
        self.handler.maxBytes = 200
        for i in range(50):
            diag.log.info('event %d', i)
        self.assertIn('event 49', self.path.read_text(encoding='utf-8'))
        self.assertEqual(len(list(self.path.parent.glob('dictor.log*'))), 4)

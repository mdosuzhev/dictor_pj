from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from urllib.error import URLError

from dictor import transcribe as asr


class MirrorTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.spec = ('sample.bin', 4, sha256(b'pass').hexdigest())

    def fetch(self, allow=True, cancel=lambda: False):
        return asr.ensure_model(self.cache, self.spec, lambda *_: None, cancel, allow)

    def test_primary_cache_and_manual_install(self):
        with patch('urllib.request.urlopen', return_value=BytesIO(b'pass')) as fetch:
            self.assertEqual(self.fetch().read_bytes(), b'pass')
            self.assertEqual(fetch.call_args.args[0], asr.MIRROR + self.spec[0])
            self.assertEqual(self.fetch(False).read_bytes(), b'pass')
            fetch.assert_called_once()

    def test_connection_reset_10054(self):
        with patch('urllib.request.urlopen', side_effect=[
                URLError(ConnectionResetError(10054, 'reset')), BytesIO(b'pass')]) as fetch:
            self.assertEqual(self.fetch().read_bytes(), b'pass')
            self.assertEqual([c.args[0] for c in fetch.call_args_list],
                             [host + self.spec[0] for host in (asr.MIRROR, asr.MODEL_ROOT)])

    def test_truncated_or_corrupt_never_installed(self):
        with patch('urllib.request.urlopen', side_effect=[BytesIO(b'p'), BytesIO(b'fail')]):
            with self.assertRaises(asr.SourceError):
                self.fetch()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_no_download_without_consent(self):
        (self.cache / self.spec[0]).write_bytes(b'fail')
        with patch('urllib.request.urlopen') as fetch:
            with self.assertRaises(asr.InvalidCache):
                self.fetch(False)
            fetch.assert_not_called()

    def test_cancel_between_hosts(self):
        with patch('urllib.request.urlopen', side_effect=TimeoutError()) as fetch:
            with self.assertRaises(asr.Cancelled):
                self.fetch(cancel=lambda: fetch.called)
            fetch.assert_called_once()

    def test_disk_errors_do_not_retry(self):
        with patch('urllib.request.urlopen') as fetch, patch.object(
                asr.tempfile, 'NamedTemporaryFile', side_effect=OSError(28, 'no space')):
            with self.assertRaisesRegex(RuntimeError, 'диске'):
                self.fetch()
            fetch.assert_not_called()

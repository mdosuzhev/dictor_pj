import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from dictor import updates


class UpdateTests(TestCase):
    def check(self, tag='v0.10.1', **changes):
        name = updates.ASSETS['win32']
        asset = dict(name=name, size=4, state='uploaded',
                     digest='sha256:' + hashlib.sha256(b'test').hexdigest(),
                     browser_download_url=f'https://github.com/{updates.REPO}/releases/download/{tag}/{name}')
        asset.update(changes)
        payload = dict(tag_name=tag, draft=False, prerelease=False, assets=[asset])
        with patch.object(updates, 'request', return_value=BytesIO(json.dumps(payload).encode())):
            return updates.latest('win32')

    def test_verification(self):
        self.assertIsNone(self.check('v0.2.1'))
        for wrong in (dict(digest=None), dict(browser_download_url='https://other.invalid'),
                      dict(name='../unsafe.exe'), dict(state='new')):
            with self.assertRaises(ValueError):
                self.check(**wrong)
        release = self.check()
        with TemporaryDirectory() as tmp:
            for content in (b'fail', b'cut', b'excess'):
                with patch.object(updates, 'request', return_value=BytesIO(content)), self.assertRaises(ValueError):
                    updates.download(release, Path(tmp), lambda n: None, lambda: False)
            self.assertFalse(any(p.is_file() for p in Path(tmp).rglob('*')))
            reports = []
            with patch.object(updates, 'request', return_value=BytesIO(b'test')):
                path = updates.download(release, Path(tmp), reports.append, lambda: False)
            self.assertEqual(reports, [100])
            self.assertTrue(updates.verified(path, release))
            path.write_bytes(b'fail')
            self.assertFalse(updates.verified(path, release))

    def test_api_errors(self):
        for code in (401, 404, 403, 429):
            error = HTTPError(updates.API, code, '', {}, None)
            with patch.object(updates, 'request', side_effect=error), self.assertRaises(HTTPError):
                updates.latest('win32')
            self.assertIn('GitHub', updates.failure(error))

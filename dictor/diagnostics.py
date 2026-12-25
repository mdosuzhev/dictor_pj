"""Small, local-only diagnostic log. Never log raw exceptions, URLs or Whisper output."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import shutil
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit


log = logging.getLogger('dictor')
log.propagate = False
log.setLevel(logging.INFO)
log.addHandler(logging.NullHandler())


def start(version, root=None):
    if root is None:
        root = (Path(sys.executable).parent if getattr(sys, 'frozen', False)
                else Path(__file__).resolve().parent.parent)
    folder = root / 'logs'
    try:
        folder.mkdir(exist_ok=True)
        handler = RotatingFileHandler(folder / 'dictor.log', maxBytes=1024 * 1024,
                                      backupCount=3, encoding='utf-8')
    except OSError:
        return None
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.addHandler(handler)
    log.info('app.start version=%s platform=%s', version, sys.platform)
    return handler


def free_mb(folder):
    try:
        return shutil.disk_usage(folder).free // (1024 * 1024)
    except OSError:
        return -1


def endpoint(url):
    try:
        host = urlsplit(url).hostname or ''
    except (TypeError, ValueError):
        return 'unknown'
    for domain in ('huggingface.co', 'hf.co', 'github.com', 'githubusercontent.com'):
        if host == domain or host.endswith('.' + domain):
            return host
    return 'other'


def failure(stage, error):
    # Numeric OS / TLS diagnostics survive wrapping by urllib. Messages may
    # contain local filenames, proxy credentials and signed redirect URLs.
    seen = set()
    while isinstance(error, BaseException) and id(error) not in seen:
        seen.add(id(error))
        fields = ['type=' + type(error).__name__]
        if isinstance(error, HTTPError):
            fields.extend((f'http={error.code}', 'host=' + endpoint(error.url)))
        for key in ('errno', 'winerror', 'verify_code', 'expected'):
            value = getattr(error, key, None)
            if isinstance(value, int):
                fields.append(f'{key}={value}')
        log.error('%s %s', stage, ' '.join(fields))
        reason = error.reason if isinstance(error, URLError) else None
        error = reason if isinstance(reason, BaseException) else error.__cause__ or error.__context__

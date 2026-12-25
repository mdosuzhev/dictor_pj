"""Local Whisper inference. Network functions only receive fixed public dependencies."""
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
import zipfile

import certifi
import miniaudio

from .trash import identity
from .diagnostics import endpoint, failure, free_mb, log as events

from .model_catalog import MODEL_ROOT, MIRROR, MODELS

CUDA = ('whisper-cublas-12.4.0-bin-x64.zip', 459854042,
        'c12a563333d3c3707be70754dc0e87c1cb58aa6333a87055bbcf9b524488dfb0')
ENGINE_ROOT = 'https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.3/'
CPU = (Path(sys.executable).parent if getattr(sys, 'frozen', False)
       else Path(__file__).resolve().parent.parent) / 'whisper' / 'whisper-cli.exe'


class SourceError(RuntimeError):
    pass


class InvalidCache(RuntimeError):
    def __init__(self, spec):
        self.spec = spec
        super().__init__('Файл отсутствует или повреждён. Нажмите «Скачать», чтобы получить его заново.')


class Cancelled(Exception):
    pass


def check(cancel):
    if cancel():
        raise Cancelled()


def has_cuda():
    if sys.platform != 'win32':
        return False
    import ctypes
    try:
        cuda = ctypes.WinDLL('nvcuda.dll', winmode=0x800)
        count = ctypes.c_int()
        return cuda.cuInit(0) == 0 and cuda.cuDeviceGetCount(ctypes.byref(count)) == 0 and count.value > 0
    except (OSError, AttributeError):
        return False


def ensure_file(folder, url, spec, report, cancel, allow_download):
    name, size, digest = spec
    target = folder / name
    events.info('asset.check name=%s expected_bytes=%d download_allowed=%s free_mb=%d',
                name, size, allow_download, free_mb(folder))
    check(cancel)
    if target.exists() and not target.is_symlink() and target.stat().st_size == size:
        report('Проверяю SHA-256…', -1)
        with target.open('rb') as src:
            if hashlib.file_digest(src, 'sha256').hexdigest() == digest:
                events.info('cache.verified name=%s', name)
                return target
            events.warning('cache.sha256_mismatch name=%s', name)
    if not allow_download:
        events.warning('cache.unavailable name=%s', name)
        raise InvalidCache(spec)
    partial = None
    stage = 'download.tempfile'
    received = 0
    started = time.monotonic()
    try:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
            partial = Path(out.name)
            sha = hashlib.sha256()
            service = 'GitHub' if url.startswith('https://github.com/') else 'Hugging Face'
            label = ('CUDA' if spec == CUDA else 'Whisper') + ' · ' + service
            report('Подключение · ' + label, -1)
            stage = 'download.tls_context'
            context = ssl.create_default_context()
            context.load_verify_locations(cafile=certifi.where())
            stage = 'download.connect'
            events.info('download.start host=%s timeout_s=25', endpoint(url))
            with urllib.request.urlopen(url + name, timeout=25, context=context) as response:
                length = getattr(response, 'headers', {}).get('Content-Length', '')
                events.info('download.response host=%s http=%s content_length=%s',
                            endpoint(getattr(response, 'url', url)), getattr(response, 'status', None),
                            length if length.isdecimal() else 'unknown')
                stage = 'download.read'
                last = -1
                while block := response.read(256 * 1024):
                    check(cancel)
                    received += len(block)
                    if out.tell() + len(block) > size:
                        stage = 'download.oversize'
                        raise ValueError()
                    sha.update(block)
                    stage = 'download.write'
                    out.write(block)
                    stage = 'download.read'
                    percent = out.tell() * 100 // size
                    if percent != last:
                        report(f'{label} · {out.tell()/1e6:.1f} из {size/1e6:.1f} МБ', percent)
                        if percent // 10 != last // 10:
                            events.info('download.progress percent=%d bytes=%d', percent, received)
                        last = percent
            stage = 'download.size' if out.tell() != size else 'download.sha256'
            if out.tell() != size or sha.hexdigest() != digest:
                events.error('download.integrity expected_bytes=%d actual_bytes=%d sha256_match=%s',
                             size, out.tell(), sha.hexdigest() == digest)
                raise ValueError()
        check(cancel)
        stage = 'download.replace'
        partial.replace(target)
        events.info('download.verified bytes=%d elapsed_s=%.2f', received, time.monotonic()-started)
        return target
    except Exception as exc:
        if isinstance(exc, Cancelled):
            events.info('download.cancelled bytes=%d', received)
            raise
        events.error('download.failed stage=%s bytes=%d elapsed_s=%.2f free_mb=%d',
                     stage, received, time.monotonic()-started, free_mb(folder))
        failure(stage, exc)
        if stage in ('download.connect', 'download.read', 'download.oversize',
                     'download.size', 'download.sha256') and isinstance(exc, (OSError, ValueError, HTTPException)):
            raise SourceError('Источник не ответил или файл не прошёл проверку.') from exc
        if not isinstance(exc, (OSError, ValueError)):
            raise
        raise RuntimeError('Не удалось сохранить файл. Проверьте права на запись и место на диске.') from exc
    finally:
        if partial:
            partial.unlink(missing_ok=True)


def ensure_model(cache, spec, report, cancel, allow_download):
    # Consent covers only this model. Both hosts must return identical verified bytes.
    try:
        return ensure_file(cache, MIRROR, spec, report, cancel, allow_download)
    except SourceError:
        check(cancel)
        if not allow_download:
            raise
        events.warning('model.fallback from=github.com to=huggingface.co')
        report('GitHub недоступен. Пробую Hugging Face…', -1)
    try:
        return ensure_file(cache, MODEL_ROOT, spec, report, cancel, True)
    except SourceError as exc:
        raise SourceError('Модель не удалось получить с GitHub и Hugging Face. '
                          'Повторите позже или скопируйте ' + spec[0] +
                          ' в %LOCALAPPDATA%\\Dictor\\Dictor\\whisper.') from exc


def prepare_audio(source, output, cancel):
    stream = miniaudio.stream_file(str(source), nchannels=1, sample_rate=16000, frames_to_read=16384)
    try:
        with wave.open(str(output), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', ''))
            for block in stream:
                check(cancel)
                wav.writeframesraw(block.tobytes())
    finally:
        stream.close()


def gpu_cli(archive, work, cancel):
    # Only extract the pinned, verified distribution into this job's private directory.
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            name = Path(item.filename).name
            if item.filename != 'Release/' + name or not (name.endswith('.dll') or name == 'whisper-cli.exe'):
                continue
            with z.open(item) as src, (work / name).open('xb') as dst:
                while chunk := src.read(1024 * 1024):
                    check(cancel)
                    dst.write(chunk)
    return work / 'whisper-cli.exe'


def recognize(exe, work, model, lang, gpu, report, cancel):
    label = 'Распознаю · ' + ('NVIDIA' if gpu else 'CPU')
    report(label, -1)
    output = 'cuda' if gpu else 'cpu'
    args = [str(exe), '-m', '../' + model.name, '-f', 'input.wav', '-l', lang,
            '-pp', '-nt', '-otxt', '-of', output, '-t', str(min(4, max(1, (os.cpu_count() or 2)//2)))]
    if not gpu:
        args.append('-ng')
    check(cancel)
    events.info('inference.start backend=%s', output)
    log_path = work / (output + '.log')
    with log_path.open('wb') as log, log_path.open('rb') as reader:
        with subprocess.Popen(args, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
            try:
                while proc.poll() is None:
                    check(cancel)
                    for line in reader.readlines():
                        match = re.search(rb'progress =\s*(\d+)%', line)
                        if match:
                            report(label, min(99, int(match[1])))
                    time.sleep(.15)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            check(cancel)
            events.info('inference.exit backend=%s code=%d', output, proc.returncode)
            if proc.returncode:
                raise RuntimeError('Whisper не смог обработать запись. Попробуйте модель Base.')
    return (work / (output + '.txt')).read_text(encoding='utf-8').strip()


def transcribe(source, original, cache, spec, lang, gpu, downloads, report, cancel):
    events.info('transcription.start model=%s language=%s gpu=%s', spec[0], lang, gpu)
    cache.mkdir(parents=True, exist_ok=True)
    model = ensure_model(cache, spec, report, cancel, spec in downloads)
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        work = Path(temp)
        if original != identity(source, source.parent):
            raise RuntimeError('Запись изменилась. Выберите файл заново.')
        report('Подготавливаю звук…', -1)
        events.info('audio.prepare')
        prepare_audio(source, work / 'input.wav', cancel)
        events.info('audio.ready')
        if gpu:
            try:
                archive = ensure_file(cache, ENGINE_ROOT, CUDA, report, cancel, CUDA in downloads)
                report('Подготавливаю CUDA…', -1)
                exe = gpu_cli(archive, work, cancel)
                return recognize(exe, work, model, lang, True, report, cancel)
            except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                failure('gpu.fallback', exc)
                report('Не удалось использовать NVIDIA. Перехожу на CPU.', -1)
        return recognize(CPU, work, model, lang, False, report, cancel)


def save_text(path, text, overwrite=False):
    if not overwrite:
        with path.open('x', encoding='utf-8') as out:
            out.write(text)
        return
    if path.is_symlink() or not path.is_file():
        raise OSError('Invalid text file')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8') as out:
        pending = Path(out.name)
        out.write(text)
    try:
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)

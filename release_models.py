"""Fetch only the three pinned, separately distributed release assets."""
import hashlib
from pathlib import Path
import subprocess

from dictor.model_catalog import MODELS, MODEL_ROOT

for name, size, digest in MODELS.values():
    path = Path(name)
    subprocess.run(['curl', '--fail', '--location', '--retry', '3', '--retry-all-errors',
                    '--max-time', '300', '--proto', '=https', '--silent', '--show-error',
                    '--output', name, MODEL_ROOT + name], check=True)
    with path.open('rb') as src:
        if path.stat().st_size != size or hashlib.file_digest(src, 'sha256').hexdigest() != digest:
            raise ValueError(f'Invalid model: {name}')
    print(f'{name}: verified {size} bytes')

"""CI packaging helper. No model is distributed in the installer."""
from pathlib import Path
import zipfile
from dictor.transcribe import ENGINE_ROOT, MODELS, MODEL_ROOT, ensure_file

cpu = ('whisper-bin-x64.zip', 3968674, 'd824b1e37599f882b396e73f1ee0bfd5d0529f700314c48311dcbd00b803321d')
fixture = ('jfk.wav', 352078, '59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e')
artifacts = Path('asr-test')
artifacts.mkdir(exist_ok=True)
runtime = Path('whisper')
runtime.mkdir(exist_ok=True)


def fetch(url, spec):
    return ensure_file(artifacts, url, spec, lambda *args: None, lambda: False, True)


with zipfile.ZipFile(fetch(ENGINE_ROOT, cpu)) as package:
    for name in ('whisper-cli.exe', 'ggml-base.dll', 'ggml-cpu.dll', 'ggml.dll', 'whisper.dll', 'SDL2.dll'):
        (runtime / name).write_bytes(package.read('Release/' + name))
fetch('https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.8.3/samples/', fixture)
fetch(MODEL_ROOT, MODELS['Base · быстро'])

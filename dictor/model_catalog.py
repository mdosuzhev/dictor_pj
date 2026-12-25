"""Pinned upstream revision and SHA-256 values for both model sources."""

MODEL_ROOT = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/'
MODELS = {
    'Small · стандарт': ('ggml-small-q5_1.bin', 190085487, 'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb'),
    'Medium · качество': ('ggml-medium-q5_0.bin', 539212467, '19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f'),
    'Base · быстро': ('ggml-base-q5_1.bin', 59707625, '422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898'),
}
MIRROR = 'https://github.com/mdosuzhev/dictor_pj/releases/download/v0.2.6/'

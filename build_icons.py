"""Package the transparent Dictor artwork as a multi-resolution Windows icon."""
from PIL import Image

with Image.open('megaphone.png') as source:
    assert source.mode == 'RGBA' and source.getpixel((0, 0))[3] == 0
    source.save('Dictor.ico', sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    source.resize((256, 256), Image.Resampling.LANCZOS).save('Dictor.png')
with Image.open('Dictor.ico') as icon:
    assert {(16,16), (32,32), (256,256)} <= icon.ico.sizes()
    for size in icon.ico.sizes():
        assert icon.ico.getimage(size).getpixel((0, 0))[3] == 0

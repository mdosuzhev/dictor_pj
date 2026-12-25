"""Draw the Dictor megaphone and export native app icons."""
from PIL import Image, ImageDraw

base = Image.new('RGBA', (1024,1024))
pen = ImageDraw.Draw(base)
pen.rounded_rectangle((24,24,1000,1000), 224, fill='#ba572b')
logo = Image.new('RGBA', base.size)
pen = ImageDraw.Draw(logo)
pen.polygon([(256,512),(400,512),(456,816),(312,816)], '#452520')
pen.rounded_rectangle((136,336,408,600), 72, fill='#ffdea0')
pen.polygon([(336,336),(688,184),(688,752),(336,600)], '#fff6dc')
pen.polygon([(336,520),(688,592),(688,752),(336,600)], '#f2c27d')
pen.rounded_rectangle((656,168,728,768),32,fill='#512921')
for y in (-120,0,120):
    pen.line((800,464+y,888,464+int(y*1.35)), fill='#fff6dc', width=48)
base.alpha_composite(logo.rotate(14, Image.Resampling.BICUBIC))
base.save('Dictor.ico', sizes=[(s,s) for s in (16,20,24,32,40,48,64,128,256)])
base.save('Dictor.icns')
base.resize((256,256), Image.Resampling.LANCZOS).save('Dictor.png')
with Image.open('Dictor.ico') as ico:
    assert {(16,16), (32,32), (256,256)} <= ico.ico.sizes()
with Image.open('Dictor.icns') as icns:
    assert icns.size == (1024,1024)

"""Tile test frames into one contact sheet (transparent frames composited over the page colour)."""
import sys, os, glob
from PIL import Image, ImageDraw

d = sys.argv[1]
files = sorted(glob.glob(os.path.join(d, 'f*.png')))
ims = []
for f in files:
    im = Image.open(f).convert('RGBA')
    bg = Image.new('RGBA', im.size, (243, 245, 244, 255))
    bg.alpha_composite(im)
    ImageDraw.Draw(bg).text((8, 6), os.path.basename(f)[1:4], fill=(255, 60, 60, 255))
    ims.append(bg.convert('RGB'))
cols = 3 if len(ims) > 4 else 2
w, h = ims[0].size
rows = (len(ims) + cols - 1) // cols
sheet = Image.new('RGB', (w * cols, h * rows), (0, 0, 0))
for i, im in enumerate(ims):
    sheet.paste(im, ((i % cols) * w, (i // cols) * h))
sheet.save(os.path.join(d, 'sheet.png'))
print('sheet', len(ims))

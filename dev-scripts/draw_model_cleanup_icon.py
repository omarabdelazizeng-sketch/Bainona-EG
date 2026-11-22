"""Draw the 32px ribbon icon from geometric paths (supersampled, no external assets)."""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Template.panel',
                    'col2.stack', 'Model Cleanup.pushbutton', 'icon.png')
scale = 4
im = Image.new('RGBA', (32 * scale, 32 * scale))
d = ImageDraw.Draw(im)


def polygon(points, fill):
    d.polygon([(x * scale, y * scale) for x, y in points], fill=fill)


navy, blue, pale, danger = '#28588C', '#1D63B8', '#DCE8F8', '#B0303A'
# Stacked model sheets and the sweep head; red is reserved for the deletion cue.
polygon([(3, 4), (17, 4), (21, 8), (21, 21), (3, 21)], navy)
polygon([(5, 6), (16, 6), (19, 9), (19, 19), (5, 19)], pale)
for y, width in ((9, 9), (13, 7), (17, 5)):
    d.line([(7 * scale, y * scale), ((7 + width) * scale, y * scale)], fill=blue, width=2 * scale)
d.line([(27 * scale, 3 * scale), (18 * scale, 21 * scale)], fill=blue, width=3 * scale)
polygon([(16, 18), (24, 22), (26, 29), (10, 29)], navy)
polygon([(16, 21), (22, 24), (23, 27), (13, 27)], pale)
for x in (15, 18, 21):
    d.line([(x * scale, 25 * scale), (x * scale, 29 * scale)], fill=blue, width=scale)
d.ellipse((23 * scale, 10 * scale, 31 * scale, 18 * scale), fill=danger)
d.line([(25 * scale, 14 * scale), (29 * scale, 14 * scale)], fill='#FFFFFF', width=2 * scale)
im.resize((32, 32), Image.Resampling.LANCZOS).save(path)
print(path)

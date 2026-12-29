"""Draw the Family Purge ribbon icons, light and dark (supersampled, no external assets)."""
import os
import sys
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Families.panel', 'Family Purge.pushbutton')
S = 8


def draw(name, ink, accent):
    im = Image.new('RGBA', (32 * S, 32 * S))
    d = ImageDraw.Draw(im)

    def line(points, fill, width=2.0):
        pts = [(x * S, y * S) for x, y in points]
        d.line(pts, fill=fill, width=int(width * S), joint='curve')
        r = width * S / 2.0
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    # A family as a box: top face, two sides.
    line([(12, 3), (21, 7.5), (12, 12), (3, 7.5), (12, 3)], ink)
    line([(3, 7.5), (3, 18.5), (12, 23), (12, 12)], ink)
    line([(21, 7.5), (21, 12.5)], ink)
    # Size bars that get shorter: what the tool does.
    line([(17, 17.5), (29, 17.5)], accent, 2.6)
    line([(17, 22.7), (25, 22.7)], accent, 2.6)
    line([(17, 27.9), (20.5, 27.9)], accent, 2.6)
    path = os.path.join(FOLDER, name)
    im.resize((32, 32), Image.Resampling.LANCZOS).save(path)
    print(path)


draw('icon.png', '#1F2933', '#1D63B8')
draw('icon.dark.png', '#F2F5F8', '#6FA8F0')

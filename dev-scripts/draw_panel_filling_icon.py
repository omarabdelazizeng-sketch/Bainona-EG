"""Draw the Panel Filling ribbon icons (64px line art, light + dark), supersampled.

Matches Panel Load Bridge: navy strokes on light, amber strokes on dark.
A panel-schedule table with filled rows and a pencil writing into the last row.
"""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Electrical.panel', 'col1.stack',
                      'Panel Filling.pushbutton')
S = 8           # supersample factor
W = 64


def draw(colour, path):
    im = Image.new('RGBA', (W * S, W * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def line(points, width=3):
        d.line([(x * S, y * S) for x, y in points], fill=colour, width=int(width * S), joint='curve')

    def rect(x0, y0, x1, y1, width=3):
        d.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), outline=colour, width=int(width * S))

    def box(x0, y0, x1, y1):
        d.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), fill=colour)

    # Schedule table: header band, three rows, a circuit-number column.
    rect(6, 6, 46, 54)
    box(6, 6, 46, 16)
    for y in (26, 36, 46):
        line([(6, y), (46, y)], width=2)
    line([(16, 16), (16, 54)], width=2)
    # Filled values in the first two rows; the third row is being written.
    for y in (21, 31):
        line([(21, y), (40, y)], width=3)
    line([(21, 41), (28, 41)], width=3)

    # Pencil writing into the third row.
    line([(36, 44), (56, 24)], width=7)
    d.polygon([(31 * S, 49 * S), (33 * S, 41 * S), (39 * S, 47 * S)], fill=colour)
    clear = (0, 0, 0, 0)
    d.line([(38 * S, 43.5 * S), (54.5 * S, 27 * S)], fill=clear, width=int(2.4 * S))
    line([(51, 29), (54, 32)], width=2)

    im.resize((W, W), Image.LANCZOS).save(path)


draw((34, 57, 106, 255), os.path.join(FOLDER, 'icon.png'))
draw((236, 163, 47, 255), os.path.join(FOLDER, 'icon.dark.png'))

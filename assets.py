"""Build Roomcast's app icon and speaker illustration."""

import math
from pathlib import Path

from PIL import Image, ImageDraw

dest = Path(__file__).parent
ink = "#132936"
mint = "#75ead2"


def icon():
    im = Image.new("RGBA", (256, 256))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 255, 255), radius=62, fill=ink)
    for i, h in enumerate([56, 106, 158, 88, 48]):
        x = 52 + i * 38
        d.rounded_rectangle(
            (x - 11, 128 - h / 2, x + 11, 128 + h / 2),
            radius=11,
            fill=mint if i != 2 else "#efffff",
        )
    im.save(dest / "roomcast.ico", sizes=[(i, i) for i in [16, 24, 32, 48, 64, 128, 256]])


def speaker():
    K = 4
    im = Image.new("RGB", (202 * K, 186 * K), ink)
    d = ImageDraw.Draw(im)

    def box(*a):
        return tuple(int(v * K) for v in a)

    for rad, c in [(88, "#1c3542"), (72, "#23414e"), (59, "#29515b")]:
        d.ellipse(box(104 - rad, 96 - rad, 104 + rad, 96 + rad), outline=c, width=K)
    for x, y, r in [(36, 71, 2.1), (162, 106, 2.4), (137, 14, 1.9), (52, 143, 1.6)]:
        d.ellipse(box(x - r, y - r, x + r, y + r), fill="#70cbb9")
    mask = Image.new("L", im.size)
    m = ImageDraw.Draw(mask)
    m.rounded_rectangle(box(62, 43, 146, 147), radius=31 * K, fill=255)
    body = im.copy()
    b = ImageDraw.Draw(body)
    for x in range(62 * K, 147 * K):
        q = (x / K - 104) / 42
        v = math.sqrt(max(0, 1 - q * q))
        t = 0.1 + 0.68 * v - 0.2 * q
        b.line((x, 40 * K, x, 150 * K), fill=tuple(int(a * t) for a in (172, 206, 214)))
    for y in range(42 * K, 152 * K, 8):
        for x in range(62 * K + (y // 8 % 2) * 4, 147 * K, 8):
            b.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#425d6b")
    im.paste(body, mask=mask)
    d.ellipse(box(73, 44, 135, 60), fill="#2b4654", outline="#bedddb", width=K)
    for i in range(23, 0, -1):
        p = i / 23
        col = (int(100 + p * 26), int(254 - p * 163), int(224 - p * 79))
        d.ellipse(box(104 - i, 52 - 5.8 * p, 104 + i, 52 + 5.8 * p), fill=col)
    im.save(dest / "speaker.png")


icon()
speaker()

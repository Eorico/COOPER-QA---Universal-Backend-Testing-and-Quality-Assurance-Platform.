"""Regenerate the pixel-art logo, app icon and checkbox tick from Cooper's in-code artwork.

    python tools/make_icons.py

Writes assets/logo.png (512 px), assets/icon.png (256 px), assets/icon.ico (16-256 px) and
assets/check.png. Everything is drawn small and enlarged with nearest-neighbour scaling, so the
pixels stay crisp.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, Qt  # noqa: E402
from PyQt5.QtGui import QColor, QImage  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from ui.mascot import logo_image  # noqa: E402

CHECK = ["........",
         "......##",
         ".....##.",
         "#...##..",
         "##.##...",
         ".###....",
         "..#.....",
         "........"]


def big(img: QImage, factor: int) -> QImage:
    return img.scaled(img.width() * factor, img.height() * factor, Qt.IgnoreAspectRatio, Qt.FastTransformation)


def to_pil(img: QImage):
    from PIL import Image
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(data)))


def main() -> None:
    QApplication.instance() or QApplication(sys.argv)
    assets = ROOT / "assets"
    base = logo_image(32)
    big(base, 16).save(str(assets / "logo.png"))
    big(base, 8).save(str(assets / "icon.png"))
    frames = {16: logo_image(16), 24: logo_image(24), 32: base, 48: big(logo_image(24), 2), 64: big(base, 2),
              128: big(base, 4), 256: big(base, 8)}
    pil = {size: to_pil(img).convert("RGBA") for size, img in frames.items()}
    pil[256].save(assets / "icon.ico", format="ICO", sizes=[(s, s) for s in frames],
                  append_images=[pil[s] for s in frames if s != 256])
    tick = QImage(8, 8, QImage.Format_ARGB32)
    tick.fill(Qt.transparent)
    for y, row in enumerate(CHECK):
        for x, ch in enumerate(row):
            if ch == "#":
                tick.setPixelColor(x, y, QColor("#000000"))
    big(tick, 2).save(str(assets / "check.png"))
    print("Wrote logo.png, icon.png, icon.ico and check.png in", assets)


if __name__ == "__main__":
    main()

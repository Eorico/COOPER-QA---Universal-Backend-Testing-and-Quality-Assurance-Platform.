"""Regenerate the logo and app icon from Cooper's in-code artwork, so they always match the mascot.

    python tools/make_icons.py

Writes assets/logo.png (512 px), assets/icon.png (256 px) and assets/icon.ico (16-256 px).
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PyQt5.QtGui import QImage, QPainter  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from ui.mascot import paint_logo  # noqa: E402


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    paint_logo(p, QRectF(0, 0, size, size))
    p.end()
    return img


def main() -> None:
    QApplication.instance() or QApplication(sys.argv)
    assets = ROOT / "assets"
    render(512).save(str(assets / "logo.png"))
    render(256).save(str(assets / "icon.png"))
    from PIL import Image
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    render(256).save(buf, "PNG")
    big = Image.open(io.BytesIO(bytes(data)))
    big.save(assets / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Wrote logo.png, icon.png and icon.ico in", assets)


if __name__ == "__main__":
    main()

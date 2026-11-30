"""Pixel-art helpers.

Vector art is rendered small (one image pixel = one "art pixel"), then ``crisp`` snaps it to hard edges
and a few colour levels, and it is shown enlarged with nearest-neighbour scaling. That turns the mascot,
logo, icons and workshop into real chunky pixel art while keeping one source of truth for the drawings.
"""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QApplication

UI_FAMILY = "VT323"
MONO_FAMILY = "VT323"
FONT_SCALE = 1.3   # VT323 has a small x-height; every size is enlarged by this factor
_loaded = False


def load_fonts(asset) -> None:
    """Register the bundled OFL pixel font (application only; nothing is installed system-wide)."""
    global _loaded
    if _loaded:
        return
    for name in ("VT323-Regular.ttf",):
        QFontDatabase.addApplicationFont(asset(f"fonts/{name}"))
    _loaded = True


def font(px: int, bold: bool = False, mono: bool = False) -> QFont:
    f = QFont(MONO_FAMILY if mono else UI_FAMILY)
    f.setPixelSize(max(1, round(px * FONT_SCALE)))
    f.setBold(bold)
    return f


# ---------------------------------------------------------------------- rasterising
_ALPHA = bytes(0 if a < 110 else 255 for a in range(256))


def _levels(n: int) -> bytes:
    step = 255 / (n - 1)
    return bytes(int(round(round(v / step) * step)) for v in range(256))


_POSTER = {n: _levels(n) for n in (5, 6, 8, 12)}


def crisp(img: QImage, levels: int = 8) -> QImage:
    """Hard alpha edges and posterised colour channels, done with C-speed byte tables."""
    img = img.convertToFormat(QImage.Format_ARGB32)
    size = img.sizeInBytes()
    ptr = img.bits()
    ptr.setsize(size)
    buf = bytearray(ptr.asstring())
    table = _POSTER.get(levels) or _levels(levels)
    buf[3::4] = buf[3::4].translate(_ALPHA)
    for ch in (0, 1, 2):
        buf[ch::4] = buf[ch::4].translate(table)
    out = QImage(bytes(buf), img.width(), img.height(), img.bytesPerLine(), QImage.Format_ARGB32)
    return out.copy()


def outline(img: QImage, color: str = "#2b1608") -> QImage:
    """Add a one-pixel dark outline around every opaque shape (the classic sprite edge)."""
    import numpy as np
    img = img.convertToFormat(QImage.Format_ARGB32)
    w, h = img.width(), img.height()
    ptr = img.bits()
    ptr.setsize(img.sizeInBytes())
    arr = np.frombuffer(ptr.asstring(), dtype=np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w].copy()
    solid = arr[:, :, 3] > 0
    grown = solid.copy()
    grown[1:, :] |= solid[:-1, :]
    grown[:-1, :] |= solid[1:, :]
    grown[:, 1:] |= solid[:, :-1]
    grown[:, :-1] |= solid[:, 1:]
    ring = grown & ~solid
    c = QColor(color)
    arr[ring] = (c.blue(), c.green(), c.red(), 255)
    out = QImage(arr.tobytes(), w, h, w * 4, QImage.Format_ARGB32)
    return out.copy()


def render(width: int, height: int, paint, levels: int = 8, antialias: bool = True,
           edge: str | None = None) -> QImage:
    """Run ``paint(painter)`` on a small transparent image and return it snapped to pixels."""
    img = QImage(max(1, width), max(1, height), QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, antialias)
    paint(p)
    p.end()
    img = crisp(img, levels) if antialias else img
    return outline(img, edge) if edge else img


def upscale(img: QImage, factor: int) -> QPixmap:
    return QPixmap.fromImage(img.scaled(img.width() * factor, img.height() * factor, Qt.IgnoreAspectRatio,
                                        Qt.FastTransformation))


def device_ratio() -> float:
    app = QApplication.instance()
    return app.devicePixelRatio() if app else 1.0


def blit(p: QPainter, img, target: QRectF) -> None:
    """Draw a pixel image enlarged without smoothing."""
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform, False)
    if isinstance(img, QImage):
        p.drawImage(target, img)
    else:
        p.drawPixmap(target, img, QRectF(img.rect()))
    p.restore()


# ---------------------------------------------------------------------- pixel-styled vector shapes
def notched(r: QRectF, step: float = 3.0) -> QPainterPath:
    """Rectangle with stepped (pixel) corners."""
    s = step
    path = QPainterPath(QPointF(r.left() + 2 * s, r.top()))
    pts = [(r.right() - 2 * s, r.top()), (r.right() - 2 * s, r.top() + s), (r.right() - s, r.top() + s),
           (r.right() - s, r.top() + 2 * s), (r.right(), r.top() + 2 * s), (r.right(), r.bottom() - 2 * s),
           (r.right() - s, r.bottom() - 2 * s), (r.right() - s, r.bottom() - s), (r.right() - 2 * s, r.bottom() - s),
           (r.right() - 2 * s, r.bottom()), (r.left() + 2 * s, r.bottom()), (r.left() + 2 * s, r.bottom() - s),
           (r.left() + s, r.bottom() - s), (r.left() + s, r.bottom() - 2 * s), (r.left(), r.bottom() - 2 * s),
           (r.left(), r.top() + 2 * s), (r.left() + s, r.top() + 2 * s), (r.left() + s, r.top() + s),
           (r.left() + 2 * s, r.top() + s)]
    for x, y in pts:
        path.lineTo(QPointF(x, y))
    path.closeSubpath()
    return path


def panel(p: QPainter, r: QRectF, fill, border="#000000", shadow=QColor(0, 0, 0, 110), step: float = 3.0,
          width: float = 2.0, light=None) -> None:
    """Pixel panel: stepped corners, flat fill, hard offset shadow and an optional top highlight."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    if shadow is not None:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(shadow))
        p.drawPath(notched(r.translated(step + 1, step + 1), step))
    p.setPen(QPen(QColor(border), width, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.setBrush(QColor(fill))
    p.drawPath(notched(r, step))
    if light is not None:
        p.setPen(QPen(QColor(light), width))
        p.drawLine(QPointF(r.left() + 2 * step, r.top() + width + 1), QPointF(r.right() - 2 * step, r.top() + width + 1))
    p.restore()


def blocks(p: QPainter, r: QRectF, fraction, color, track, border="#000000", block: float = 8.0, gap: float = 2.0) -> None:
    """Segmented bar (retro health bar)."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setPen(QPen(QColor(border), 2))
    p.setBrush(QColor(track))
    p.drawRect(r)
    inner = r.adjusted(3, 3, -3, -3)
    if fraction and inner.width() > 0:
        count = max(1, int((inner.width() + gap) // (block + gap)))
        lit = int(round(count * max(0.0, min(1.0, fraction))))
        lit = max(1, lit) if fraction > 0 else 0
        w = (inner.width() - gap * (count - 1)) / count
        col = QColor(color)
        hi = QColor(col).lighter(135)
        p.setPen(Qt.NoPen)
        for k in range(lit):
            x = inner.left() + k * (w + gap)
            p.setBrush(col)
            p.drawRect(QRectF(x, inner.top(), w, inner.height()))
            p.setBrush(hi)
            p.drawRect(QRectF(x, inner.top(), w, max(1.0, inner.height() / 4)))
    p.restore()

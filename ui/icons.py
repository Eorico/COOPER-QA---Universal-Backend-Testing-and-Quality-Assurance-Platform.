"""Line icons drawn in code on a 24x24 grid (no image files, crisp at any size, any colour).

    icon("folder", "#000")            -> QIcon
    icon("chart", off, on)            -> QIcon with a different colour when the button is checked
    pixmap("bug", "#f00", 32)         -> QPixmap
    ENGINE_ICONS[engine_id]           -> icon name for each testing module
"""
from __future__ import annotations

import math
from functools import lru_cache

from PyQt5.QtCore import QPointF, QRectF, QSizeF, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui import pixel

ENGINE_ICONS = {
    "layer_analysis": "layers", "vulnerability": "bug", "security": "shield", "unit_testing": "flask",
    "api_testing": "plug", "functional": "cog", "authentication": "key", "database": "database",
    "penetration": "target", "performance": "gauge", "crud": "cycle", "workflow": "route", "consistency": "link",
    "custom": "puzzle",
}


def _P(*pts) -> QPainterPath:
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    return path


def _dashboard(p):
    for x, y, w, h in ((3, 3, 8, 10), (13, 3, 8, 6), (13, 11, 8, 10), (3, 15, 8, 6)):
        p.drawRoundedRect(QRectF(x, y, w, h), 2, 2)


def _folder(p):
    path = _P((3, 7), (3, 19), (21, 19), (21, 9), (12, 9), (10, 6), (4, 6))
    path.closeSubpath()
    p.drawPath(path)


def _folder_open(p):
    p.drawPath(_P((3, 18), (3, 6), (9, 6), (11, 8), (19, 8), (19, 10)))
    path = _P((3, 18), (6, 11), (22, 11), (19, 18))
    path.closeSubpath()
    p.drawPath(path)


def _sliders(p):
    for y, x in ((6, 15), (12, 8), (18, 13)):
        p.drawLine(QPointF(3, y), QPointF(21, y))
        p.save()
        p.setBrush(p.pen().color())
        p.drawEllipse(QPointF(x, y), 2.2, 2.2)
        p.restore()


def _pulse(p):
    p.drawPath(_P((2, 12), (6, 12), (9, 5), (13, 19), (16, 10), (18, 12), (22, 12)))


def _chart(p):
    p.drawLine(QPointF(3, 21), QPointF(21, 21))
    for x, top in ((5, 13), (10, 8), (15, 4), (20, 11)):
        p.drawLine(QPointF(x, 18), QPointF(x, top))


def _document(p):
    path = _P((14, 3), (6, 3), (5, 4), (5, 20), (6, 21), (18, 21), (19, 20), (19, 8), (14, 3), (14, 8), (19, 8))
    p.drawPath(path)
    for y in (12, 15, 18):
        p.drawLine(QPointF(8, y), QPointF(16 if y != 18 else 13, y))


def _flow(p):
    p.drawRoundedRect(QRectF(2, 9, 6, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(16, 3, 6, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(16, 15, 6, 6), 1.5, 1.5)
    p.drawPath(_P((8, 12), (12, 12), (12, 6), (16, 6)))
    p.drawPath(_P((12, 12), (12, 18), (16, 18)))


def _cat(p):
    path = _P((4, 20), (4, 8), (4.5, 3), (9, 6.5), (15, 6.5), (19.5, 3), (20, 8), (20, 20))
    path.closeSubpath()
    p.drawPath(path)
    p.save()
    p.setBrush(p.pen().color())
    p.drawEllipse(QPointF(9, 12.5), 1.2, 1.4)
    p.drawEllipse(QPointF(15, 12.5), 1.2, 1.4)
    p.restore()
    p.drawPath(_P((10.5, 16), (12, 17), (13.5, 16)))


def _sun(p):
    p.drawEllipse(QPointF(12, 12), 4, 4)
    for i in range(8):
        a = i * math.pi / 4
        p.drawLine(QPointF(12 + 7 * math.cos(a), 12 + 7 * math.sin(a)), QPointF(12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a)))


def _moon(p):
    outer = QPainterPath()
    outer.addEllipse(QPointF(12, 12), 8.5, 8.5)
    bite = QPainterPath()
    bite.addEllipse(QPointF(16.5, 8), 7, 7)
    p.drawPath(outer.subtracted(bite))


def _play(p):
    path = _P((7, 4), (19, 12), (7, 20))
    path.closeSubpath()
    p.save()
    p.setBrush(p.pen().color())
    p.drawPath(path)
    p.restore()


def _stop(p):
    p.drawRoundedRect(QRectF(5, 5, 14, 14), 2.5, 2.5)
    p.save()
    p.setBrush(p.pen().color())
    p.drawRoundedRect(QRectF(9, 9, 6, 6), 1, 1)
    p.restore()


def _download(p):
    p.drawLine(QPointF(12, 3), QPointF(12, 15))
    p.drawPath(_P((7, 10), (12, 15), (17, 10)))
    p.drawPath(_P((4, 16), (4, 20), (20, 20), (20, 16)))


def _pdf(p):
    color = QColor(p.pen().color())
    _document(p)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRect(QRectF(1, 12, 13, 8))
    p.restore()


def _html(p):
    p.drawPath(_P((8, 7), (3, 12), (8, 17)))
    p.drawPath(_P((16, 7), (21, 12), (16, 17)))
    p.drawLine(QPointF(13.5, 5), QPointF(10.5, 19))


def _json(p):
    for side in (-1, 1):
        cx = 12 + 7.5 * side
        inner = 12 + 4.5 * side
        path = QPainterPath(QPointF(inner, 4))
        path.quadTo(QPointF(cx, 4), QPointF(cx, 8))
        path.lineTo(QPointF(cx, 10))
        path.quadTo(QPointF(cx, 12), QPointF(cx + 2 * side, 12))
        path.quadTo(QPointF(cx, 12), QPointF(cx, 14))
        path.lineTo(QPointF(cx, 16))
        path.quadTo(QPointF(cx, 20), QPointF(inner, 20))
        p.drawPath(path)
    p.save()
    p.setBrush(p.pen().color())
    for x in (9.5, 14.5):
        p.drawEllipse(QPointF(x, 12), 0.6, 0.6)
    p.restore()


def _trash(p):
    p.drawLine(QPointF(3, 6), QPointF(21, 6))
    p.drawPath(_P((9, 6), (9, 3), (15, 3), (15, 6)))
    p.drawPath(_P((5, 6), (6, 21), (18, 21), (19, 6)))
    p.drawLine(QPointF(10, 10), QPointF(10, 17))
    p.drawLine(QPointF(14, 10), QPointF(14, 17))


def _search(p):
    p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
    p.drawLine(QPointF(15.5, 15.5), QPointF(21, 21))


def _zoom(p, plus):
    _search(p)
    p.drawLine(QPointF(7.5, 10.5), QPointF(13.5, 10.5))
    if plus:
        p.drawLine(QPointF(10.5, 7.5), QPointF(10.5, 13.5))


def _check(p):
    p.drawPath(_P((4, 12.5), (9.5, 18), (20, 6)))


def _x(p):
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


def _alert(p):
    path = _P((12, 3), (22, 20), (2, 20))
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(12, 9), QPointF(12, 14))
    p.drawPoint(QPointF(12, 17))


def _info(p):
    p.drawEllipse(QPointF(12, 12), 9, 9)
    p.drawLine(QPointF(12, 11), QPointF(12, 16.5))
    p.drawPoint(QPointF(12, 7.5))


def _git(p):
    p.drawEllipse(QPointF(6, 5), 2.2, 2.2)
    p.drawEllipse(QPointF(6, 19), 2.2, 2.2)
    p.drawEllipse(QPointF(18, 8), 2.2, 2.2)
    p.drawLine(QPointF(6, 7.2), QPointF(6, 16.8))
    path = QPainterPath(QPointF(18, 10.2))
    path.cubicTo(QPointF(18, 15), QPointF(8, 12), QPointF(6.5, 16.8))
    p.drawPath(path)


def _archive(p):
    p.drawRoundedRect(QRectF(3, 4, 18, 5), 1.5, 1.5)
    p.drawPath(_P((5, 9), (5, 20), (19, 20), (19, 9)))
    p.drawLine(QPointF(10, 13), QPointF(14, 13))


def _layers(p):
    top = _P((12, 3), (21, 8), (12, 13), (3, 8))
    top.closeSubpath()
    p.drawPath(top)
    p.drawPath(_P((3, 12), (12, 17), (21, 12)))
    p.drawPath(_P((3, 16), (12, 21), (21, 16)))


def _bug(p):
    p.drawEllipse(QRectF(7, 7, 10, 13))
    p.drawLine(QPointF(7.5, 12.5), QPointF(16.5, 12.5))
    p.drawLine(QPointF(12, 12.5), QPointF(12, 20))
    p.drawPath(_P((9, 8), (7.5, 4.5)))
    p.drawPath(_P((15, 8), (16.5, 4.5)))
    for y, dx in ((10, 3.5), (14, 4.5), (18, 3.5)):
        p.drawLine(QPointF(7, y), QPointF(7 - dx, y - 1))
        p.drawLine(QPointF(17, y), QPointF(17 + dx, y - 1))


def _shield(p):
    path = QPainterPath(QPointF(12, 2.5))
    path.lineTo(QPointF(20, 5.5))
    path.cubicTo(QPointF(20, 13), QPointF(17, 18.5), QPointF(12, 21.5))
    path.cubicTo(QPointF(7, 18.5), QPointF(4, 13), QPointF(4, 5.5))
    path.closeSubpath()
    p.drawPath(path)
    p.drawPath(_P((8.5, 12), (11, 14.5), (15.5, 9.5)))


def _flask(p):
    p.drawLine(QPointF(8, 3), QPointF(16, 3))
    path = _P((10, 3), (10, 9), (4.5, 19), (5.5, 21), (18.5, 21), (19.5, 19), (14, 9), (14, 3))
    p.drawPath(path)
    p.drawLine(QPointF(7, 15), QPointF(17, 15))


def _plug(p):
    p.drawLine(QPointF(9, 3), QPointF(9, 7))
    p.drawLine(QPointF(15, 3), QPointF(15, 7))
    path = _P((6, 7), (18, 7), (18, 11))
    path.cubicTo(QPointF(18, 15), QPointF(15, 17), QPointF(12, 17))
    path.cubicTo(QPointF(9, 17), QPointF(6, 15), QPointF(6, 11))
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(12, 17), QPointF(12, 21))


def _cog(p):
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4)
        r = 9 if (i % 4) in (1, 2) else 6.8
        pt = QPointF(12 + r * math.cos(a), 12 + r * math.sin(a))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    p.drawPath(path)
    p.drawEllipse(QPointF(12, 12), 2.8, 2.8)


def _key(p):
    p.drawEllipse(QPointF(7.5, 12), 4.5, 4.5)
    p.drawLine(QPointF(12, 12), QPointF(21, 12))
    p.drawLine(QPointF(18, 12), QPointF(18, 16))
    p.drawLine(QPointF(15, 12), QPointF(15, 15))


def _database(p):
    p.drawEllipse(QRectF(4, 3, 16, 5))
    p.drawLine(QPointF(4, 5.5), QPointF(4, 18.5))
    p.drawLine(QPointF(20, 5.5), QPointF(20, 18.5))
    for y in (12, 18.5):
        path = QPainterPath(QPointF(4, y))
        path.cubicTo(QPointF(4, y + 3.3), QPointF(20, y + 3.3), QPointF(20, y))
        p.drawPath(path)


def _target(p):
    p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
    p.drawEllipse(QPointF(12, 12), 4.5, 4.5)
    for a, b in (((12, 1.5), (12, 6)), ((12, 18), (12, 22.5)), ((1.5, 12), (6, 12)), ((18, 12), (22.5, 12))):
        p.drawLine(QPointF(*a), QPointF(*b))


def _gauge(p):
    path = QPainterPath()
    path.arcMoveTo(QRectF(3, 5, 18, 18), 200)
    path.arcTo(QRectF(3, 5, 18, 18), 200, -220)
    p.drawPath(path)
    p.drawLine(QPointF(12, 14), QPointF(16.5, 9))
    p.save()
    p.setBrush(p.pen().color())
    p.drawEllipse(QPointF(12, 14), 1.6, 1.6)
    p.restore()


def _eye(p):
    path = QPainterPath(QPointF(2, 12))
    path.quadTo(QPointF(12, 2), QPointF(22, 12))
    path.quadTo(QPointF(12, 22), QPointF(2, 12))
    p.drawPath(path)
    p.drawEllipse(QPointF(12, 12), 3.2, 3.2)


def _refresh(p):
    path = QPainterPath()
    path.arcMoveTo(QRectF(4, 4, 16, 16), 40)
    path.arcTo(QRectF(4, 4, 16, 16), 40, 280)
    p.drawPath(path)
    p.drawPath(_P((19.5, 3.5), (18.2, 9.2), (13, 7.5)))


def _arrow_right(p):
    p.drawLine(QPointF(4, 12), QPointF(20, 12))
    p.drawPath(_P((14, 6), (20, 12), (14, 18)))


def _grid(p):
    for i in range(3):
        for j in range(3):
            p.drawRoundedRect(QRectF(3.5 + 6.2 * i, 3.5 + 6.2 * j, 4.6, 4.6), 1, 1)


def _fit(p):
    for (x, y), (dx, dy) in (((3, 3), (1, 1)), ((21, 3), (-1, 1)), ((3, 21), (1, -1)), ((21, 21), (-1, -1))):
        p.drawPath(_P((x, y + 5 * dy), (x, y), (x + 5 * dx, y)))
    p.drawRoundedRect(QRectF(8, 8, 8, 8), 1.5, 1.5)


def _cycle(p):
    for start in (30, 210):
        path = QPainterPath()
        path.arcMoveTo(QRectF(4, 4, 16, 16), start)
        path.arcTo(QRectF(4, 4, 16, 16), start, 130)
        p.drawPath(path)
    p.drawPath(_P((17.5, 3.5), (19.2, 7.8), (14.8, 8.5)))
    p.drawPath(_P((6.5, 20.5), (4.8, 16.2), (9.2, 15.5)))


def _route(p):
    p.drawRoundedRect(QRectF(2, 3, 6, 5), 1, 1)
    p.drawRoundedRect(QRectF(16, 16, 6, 5), 1, 1)
    p.drawPath(_P((8, 5.5), (15, 5.5), (15, 12), (9, 12), (9, 18.5), (16, 18.5)))


def _link(p):
    p.drawRoundedRect(QRectF(2, 8, 11, 8), 4, 4)
    p.drawRoundedRect(QRectF(11, 8, 11, 8), 4, 4)


def _puzzle(p):
    path = _P((4, 8), (9, 8))
    path.cubicTo(QPointF(8, 3), QPointF(14, 3), QPointF(13, 8))
    for pt in ((19, 8), (19, 12)):
        path.lineTo(QPointF(*pt))
    path.cubicTo(QPointF(23, 11), QPointF(23, 17), QPointF(19, 16))
    for pt in ((19, 21), (4, 21)):
        path.lineTo(QPointF(*pt))
    path.closeSubpath()
    p.drawPath(path)


def _send(p):
    path = _P((3, 11), (21, 3), (14, 21), (11, 13))
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(11, 13), QPointF(21, 3))


def _plus(p):
    p.drawLine(QPointF(12, 4), QPointF(12, 20))
    p.drawLine(QPointF(4, 12), QPointF(20, 12))


def _save(p):
    p.drawPath(_P((4, 4), (17, 4), (20, 7), (20, 20), (4, 20)))
    p.drawLine(QPointF(4, 4), QPointF(4, 20))
    p.drawRect(QRectF(8, 4, 8, 5))
    p.drawRect(QRectF(7, 13, 10, 7))


def _copy(p):
    p.drawRect(QRectF(8, 8, 12, 13))
    p.drawPath(_P((5, 16), (4, 16), (4, 3), (16, 3), (16, 5)))


def _upload(p):
    p.drawLine(QPointF(12, 15), QPointF(12, 3))
    p.drawPath(_P((7, 8), (12, 3), (17, 8)))
    p.drawPath(_P((4, 16), (4, 20), (20, 20), (20, 16)))


DRAW = {
    "dashboard": _dashboard, "folder": _folder, "folder_open": _folder_open, "sliders": _sliders, "pulse": _pulse,
    "chart": _chart, "document": _document, "flow": _flow, "cat": _cat, "sun": _sun, "moon": _moon, "play": _play,
    "stop": _stop, "download": _download, "pdf": _pdf, "html": _html, "json": _json, "trash": _trash,
    "search": _search, "zoom_in": lambda p: _zoom(p, True), "zoom_out": lambda p: _zoom(p, False),
    "check": _check, "x": _x, "alert": _alert, "info": _info, "git": _git, "archive": _archive,
    "layers": _layers, "bug": _bug, "shield": _shield, "flask": _flask, "plug": _plug, "cog": _cog, "key": _key,
    "database": _database, "target": _target, "gauge": _gauge, "eye": _eye, "refresh": _refresh,
    "arrow_right": _arrow_right, "grid": _grid, "fit": _fit, "cycle": _cycle, "route": _route, "link": _link,
    "puzzle": _puzzle, "send": _send, "plus": _plus, "save": _save, "copy": _copy, "upload": _upload,
}


def draw_vector(p: QPainter, name: str, rect: QRectF, color, width: float = 2.0) -> None:
    """Vector drawing of icon ``name`` (the source the pixel versions are rasterised from)."""
    draw = DRAW.get(name)
    if draw is None:
        return
    p.save()
    p.translate(rect.topLeft())
    s = min(rect.width(), rect.height()) / 24.0
    p.scale(s, s)
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.setBrush(Qt.NoBrush)
    draw(p)
    p.restore()


@lru_cache(maxsize=1024)
def pixel_image(name: str, color: str, art: int):
    """Icon as an ``art`` x ``art`` pixel image with hard edges."""
    stroke = max(2.0, 1.25 * 24.0 / art)
    return pixel.render(art, art, lambda p: draw_vector(p, name, QRectF(0, 0, art, art), color, stroke), levels=256)


def paint(p: QPainter, name: str, rect: QRectF, color, width: float = 2.0, px: int = 2) -> None:
    """Draw the pixel icon into ``rect`` (each art pixel ``px`` units wide) with an existing painter."""
    art = max(6, int(round(min(rect.width(), rect.height()) / px)))
    pixel.blit(p, pixel_image(name, QColor(color).name(), art), QRectF(rect.topLeft(), QSizeF(art * px, art * px)))


@lru_cache(maxsize=512)
def pixmap(name: str, color: str, size: int = 20, width: float = 2.0) -> QPixmap:
    """Pixel icon of ``size`` logical pixels: drawn at half size and doubled with hard edges."""
    ratio = max(1, round(pixel.device_ratio()))
    art = max(6, size // 2)
    pm = pixel.upscale(pixel_image(name, QColor(color).name(), art), 2 * ratio)
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str, checked_color: str | None = None, size: int = 20) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap(name, "#9a9a9a", size), QIcon.Disabled, QIcon.Off)
    if checked_color:
        ic.addPixmap(pixmap(name, checked_color, size), QIcon.Normal, QIcon.On)
        ic.addPixmap(pixmap(name, checked_color, size), QIcon.Active, QIcon.On)
    return ic

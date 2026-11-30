"""Cooper, the sidebar mascot: a 2D cartoon cat drawn and animated in code.

No sprite frames: every part (tail, body, ears, eyes) is a vector shape moved by simple motion curves,
so the animation is smooth at any size. Moods: idle, busy, happy, sad. Click Cooper to say hi.
"""
from __future__ import annotations

import math
import random

from PyQt5.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt5.QtWidgets import QSizePolicy, QWidget

from ui import pixel

# Design canvas; scaled uniformly to the widget.
W, H = 220.0, 200.0
HEAD = QPointF(112, 86)

INK = QColor("#2b1608")
ORANGE_LIGHT = QColor("#ffc36b")
ORANGE = QColor("#f39a2e")
ORANGE_DARK = QColor("#cf6f1a")
CREAM = QColor("#fff3d8")
CREAM_SHADE = QColor("#f6d39c")
PINK = QColor("#f5a7a2")
NOSE = QColor("#ee8686")

MEOWS = ("Meow!", "Mrrp?", "Purr...", "Meow~", "Hi!")


def fluffy(cx: float, cy: float, rx: float, ry: float, tufts: int, depth: float = 1.1) -> QPainterPath:
    """Ellipse with a scalloped edge: the fur outline used for body, mane, bib and head."""
    def at(a: float, k: float = 1.0) -> QPointF:
        return QPointF(cx + rx * k * math.cos(a), cy + ry * k * math.sin(a))

    path = QPainterPath(at(0))
    for i in range(tufts):
        a, b = 2 * math.pi * i / tufts, 2 * math.pi * (i + 1) / tufts
        path.quadTo(at((a + b) / 2, depth), at(b))
    path.closeSubpath()
    return path


def soft_triangle(a: QPointF, tip: QPointF, b: QPointF, bulge: float = 0.22) -> QPainterPath:
    """Triangle whose sides bow outward slightly, for rounded cartoon ears."""
    c = (a + tip + b) / 3

    def ctrl(p: QPointF, q: QPointF) -> QPointF:
        m = (p + q) / 2
        return m + (m - c) * bulge

    path = QPainterPath(a)
    path.quadTo(ctrl(a, tip), tip)
    path.quadTo(ctrl(tip, b), b)
    path.closeSubpath()
    return path


class _CooperArt:
    """Cooper's drawing code. Shared by the animated mascot and the static logo badge."""
    look = (0.0, 0.0)
    whiskers = False   # too fine for pixel art; the face reads better without them

    def _tail(self, p: QPainter, m: dict) -> None:
        up = (QPointF(166, 154), QPointF(206, 154), QPointF(210, 112), QPointF(188, 86))
        down = (QPointF(166, 156), QPointF(196, 166), QPointF(214, 162), QPointF(212, 146))
        d = m["droop"]
        pts = [a * (1 - d) + b * d for a, b in zip(up, down)]
        pivot = QPointF(168, 152)
        p.save()
        p.translate(pivot)
        p.rotate(m["tail"])
        p.translate(-pivot)
        path = QPainterPath(pts[0])
        path.cubicTo(pts[1], pts[2], pts[3])
        tip = pts[3]
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(INK, 27, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(path)
        p.setPen(QPen(ORANGE, 22.5, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(path)
        bands = QPen(QColor(207, 111, 26, 150), 22.5, Qt.CustomDashLine, Qt.FlatCap)
        bands.setDashPattern([0.18, 0.55])
        p.setPen(bands)
        p.drawPath(path)
        p.setPen(QPen(QColor(255, 210, 130, 150), 7, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(path)
        p.setPen(QPen(INK, 2.2))
        p.setBrush(CREAM)
        p.drawPath(fluffy(tip.x(), tip.y(), 11, 11, 9, 1.2))
        p.restore()

    def _body(self, p: QPainter, m: dict) -> None:
        ry = 32 * (1 + 0.03 * m["breath"])
        cy = 170 - ry
        grad = QLinearGradient(0, cy - ry, 0, cy + ry)
        grad.setColorAt(0, ORANGE_LIGHT)
        grad.setColorAt(0.55, ORANGE)
        grad.setColorAt(1, ORANGE_DARK)
        p.setPen(QPen(INK, 2.4))
        p.setBrush(grad)
        p.drawPath(fluffy(112, cy, 72, ry, 26, 1.07))
        fur = QPen(ORANGE_DARK, 2.6, Qt.SolidLine, Qt.RoundCap)
        p.setPen(fur)
        p.setBrush(Qt.NoBrush)
        haunch = QPainterPath(QPointF(56, 162))
        haunch.cubicTo(QPointF(46, 136), QPointF(74, 120), QPointF(90, 134))
        p.drawPath(haunch)
        for a, b in ((QPointF(60, 124), QPointF(66, 136)), (QPointF(72, 117), QPointF(77, 129)),
                     (QPointF(152, 118), QPointF(148, 131)), (QPointF(164, 126), QPointF(158, 137))):
            p.drawLine(a, b)
        # cream bib and front paws
        bib = QLinearGradient(0, 118, 0, 158)
        bib.setColorAt(0, CREAM)
        bib.setColorAt(1, CREAM_SHADE)
        p.setPen(QPen(INK, 2))
        p.setBrush(bib)
        p.drawPath(fluffy(112, 138, 29, 20, 12, 1.16))
        for x in (93, 131):
            paw = QLinearGradient(0, 156, 0, 172)
            paw.setColorAt(0, QColor("#ffe2b0"))
            paw.setColorAt(1, QColor("#f2b469"))
            p.setPen(QPen(INK, 2.2))
            p.setBrush(paw)
            p.drawEllipse(QPointF(x, 165), 14, 8)
            p.setPen(QPen(INK, 1.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x - 4, 167), QPointF(x - 4, 171))
            p.drawLine(QPointF(x + 4, 167), QPointF(x + 4, 171))

    def _head(self, p: QPainter, m: dict) -> None:
        # mane behind the head moves half as much as the head
        mane = QLinearGradient(0, 56, 0, 148)
        mane.setColorAt(0, ORANGE)
        mane.setColorAt(1, ORANGE_DARK)
        p.setPen(QPen(INK, 2.4))
        p.setBrush(mane)
        p.drawPath(fluffy(112, 100 + m["bob"] / 2, 58, 45, 22, 1.15))

        p.save()
        neck = QPointF(112, 118)
        p.translate(0, m["bob"])
        p.translate(neck)
        p.rotate(m["tilt"])
        p.translate(-neck)
        self._ear(p, QPointF(78, 64), QPointF(72, 24), QPointF(101, 51), m["ear_l"])
        self._ear(p, QPointF(123, 51), QPointF(152, 24), QPointF(146, 64), m["ear_r"])

        head = QRadialGradient(QPointF(108, 70), 56)
        head.setColorAt(0, ORANGE_LIGHT)
        head.setColorAt(0.7, ORANGE)
        head.setColorAt(1, ORANGE_DARK)
        p.setPen(QPen(INK, 2.4))
        p.setBrush(head)
        p.drawPath(fluffy(HEAD.x(), HEAD.y(), 47, 39, 22, 1.07))

        stripes = QPen(ORANGE_DARK, 3.2, Qt.SolidLine, Qt.RoundCap)
        p.setPen(stripes)
        for a, b in (((112, 54), (112, 65)), ((102, 56), (105, 66)), ((122, 56), (119, 66)),
                     ((68, 90), (79, 92)), ((70, 98), (80, 98)), ((156, 90), (145, 92)), ((154, 98), (144, 98))):
            p.drawLine(QPointF(*a), QPointF(*b))

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(245, 140, 140, 95))
        p.drawEllipse(QPointF(87, 102), 6.5, 3.6)
        p.drawEllipse(QPointF(137, 102), 6.5, 3.6)
        p.setBrush(CREAM)
        p.drawEllipse(QPointF(104, 105), 11, 8.5)
        p.drawEllipse(QPointF(120, 105), 11, 8.5)
        p.drawEllipse(QPointF(112, 112), 8, 5.5)

        lx, ly = self.look
        for cx in (95, 129):
            self._eye(p, QPointF(cx, 86), m, lx, ly)
        self._face(p, m)
        p.restore()

    def _ear(self, p: QPainter, a: QPointF, tip: QPointF, b: QPointF, angle: float) -> None:
        pivot = (a + b) / 2
        p.save()
        p.translate(pivot)
        p.rotate(angle)
        p.translate(-pivot)
        grad = QLinearGradient(tip, pivot)
        grad.setColorAt(0, ORANGE_DARK)
        grad.setColorAt(1, ORANGE)
        p.setPen(QPen(INK, 2.4))
        p.setBrush(grad)
        p.drawPath(soft_triangle(a, tip, b))
        base = (a + b) / 2 + QPointF(0, 3)
        inner = [base + (pt - base) * 0.6 for pt in (a, tip, b)]
        p.setPen(Qt.NoPen)
        p.setBrush(PINK)
        p.drawPath(soft_triangle(*inner))
        p.setPen(QPen(CREAM, 1.5, Qt.SolidLine, Qt.RoundCap))
        for f in (0.35, 0.5, 0.65):
            start = inner[0] * (1 - f) + inner[2] * f
            p.drawLine(start, start + (inner[1] - start) * 0.55)
        p.restore()

    def _eye(self, p: QPainter, c: QPointF, m: dict, lx: float, ly: float) -> None:
        if m["cheer"]:
            arc = QPainterPath(c + QPointF(-8, 3))
            arc.quadTo(c + QPointF(0, -9), c + QPointF(8, 3))
            p.setPen(QPen(INK, 3, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(arc)
            return
        openness = m["open"]
        if openness < 0.18:
            lid = QPainterPath(c + QPointF(-9, 0))
            lid.quadTo(c + QPointF(0, 5), c + QPointF(9, 0))
            p.setPen(QPen(INK, 2.8, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(lid)
            return
        r = 11.0
        p.save()
        p.translate(c)
        p.scale(1, openness)
        iris = QRadialGradient(QPointF(0, 2), r)
        iris.setColorAt(0, QColor("#ffe27a"))
        iris.setColorAt(0.55, QColor("#f7a813"))
        iris.setColorAt(1, QColor("#b85c00"))
        p.setPen(QPen(INK, 2.4))
        p.setBrush(iris)
        p.drawEllipse(QPointF(0, 0), r, r)
        dilate = m["dilate"]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1a0d05"))
        p.drawEllipse(QPointF(lx * 3.6, ly * 3.0), 3.0 + 3.6 * dilate, 8.0 + 1.5 * dilate)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawEllipse(QPointF(-3.6 + lx * 2, -4.2 + ly * 1.5), 2.8, 2.8)
        p.setBrush(QColor(255, 255, 255, 170))
        p.drawEllipse(QPointF(3.2 + lx * 2, 3.6 + ly * 1.5), 1.3, 1.3)
        p.restore()
        if m["sad"]:  # heavy upper lid
            p.setPen(QPen(INK, 2.6, Qt.SolidLine, Qt.RoundCap))
            inner = 1 if c.x() < HEAD.x() else -1
            p.drawLine(c + QPointF(-10 * inner, -5), c + QPointF(9 * inner, -2))

    def _face(self, p: QPainter, m: dict) -> None:
        nose = QPainterPath(QPointF(106, 97))
        nose.quadTo(QPointF(112, 95), QPointF(118, 97))
        nose.quadTo(QPointF(115, 102), QPointF(112, 103))
        nose.quadTo(QPointF(109, 102), QPointF(106, 97))
        p.setPen(QPen(QColor("#7a3b2b"), 1.4))
        p.setBrush(NOSE)
        p.drawPath(nose)
        p.setPen(QPen(INK, 2, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(112, 103), QPointF(112, 106))
        if m["cheer"]:
            mouth = QPainterPath(QPointF(105, 107))
            mouth.quadTo(QPointF(112, 118), QPointF(119, 107))
            mouth.closeSubpath()
            p.setBrush(QColor("#d9605f"))
            p.drawPath(mouth)
            p.setBrush(Qt.NoBrush)
        else:
            depth = -1.5 if m["sad"] else 3.5
            for side in (-1, 1):
                curve = QPainterPath(QPointF(112, 106))
                curve.quadTo(QPointF(112 + 3.5 * side, 106 + depth), QPointF(112 + 7 * side, 106 + depth * 0.4))
                p.drawPath(curve)
        if not self.whiskers:
            return
        sway = m["whisker"]
        p.setPen(QPen(QColor(255, 248, 232, 230), 1.4, Qt.SolidLine, Qt.RoundCap))
        for side in (-1, 1):
            root = QPointF(112 + 11 * side, 105)
            for i, dy in enumerate((-7, 1, 9)):
                end = QPointF(112 + 54 * side, 105 + dy + sway * (1 if i != 1 else -1))
                mid = (root + end) / 2 + QPointF(0, -3)
                whisker = QPainterPath(root)
                whisker.quadTo(mid, end)
                p.drawPath(whisker)


PIXEL = 3              # screen pixels per art pixel in the sidebar
LOOP = 8               # frames per animation loop
FPS = {"idle": 7, "busy": 11, "happy": 10, "sad": 5}


def mascot_pose(state: str, k: int, look: int = 0, blink: bool = False) -> dict:
    """Motion values for frame ``k`` of a looping state (deterministic, so frames can be cached)."""
    ph = 2 * math.pi * k / LOOP
    breath = math.sin(ph)
    m = dict(STILL)
    m.update(breath=breath, bob=1.3 * breath, tilt=2 * math.sin(ph), whisker=1.5 * math.sin(ph),
             tail=7 * math.sin(ph) + 3 * math.sin(2 * ph), look=(0.8 * look, 0.0))
    if state == "busy":
        m.update(tail=17 * math.sin(2 * ph), tilt=3 * math.sin(ph), look=(0.9 * math.sin(ph), 0.1), dilate=1.0,
                 ear_l=4, ear_r=-4)
    elif state == "happy":
        m.update(cheer=True, tail=13 * math.sin(2 * ph), hop=-10 * abs(math.sin(ph)))
    elif state == "sad":
        m.update(sad=True, droop=1.0, open=0.6, tail=2 * math.sin(ph), bob=1.3 * breath + 3, ear_l=-26, ear_r=26)
    if blink and state != "happy":
        m["open"] = 0.1
    return m


class CatMascot(_CooperArt, QWidget):
    """Cooper as pixel art: the vector drawing is rendered at 1/3 size, snapped to pixels and played as frames."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(144)
        self.setMinimumWidth(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("This is Cooper. Click to say hi!")
        self.setAccessibleName("Cooper the cat, COOPER QA mascot")
        self.clock = QElapsedTimer()
        self.clock.start()
        self.state = "idle"
        self.state_until = 0.0
        self.next_blink, self.blink_until = 1.5, 0.0
        self.hop_start = -10.0
        self.cheer_until = 0.0
        self.meow_text, self.meow_until = "", 0.0
        self.frames: dict = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(60)

    # ------------------------------------------------------------------ public
    def set_state(self, state: str) -> None:
        """idle | busy | happy | sad. Happy lasts a few seconds, then Cooper settles back to idle."""
        self.state = state if state in ("idle", "busy", "happy", "sad") else "idle"
        if self.state == "happy":
            self.state_until = self._now() + 3.5

    # ------------------------------------------------------------------ timing
    def _now(self) -> float:
        return self.clock.elapsed() / 1000.0

    def _tick(self) -> None:
        if self.isVisible() and not self.window().isMinimized():
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.LeftButton:
            now = self._now()
            self.meow_text = random.choice(MEOWS)
            self.meow_until = now + 1.6
            self.hop_start = now
            self.cheer_until = now + 1.0
        super().mousePressEvent(event)

    # ------------------------------------------------------------------ frames
    def _art_size(self) -> tuple[int, int]:
        return max(1, self.width() // PIXEL), max(1, self.height() // PIXEL)

    def _frame(self, state: str, k: int, look: int, blink: bool):
        aw, ah = self._art_size()
        key = (aw, ah, state, k, look, blink)
        img = self.frames.get(key)
        if img is None:
            m = mascot_pose(state, k, look, blink)

            def paint(p: QPainter) -> None:
                s = min(aw / W, ah / H)
                p.translate((aw - W * s) / 2, ah - H * s)
                p.scale(s, s)
                self._stage(p)
                p.translate(0, m["hop"])
                self._tail(p, m)
                self._body(p, m)
                self.look = m["look"]
                self._head(p, m)

            img = pixel.render(aw, ah, paint, levels=8, edge="#2b1608")
            if len(self.frames) > 400:
                self.frames.clear()
            self.frames[key] = img
        return img

    def _look(self) -> int:
        cursor = self.mapFromGlobal(QCursor.pos())
        dx = cursor.x() - self.width() / 2
        return -1 if dx < -60 else 1 if dx > 60 else 0

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        t = self._now()
        if self.state == "happy" and t > self.state_until:
            self.state = "idle"
        state = "happy" if t < self.cheer_until else self.state
        if t > self.next_blink:
            self.blink_until = t + 0.14
            self.next_blink = t + (0.35 if random.random() < 0.2 else random.uniform(2.2, 5.5))
        k = int(t * FPS[state]) % LOOP
        look = self._look() if state in ("idle", "sad") else 0
        img = self._frame(state, k, look, t < self.blink_until)
        p = QPainter(self)
        hp = (t - self.hop_start) / 0.45
        hop = -round(4 * math.sin(math.pi * hp)) * PIXEL if 0 <= hp < 1 else 0
        aw, ah = self._art_size()
        pixel.blit(p, img, QRectF((self.width() - aw * PIXEL) / 2, self.height() - ah * PIXEL + hop, aw * PIXEL, ah * PIXEL))
        self._bubble(p, t)
        p.end()

    def _stage(self, p: QPainter) -> None:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRect(QRectF(22, 188, 180, 8))
        p.setPen(QPen(QColor("#1a1200"), 4))
        p.setBrush(QColor("#c98f00"))
        p.drawRect(QRectF(16, 168, 192, 22))
        p.setBrush(QColor("#ffc91f"))
        p.drawRect(QRectF(16, 156, 192, 18))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#fff1a8"))
        p.drawRect(QRectF(24, 160, 176, 5))

    def _bubble(self, p: QPainter, t: float) -> None:
        if t >= self.meow_until:
            return
        box = QRectF(4, 6, 84, 30)
        pixel.panel(p, box, "#ffffff", "#000000", QColor(0, 0, 0, 120), step=3)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        for i in range(4):
            p.drawRect(QRectF(60 + i * 3, 36 + i * 3, 6 - i, 3))
        p.setFont(pixel.font(15, bold=True))
        p.setPen(QColor("#111111"))
        p.drawText(box, Qt.AlignCenter, self.meow_text)


STILL = {"t": 0.0, "breath": 0.0, "tail": 0.0, "droop": 0.0, "hop": 0.0, "bob": 0.0, "tilt": 0.0, "open": 1.0,
         "cheer": False, "sad": False, "dilate": 0.35, "ear_l": 0.0, "ear_r": 0.0, "whisker": 0.0}


def paint_logo(p: QPainter, rect: QRectF, badge: bool = True, parts: str = "all") -> None:
    """Cooper's face on a yellow badge: the app logo, drawn from the same art as the mascot.

    ``parts`` is "all", "badge" (only the badge) or "cat" (only Cooper, clipped to the badge).
    """
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    d = min(rect.width(), rect.height())
    c = rect.center()
    if badge:
        r = d / 2 - 0.5
        inner = r * 0.84
        if parts in ("all", "badge"):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#000000"))
            p.drawEllipse(c, r, r)
            p.setBrush(QColor("#ffc91f"))
            p.drawEllipse(c, inner, inner)
            p.setBrush(QColor("#fff1a8"))
            p.drawEllipse(QRectF(c.x() - inner * 0.6, c.y() - inner * 0.9, inner * 1.2, inner * 0.55))
        if parts == "badge":
            p.restore()
            return
        clip = QPainterPath()
        clip.addEllipse(c, inner, inner)
        p.setClipPath(clip)
        span = inner * 2 / 164.0          # head + mane is ~150 design units wide, plus breathing room
        center = QPointF(112, 96)
    else:
        span = d / 140.0
        center = QPointF(112, 88)
    p.translate(c)
    p.scale(span, span)
    p.translate(-center)
    art = _CooperArt()
    if badge:  # a little of the body so Cooper sits in the badge rather than floating
        art._body(p, STILL)
    art._head(p, STILL)
    p.restore()


def logo_image(art: int, badge: bool = True):
    """Logo as pixel art: ``art`` x ``art`` pixels. Cooper gets his own dark outline so he reads on the badge."""
    rect = QRectF(0, 0, art, art)
    cat = pixel.render(art, art, lambda p: paint_logo(p, rect, badge, "cat"), levels=8, edge="#2b1608")
    if not badge:
        return cat
    img = pixel.render(art, art, lambda p: paint_logo(p, rect, True, "badge"), levels=256)
    p = QPainter(img)
    p.drawImage(0, 0, cat)
    p.end()
    return img


def logo_pixmap(size: int, badge: bool = True, pixel_size: int = 2):
    """Pixel logo enlarged with nearest-neighbour scaling to ``size`` logical pixels."""
    ratio = max(1, round(pixel.device_ratio()))
    art = max(8, size // pixel_size)
    pm = pixel.upscale(logo_image(art, badge), pixel_size * ratio)
    pm.setDevicePixelRatio(ratio)
    return pm

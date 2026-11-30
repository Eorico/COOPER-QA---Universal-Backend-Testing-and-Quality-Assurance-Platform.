"""Cooper, the sidebar mascot: a 2D cartoon cat drawn and animated in code.

No sprite frames: every part (tail, body, ears, eyes) is a vector shape moved by simple motion curves,
so the animation is smooth at any size. Moods: idle, busy, happy, sad. Click Cooper to say hi.
"""
from __future__ import annotations

import math
import random

from PyQt5.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt5.QtWidgets import QSizePolicy, QWidget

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


class CatMascot(_CooperArt, QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(190)
        self.setMinimumWidth(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("This is Cooper. Click to say hi!")
        self.setAccessibleName("Cooper the cat, COOPER QA mascot")
        self.clock = QElapsedTimer()
        self.clock.start()
        self.state = "idle"
        self.state_until = 0.0
        self.last = 0.0
        self.look = [0.0, 0.0]
        self.next_blink, self.blink_start = 1.2, -10.0
        self.next_twitch, self.twitch_start, self.twitch_side = 3.5, -10.0, 1
        self.hop_start = -10.0
        self.cheer_until = 0.0
        self.meow_text, self.meow_until = "", 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(25)

    # ------------------------------------------------------------------ public
    def set_state(self, state: str) -> None:
        """idle | busy | happy | sad. Happy lasts a few seconds, then Cooper settles back to idle."""
        self.state = state if state in ("idle", "busy", "happy", "sad") else "idle"
        now = self._now()
        if self.state == "happy":
            self.state_until = now + 3.5
            self.hop_start = now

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
            self.meow_until = now + 1.5
            self.hop_start = now
            self.cheer_until = now + 1.0
        super().mousePressEvent(event)

    def _transform(self) -> tuple[float, float, float]:
        s = min(self.width() / W, self.height() / H)
        return s, (self.width() - W * s) / 2, self.height() - H * s

    def _update_motion(self, t: float) -> dict:
        dt = max(0.0, min(0.1, t - self.last))
        self.last = t
        if self.state == "happy" and t > self.state_until:
            self.state = "idle"
        state = self.state
        busy, sad = state == "busy", state == "sad"
        cheer = state == "happy" or t < self.cheer_until

        if t > self.next_blink:
            self.blink_start = t
            self.next_blink = t + (0.28 if random.random() < 0.2 else random.uniform(2.2, 5.5))
        bt = t - self.blink_start
        openness = abs(bt - 0.08) / 0.08 if 0 <= bt < 0.16 else 1.0
        if sad:
            openness *= 0.6

        if t > self.next_twitch and not sad:
            self.twitch_start, self.twitch_side = t, random.choice((-1, 1))
            self.next_twitch = t + random.uniform(4.0, 10.0)
        tp = (t - self.twitch_start) / 0.35
        twitch = 14 * math.sin(math.pi * tp) if 0 <= tp < 1 else 0.0

        if busy:
            target = (math.sin(t * 1.8) * 0.9, 0.1)
        else:
            s, ox, oy = self._transform()
            cursor = self.mapFromGlobal(QCursor.pos())
            px, py = (cursor.x() - ox) / s, (cursor.y() - oy) / s
            target = (max(-1.0, min(1.0, (px - HEAD.x()) / 140)), max(-1.0, min(1.0, (py - HEAD.y()) / 140)))
        k = min(1.0, dt * 7)
        self.look[0] += (target[0] - self.look[0]) * k
        self.look[1] += (target[1] - self.look[1]) * k

        breath = math.sin(t * 2 * math.pi / 3.4)
        if busy:
            tail = 17 * math.sin(t * 5.2)
        elif cheer:
            tail = 13 * math.sin(t * 3.2)
        elif sad:
            tail = 2 * math.sin(t * 0.8)
        else:
            tail = 7 * math.sin(t * 1.3) + 3 * math.sin(t * 0.53)
        hp = (t - self.hop_start) / 0.45
        hop = -12 * math.sin(math.pi * hp) if 0 <= hp < 1 else 0.0
        ears = 26 if sad else (-4 if busy else 0)
        return {
            "t": t, "breath": breath, "tail": tail, "droop": 1.0 if sad else 0.0, "hop": hop,
            "bob": 1.3 * breath + (3 if sad else 0), "tilt": 3 * math.sin(t * 1.8) if busy else 2 * math.sin(t * 0.6),
            "open": openness, "cheer": cheer, "sad": sad, "dilate": 1.0 if busy else 0.35,
            "ear_l": -ears - (twitch if self.twitch_side < 0 else 0),
            "ear_r": ears + (twitch if self.twitch_side > 0 else 0),
            "whisker": 1.5 * math.sin(t * 1.7),
        }

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        m = self._update_motion(self._now())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s, ox, oy = self._transform()
        p.translate(ox, oy)
        p.scale(s, s)
        self._stage(p)
        p.save()
        p.translate(0, m["hop"])
        self._tail(p, m)
        self._body(p, m)
        self._head(p, m)
        p.restore()
        self._bubble(p, m["t"])
        p.end()

    def _stage(self, p: QPainter) -> None:
        glow = QRadialGradient(QPointF(112, 118), 118)
        glow.setColorAt(0, QColor(255, 201, 31, 70))
        glow.setColorAt(1, QColor(255, 201, 31, 0))
        p.fillRect(QRectF(0, 0, W, H), QBrush(glow))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 130))
        p.drawEllipse(QPointF(112, 194), 90, 5)
        side = QLinearGradient(0, 168, 0, 190)
        side.setColorAt(0, QColor("#e9a800"))
        side.setColorAt(1, QColor("#9c7000"))
        p.setPen(QPen(QColor("#1a1200"), 2))
        p.setBrush(side)
        p.drawRoundedRect(QRectF(16, 166, 192, 24), 12, 12)
        top = QLinearGradient(0, 155, 0, 185)
        top.setColorAt(0, QColor("#fff3b0"))
        top.setColorAt(0.5, QColor("#ffd23d"))
        top.setColorAt(1, QColor("#f2b200"))
        p.setBrush(top)
        p.drawEllipse(QPointF(112, 168), 96, 15)
        p.setPen(QPen(QColor(255, 255, 255, 140), 1.6, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(112, 168), 88, 11)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(120, 70, 0, 70))
        p.drawEllipse(QPointF(112, 168), 74, 7)

    def _bubble(self, p: QPainter, t: float) -> None:
        if t >= self.meow_until:
            return
        fade = min(1.0, (self.meow_until - t) / 0.3)
        p.save()
        p.setOpacity(fade)
        box = QRectF(2, 2, 68, 28)
        pointer = QPainterPath(QPointF(46, 28))
        pointer.lineTo(QPointF(62, 44))
        pointer.lineTo(QPointF(58, 28))
        shape = QPainterPath()
        shape.addRoundedRect(box, 11, 11)
        shape = shape.united(pointer)
        p.setPen(QPen(INK, 2))
        p.setBrush(QColor("#ffffff"))
        p.drawPath(shape)
        font = QFont("Segoe UI")
        font.setPointSizeF(10.5)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#111111"))
        p.drawText(box, Qt.AlignCenter, self.meow_text)
        p.restore()


STILL = {"t": 0.0, "breath": 0.0, "tail": 0.0, "droop": 0.0, "hop": 0.0, "bob": 0.0, "tilt": 0.0, "open": 1.0,
         "cheer": False, "sad": False, "dilate": 0.35, "ear_l": 0.0, "ear_r": 0.0, "whisker": 0.0}


def paint_logo(p: QPainter, rect: QRectF, badge: bool = True) -> None:
    """Cooper's face on a glossy yellow badge: the app logo, drawn from the same art as the mascot."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    d = min(rect.width(), rect.height())
    c = rect.center()
    if badge:
        r = d / 2 - max(1.0, d * 0.02)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(c + QPointF(0, d * 0.02), r, r)
        rim = QLinearGradient(0, c.y() - r, 0, c.y() + r)
        rim.setColorAt(0, QColor("#3a3a3a"))
        rim.setColorAt(1, QColor("#000000"))
        p.setBrush(rim)
        p.drawEllipse(c, r, r)
        inner = r * 0.9
        face = QRadialGradient(c + QPointF(0, -inner * 0.35), inner * 1.25)
        face.setColorAt(0, QColor("#fff6c4"))
        face.setColorAt(0.55, QColor("#ffd23d"))
        face.setColorAt(1, QColor("#e9a800"))
        p.setBrush(face)
        p.drawEllipse(c, inner, inner)
        gloss = QLinearGradient(0, c.y() - inner, 0, c.y())
        gloss.setColorAt(0, QColor(255, 255, 255, 150))
        gloss.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(gloss)
        p.drawEllipse(QRectF(c.x() - inner * 0.72, c.y() - inner * 0.94, inner * 1.44, inner * 0.9))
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


def logo_pixmap(size: int, badge: bool = True):
    """Logo as a QPixmap (needs a QApplication)."""
    from PyQt5.QtGui import QPixmap
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance()
    ratio = max(1.0, app.devicePixelRatio() if app else 1.0)
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_logo(p, QRectF(0, 0, size * ratio, size * ratio), badge)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm

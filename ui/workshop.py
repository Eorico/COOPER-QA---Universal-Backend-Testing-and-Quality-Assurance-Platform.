"""H. Cat Workshop - an isometric office where every testing module is a cat worker at its own desk.

The number of cats always equals the number of testing modules (taken from the engine registry). The cats
are 2D sprite animations (see ui/sprites.py) placed in a 2:1 isometric room drawn with QPainter. During an
assessment each cat follows its module live: sleeping when not selected, waiting when queued, typing
while it runs, cheering on a pass and drooping on a failure. "Play demo" animates a pretend run.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

from PyQt5.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTime, QTimer
from PyQt5.QtGui import (QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                         QRadialGradient, QTransform)
from PyQt5.QtWidgets import (QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout,
                             QWidget)

from core.models import Status
from engines import all_engines
from ui import icons, sprites, theme
from ui.mascot import paint_logo
from ui.widgets import Meter, Page, card, chip, label, on_theme, section_title, set_icon

# isometric grid
TW, TH = 110.0, 55.0
NI, NJ = 12, 8
WALL_H = 180.0
OX, OY = 460.0, 186.0
VW, VH = 1138.0, 756.0
DESK_A = 0.55          # half footprint in tiles
DESK_H = 30.0
SPRITE = 84.0          # on-screen sprite size in virtual pixels
WALL_DIR = QPointF(TW / 2, TH / 2) / math.hypot(TW / 2, TH / 2)

SHORT = {"layer_analysis": "Layers", "vulnerability": "Vulnerabilities", "security": "Security",
         "unit_testing": "Unit tests", "api_testing": "API", "functional": "Functional", "authentication": "Auth",
         "database": "Database", "penetration": "Pen test", "performance": "Performance"}
STATE_TEXT = {"idle": "Waiting for work", "queued": "Queued", "running": "Working...", "skipped": "Napping (not selected)",
              "notrun": "Did not run"}


def iso(i: float, j: float, z: float = 0.0) -> QPointF:
    return QPointF(OX + (i - j) * TW / 2, OY + (i + j) * TH / 2 - z)


def poly(*pts: QPointF) -> QPolygonF:
    return QPolygonF(list(pts))


@dataclass
class Worker:
    key: str
    module: str
    description: str
    coat: int
    ci: float
    cj: float
    live: bool
    phase: float
    state: str = "idle"
    status: Optional[Status] = None
    score: Optional[float] = None
    summary: str = ""
    changed: float = -100.0

    @property
    def cat_name(self) -> str:
        return sprites.COATS[self.coat % len(sprites.COATS)].name

    def anim(self, t: float) -> str:
        since = t - self.changed
        if self.state == "running":
            return "work"
        if self.state == "skipped":
            return "sleep"
        if self.state == "done":
            if self.status == Status.PASSED and since < 3.0:
                return "happy"
            if self.status == Status.FAILED and since < 4.5:
                return "sad"
            return "idle"
        if self.state == "idle":
            return "sleep" if ((t / 14.0) + self.phase) % 1.0 < 0.3 else "idle"
        return "idle"


def status_tone(status: Optional[Status]) -> str:
    return {Status.PASSED: "GREEN", Status.FAILED: "RED", Status.WARNING: "AMBER",
            Status.INCONCLUSIVE: "VIOLET", Status.NOT_TESTED: "GREY"}.get(status, "GREY")


class WorkshopScene(QWidget):
    def __init__(self, page: "WorkshopPage") -> None:
        super().__init__()
        self.page = page
        self.setMouseTracking(True)
        self.setMinimumSize(560, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.hover: Optional[str] = None
        self.selected: Optional[str] = None
        self.workers: list[Worker] = []
        engines = all_engines()
        per_row = 5
        for n, e in enumerate(engines):
            row, col = divmod(n, per_row)
            ci = 2.3 + col * 2.2
            cj = 2.6 + row * 3.2
            self.workers.append(Worker(e.id, e.name, e.description, n, ci, cj, e.needs_target, random.random()))
        self.by_key = {w.key: w for w in self.workers}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(40)
        on_theme(self, self.update)

    # ------------------------------------------------------------------ geometry
    def _transform(self) -> tuple[float, float, float]:
        s = min(self.width() / VW, self.height() / VH)
        return s, (self.width() - VW * s) / 2, (self.height() - VH * s) / 2

    def now(self) -> float:
        return self.clock.elapsed() / 1000.0

    def _tick(self) -> None:
        if self.isVisible() and not self.window().isMinimized():
            self.update()

    def _anchor(self, w: Worker) -> QPointF:
        """Where the sprite's paw line (x 32, y 50) sits: just behind the keyboard."""
        return iso(w.ci - 0.3, w.cj - 0.3, DESK_H)

    def sprite_rect(self, w: Worker, t: float) -> QRectF:
        k = SPRITE / sprites.FRAME
        a = self._anchor(w)
        return QRectF(a.x() - 32 * k, a.y() - 50 * k, SPRITE, SPRITE)

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self.now()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s, ox, oy = self._transform()
        p.translate(ox, oy)
        p.scale(s, s)
        self._floor(p)
        self._walls(p, t)
        self._decor_back(p, t)
        for w in sorted(self.workers, key=lambda w: w.ci + w.cj):
            self._station(p, w, t)
        self._decor_front(p, t)
        for w in self.workers:
            self._bubble(p, w, t)
        p.end()

    # floor and room ------------------------------------------------------
    def _floor(self, p: QPainter) -> None:
        dark = theme.is_dark()
        a, b = (QColor("#3a352c"), QColor("#332e26")) if dark else (QColor("#f1e8d2"), QColor("#e7dcc1"))
        grout = QColor(0, 0, 0, 60 if dark else 28)
        # slab edge under the floor
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000") if dark else QColor("#2b2b2b"))
        p.drawPolygon(poly(iso(0, NJ), iso(NI, NJ), iso(NI, NJ, -16), iso(0, NJ, -16)))
        p.setBrush(QColor("#151515") if dark else QColor("#444444"))
        p.drawPolygon(poly(iso(NI, 0), iso(NI, NJ), iso(NI, NJ, -16), iso(NI, 0, -16)))
        for i in range(NI):
            for j in range(NJ):
                p.setBrush(a if (i + j) % 2 == 0 else b)
                p.setPen(QPen(grout, 1))
                p.drawPolygon(poly(iso(i, j), iso(i + 1, j), iso(i + 1, j + 1), iso(i, j + 1)))
        # brand rug under the desks
        rug = poly(iso(1.2, 1.3), iso(11.6, 1.3), iso(11.6, 7.2), iso(1.2, 7.2))
        p.setPen(QPen(QColor("#111111"), 3))
        p.setBrush(QColor(255, 201, 31, 150 if not dark else 95))
        p.drawPolygon(rug)
        p.setPen(QPen(QColor(0, 0, 0, 90), 1.4, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(poly(iso(1.5, 1.6), iso(11.3, 1.6), iso(11.3, 6.9), iso(1.5, 6.9)))

    def _walls(self, p: QPainter, t: float) -> None:
        dark = theme.is_dark()
        right = poly(iso(0, 0), iso(NI, 0), iso(NI, 0, WALL_H), iso(0, 0, WALL_H))
        left = poly(iso(0, NJ), iso(0, 0), iso(0, 0, WALL_H), iso(0, NJ, WALL_H))
        g = QLinearGradient(0, OY - WALL_H, 0, OY + 200)
        g.setColorAt(0, QColor("#4a463d") if dark else QColor("#fffdf4"))
        g.setColorAt(1, QColor("#35322b") if dark else QColor("#f1ead3"))
        p.setPen(QPen(QColor("#000"), 1.5))
        p.setBrush(g)
        p.drawPolygon(right)
        g2 = QLinearGradient(0, OY - WALL_H, 0, OY + 200)
        g2.setColorAt(0, QColor("#3b3831") if dark else QColor("#f3ecd6"))
        g2.setColorAt(1, QColor("#2b2924") if dark else QColor("#e4dabd"))
        p.setBrush(g2)
        p.drawPolygon(left)
        # wainscot stripe and baseboard
        for a0, a1, b0, b1 in (((0, 0), (NI, 0), None, None), ((0, NJ), (0, 0), None, None)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 201, 31, 120 if not dark else 70))
            p.drawPolygon(poly(iso(*a0, 46), iso(*a1, 46), iso(*a1, 54), iso(*a0, 54)))
            p.setBrush(QColor("#111111"))
            p.drawPolygon(poly(iso(*a0, 0), iso(*a1, 0), iso(*a1, 12), iso(*a0, 12)))
        # wall top trim
        p.setPen(QPen(QColor("#000"), 1.2))
        p.setBrush(QColor(theme.YELLOW))
        p.drawPolygon(poly(iso(0, 0, WALL_H), iso(NI, 0, WALL_H), iso(NI, -0.15, WALL_H), iso(-0.15, -0.15, WALL_H)))
        p.drawPolygon(poly(iso(0, NJ, WALL_H), iso(0, 0, WALL_H), iso(-0.15, -0.15, WALL_H), iso(-0.15, NJ, WALL_H)))
        self._right_wall_art(p, t)
        self._left_wall_art(p, t)

    def _on_wall(self, p: QPainter, right: bool) -> None:
        """Map wall coordinates: x runs along the wall from its back corner, y goes up from the floor (negative)."""
        if right:
            base = iso(0, 0)
            p.setTransform(QTransform(WALL_DIR.x(), WALL_DIR.y(), 0, 1, base.x(), base.y()), True)
        else:
            base = iso(0, NJ)
            p.setTransform(QTransform(WALL_DIR.x(), -WALL_DIR.y(), 0, 1, base.x(), base.y()), True)

    def _right_wall_art(self, p: QPainter, t: float) -> None:
        dark = theme.is_dark()
        p.save()
        self._on_wall(p, True)
        # window
        win = QRectF(70, -165, 170, 100)
        p.setPen(QPen(QColor("#111"), 6))
        sky = QLinearGradient(0, win.top(), 0, win.bottom())
        if dark:
            sky.setColorAt(0, QColor("#0c1330"))
            sky.setColorAt(1, QColor("#283a6b"))
        else:
            sky.setColorAt(0, QColor("#8fd3ff"))
            sky.setColorAt(1, QColor("#e3f6ff"))
        p.setBrush(sky)
        p.drawRect(win)
        p.save()
        p.setClipRect(win)
        p.setPen(Qt.NoPen)
        if dark:
            p.setBrush(QColor("#fff6c4"))
            p.drawEllipse(QPointF(win.right() - 36, win.top() + 30), 15, 15)
            p.setBrush(QColor("#0c1330"))
            p.drawEllipse(QPointF(win.right() - 29, win.top() + 25), 13, 13)
            random.seed(7)
            for _ in range(14):
                x, y = win.left() + random.random() * win.width(), win.top() + random.random() * win.height() * 0.8
                tw = 0.5 + 0.5 * math.sin(t * 2 + x)
                p.setBrush(QColor(255, 255, 255, int(120 + 120 * tw)))
                p.drawEllipse(QPointF(x, y), 1.4, 1.4)
            random.seed()
        else:
            p.setBrush(QColor("#ffd23d"))
            p.drawEllipse(QPointF(win.left() + 38, win.top() + 30), 16, 16)
            p.setBrush(QColor(255, 255, 255, 230))
            cx = win.left() + ((t * 8) % (win.width() + 80)) - 40
            for dx, dy, r in ((0, 0, 14), (16, -6, 16), (32, 0, 13)):
                p.drawEllipse(QPointF(cx + dx, win.top() + 62 + dy), r, r * 0.7)
        p.restore()
        p.setPen(QPen(QColor("#111"), 4))
        p.drawLine(QPointF(win.center().x(), win.top()), QPointF(win.center().x(), win.bottom()))
        p.drawLine(QPointF(win.left(), win.center().y()), QPointF(win.right(), win.center().y()))
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#2b2b2b"))
        p.drawRect(QRectF(win.left() - 8, win.bottom() + 3, win.width() + 16, 7))
        # progress board
        board = QRectF(300, -175, 260, 112)
        p.setPen(QPen(QColor("#000"), 2))
        bg = QLinearGradient(0, board.top(), 0, board.bottom())
        bg.setColorAt(0, QColor("#2c2c2c"))
        bg.setColorAt(1, QColor("#050505"))
        p.setBrush(bg)
        p.drawRoundedRect(board, 8, 8)
        p.setPen(QPen(QColor(theme.YELLOW), 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(board.adjusted(6, 6, -6, -6), 5, 5)
        f = QFont("Segoe UI")
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.YELLOW))
        p.drawText(board.adjusted(0, 16, 0, 0), Qt.AlignHCenter | Qt.AlignTop, "COOPER QA WORKSHOP")
        done, total, running = self.page.counts()
        f.setPixelSize(13)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor("#f1ead3"))
        line = (f"{done} of {total} modules done" if total else f"{len(self.workers)} cats on duty")
        p.drawText(board.adjusted(0, 42, 0, 0), Qt.AlignHCenter | Qt.AlignTop, line)
        groove = QRectF(board.left() + 24, board.bottom() - 34, board.width() - 48, 12)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#1a1a1a"))
        p.drawRoundedRect(groove, 6, 6)
        frac = (done / total) if total else 0.0
        if frac:
            fill = QLinearGradient(0, groove.top(), 0, groove.bottom())
            fill.setColorAt(0, QColor("#fff1a8"))
            fill.setColorAt(1, QColor("#e9a800"))
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(groove.left() + 1, groove.top() + 1, (groove.width() - 2) * frac, groove.height() - 2), 5, 5)
        # clock showing the real time
        c = QPointF(640, -120)
        p.setPen(QPen(QColor("#000"), 3))
        face = QRadialGradient(c + QPointF(0, -6), 30)
        face.setColorAt(0, QColor("#ffffff"))
        face.setColorAt(1, QColor("#e9e5d8"))
        p.setBrush(face)
        p.drawEllipse(c, 26, 26)
        now = QTime.currentTime()
        for value, length, width in ((now.hour() % 12 + now.minute() / 60) / 12, 13, 3), (now.minute() / 60, 19, 2):
            ang = value * 2 * math.pi - math.pi / 2
            p.setPen(QPen(QColor("#111"), width, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c, c + QPointF(length * math.cos(ang), length * math.sin(ang)))
        p.setBrush(QColor(theme.YELLOW_DEEP))
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, 2.5, 2.5)
        p.restore()

    def _left_wall_art(self, p: QPainter, t: float) -> None:
        dark = theme.is_dark()
        p.save()
        self._on_wall(p, False)
        # door near the front
        door = QRectF(40, -150, 82, 150)
        p.setPen(QPen(QColor("#111"), 2))
        dg = QLinearGradient(0, door.top(), 0, door.bottom())
        dg.setColorAt(0, QColor("#6b4a2b") if dark else QColor("#b07a45"))
        dg.setColorAt(1, QColor("#4a321c") if dark else QColor("#8a5a2f"))
        p.setBrush(dg)
        p.drawRect(door)
        p.setBrush(QColor(theme.YELLOW))
        p.drawEllipse(QPointF(door.right() - 13, door.top() + 82), 4.5, 4.5)
        p.setPen(QPen(QColor(0, 0, 0, 70), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawRect(door.adjusted(12, 14, -12, -84))
        p.drawRect(door.adjusted(12, 80, -12, -12))
        # shelf with plant and books
        shelf_y = -112
        p.setPen(QPen(QColor("#111"), 1.5))
        p.setBrush(QColor("#2b2b2b"))
        p.drawRect(QRectF(170, shelf_y, 140, 8))
        for k, (h, col) in enumerate(((34, "#ffc91f"), (28, "#121212"), (38, "#f4f1e6"), (30, "#e9a800"))):
            p.setBrush(QColor(col))
            p.drawRect(QRectF(182 + k * 13, shelf_y - h, 11, h))
        p.setBrush(QColor("#c45f2c"))
        pot = QPainterPath(QPointF(260, shelf_y))
        pot.lineTo(256, shelf_y - 20)
        pot.lineTo(292, shelf_y - 20)
        pot.lineTo(288, shelf_y)
        pot.closeSubpath()
        p.drawPath(pot)
        p.setBrush(QColor("#3e9b4f"))
        sway = 3 * math.sin(t * 1.2)
        for dx, h in ((-10, 30), (0, 40), (10, 32)):
            leaf = QPainterPath(QPointF(274, shelf_y - 20))
            leaf.quadTo(QPointF(274 + dx * 2 + sway, shelf_y - 20 - h * 0.6), QPointF(274 + dx * 1.6 + sway, shelf_y - 20 - h))
            leaf.quadTo(QPointF(274 + dx * 0.4, shelf_y - 20 - h * 0.5), QPointF(274, shelf_y - 20))
            p.drawPath(leaf)
        # framed portrait of Cooper, the boss
        frame = QRectF(360, -175, 110, 110)
        p.setPen(QPen(QColor("#000"), 2))
        p.setBrush(QColor("#111111"))
        p.drawRect(frame)
        p.setBrush(QColor("#fffdf4"))
        p.drawRect(frame.adjusted(8, 8, -8, -8))
        paint_logo(p, frame.adjusted(14, 14, -14, -14))
        p.restore()

    def _decor_back(self, p: QPainter, t: float) -> None:
        self._plant(p, 0.7, 0.7, t)
        self._plant(p, NI - 0.7, 0.6, t + 1.3)
        self._water_cooler(p, 0.8, 4.3, t)
        self._plant(p, 0.6, 2.5, t + 2.1, big=True)

    def _decor_front(self, p: QPainter, t: float) -> None:
        self._cat_bed(p, 0.9, NJ - 0.7)
        self._bowls(p, 6.0, NJ - 0.4)

    def _box(self, p: QPainter, ci: float, cj: float, a: float, b: float, h: float, top: QColor,
             left: QColor, right: QColor, z: float = 0.0, outline: QColor = QColor("#111")) -> None:
        p.setPen(QPen(outline, 1.2))
        p.setBrush(left)
        p.drawPolygon(poly(iso(ci - a, cj + b, z), iso(ci + a, cj + b, z), iso(ci + a, cj + b, z + h), iso(ci - a, cj + b, z + h)))
        p.setBrush(right)
        p.drawPolygon(poly(iso(ci + a, cj + b, z), iso(ci + a, cj - b, z), iso(ci + a, cj - b, z + h), iso(ci + a, cj + b, z + h)))
        p.setBrush(top)
        p.drawPolygon(poly(iso(ci - a, cj - b, z + h), iso(ci + a, cj - b, z + h), iso(ci + a, cj + b, z + h), iso(ci - a, cj + b, z + h)))

    def _plant(self, p: QPainter, i: float, j: float, t: float, big: bool = False) -> None:
        k = 1.35 if big else 1.0
        self._box(p, i, j, 0.25 * k, 0.25 * k, 26 * k, QColor("#7a4a26"), QColor("#a8572a"), QColor("#c96a35"))
        base = iso(i, j, 26 * k)
        p.setPen(QPen(QColor("#1d4d26"), 1.2))
        for n in range(7):
            ang = -math.pi / 2 + (n - 3) * 0.42 + 0.06 * math.sin(t * 1.4 + n)
            length = (46 + 10 * (n % 2)) * k
            tip = base + QPointF(math.cos(ang) * length * 0.8, math.sin(ang) * length)
            leaf = QPainterPath(base)
            leaf.quadTo(base + QPointF(math.cos(ang - 0.4) * length * 0.6, math.sin(ang - 0.4) * length * 0.6), tip)
            leaf.quadTo(base + QPointF(math.cos(ang + 0.4) * length * 0.6, math.sin(ang + 0.4) * length * 0.6), base)
            p.setBrush(QColor("#3e9b4f") if n % 2 else QColor("#58b866"))
            p.drawPath(leaf)

    def _water_cooler(self, p: QPainter, i: float, j: float, t: float) -> None:
        self._box(p, i, j, 0.28, 0.28, 50, QColor("#f4f4f4"), QColor("#cfcfcf"), QColor("#e6e6e6"))
        top = iso(i, j, 50)
        p.setPen(QPen(QColor("#1f5f99"), 1.2))
        g = QLinearGradient(top.x() - 16, 0, top.x() + 16, 0)
        g.setColorAt(0, QColor(120, 190, 255, 220))
        g.setColorAt(1, QColor(60, 140, 230, 220))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(top.x() - 15, top.y() - 40, 30, 42), 10, 10)
        bubble_y = top.y() - 8 - ((t * 14) % 28)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 170))
        p.drawEllipse(QPointF(top.x() + 3, bubble_y), 2.5, 2.5)

    def _cat_bed(self, p: QPainter, i: float, j: float) -> None:
        c = iso(i, j, 0)
        p.setPen(QPen(QColor("#111"), 1.5))
        p.setBrush(QColor("#2b2b2b"))
        p.drawEllipse(c, 46, 23)
        p.setBrush(QColor(theme.YELLOW))
        p.drawEllipse(c + QPointF(0, -4), 36, 16)
        p.setBrush(QColor("#fff1a8"))
        p.drawEllipse(c + QPointF(0, -2), 26, 11)

    def _bowls(self, p: QPainter, i: float, j: float) -> None:
        for d, fill in ((-0.35, QColor("#7cc4ff")), (0.35, QColor("#b06b34"))):
            c = iso(i + d, j - d, 0)
            p.setPen(QPen(QColor("#111"), 1.2))
            p.setBrush(QColor("#c5282c") if d < 0 else QColor("#121212"))
            p.drawEllipse(c, 18, 9)
            p.setBrush(fill)
            p.drawEllipse(c + QPointF(0, -2), 12, 5)

    # desks and cats -----------------------------------------------------------
    def _station(self, p: QPainter, w: Worker, t: float) -> None:
        dark = theme.is_dark()
        a = DESK_A
        sel = w.key in (self.selected, self.hover)
        if sel:
            c = iso(w.ci - 0.3, w.cj - 0.3, 0)
            p.setPen(QPen(QColor(theme.YELLOW_DEEP), 3))
            p.setBrush(QColor(255, 201, 31, 70))
            p.drawEllipse(c, 62, 31)
        # chair behind the cat
        self._box(p, w.ci - 0.62, w.cj - 0.62, 0.22, 0.22, 16, QColor("#2b2b2b"), QColor("#121212"), QColor("#1d1d1d"))
        anim = w.anim(t)
        frame = sprites.frame_at(anim, t, w.phase)
        body, paws = sprites.sheet(w.coat)
        src = sprites.frame_rect(anim, frame)
        rect = self.sprite_rect(w, t)
        # monitor light on the cat while working
        if w.state == "running":
            glow = QRadialGradient(rect.center() + QPointF(14, 6), 46)
            glow.setColorAt(0, QColor(255, 220, 90, 110))
            glow.setColorAt(1, QColor(255, 220, 90, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(rect.center() + QPointF(14, 6), 46, 46)
        p.drawPixmap(rect, body, src)
        # desk (covers the cat's lower body)
        top = QColor("#8a6a45") if dark else QColor("#e9c88f")
        left = QColor("#5e472d") if dark else QColor("#b98a55")
        right = QColor("#74583a") if dark else QColor("#cf9f66")
        self._box(p, w.ci, w.cj, a, a, DESK_H, top, left, right)
        p.setPen(QPen(QColor(0, 0, 0, 80), 1.2))
        for z in (DESK_H * 0.55,):
            p.drawLine(iso(w.ci - a + 0.1, w.cj + a, z), iso(w.ci + a - 0.1, w.cj + a, z))
            p.drawLine(iso(w.ci + a, w.cj + a - 0.1, z), iso(w.ci + a, w.cj - a + 0.1, z))
        p.setBrush(QColor(theme.YELLOW))
        p.drawEllipse(iso(w.ci, w.cj + a, DESK_H * 0.75), 3, 2)
        # keyboard and paws
        self._box(p, w.ci - 0.22, w.cj - 0.22, 0.16, 0.24, 3, QColor("#2b2b2b"), QColor("#111"), QColor("#1a1a1a"), DESK_H)
        if w.state == "running":
            key = iso(w.ci - 0.22 + 0.08 * math.sin(t * 13), w.cj - 0.22, DESK_H + 3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 201, 31, 200))
            p.drawEllipse(key, 3, 1.6)
        p.drawPixmap(rect, paws, src)
        # mug
        mug = iso(w.ci - 0.25, w.cj + 0.3, DESK_H)
        p.setPen(QPen(QColor("#111"), 1))
        p.setBrush(QColor("#fffdf4") if w.coat % 2 else QColor(theme.YELLOW))
        p.drawRoundedRect(QRectF(mug.x() - 5, mug.y() - 11, 10, 11), 2, 2)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(mug.x() + 3, mug.y() - 9, 6, 6), -90 * 16, 180 * 16)
        if w.state == "running":
            p.setPen(QPen(QColor(255, 255, 255, 150), 1.4))
            for k in range(2):
                s = (t * 0.8 + k * 0.5) % 1.0
                p.drawLine(mug + QPointF(-1 + 2 * k, -13 - 10 * s), mug + QPointF(1 + 2 * k, -16 - 10 * s))
        self._monitor(p, w, t)
        self._nameplate(p, w)

    def _monitor(self, p: QPainter, w: Worker, t: float) -> None:
        j = w.cj - 0.32
        i0, i1 = w.ci - 0.02, w.ci + 0.44
        z0, z1 = DESK_H + 8, DESK_H + 40
        stand = iso((i0 + i1) / 2, j + 0.05, DESK_H)
        p.setPen(QPen(QColor("#111"), 1))
        p.setBrush(QColor("#2b2b2b"))
        p.drawEllipse(stand, 9, 4.5)
        p.drawRect(QRectF(stand.x() - 2, stand.y() - 10, 4, 10))
        back = poly(iso(i0, j, z0), iso(i1, j, z0), iso(i1, j, z1), iso(i0, j, z1))
        g = QLinearGradient(iso(i0, j, z1), iso(i1, j, z0))
        g.setColorAt(0, QColor("#3a3a3a"))
        g.setColorAt(1, QColor("#0d0d0d"))
        p.setPen(QPen(QColor("#000"), 1.4))
        p.setBrush(g)
        p.drawPolygon(back)
        # icon on the back of the monitor, lit by state
        if w.state == "running":
            col = QColor(theme.YELLOW)
            col.setAlpha(int(170 + 85 * (0.5 + 0.5 * math.sin(t * 5))))
        elif w.state == "done":
            col = QColor(getattr(theme, status_tone(w.status)))
        elif w.state == "skipped":
            col = QColor("#555555")
        else:
            col = QColor("#bdb59b")
        p.save()
        base = iso(i0, j, z0)
        p.setTransform(QTransform(WALL_DIR.x(), WALL_DIR.y(), 0, 1, base.x(), base.y()), True)
        width = (i1 - i0) * math.hypot(TW / 2, TH / 2)
        size = 18.0
        icons.paint(p, icons.ENGINE_ICONS.get(w.key, "cog"),
                    QRectF(width / 2 - size / 2, -(z1 - z0) / 2 - size / 2, size, size), col.name(), 2.4)
        p.restore()

    def _nameplate(self, p: QPainter, w: Worker) -> None:
        anchor = iso(w.ci + DESK_A, w.cj + DESK_A, 0) + QPointF(0, 16)
        text = SHORT.get(w.key, w.module)
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(text) + 32
        r = QRectF(anchor.x() - tw / 2, anchor.y() - 11, tw, 22)
        p.setPen(QPen(QColor("#000"), 1.2))
        p.setBrush(QColor("#121212"))
        p.drawRoundedRect(r, 11, 11)
        tone = QColor(theme.YELLOW)
        if w.state == "done":
            tone = QColor(getattr(theme, status_tone(w.status)))
            if theme.is_dark() is False and w.status == Status.PASSED:
                tone = QColor("#4ade80")
            if w.status == Status.FAILED:
                tone = QColor("#ff6b6b")
        icons.paint(p, icons.ENGINE_ICONS.get(w.key, "cog"), QRectF(r.left() + 7, r.top() + 4, 14, 14), tone.name(), 2.4)
        p.setPen(tone if w.state == "done" else QColor("#f4f1e6"))
        p.drawText(r.adjusted(24, 0, -8, 0), Qt.AlignVCenter | Qt.AlignLeft, text)

    def _bubble(self, p: QPainter, w: Worker, t: float) -> None:
        rect = self.sprite_rect(w, t)
        head = QPointF(rect.center().x() + 20, rect.top() + 2)
        anim = w.anim(t)
        if anim == "sleep":
            f = QFont("Segoe UI")
            f.setBold(True)
            for k in range(3):
                s = ((t * 0.5 + w.phase) + k / 3) % 1.0
                f.setPixelSize(int(10 + 8 * s))
                p.setFont(f)
                c = QColor(theme.TEXT if not theme.is_dark() else "#fff1a8")
                c.setAlpha(int(255 * (1 - s)))
                p.setPen(c)
                p.drawText(head + QPointF(6 + 14 * s, -4 - 34 * s), "z")
            return
        if w.state not in ("running", "done", "queued"):
            return
        bob = 2 * math.sin(t * 3 + w.phase * 6)
        c = head + QPointF(10, -14 + bob)
        r = 15.0
        p.setPen(QPen(QColor("#000"), 1.6))
        p.setBrush(QColor("#ffffff"))
        tail = QPainterPath(c + QPointF(-8, 10))
        tail.lineTo(c + QPointF(-16, 20))
        tail.lineTo(c + QPointF(-2, 13))
        shape = QPainterPath()
        shape.addEllipse(c, r, r)
        p.drawPath(shape.united(tail))
        if w.state == "running":
            p.setPen(QPen(QColor(theme.YELLOW_DEEP), 3.4, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(c.x() - 9, c.y() - 9, 18, 18), int(-t * 420 * 16) % (360 * 16), 250 * 16)
        elif w.state == "queued":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#555"))
            for k in range(3):
                lift = 2 * max(0.0, math.sin(t * 5 - k * 0.8))
                p.drawEllipse(c + QPointF(-6 + 6 * k, -lift), 2, 2)
        else:
            name = {Status.PASSED: "check", Status.FAILED: "x", Status.WARNING: "alert"}.get(w.status, "info")
            col = getattr(theme, status_tone(w.status))
            if not theme.is_dark():
                col = {Status.PASSED: "#1d8a4b", Status.FAILED: "#c5282c", Status.WARNING: "#b36f00"}.get(w.status, col)
            icons.paint(p, name, QRectF(c.x() - 9, c.y() - 9, 18, 18), col, 3)

    # ------------------------------------------------------------------ interaction
    def _hit(self, pos) -> Optional[str]:
        s, ox, oy = self._transform()
        pt = QPointF((pos.x() - ox) / s, (pos.y() - oy) / s)
        t = self.now()
        for w in sorted(self.workers, key=lambda w: -(w.ci + w.cj)):
            r = self.sprite_rect(w, t).adjusted(16, 4, -16, 10)
            desk = QRectF(iso(w.ci - DESK_A, w.cj + DESK_A).x(), iso(w.ci - DESK_A, w.cj - DESK_A, DESK_H).y(),
                          TW * DESK_A * 2, TH * DESK_A * 2 + DESK_H)
            if r.contains(pt) or desk.contains(pt):
                return w.key
        return None

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        key = self._hit(e.pos())
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            w = self.by_key.get(key) if key else None
            self.setToolTip(f"{w.cat_name} · {w.module}" if w else "")

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self.hover = None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        key = self._hit(e.pos())
        if key:
            self.page.select(key)


class SpritePreview(QWidget):
    """Large animated portrait of the selected worker."""

    def __init__(self, scene: WorkshopScene) -> None:
        super().__init__()
        self.scene = scene
        self.worker: Optional[Worker] = None
        self.setFixedSize(112, 112)
        on_theme(self, self.update)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        g = QRadialGradient(r.center() + QPointF(0, -14), r.width() * 0.7)
        g.setColorAt(0, QColor("#fff6c4"))
        g.setColorAt(0.65, QColor("#ffd23d"))
        g.setColorAt(1, QColor("#e9a800"))
        p.setPen(QPen(QColor("#000"), 2))
        p.setBrush(g)
        p.drawEllipse(r)
        if self.worker:
            t = self.scene.now()
            anim = self.worker.anim(t)
            clip = QPainterPath()
            clip.addEllipse(r.adjusted(2, 2, -2, -2))
            p.setClipPath(clip)
            sprites.draw_preview(p, self.worker.coat, anim, sprites.frame_at(anim, t, self.worker.phase),
                                 QRectF(r.left() + 4, r.top() + 8, r.width() - 8, r.height() - 8))
        p.end()


class WorkshopPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Cat Workshop", "", scroll=False)
        self.main = main
        self.run_counts = (0, 0)
        self.demo_queue: list[str] = []
        self.demo_current: Optional[str] = None
        self.demo_timer = QTimer(self)
        self.demo_timer.timeout.connect(self._demo_step)

        row = QHBoxLayout()
        row.setSpacing(14)
        scene_card, sc = card(margins=8, name="paperDesk")
        self.scene = WorkshopScene(self)
        sc.addWidget(self.scene)
        row.addWidget(scene_card, 1)

        side = QVBoxLayout()
        side.setSpacing(12)
        info, il = card(spacing=8)
        info.setFixedWidth(280)
        il.addLayout(section_title("Worker", "cat"))
        top = QHBoxLayout()
        self.preview = SpritePreview(self.scene)
        top.addWidget(self.preview)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.cat_name = label("", "heroTitle")
        self.cat_role = label("", wrap=True)
        self.cat_state = chip("")
        names.addWidget(self.cat_name)
        names.addWidget(self.cat_role)
        names.addWidget(self.cat_state, 0, Qt.AlignLeft)
        names.addStretch(1)
        top.addLayout(names, 1)
        il.addLayout(top)
        self.meter = Meter(12)
        il.addWidget(self.meter)
        self.cat_desc = label("", "muted", wrap=True)
        il.addWidget(self.cat_desc)
        side.addWidget(info)

        crew, cl = card(spacing=6)
        crew.setFixedWidth(280)
        cl.addLayout(section_title(f"Crew · {len(self.scene.workers)} cats", "grid"))
        cl.addWidget(label("One cat worker for every testing module.", "muted", wrap=True))
        self.roster = QListWidget()
        self.roster.setObjectName("outline")
        self.roster.setIconSize(QSize(30, 30))
        for w in self.scene.workers:
            item = QListWidgetItem(self._portrait(w), f"{w.cat_name}  ·  {SHORT.get(w.key, w.module)}")
            item.setData(Qt.UserRole, w.key)
            self.roster.addItem(item)
        self.roster.currentItemChanged.connect(lambda item, _old: item and self.select(item.data(Qt.UserRole), False))
        cl.addWidget(self.roster, 1)
        self.demo_btn = QPushButton("Play demo")
        self.demo_btn.setToolTip("Animates a pretend run. Nothing is tested and no project is needed.")
        set_icon(self.demo_btn, "play")
        self.demo_btn.clicked.connect(self.play_demo)
        cl.addWidget(self.demo_btn)
        cl.addWidget(label("Click a cat to see what it checks. While an assessment runs, each cat works on its own module.",
                           "muted", wrap=True))
        side.addWidget(crew, 1)
        row.addLayout(side)
        self.body.addLayout(row, 1)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)
        self.anim_timer.start(80)
        self.select(self.scene.workers[0].key)

    @staticmethod
    def _portrait(w: Worker) -> QIcon:
        pm = QPixmap(96, 96)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sprites.draw_preview(p, w.coat, "idle", 0, QRectF(-8, 0, 112, 112))
        p.end()
        return QIcon(pm)

    # ------------------------------------------------------------------ selection
    def select(self, key: str, sync_list: bool = True) -> None:
        w = self.scene.by_key.get(key)
        if not w:
            return
        self.scene.selected = key
        self.preview.worker = w
        if sync_list:
            for row in range(self.roster.count()):
                if self.roster.item(row).data(Qt.UserRole) == key:
                    self.roster.blockSignals(True)
                    self.roster.setCurrentRow(row)
                    self.roster.blockSignals(False)
        self._details()

    def _details(self) -> None:
        w = self.scene.by_key.get(self.scene.selected or "")
        if not w:
            return
        self.cat_name.setText(w.cat_name)
        self.cat_role.setText(w.module)
        if w.state == "done":
            state = (w.status.value if w.status else "Done") + ("" if w.score is None else f" · {w.score:.0f}/100")
        else:
            state = STATE_TEXT.get(w.state, "")
        self.cat_state.setText(state)
        self.meter.set(w.score if w.state == "done" else None)
        desc = w.description + ("  Needs the running application." if w.live else "")
        if w.summary:
            desc += f"\n\nLast result: {w.summary}"
        self.cat_desc.setText(desc)

    def _tick(self) -> None:
        if self.isVisible():
            self.preview.update()

    def counts(self) -> tuple[int, int, int]:
        done, total = self.run_counts
        return done, total, sum(1 for w in self.scene.workers if w.state == "running")

    # ------------------------------------------------------------------ live run
    def begin(self, selected: list[str]) -> None:
        now = self.scene.now()
        self.run_counts = (0, len(selected))
        for w in self.scene.workers:
            w.state = "queued" if w.key in selected else "skipped"
            w.status, w.score, w.summary, w.changed = None, None, "", now
        self.demo_btn.setEnabled(False)
        self._details()

    def engine_started(self, engine_id: str, _name: str = "", _index: int = 0, _total: int = 0) -> None:
        w = self.scene.by_key.get(engine_id)
        if w:
            w.state, w.changed = "running", self.scene.now()
            self._details()

    def engine_finished(self, result, _index: int = 0, _total: int = 0) -> None:
        w = self.scene.by_key.get(result.engine_id)
        if w:
            w.state, w.changed = "done", self.scene.now()
            w.status, w.score, w.summary = result.status or Status.INCONCLUSIVE, result.score, result.summary
        done, total = self.run_counts
        self.run_counts = (done + 1, total)
        self._details()

    def finish(self, _cancelled: bool = False, _error: str = "") -> None:
        for w in self.scene.workers:
            if w.state in ("queued", "running"):
                w.state, w.changed = "notrun", self.scene.now()
        self.demo_btn.setEnabled(True)
        self._details()

    def reset(self) -> None:
        self.demo_timer.stop()
        self.run_counts = (0, 0)
        for w in self.scene.workers:
            w.state, w.status, w.score, w.summary = "idle", None, None, ""
        self.demo_btn.setEnabled(True)
        self._details()

    # ------------------------------------------------------------------ demo
    def play_demo(self) -> None:
        if self.main.is_busy():
            return
        keys = [w.key for w in self.scene.workers]
        self.begin(keys)
        self.demo_queue = keys
        self.demo_current = None
        self.demo_timer.start(1300)

    def _demo_step(self) -> None:
        if self.demo_current:
            status = random.choices([Status.PASSED, Status.WARNING, Status.FAILED], [6, 3, 2])[0]
            score = {Status.PASSED: random.uniform(85, 100), Status.WARNING: random.uniform(62, 80),
                     Status.FAILED: random.uniform(30, 58)}[status]
            self.engine_finished(SimpleNamespace(engine_id=self.demo_current, status=status, score=score,
                                                 summary="Demo result - nothing was actually tested."))
            self.demo_current = None
            if not self.demo_queue:
                self.demo_timer.stop()
                self.finish()
            return
        if self.demo_queue:
            self.demo_current = self.demo_queue.pop(0)
            self.engine_started(self.demo_current)

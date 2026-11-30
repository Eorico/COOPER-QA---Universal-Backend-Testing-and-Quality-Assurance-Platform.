"""Sprite sheets for the Cat Workshop workers, generated in code.

Each worker cat has its own coat. ``sheet(coat)`` draws every animation frame once into a sprite sheet
(rows = animations, columns = frames, two layers: body and paws) and the workshop then plays the
frames like a classic 2D sprite animation. ``tools/make_icons.py`` can also export the sheets as PNG.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from ui.mascot import fluffy, soft_triangle

FRAME = 64            # logical sprite size
SCALE = 3             # sheets are rendered at 3x for crisp scaling
ANIMS = ("idle", "work", "sleep", "happy", "sad")
FRAMES = 4
FPS = {"idle": 4, "work": 9, "sleep": 2.5, "happy": 8, "sad": 3}
INK = QColor("#2b1608")


@dataclass(frozen=True)
class Coat:
    name: str
    base: str
    dark: str
    light: str
    eye: str
    stripes: bool = False
    patches: tuple = ()          # ((x, y, rx, ry, colour), ...) in head coordinates
    points: str = ""             # siamese-style darker ears/face mask
    chest: str = ""              # tuxedo bib colour


COATS = (
    Coat("Biscuit", "#f39a2e", "#cf6f1a", "#fff3d8", "#f7a813", stripes=True),
    Coat("Pepper", "#9a9a9a", "#5f5f5f", "#f2f2f2", "#8fd14f", stripes=True),
    Coat("Midnight", "#2a2a33", "#111116", "#4a4a55", "#ffd23d"),
    Coat("Snowy", "#fbfbf7", "#d8d6cc", "#ffffff", "#5fb8ff"),
    Coat("Oreo", "#25252b", "#0f0f12", "#ffffff", "#9ad14f", chest="#ffffff"),
    Coat("Patches", "#fbf7ee", "#d9d0bd", "#ffffff", "#f7a813",
         patches=((-9, -6, 8, 7, "#f39a2e"), (9, -9, 7, 6, "#2a2a2a"))),
    Coat("Miso", "#f4e6cc", "#d8c39b", "#fff8ea", "#5fb8ff", points="#5a3a26"),
    Coat("Hazel", "#8a5a36", "#5a3519", "#e9d2b4", "#c9e04a", stripes=True),
    Coat("Butter", "#ffd98a", "#e8b356", "#fff6df", "#f7a813", stripes=True),
    Coat("Smokey", "#7d8aa0", "#56627a", "#c9d1de", "#8fd14f"),
)


def _pose(anim: str, f: int) -> dict:
    """Motion values for one frame."""
    pose = {"dy": 0.0, "head_dy": 0.0, "breath": 0.0, "tail": 0.0, "tail_up": 0.5, "eyes": "open",
            "look": (0.0, 0.0), "ears": 0.0, "paws": "rest", "paw_l": 0.0, "paw_r": 0.0, "mouth": "smile",
            "tear": False, "arms_up": 0.0}
    wave = (0.0, 1.0, 0.0, -1.0)[f]
    if anim == "idle":
        pose.update(breath=(0, 0.6, 1, 0.6)[f], tail=12 * wave, look=((0, 0), (0.6, 0), (0, 0), (-0.6, 0))[f],
                    eyes="blink" if f == 2 else "open")
    elif anim == "work":
        pose.update(head_dy=(0, 0.6, 0, 0.6)[f], tail=6 * wave, look=(0, 0.9), paws="type",
                    paw_l=(-4, 0, 0, 0)[f], paw_r=(0, 0, -4, 0)[f], mouth="flat")
    elif anim == "sleep":
        pose.update(head_dy=6.5, breath=(0, 0.5, 1, 0.5)[f], tail=3 * wave, tail_up=0.0, eyes="closed",
                    ears=10, paws="pillow", mouth="none")
    elif anim == "happy":
        pose.update(dy=(0, -3, -5, -2)[f], tail=18 * wave, tail_up=1.0, eyes="happy", mouth="open",
                    arms_up=(0.6, 1, 1, 0.8)[f], paws="none")
    elif anim == "sad":
        pose.update(head_dy=2.5, tail=3 * wave, tail_up=0.0, eyes="sad", ears=34, mouth="frown",
                    tear=f >= 2, look=(0, 0.6))
    return pose


def _grad(top: str, bottom: str, y0: float, y1: float) -> QLinearGradient:
    g = QLinearGradient(0, y0, 0, y1)
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    return g


def draw_body_layer(p: QPainter, coat: Coat, pose: dict) -> None:
    """Tail, body and head, in a 64x64 box. The desk is drawn over the lower part of this layer."""
    p.save()
    p.translate(0, pose["dy"])
    # tail
    up = pose["tail_up"]
    tip = QPointF(54, 40 - 22 * up)
    ctrl = QPointF(60, 52 - 6 * up)
    p.save()
    p.translate(43, 52)
    p.rotate(pose["tail"])
    p.translate(-43, -52)
    tail = QPainterPath(QPointF(42, 54))
    tail.quadTo(ctrl, tip)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(INK, 7.2, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    p.setPen(QPen(QColor(coat.base), 5, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    if coat.stripes:
        bands = QPen(QColor(coat.dark), 5, Qt.CustomDashLine, Qt.FlatCap)
        bands.setDashPattern([0.4, 0.9])
        p.setPen(bands)
        p.drawPath(tail)
    if coat.points:
        p.setPen(QPen(QColor(coat.points), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawPoint(tip)
    p.restore()
    # body
    b = pose["breath"]
    body = fluffy(32, 47, 14 + 0.4 * b, 13 + 0.5 * b, 14, 1.06)
    p.setPen(QPen(INK, 1.6))
    p.setBrush(_grad(coat.base, coat.dark, 34, 60))
    p.drawPath(body)
    chest = coat.chest or coat.light
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(chest))
    p.drawPath(fluffy(32, 46, 7, 8, 8, 1.12))
    # raised arms (happy)
    if pose["arms_up"]:
        for side in (-1, 1):
            a = pose["arms_up"]
            path = QPainterPath(QPointF(32 + 9 * side, 42))
            path.quadTo(QPointF(32 + 17 * side, 36 - 6 * a), QPointF(32 + 15 * side, 30 - 10 * a))
            p.setPen(QPen(INK, 6.6, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
            p.setPen(QPen(QColor(coat.base), 4.6, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
            p.setPen(QPen(INK, 1.2))
            p.setBrush(QColor(coat.light))
            p.drawEllipse(QPointF(32 + 15 * side, 30 - 10 * pose["arms_up"]), 3.2, 3.2)
    _head(p, coat, pose)
    p.restore()


def _head(p: QPainter, coat: Coat, pose: dict) -> None:
    p.save()
    p.translate(0, pose["head_dy"])
    cx, cy = 32.0, 22.0
    ear_color = coat.points or coat.base
    for side in (-1, 1):
        a = QPointF(cx + 15 * side, cy - 4)
        tip = QPointF(cx + 15 * side, cy - 19)
        bb = QPointF(cx + 4 * side, cy - 12)
        pivot = (a + bb) / 2
        p.save()
        p.translate(pivot)
        p.rotate(pose["ears"] * side)
        p.translate(-pivot)
        p.setPen(QPen(INK, 1.6))
        p.setBrush(QColor(ear_color))
        p.drawPath(soft_triangle(a, tip, bb))
        base = (a + bb) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f5a7a2"))
        p.drawPath(soft_triangle(*[base + (pt - base) * 0.55 for pt in (a, tip, bb)]))
        p.restore()
    head = fluffy(cx, cy, 17, 14.5, 16, 1.07)
    g = QRadialGradient(QPointF(cx - 3, cy - 5), 20)
    g.setColorAt(0, QColor(coat.base).lighter(115))
    g.setColorAt(1, QColor(coat.base))
    p.setPen(QPen(INK, 1.6))
    p.setBrush(g)
    p.drawPath(head)
    p.save()
    p.setClipPath(head)
    p.setPen(Qt.NoPen)
    for x, y, rx, ry, col in coat.patches:
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(cx + x, cy + y), rx, ry)
    if coat.points:
        tone = QColor(coat.points)
        mask = QRadialGradient(QPointF(cx, cy + 6.5), 8.5)
        mask.setColorAt(0, tone)
        mask.setColorAt(0.55, tone)
        tone.setAlpha(0)
        mask.setColorAt(1, tone)
        p.setBrush(mask)
        p.drawEllipse(QPointF(cx, cy + 6.5), 9, 7)
    p.restore()
    if coat.stripes:
        p.setPen(QPen(QColor(coat.dark), 1.6, Qt.SolidLine, Qt.RoundCap))
        for a, b in (((cx, cy - 13), (cx, cy - 9)), ((cx - 4, cy - 12), (cx - 3, cy - 8.5)),
                     ((cx + 4, cy - 12), (cx + 3, cy - 8.5)), ((cx - 16, cy + 1), (cx - 12, cy + 1.5)),
                     ((cx + 16, cy + 1), (cx + 12, cy + 1.5))):
            p.drawLine(QPointF(*a), QPointF(*b))
    if not coat.points:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(coat.light))
        p.drawEllipse(QPointF(cx - 3.6, cy + 6), 4.4, 3.4)
        p.drawEllipse(QPointF(cx + 3.6, cy + 6), 4.4, 3.4)
    p.setBrush(QColor(245, 140, 140, 90))
    p.drawEllipse(QPointF(cx - 10, cy + 5), 2.6, 1.5)
    p.drawEllipse(QPointF(cx + 10, cy + 5), 2.6, 1.5)
    _eyes(p, coat, pose, cx, cy)
    # nose and mouth
    p.setPen(QPen(QColor("#7a3b2b"), 0.8))
    p.setBrush(QColor("#ee8686"))
    nose = QPainterPath(QPointF(cx - 2, cy + 3.2))
    nose.lineTo(cx + 2, cy + 3.2)
    nose.lineTo(cx, cy + 5)
    nose.closeSubpath()
    p.drawPath(nose)
    mouth = pose["mouth"]
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(INK, 1.1, Qt.SolidLine, Qt.RoundCap))
    if mouth == "smile":
        for s in (-1, 1):
            m = QPainterPath(QPointF(cx, cy + 5.2))
            m.quadTo(QPointF(cx + 1.6 * s, cy + 7.2), QPointF(cx + 3.2 * s, cy + 5.8))
            p.drawPath(m)
    elif mouth == "open":
        m = QPainterPath(QPointF(cx - 3, cy + 6))
        m.quadTo(QPointF(cx, cy + 11), QPointF(cx + 3, cy + 6))
        m.closeSubpath()
        p.setBrush(QColor("#d9605f"))
        p.drawPath(m)
    elif mouth == "flat":
        p.drawLine(QPointF(cx - 2, cy + 6.4), QPointF(cx + 2, cy + 6.4))
    elif mouth == "frown":
        m = QPainterPath(QPointF(cx - 3, cy + 7.5))
        m.quadTo(QPointF(cx, cy + 5.5), QPointF(cx + 3, cy + 7.5))
        p.drawPath(m)
    # whiskers
    p.setPen(QPen(QColor(255, 250, 240, 200) if QColor(coat.base).lightness() < 140 else QColor(60, 40, 30, 150), 0.7))
    for s in (-1, 1):
        for dy in (-1.5, 1.0):
            p.drawLine(QPointF(cx + 6 * s, cy + 5 + dy * 0.4), QPointF(cx + 19 * s, cy + 4 + dy * 1.6))
    p.restore()


def _eyes(p: QPainter, coat: Coat, pose: dict, cx: float, cy: float) -> None:
    state = pose["eyes"]
    lx, ly = pose["look"]
    for side in (-1, 1):
        c = QPointF(cx + 7 * side, cy - 1)
        if state in ("closed", "blink"):
            arc = QPainterPath(c + QPointF(-3.4, 0))
            arc.quadTo(c + QPointF(0, 2.6), c + QPointF(3.4, 0))
            p.setPen(QPen(INK, 1.4, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(arc)
            continue
        if state == "happy":
            arc = QPainterPath(c + QPointF(-3.4, 1.2))
            arc.quadTo(c + QPointF(0, -3.6), c + QPointF(3.4, 1.2))
            p.setPen(QPen(INK, 1.5, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawPath(arc)
            continue
        ry = 3.2 if state == "sad" else 4.2
        p.setPen(QPen(INK, 1.1))
        p.setBrush(QColor(coat.eye))
        p.drawEllipse(c, 4.0, ry)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#140a04"))
        p.drawEllipse(c + QPointF(lx * 1.3, ly * 1.3), 1.9, ry - 0.8)
        p.setBrush(QColor(255, 255, 255, 230))
        p.drawEllipse(c + QPointF(-1.3 + lx, -1.6 + ly), 1.1, 1.1)
        if state == "sad":
            p.setPen(QPen(INK, 1.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c + QPointF(-4 * side, -4.6), c + QPointF(3.5 * side, -3.2))
            if pose["tear"] and side == 1:
                p.setPen(QPen(QColor("#2f7fd6"), 0.6))
                p.setBrush(QColor("#7cc4ff"))
                drop = QPainterPath(c + QPointF(2.5, 3))
                drop.quadTo(c + QPointF(4.5, 6.5), c + QPointF(2.5, 7))
                drop.quadTo(c + QPointF(0.5, 6.5), c + QPointF(2.5, 3))
                p.drawPath(drop)


def draw_paws_layer(p: QPainter, coat: Coat, pose: dict) -> None:
    """Front paws, drawn after (on top of) the desk so they rest on the keyboard."""
    mode = pose["paws"]
    if mode == "none":
        return
    paw = QColor(coat.chest or coat.light) if coat.chest or coat.points else QColor(coat.base).lighter(108)
    p.setPen(QPen(INK, 1.3))
    p.setBrush(paw)
    if mode == "type":
        for side, lift in ((-1, pose["paw_l"]), (1, pose["paw_r"])):
            p.drawEllipse(QPointF(32 + 7 * side, 50 + lift), 4.2, 3.2)
    elif mode == "rest":
        for side in (-1, 1):
            p.drawEllipse(QPointF(32 + 7 * side, 52), 4.4, 3.0)
    elif mode == "pillow":
        p.drawEllipse(QPointF(26, 50), 6, 3.2)
        p.drawEllipse(QPointF(38, 50), 6, 3.2)


@lru_cache(maxsize=None)
def sheet(coat_index: int) -> tuple[QPixmap, QPixmap]:
    """(body sheet, paws sheet) for one coat; ANIMS rows x FRAMES columns of FRAME*SCALE pixels."""
    coat = COATS[coat_index % len(COATS)]
    size = FRAME * SCALE
    sheets = []
    for layer in (draw_body_layer, draw_paws_layer):
        pm = QPixmap(size * FRAMES, size * len(ANIMS))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        for row, anim in enumerate(ANIMS):
            for f in range(FRAMES):
                p.save()
                p.translate(f * size, row * size)
                p.scale(SCALE, SCALE)
                layer(p, coat, _pose(anim, f))
                p.restore()
        p.end()
        sheets.append(pm)
    return sheets[0], sheets[1]


def frame_rect(anim: str, frame: int) -> QRectF:
    size = FRAME * SCALE
    return QRectF((frame % FRAMES) * size, ANIMS.index(anim) * size, size, size)


def frame_at(anim: str, t: float, phase: float = 0.0) -> int:
    return int((t + phase) * FPS[anim]) % FRAMES


def draw_preview(p: QPainter, coat_index: int, anim: str, frame: int, target: QRectF) -> None:
    body, paws = sheet(coat_index)
    src = frame_rect(anim, frame)
    p.drawPixmap(target, body, src)
    p.drawPixmap(target, paws, src)



"""Pixel-art sprites for the Cat Workshop workers, generated in code.

Each worker cat has its own coat. Every animation frame is drawn once from vector shapes, rasterised to a
small pixel grid with a dark outline (``frame``), cached, and then played frame by frame like a classic
2D sprite animation. Front-view frames have two layers (body behind the desk, paws on top of it);
side-view frames (walk, eat) are mirrored for walking left.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from ui import pixel
from ui.mascot import fluffy, soft_triangle

FRAME = 64            # design units of one frame (drawing coordinates)
FPS = {"idle": 4, "work": 9, "sleep": 2.5, "happy": 8, "sad": 3, "sip": 3, "walk": 8, "eat": 4, "loaf": 2}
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
    Coat("Ginger", "#e0662a", "#a8441a", "#ffe0c2", "#7cc4ff", stripes=True),
    Coat("Tofu", "#efe9dc", "#c9bfa9", "#ffffff", "#f7a813",
         patches=((0, -10, 9, 5, "#7d8aa0"),)),
    Coat("Cocoa", "#5a3a26", "#3a2416", "#c9a27a", "#ffd23d"),
    Coat("Luna", "#3a3f58", "#22263a", "#9aa3c7", "#5fb8ff", chest="#e7e9f3"),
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
    elif anim == "sip":
        pose.update(breath=(0, 0.6, 1, 0.6)[f], tail=8 * wave, paws="cup", eyes="blink" if f == 2 else "open",
                    head_dy=(0, 0, 0.8, 0.8)[f], mouth="smile")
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
    elif mode == "cup":
        p.setBrush(QColor("#fffdf4"))
        p.drawRect(QRectF(27, 41, 10, 10))
        p.setBrush(QColor("#6b3e1f"))
        p.drawRect(QRectF(28, 41, 8, 2))
        p.setBrush(paw)
        for side in (-1, 1):
            p.drawEllipse(QPointF(32 + 6.5 * side, 47), 3.8, 3.2)
    elif mode == "pillow":
        p.drawEllipse(QPointF(26, 50), 6, 3.2)
        p.drawEllipse(QPointF(38, 50), 6, 3.2)


def draw_side_cat(p: QPainter, coat: Coat, anim: str, f: int) -> None:
    """Side view facing right (walk / eat). Flipped copies are made for walking left."""
    step = (0, 1, 0, -1)[f % 4]
    eat = anim == "eat"
    bob = 0.0 if eat else (0.0, -1.0, 0.0, -1.0)[f % 4]
    p.save()
    p.translate(0, bob)
    # tail
    tail = QPainterPath(QPointF(16, 42))
    sway = 4 * math.sin(f * math.pi / 2)
    tail.cubicTo(QPointF(6, 40), QPointF(4 + sway, 30), QPointF(8 + sway, 20))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(INK, 7, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    p.setPen(QPen(QColor(coat.points or coat.base), 4.6, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    # legs (far pair darker, near pair lighter)
    legs = ((22, -step), (40, step), (26, step), (44, -step)) if not eat else ((22, 0), (40, 0), (26, 0), (44, 0))
    for k, (x, s) in enumerate(legs):
        far = k < 2
        p.setPen(QPen(INK, 1.4))
        p.setBrush(QColor(coat.dark if far else (coat.points or coat.base)))
        p.drawRect(QRectF(x + 2.2 * s, 46, 5, 13))
        p.setBrush(QColor(coat.chest or coat.light))
        p.drawRect(QRectF(x + 2.2 * s - 0.5, 56, 6, 3.5))
    # body
    p.setPen(QPen(INK, 1.6))
    p.setBrush(_grad(coat.base, coat.dark, 32, 56))
    p.drawPath(fluffy(32, 44, 18, 10, 14, 1.05))
    if coat.stripes:
        p.setPen(QPen(QColor(coat.dark), 2, Qt.SolidLine, Qt.RoundCap))
        for x in (24, 30, 36):
            p.drawLine(QPointF(x, 35), QPointF(x - 1, 40))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(coat.chest or coat.light))
    p.drawEllipse(QPointF(42, 48), 6, 4)
    # head
    hx, hy = (50, 44) if eat else (50, 31)
    for dx, tip in ((-6, (-8, -14)), (4, (4, -15))):
        a = QPointF(hx + dx - 3, hy - 6)
        b = QPointF(hx + dx + 5, hy - 7)
        t = QPointF(hx + dx + tip[0] * 0.3 + 2, hy + tip[1])
        p.setPen(QPen(INK, 1.4))
        p.setBrush(QColor(coat.points or coat.base))
        p.drawPath(soft_triangle(a, t, b))
    p.setPen(QPen(INK, 1.6))
    p.setBrush(QColor(coat.base))
    p.drawPath(fluffy(hx, hy, 11, 10, 12, 1.06))
    if coat.points:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(coat.points))
        p.drawEllipse(QPointF(hx + 5, hy + 3), 6, 5)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(coat.light) if not coat.points else QColor(coat.points))
    p.drawEllipse(QPointF(hx + 7, hy + 4), 4.5, 3.5)
    p.setBrush(QColor(coat.eye))
    p.setPen(QPen(INK, 1))
    if eat:
        p.drawLine(QPointF(hx + 2, hy - 1), QPointF(hx + 7, hy - 1))
    else:
        p.drawEllipse(QPointF(hx + 4, hy - 1), 2.6, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#140a04"))
        p.drawEllipse(QPointF(hx + 5, hy - 1), 1.2, 2.2)
    p.setBrush(QColor("#ee8686"))
    p.drawEllipse(QPointF(hx + 10.5, hy + 2), 1.6, 1.3)
    p.restore()
    if eat:  # bowl in front of the face
        p.setPen(QPen(INK, 1.4))
        p.setBrush(QColor("#c5282c"))
        p.drawRect(QRectF(50, 54, 14, 6))
        p.setBrush(QColor("#b06b34"))
        p.drawRect(QRectF(52, 52, 10, 2.5))


def draw_loaf(p: QPainter, coat: Coat, f: int) -> None:
    """Curled-up nap (front view), for sofas, cat-tree platforms and rugs."""
    breath = (0, 0.6, 1, 0.6)[f % 4]
    p.setPen(QPen(INK, 1.6))
    p.setBrush(_grad(coat.base, coat.dark, 36, 62))
    p.drawPath(fluffy(32, 50, 20 + breath * 0.5, 11 + breath * 0.6, 16, 1.05))
    tail = QPainterPath(QPointF(50, 54))
    tail.quadTo(QPointF(40, 64), QPointF(20, 59))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(INK, 6.5, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    p.setPen(QPen(QColor(coat.points or coat.base), 4.2, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(tail)
    pose = _pose("sleep", f)
    pose["head_dy"] = 18
    p.save()
    p.translate(0, 0)
    _head(p, coat, pose)
    p.restore()


# ---------------------------------------------------------------------- pixel frames
FRAME_ART = 28                      # sprite frame size in art pixels (workshop pixel grid)
SIDE = ("walk", "eat")
COUNTS = {"idle": 4, "work": 4, "sleep": 4, "happy": 4, "sad": 4, "sip": 4, "walk": 4, "eat": 2, "loaf": 4}
ANIMS = tuple(COUNTS)


def _draw(p: QPainter, coat: Coat, anim: str, k: int, layer: str) -> None:
    if anim in SIDE:
        if layer == "body":
            draw_side_cat(p, coat, anim, k)
    elif anim == "loaf":
        if layer == "body":
            draw_loaf(p, coat, k)
    else:
        pose = _pose(anim, k % 4)
        (draw_body_layer if layer == "body" else draw_paws_layer)(p, coat, pose)


@lru_cache(maxsize=4096)
def frame(coat_index: int, anim: str, k: int, layer: str = "body", flip: bool = False, art: int = FRAME_ART):
    """One pixel-art frame (QImage, ``art`` x ``art``), outlined, optionally mirrored."""
    coat = COATS[coat_index % len(COATS)]
    k %= COUNTS[anim]

    def paint(p: QPainter) -> None:
        p.scale(art / FRAME, art / FRAME)
        _draw(p, coat, anim, k, layer)

    img = pixel.render(art, art, paint, levels=8, edge="#2b1608")
    return img.mirrored(True, False) if flip else img


def frame_at(anim: str, t: float, phase: float = 0.0) -> int:
    return int((t + phase) * FPS.get(anim, 4)) % COUNTS[anim]


def draw_preview(p: QPainter, coat_index: int, anim: str, k: int, target: QRectF) -> None:
    """Large pixel preview (e.g. the worker portrait): both layers, enlarged without smoothing."""
    art = 32
    pixel.blit(p, frame(coat_index, anim, k, "body", False, art), target)
    if anim not in SIDE and anim != "loaf":
        pixel.blit(p, frame(coat_index, anim, k, "paws", False, art), target)

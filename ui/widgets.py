"""Small reusable widgets."""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QScrollArea,
                             QSizePolicy, QTableWidgetItem, QVBoxLayout, QWidget)

from ui import icons, pixel, theme


# ---------------------------------------------------------------------- theme helpers
def _alive(obj) -> bool:
    try:
        obj.objectName()
        return True
    except RuntimeError:
        return False


def on_theme(widget: QWidget, callback) -> None:
    """Call ``callback()`` whenever light/dark mode changes, for as long as ``widget`` exists."""
    def handler(_mode: str) -> None:
        if _alive(widget):
            callback()
    theme.notifier.changed.connect(handler)


def refresh_icon(btn: QAbstractButton) -> None:
    name = getattr(btn, "_icon_name", "")
    if not name:
        return
    kind = btn.objectName()
    color = "#000000" if kind == "primary" else theme.YELLOW if kind == "danger" else theme.BTN_TEXT
    btn.setIcon(icons.icon(name, color, size=18))


def set_icon(btn: QAbstractButton, name: str, size: int = 18) -> QAbstractButton:
    """Give a button a drawn icon whose colour follows the button style and the light/dark mode."""
    btn._icon_name = name
    btn.setIconSize(QSize(size, size))
    refresh_icon(btn)
    on_theme(btn, lambda: refresh_icon(btn))
    return btn


def set_kind(btn: QAbstractButton, kind: str) -> None:
    """Switch a button between '' / primary / danger and repolish it (and its icon)."""
    if btn.objectName() != kind:
        btn.setObjectName(kind)
        btn.style().unpolish(btn)
        btn.style().polish(btn)
        refresh_icon(btn)


# ---------------------------------------------------------------------- basic building blocks
def card(layout_cls=QVBoxLayout, margins: int = 16, spacing: int = 10, name: str = "card") -> tuple[QFrame, object]:
    frame = QFrame()
    frame.setObjectName(name)
    layout = layout_cls(frame)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(spacing)
    return frame, layout


def label(text: str = "", name: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def chip(text: str) -> QLabel:
    return label(text, "chip")


def icon_label(name: str, tone: str = "ACCENT", size: int = 20) -> QLabel:
    """Small icon that follows the theme colour ``tone``."""
    lbl = QLabel()
    lbl.setFixedSize(size + 4, size + 4)
    lbl.setAlignment(Qt.AlignCenter)

    def paint() -> None:
        lbl.setPixmap(icons.pixmap(name, getattr(theme, tone, tone), size))
    paint()
    on_theme(lbl, paint)
    return lbl


def section_title(text: str, icon_name: str = "") -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    if icon_name:
        row.addWidget(icon_label(icon_name, "ACCENT", 18))
    row.addWidget(label(text, "sectionTitle"))
    row.addStretch(1)
    return row


def colored(text: str, color: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setForeground(QColor(color))
    font = item.font()
    font.setBold(True)
    item.setFont(font)
    return item


def cell(text: str, tooltip: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    if tooltip and text:
        item.setToolTip(text)
    return item


class Page(QWidget):
    """Scrollable page with a title, a subtitle and a body layout."""

    def __init__(self, title: str, subtitle: str = "", scroll: bool = True) -> None:
        super().__init__()
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        host = QWidget()
        host.setObjectName("page")
        self.body = QVBoxLayout(host)
        self.body.setContentsMargins(28, 24, 28, 24)
        self.body.setSpacing(16)
        header = QVBoxLayout()
        header.setSpacing(2)
        header.addWidget(label(title, "pageTitle"))
        if subtitle:
            header.addWidget(label(subtitle, "pageSubtitle", wrap=True))
        self.body.addLayout(header)
        if scroll:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setWidget(host)
            outer.addWidget(area)
        else:
            outer.addWidget(host)


def drop_shadow(widget: QWidget, blur: int = 0, offset: int = 6, alpha: int = 200) -> None:
    """Hard pixel shadow (no blur) offset down and to the right."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(0)
    effect.setOffset(offset, offset)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class StatCard(QFrame):
    """Number tile. ``tone`` is a theme colour name (GREEN, RED, ...) so it follows light/dark mode."""

    def __init__(self, caption: str, tone: str = "TEXT", icon_name: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        self.tone, self.icon_name = tone, icon_name
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        self.badge = QLabel()
        self.badge.setFixedSize(40, 40)
        self.badge.setAlignment(Qt.AlignCenter)
        if icon_name:
            layout.addWidget(self.badge, 0, Qt.AlignVCenter)
        else:
            self.badge.hide()
        text = QVBoxLayout()
        text.setSpacing(0)
        self.value = label("0", "statValue")
        text.addWidget(self.value)
        text.addWidget(label(caption, "statLabel", wrap=True))
        layout.addLayout(text, 1)
        self._restyle()
        on_theme(self, self._restyle)

    def _restyle(self) -> None:
        color = getattr(theme, self.tone, theme.TEXT)
        self.value.setStyleSheet(f"color: {color};")
        if self.icon_name:
            tint = QColor(color)
            rgb = f"{tint.red()},{tint.green()},{tint.blue()}"
            self.badge.setStyleSheet(f"background: rgba({rgb},40); border: 2px solid {color};")
            self.badge.setPixmap(icons.pixmap(self.icon_name, color, 24))

    def set(self, value) -> None:
        self.value.setText(str(value))


class ScoreRing(QWidget):
    """Instrument-style gauge for a 0-100 score: black bezel, dial face, coloured arc."""

    def __init__(self, size: int = 150) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.score = None
        self.caption = ""
        on_theme(self, self.update)

    def set(self, score, caption: str = "") -> None:
        self.score, self.caption = score, caption
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        w = self.width()
        px = 3 if w >= 120 else 2
        art = w // px
        img = ring_image(art, self.score, theme.MODE)
        p = QPainter(self)
        pixel.blit(p, img, QRectF((w - art * px) / 2, (w - art * px) / 2, art * px, art * px))
        p.setPen(QColor(theme.TEXT))
        p.setFont(pixel.font(max(16, w // 4), bold=True))
        text = "–" if self.score is None else f"{self.score:.0f}"
        inner = QRectF(0, 0, w, w)
        p.drawText(inner.adjusted(0, -10 if self.caption else 0, 0, 0), Qt.AlignCenter, text)
        if self.caption:
            p.setPen(QColor(theme.MUTED))
            p.setFont(pixel.font(max(10, w // 12)))
            p.drawText(inner.adjusted(0, w // 4, 0, 0), Qt.AlignCenter, self.caption)
        p.end()


def ring_image(art: int, score, _mode: str, parts=None):
    """Pixel gauge: black bezel, dial face, segmented track and a coloured arc (or donut ``parts``)."""
    def paint(p: QPainter) -> None:
        r = QRectF(0.5, 0.5, art - 1, art - 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawEllipse(r)
        rim = max(2.0, art / 16)
        face = r.adjusted(rim, rim, -rim, -rim)
        p.setBrush(QColor(theme.DIAL_TOP))
        p.drawEllipse(face)
        thick = max(3.0, art / 8)
        arc = face.adjusted(thick / 2 + 1.5, thick / 2 + 1.5, -thick / 2 - 1.5, -thick / 2 - 1.5)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.DIAL_TRACK), thick, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(arc, 0, 360 * 16)
        if parts:
            total = sum(c for _, c, _ in parts)
            start = 90 * 16
            for _, count, color in parts:
                if count and total:
                    span = -max(16, int(360 * 16 * count / total))
                    p.setPen(QPen(QColor(getattr(theme, color, color)), thick, Qt.SolidLine, Qt.FlatCap))
                    p.drawArc(arc, start, span)
                    start += span
        elif score is not None:
            p.setPen(QPen(QColor(theme.score_color(score)), thick, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(arc, 90 * 16, int(-360 * 16 * max(0.0, min(100.0, score)) / 100))
        # notches every 10%
        p.setPen(QPen(QColor(theme.DIAL_TOP), 1))
        import math
        c = arc.center()
        for k in range(10):
            a = math.radians(90 - 36 * k)
            r1, r2 = arc.width() / 2 - thick / 2, arc.width() / 2 + thick / 2
            p.drawLine(QPointF(c.x() + r1 * math.cos(a), c.y() - r1 * math.sin(a)),
                       QPointF(c.x() + r2 * math.cos(a), c.y() - r2 * math.sin(a)))
    return pixel.render(art, art, paint, levels=256)


def banner(text: str, warn: bool = False, icon_name: str = "") -> QFrame:
    frame = QFrame()
    frame.setObjectName("warnBanner" if warn else "banner")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.setSpacing(10)
    name = icon_name or ("alert" if warn else "info")
    layout.addWidget(icon_label(name, "YELLOW" if warn else "ACCENT", 18), 0, Qt.AlignTop)
    layout.addWidget(label(text, wrap=True), 1)
    return frame


# ---------------------------------------------------------------------- charts
def _color(name: str) -> QColor:
    return QColor(getattr(theme, name, name))


class SeverityBars(QWidget):
    """One bar per row in an inset groove with a glossy coloured fill."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, int, str]] = []
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        on_theme(self, self.update)

    def set(self, rows: list[tuple[str, int, str]]) -> None:
        """rows: (label, count, theme colour name or #hex)."""
        self.rows = rows
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.rows:
            return
        p = QPainter(self)
        n = len(self.rows)
        row_h = min(34.0, self.height() / n)
        top = (self.height() - row_h * n) / 2
        peak = max(1, max(c for _, c, _ in self.rows))
        name_w, num_w = 82, 38
        for i, (name, count, color) in enumerate(self.rows):
            col = _color(color)
            y = top + i * row_h
            mid = y + row_h / 2
            p.setFont(pixel.font(15))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(0, y, name_w, row_h), Qt.AlignVCenter | Qt.AlignLeft, name)
            bar = QRectF(name_w, mid - 9, self.width() - name_w - num_w - 8, 18)
            pixel.blocks(p, bar, count / peak if count else 0, col, theme.TRACK, block=9, gap=2)
            p.setFont(pixel.font(17, bold=True))
            p.setPen(col if count else QColor(theme.MUTED))
            p.drawText(QRectF(self.width() - num_w, y, num_w, row_h), Qt.AlignVCenter | Qt.AlignRight, str(count))
        p.end()


class Donut(QWidget):
    """Ring chart with the total in the middle and a legend beside it."""

    def __init__(self, size: int = 128, unit: str = "checks") -> None:
        super().__init__()
        self.ring, self.unit = size, unit
        self.parts: list[tuple[str, int, str]] = []
        self.setMinimumSize(size + 160, size + 4)
        on_theme(self, self.update)

    def set(self, parts: list[tuple[str, int, str]]) -> None:
        self.parts = parts
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        d = min(self.ring, self.height() - 4)
        px = 3
        art = int(d // px)
        rect = QRectF(2, (self.height() - art * px) / 2, art * px, art * px)
        pixel.blit(p, ring_image(art, None, theme.MODE, self.parts), rect)
        total = sum(c for _, c, _ in self.parts)
        p.setPen(QColor(theme.TEXT))
        p.setFont(pixel.font(max(18, int(d / 5)), bold=True))
        p.drawText(rect.adjusted(0, -10, 0, -10), Qt.AlignCenter, str(total))
        p.setPen(QColor(theme.MUTED))
        p.setFont(pixel.font(12))
        p.drawText(rect.adjusted(0, d * 0.26, 0, 0), Qt.AlignCenter, self.unit)
        x = rect.right() + 18
        line = 22
        y = (self.height() - line * len(self.parts)) / 2
        p.setFont(pixel.font(15))
        for name, count, color in self.parts:
            p.setPen(QPen(QColor("#000000"), 2))
            p.setBrush(_color(color))
            p.drawRect(QRectF(x, y + 5, 11, 11))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(x + 18, y, 200, line), Qt.AlignVCenter, name)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x + 18, y, self.width() - x - 20, line), Qt.AlignVCenter | Qt.AlignRight, str(count))
            y += line
        p.end()


def paint_meter(p: QPainter, r: QRectF, score) -> None:
    """Segmented pixel bar coloured by score."""
    color = theme.score_color(score) if score is not None else theme.GREY
    pixel.blocks(p, r, (score or 0) / 100 if score is not None else 0, color, theme.TRACK,
                 block=max(4.0, r.height() - 2), gap=2)


class Meter(QWidget):
    def __init__(self, height: int = 10) -> None:
        super().__init__()
        self.score = None
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        on_theme(self, self.update)

    def set(self, score) -> None:
        self.score = score
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        paint_meter(p, QRectF(0, 0, self.width(), self.height()), self.score)
        p.end()


def pill_path(rect: QRectF) -> QPainterPath:
    """Tag shape with stepped pixel corners."""
    return pixel.notched(rect, 2)

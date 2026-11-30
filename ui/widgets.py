"""Small reusable widgets."""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt5.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QScrollArea,
                             QSizePolicy, QTableWidgetItem, QVBoxLayout, QWidget)

from ui import icons, theme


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


def drop_shadow(widget: QWidget, blur: int = 18, offset: int = 4, alpha: int = 70) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, offset)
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
        drop_shadow(self, 14, 3, 55)
        self._restyle()
        on_theme(self, self._restyle)

    def _restyle(self) -> None:
        color = getattr(theme, self.tone, theme.TEXT)
        self.value.setStyleSheet(f"color: {color};")
        if self.icon_name:
            tint = QColor(color)
            rgb = f"{tint.red()},{tint.green()},{tint.blue()}"
            self.badge.setStyleSheet(f"background: rgba({rgb},38); border: 1px solid rgba({rgb},110); border-radius: 20px;")
            self.badge.setPixmap(icons.pixmap(self.icon_name, color, 22))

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
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        outer = QRectF(2, 2, w - 4, w - 4)
        bezel = QLinearGradient(0, 0, 0, w)
        bezel.setColorAt(0, QColor("#6a6a6a"))
        bezel.setColorAt(0.5, QColor("#1c1c1c"))
        bezel.setColorAt(1, QColor("#000000"))
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(bezel)
        p.drawEllipse(outer)
        rim = max(6, w // 22)
        face_rect = outer.adjusted(rim, rim, -rim, -rim)
        face = QRadialGradient(QPointF(w / 2, w * 0.38), w * 0.62)
        face.setColorAt(0, QColor(theme.DIAL_TOP))
        face.setColorAt(1, QColor(theme.DIAL_BOTTOM))
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(face)
        p.drawEllipse(face_rect)
        thickness = max(8, w // 13)
        inset = thickness / 2 + 5
        arc = face_rect.adjusted(inset, inset, -inset, -inset)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.DIAL_TRACK), thickness, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(arc, 0, 360 * 16)
        if self.score is not None:
            p.setPen(QPen(QColor(theme.score_color(self.score)), thickness, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc, 90 * 16, int(-360 * 16 * max(0.0, min(100.0, self.score)) / 100))
        p.setPen(QColor(theme.TEXT))
        font = QFont("Segoe UI", max(12, w // 6))
        font.setBold(True)
        p.setFont(font)
        text = "–" if self.score is None else f"{self.score:.0f}"
        p.drawText(arc.adjusted(0, -8 if self.caption else 0, 0, 0), Qt.AlignCenter, text)
        if self.caption:
            p.setPen(QColor(theme.MUTED))
            p.setFont(QFont("Segoe UI", max(7, w // 17)))
            p.drawText(arc.adjusted(0, w // 4, 0, 0), Qt.AlignCenter, self.caption)
        p.end()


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
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.rows)
        row_h = min(32.0, self.height() / n)
        top = (self.height() - row_h * n) / 2
        peak = max(1, max(c for _, c, _ in self.rows))
        name_w, num_w = 76, 34
        font = QFont("Segoe UI", 9)
        bold = QFont("Segoe UI", 10)
        bold.setBold(True)
        for i, (name, count, color) in enumerate(self.rows):
            col = _color(color)
            y = top + i * row_h
            mid = y + row_h / 2
            p.setFont(font)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(0, y, name_w, row_h), Qt.AlignVCenter | Qt.AlignLeft, name)
            groove = QRectF(name_w, mid - 7, self.width() - name_w - num_w - 6, 14)
            g = QLinearGradient(0, groove.top(), 0, groove.bottom())
            g.setColorAt(0, QColor(0, 0, 0, 110 if theme.is_dark() else 45))
            g.setColorAt(1, QColor(255, 255, 255, 12 if theme.is_dark() else 140))
            p.setPen(QPen(QColor(0, 0, 0, 70), 1))
            p.setBrush(g)
            p.drawRoundedRect(groove, 7, 7)
            if count:
                fill = QRectF(groove.left() + 1, groove.top() + 1,
                              max(12.0, (groove.width() - 2) * count / peak), groove.height() - 2)
                fg = QLinearGradient(0, fill.top(), 0, fill.bottom())
                fg.setColorAt(0, col.lighter(140))
                fg.setColorAt(0.5, col)
                fg.setColorAt(1, col.darker(130))
                p.setPen(Qt.NoPen)
                p.setBrush(fg)
                p.drawRoundedRect(fill, 6, 6)
                p.setBrush(QColor(255, 255, 255, 70))
                p.drawRoundedRect(QRectF(fill.left() + 3, fill.top() + 1.5, max(0.0, fill.width() - 6), 3.5), 2, 2)
            p.setFont(bold)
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
        p.setRenderHint(QPainter.Antialiasing)
        d = min(self.ring, self.height() - 4)
        rect = QRectF(2, (self.height() - d) / 2, d, d)
        thick = d * 0.17
        arc = rect.adjusted(thick / 2, thick / 2, -thick / 2, -thick / 2)
        p.setPen(QPen(QColor(theme.DIAL_TRACK), thick))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(arc)
        total = sum(c for _, c, _ in self.parts)
        start = 90 * 16
        for _, count, color in self.parts:
            if not count or not total:
                continue
            span = -max(16, int(360 * 16 * count / total))
            p.setPen(QPen(_color(color), thick, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(arc, start, span)
            start += span
        p.setPen(QColor(theme.TEXT))
        f = QFont("Segoe UI", max(10, int(d / 7)))
        f.setBold(True)
        p.setFont(f)
        p.drawText(arc.adjusted(0, -10, 0, -10), Qt.AlignCenter, str(total))
        p.setPen(QColor(theme.MUTED))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(arc.adjusted(0, d * 0.24, 0, 0), Qt.AlignCenter, self.unit)
        x = rect.right() + 18
        line = 20
        y = (self.height() - line * len(self.parts)) / 2
        p.setFont(QFont("Segoe UI", 9))
        for name, count, color in self.parts:
            p.setPen(Qt.NoPen)
            p.setBrush(_color(color))
            p.drawRoundedRect(QRectF(x, y + 5, 10, 10), 3, 3)
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(x + 16, y, 200, line), Qt.AlignVCenter, name)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x + 16, y, self.width() - x - 18, line), Qt.AlignVCenter | Qt.AlignRight, str(count))
            y += line
        p.end()


def paint_meter(p: QPainter, r: QRectF, score) -> None:
    """Inset groove with a glossy fill coloured by score."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    rad = r.height() / 2
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0, QColor(0, 0, 0, 120 if theme.is_dark() else 50))
    g.setColorAt(1, QColor(255, 255, 255, 12 if theme.is_dark() else 140))
    p.setPen(QPen(QColor(0, 0, 0, 60), 1))
    p.setBrush(g)
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
    if score is not None:
        col = QColor(theme.score_color(score))
        w = max(r.height() - 2, (r.width() - 2) * max(0.0, min(100.0, score)) / 100)
        fill = QRectF(r.left() + 1, r.top() + 1, w, r.height() - 2)
        fg = QLinearGradient(0, fill.top(), 0, fill.bottom())
        fg.setColorAt(0, col.lighter(135))
        fg.setColorAt(1, col.darker(120))
        p.setPen(Qt.NoPen)
        p.setBrush(fg)
        p.drawRoundedRect(fill, max(0.0, rad - 1), max(0.0, rad - 1))
    p.restore()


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
    path = QPainterPath()
    path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    return path

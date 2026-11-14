"""Small reusable widgets."""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PyQt5.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QScrollArea, QTableWidgetItem,
                             QVBoxLayout, QWidget)

from ui import theme


def card(layout_cls=QVBoxLayout, margins: int = 16, spacing: int = 10) -> tuple[QFrame, object]:
    frame = QFrame()
    frame.setObjectName("card")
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


class StatCard(QFrame):
    def __init__(self, caption: str, color: str = theme.TEXT) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(2)
        self.value = label("0", "statValue")
        self.value.setStyleSheet(f"color: {color};")
        layout.addWidget(self.value)
        layout.addWidget(label(caption, "statLabel"))
        drop_shadow(self, 14, 3, 55)

    def set(self, value) -> None:
        self.value.setText(str(value))


def drop_shadow(widget: QWidget, blur: int = 18, offset: int = 4, alpha: int = 70) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, offset)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class ScoreRing(QWidget):
    """Instrument-style gauge for a 0-100 score: black bezel, white dial, coloured arc."""

    def __init__(self, size: int = 150) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.score = None
        self.caption = ""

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
        face.setColorAt(0, QColor("#ffffff"))
        face.setColorAt(1, QColor("#e9e5d8"))
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(face)
        p.drawEllipse(face_rect)
        thickness = max(8, w // 13)
        inset = thickness / 2 + 5
        arc = face_rect.adjusted(inset, inset, -inset, -inset)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#cfcabb"), thickness, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(arc, 0, 360 * 16)
        if self.score is not None:
            p.setPen(QPen(QColor(theme.score_color(self.score)), thickness, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc, 90 * 16, int(-360 * 16 * max(0.0, min(100.0, self.score)) / 100))
        p.setPen(QColor("#111111"))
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


class CatSprite(QLabel):
    """Cooper: loops the frames of a horizontal sprite strip forever."""

    def __init__(self, strip_path: str, frames: int = 8, interval_ms: int = 150) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        sheet = QPixmap(strip_path)
        self.frames = []
        if not sheet.isNull():
            width = sheet.width() // frames
            self.frames = [sheet.copy(i * width, 0, width, sheet.height()) for i in range(frames)]
            self.setMinimumHeight(sheet.height())
        self.index = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._advance)
        if self.frames:
            self.setPixmap(self.frames[0])
            self.timer.start(interval_ms)

    def _advance(self) -> None:
        self.index = (self.index + 1) % len(self.frames)
        self.setPixmap(self.frames[self.index])

    def set_speed(self, interval_ms: int) -> None:
        if self.frames:
            self.timer.setInterval(interval_ms)


def banner(text: str, warn: bool = False) -> QFrame:
    frame = QFrame()
    frame.setObjectName("warnBanner" if warn else "banner")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.addWidget(label(text, wrap=True))
    return frame

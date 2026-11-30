"""G. Testing Flow - an animated map of how COOPER QA tests a backend.

The project travels through intake, the isolated workspace, scanning and the framework adapter into the
orchestrator (the black spine). The orchestrator dispatches every testing module, collects their results
and hands them to scoring, the results dashboard, the report and cleanup. During a real run the module
nodes light up live; "Play demo" animates the same flow without running anything.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Optional

from PyQt5.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from core.models import Status
from engines import all_engines
from ui import icons, pixel, theme
from ui.widgets import Page, card, chip, icon_label, label, on_theme, set_icon

W = 1000.0
NODE_H = 72.0
GAP = 18.0
SPINE_X, SPINE_W = 430.0, 140.0

PLATFORM = {
    "project": ("Your project", "folder", "Folder, ZIP or Git",
                "The folder, ZIP archive or Git repository you choose. COOPER QA never modifies the original."),
    "workspace": ("Isolated workspace", "archive", "Temporary copy",
                  "The project is copied into a temporary folder. Untrusted code only ever runs inside Docker containers "
                  "with no network, no extra privileges and CPU, memory and time limits."),
    "scanner": ("Scanner & detector", "search", "Files, deps, endpoints",
                "Indexes files, languages, dependencies, endpoints and existing tests, then scores every framework "
                "adapter to recognise the stack."),
    "adapter": ("Framework adapter", "plug", "Spring, FastAPI, Django...",
                "Translates the project into one common model (routes, layers, configuration, test commands) so every "
                "module works the same way for Spring Boot, FastAPI, Django, ASP.NET Core, Laravel, Express and NestJS."),
    "orchestrator": ("Test orchestrator", "flow", "Runs the modules",
                     "Runs the selected modules one after another, shares what earlier modules discovered with later "
                     "ones, reports progress and stops everything safely when you cancel."),
    "scoring": ("Normalise & score", "gauge", "Statuses and scores",
                "Turns every module's output into Passed / Failed / Warning / Not tested / Inconclusive, removes "
                "duplicate findings and computes severity-weighted scores per category."),
    "results": ("Results dashboard", "chart", "Kept in memory",
                "Scores, findings, failed checks and suggested fixes. Held in memory only, never written to disk."),
    "report": ("Report", "document", "Export on request",
               "PDF, HTML or JSON, written only when you click Export, to the location you pick."),
    "cleanup": ("Cleanup", "trash", "Nothing left behind",
                "Temporary files, child processes, containers and credentials are wiped after the run and again "
                "when you close the app."),
}
TOP_ROW = ("project", "workspace", "scanner", "adapter")
BOTTOM_ROW = ("scoring", "results", "report", "cleanup")

STATE_TEXT = {"idle": "Ready", "queued": "Queued", "running": "Running", "skipped": "Not selected",
              "notrun": "Not run"}


@dataclass
class Node:
    key: str
    title: str
    icon: str
    subtitle: str
    description: str
    rect: QRectF = field(default_factory=QRectF)
    engine: bool = False
    live: bool = False
    state: str = "idle"           # idle | queued | running | done | skipped | notrun
    status: Optional[Status] = None
    score: Optional[float] = None
    summary: str = ""
    started: float = -10.0
    finished: float = -10.0


def _status_tone(status: Optional[Status]) -> str:
    return {Status.PASSED: "GREEN", Status.FAILED: "RED", Status.WARNING: "AMBER",
            Status.INCONCLUSIVE: "VIOLET", Status.NOT_TESTED: "GREY"}.get(status, "GREY")


class FlowCanvas(QWidget):
    def __init__(self, page: "FlowGraphPage") -> None:
        super().__init__()
        self.page = page
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.nodes: dict[str, Node] = {}
        self.hover: Optional[str] = None
        self.selected = "orchestrator"
        self.running = False
        self.pulses: list[tuple[str, float, bool]] = []   # (engine key, start time, inbound)
        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)
        on_theme(self, self.update)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        for key, (title, icon, sub, desc) in PLATFORM.items():
            self.nodes[key] = Node(key, title, icon, sub, desc)
        engines = all_engines()
        ordered = [e for e in engines if not e.needs_target] + [e for e in engines if e.needs_target]
        for e in ordered:
            self.nodes[e.id] = Node(e.id, e.name, icons.ENGINE_ICONS.get(e.id, "cog"), e.category, e.description,
                                    engine=True, live=e.needs_target)
        self.engine_keys = [e.id for e in ordered]
        half = math.ceil(len(ordered) / 2)
        self.left, self.right = self.engine_keys[:half], self.engine_keys[half:]
        top_w = (W - 3 * 40) / 4
        for i, key in enumerate(TOP_ROW):
            self.nodes[key].rect = QRectF(i * (top_w + 40), 20, top_w, NODE_H)
        self.mid_top = 20 + NODE_H + 70
        rows = max(len(self.left), len(self.right))
        for side, keys in ((0, self.left), (1, self.right)):
            for i, key in enumerate(keys):
                x = 0 if side == 0 else SPINE_X + SPINE_W + 70
                self.nodes[key].rect = QRectF(x, self.mid_top + i * (NODE_H + GAP), SPINE_X - 70, NODE_H)
        self.mid_bottom = self.mid_top + rows * (NODE_H + GAP) - GAP + 24
        self.nodes["orchestrator"].rect = QRectF(SPINE_X, self.mid_top - 10, SPINE_W, self.mid_bottom - self.mid_top + 20)
        bottom_y = self.mid_bottom + 80
        for i, key in enumerate(BOTTOM_ROW):
            self.nodes[key].rect = QRectF(i * (top_w + 40), bottom_y, top_w, NODE_H)
        self.H = bottom_y + NODE_H + 24
        live = [self.nodes[k].rect for k in self.right if self.nodes[k].live]
        self.live_zone = None
        if live:
            r = live[0]
            for other in live[1:]:
                r = r.united(other)
            self.live_zone = r.adjusted(-12, -8, 12, 30)

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return int(self.H * min(w, W * 1.1) / W) + 4

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def resizeEvent(self, _e) -> None:  # noqa: N802
        self.setMinimumHeight(self.heightForWidth(self.width()))

    def _transform(self) -> tuple[float, float]:
        s = min(self.width() / W, 1.1)
        return s, (self.width() - W * s) / 2

    def _now(self) -> float:
        return self.clock.elapsed() / 1000.0

    def _tick(self) -> None:
        if self.isVisible():
            self.update()

    # ------------------------------------------------------------------ edges
    def _edges(self) -> list[tuple[str, str, QPainterPath]]:
        n = self.nodes
        edges = []
        for a, b in zip(TOP_ROW, TOP_ROW[1:]):
            ra, rb = n[a].rect, n[b].rect
            edges.append((a, b, self._line(QPointF(ra.right(), ra.center().y()), QPointF(rb.left(), rb.center().y()))))
        ad, sp = n["adapter"].rect, n["orchestrator"].rect
        path = QPainterPath(QPointF(ad.center().x(), ad.bottom()))
        mid_y = (ad.bottom() + sp.top()) / 2
        path.lineTo(ad.center().x(), mid_y)
        path.lineTo(sp.center().x(), mid_y)
        path.lineTo(sp.center().x(), sp.top())
        edges.append(("adapter", "orchestrator", path))
        for key in self.left:
            r = n[key].rect
            edges.append(("orchestrator", key, self._line(QPointF(sp.left(), r.center().y()), QPointF(r.right(), r.center().y()))))
        for key in self.right:
            r = n[key].rect
            edges.append(("orchestrator", key, self._line(QPointF(sp.right(), r.center().y()), QPointF(r.left(), r.center().y()))))
        sc = n["scoring"].rect
        path = QPainterPath(QPointF(sp.center().x(), sp.bottom()))
        mid_y = (sp.bottom() + sc.top()) / 2
        path.lineTo(sp.center().x(), mid_y)
        path.lineTo(sc.center().x(), mid_y)
        path.lineTo(sc.center().x(), sc.top())
        edges.append(("orchestrator", "scoring", path))
        for a, b in zip(BOTTOM_ROW, BOTTOM_ROW[1:]):
            ra, rb = n[a].rect, n[b].rect
            edges.append((a, b, self._line(QPointF(ra.right(), ra.center().y()), QPointF(rb.left(), rb.center().y()))))
        return edges

    @staticmethod
    def _line(a: QPointF, b: QPointF) -> QPainterPath:
        path = QPainterPath(a)
        path.lineTo(b)
        return path

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self._now()
        p = QPainter(self)
        s, ox = self._transform()
        p.translate(ox, 0)
        p.scale(s, s)
        self._zones(p)
        for a, b, path in self._edges():
            self._edge(p, a, b, path, t)
        for node in self.nodes.values():
            if node.key == "orchestrator":
                self._spine(p, node, t)
            else:
                self._node(p, node, t)
        p.end()

    def _zones(self, p: QPainter) -> None:
        font = pixel.font(14, bold=True)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 2)
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, self.mid_top - 34, SPINE_X - 70, 18), Qt.AlignLeft | Qt.AlignVCenter, "SOURCE CODE ANALYSIS")
        p.drawText(QRectF(SPINE_X + SPINE_W + 70, self.mid_top - 34, SPINE_X - 70, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   "CONFIGURATION & LIVE CHECKS")
        if self.live_zone:
            p.setPen(QPen(QColor(theme.YELLOW_DEEP), 3, Qt.CustomDashLine, Qt.FlatCap))
            pen = p.pen()
            pen.setDashPattern([2, 2])
            p.setPen(pen)
            tint = QColor(theme.YELLOW)
            tint.setAlpha(26)
            p.setBrush(tint)
            p.drawRect(self.live_zone)
            p.setPen(QColor(theme.ACCENT))
            p.setFont(pixel.font(14, bold=True))
            p.drawText(self.live_zone.adjusted(14, 0, -10, -7), Qt.AlignBottom | Qt.AlignLeft,
                       "NEEDS YOUR RUNNING APPLICATION")

    def _edge(self, p: QPainter, a: str, b: str, path: QPainterPath, t: float) -> None:
        target = self.nodes[b]
        active = target.engine and target.state == "running"
        dim = target.engine and target.state == "skipped"
        base = QColor(theme.BORDER if not theme.is_dark() else "#5a554a")
        if dim:
            base.setAlpha(70)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 120), 8, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPath(path)
        p.setPen(QPen(QColor(theme.YELLOW) if active else base, 4, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPath(path)
        # arrow head at the end
        end = path.pointAtPercent(1.0)
        before = path.pointAtPercent(max(0.0, 1.0 - 6.0 / max(1.0, path.length())))
        ang = math.atan2(end.y() - before.y(), end.x() - before.x())
        head = QPainterPath(end)
        for da in (2.5, -2.5):
            head.lineTo(end.x() - 9 * math.cos(ang + da / 6), end.y() - 9 * math.sin(ang + da / 6))
        head.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.YELLOW_DEEP) if active else base)
        p.drawPath(head)
        if dim:
            return
        length = max(1.0, path.length())
        speed = 160.0 if active else 45.0
        spacing = 70.0 if active else 160.0
        count = max(1, int(length / spacing))
        for i in range(count):
            f = ((t * speed / length) + i / count) % 1.0
            pt = path.pointAtPercent(f)
            self._dot(p, pt, 5.2 if active else 3.6, active)
        for key, start, inbound in self.pulses:
            if key == b and a == "orchestrator":
                f = (t - start) / 0.7
                if 0 <= f <= 1:
                    pt = path.pointAtPercent(1 - f if inbound else f)
                    col = QColor(getattr(theme, _status_tone(target.status))) if inbound else QColor(theme.YELLOW)
                    p.setPen(QPen(QColor("#000"), 2))
                    p.setBrush(col)
                    p.drawRect(QRectF(round(pt.x()) - 7, round(pt.y()) - 7, 14, 14))

    def _dot(self, p: QPainter, pt: QPointF, r: float, active: bool) -> None:
        """Data packet: a small square pixel block."""
        size = round(r * 1.6)
        box = QRectF(round(pt.x() - size / 2), round(pt.y() - size / 2), size, size)
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 201, 31, 90))
            p.drawRect(box.adjusted(-4, -4, 4, 4))
        p.setPen(QPen(QColor("#000000"), 2))
        p.setBrush(QColor(theme.YELLOW))
        p.drawRect(box)
        p.restore()

    def _node(self, p: QPainter, n: Node, t: float) -> None:
        r = n.rect
        hovered, selected = self.hover == n.key, self.selected == n.key
        platform = not n.engine
        dim = n.state == "skipped"
        p.save()
        if dim:
            p.setOpacity(0.42)
        if n.state == "running" and int(t * 4) % 2 == 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 201, 31, 150))
            p.drawPath(pixel.notched(r.adjusted(-6, -6, 6, 6), 4))
        fill = QColor("#141414") if platform else QColor(theme.CARD_TOP)
        border = QColor(theme.YELLOW) if (hovered or selected) else QColor("#000000")
        pixel.panel(p, r, fill, border, QColor(0, 0, 0, 160), step=4, width=3 if (hovered or selected) else 2)
        p.setRenderHint(QPainter.Antialiasing, False)
        if n.engine and n.state == "done":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(getattr(theme, _status_tone(n.status))))
            p.drawRect(QRectF(r.left() + 3, r.top() + 10, 7, r.height() - 20))
        # icon tile
        badge = QRectF(r.left() + 16, r.center().y() - 20, 40, 40)
        pixel.panel(p, badge, theme.YELLOW, "#000000", None, step=3, width=2)
        icons.paint(p, n.icon, badge.adjusted(8, 8, -8, -8), "#111111", px=2)
        text_x = badge.right() + 12
        width = int(r.right() - text_x - 10)
        p.setFont(pixel.font(17, bold=True))
        p.setPen(QColor(theme.YELLOW) if platform else QColor(theme.TEXT))
        p.drawText(QRectF(text_x, r.top() + 10, width, 24), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(n.title, Qt.ElideRight, width))
        p.setFont(pixel.font(14))
        p.setPen(QColor("#c9c1a6") if platform else QColor(theme.MUTED))
        text = n.subtitle
        if n.engine:
            if n.state == "done":
                text = f"{n.status.value if n.status else 'Done'}" + ("" if n.score is None else f" · {n.score:.0f}/100")
                p.setPen(QColor(getattr(theme, _status_tone(n.status))))
            elif n.state in STATE_TEXT and n.state != "idle":
                text = STATE_TEXT[n.state] + ("." * (int(t * 3) % 4) if n.state == "running" else "")
                if n.state == "running":
                    p.setPen(QColor(theme.ACCENT))
        p.drawText(QRectF(text_x, r.top() + 36, width, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(text, Qt.ElideRight, width))
        if n.state == "running":
            c = QPointF(r.right() - 20, r.top() + 16)
            p.setPen(Qt.NoPen)
            for k in range(4):
                on = (int(t * 8) % 4) == k
                p.setBrush(QColor(theme.YELLOW_DEEP) if on else QColor(theme.BORDER))
                dx, dy = ((-4, -4), (2, -4), (2, 2), (-4, 2))[k]
                p.drawRect(QRectF(c.x() + dx, c.y() + dy, 5, 5))
        p.restore()

    def _spine(self, p: QPainter, n: Node, t: float) -> None:
        r = n.rect
        selected = self.selected == n.key or self.hover == n.key
        pixel.panel(p, r, "#101010", theme.YELLOW if selected else "#000000", QColor(0, 0, 0, 170), step=6, width=3)
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        # hazard stripes top and bottom
        for y in (r.top() + 8, r.bottom() - 20):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.YELLOW))
            p.drawRect(QRectF(r.left() + 12, y, r.width() - 24, 12))
            p.setBrush(QColor("#000000"))
            x = r.left() + 12 + ((t * 20) % 16) - 16
            while x < r.right() - 12:
                stripe = QPainterPath(QPointF(max(x, r.left() + 12), y + 12))
                stripe.lineTo(QPointF(max(x + 6, r.left() + 12), y + 12))
                stripe.lineTo(QPointF(min(x + 12, r.right() - 12), y))
                stripe.lineTo(QPointF(min(x + 6, r.right() - 12), y))
                stripe.closeSubpath()
                p.drawPath(stripe)
                x += 16
        # moving conveyor rungs
        p.setBrush(QColor(255, 201, 31, 70))
        step = 22.0
        off = (t * (60 if self.running else 18)) % step
        y = r.top() + 30 + off
        while y < r.bottom() - 28:
            p.drawRect(QRectF(r.left() + 26, round(y), r.width() - 52, 3))
            y += step
        badge = QRectF(r.center().x() - 30, r.center().y() - 66, 60, 60)
        pixel.panel(p, badge, theme.YELLOW, "#000000", None, step=4, width=3)
        icons.paint(p, n.icon, badge.adjusted(12, 12, -12, -12), "#111111", px=3)
        p.setFont(pixel.font(18, bold=True))
        p.setPen(QColor(theme.YELLOW))
        p.drawText(QRectF(r.left(), r.center().y() + 2, r.width(), 44), Qt.AlignHCenter | Qt.AlignTop, "Test\nOrchestrator")
        status = self.page.status_text()
        box = QRectF(r.left() + 8, r.center().y() + 50, r.width() - 16, 40)
        p.setPen(QPen(QColor("#3a3a3a"), 2))
        p.setBrush(QColor("#000000"))
        p.drawRect(box)
        p.setFont(pixel.font(14))
        p.setPen(QColor("#e8e1c6"))
        p.drawText(box.adjusted(4, 2, -4, -2), Qt.AlignCenter | Qt.TextWordWrap, status)
        p.restore()

    # ------------------------------------------------------------------ interaction
    def _hit(self, pos) -> Optional[str]:
        s, ox = self._transform()
        pt = QPointF((pos.x() - ox) / s, pos.y() / s)
        for node in self.nodes.values():
            if node.rect.contains(pt):
                return node.key
        return None

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        key = self._hit(e.pos())
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        key = self._hit(e.pos())
        if key:
            self.selected = key
            self.page.show_details(self.nodes[key])
            self.update()


class FlowGraphPage(Page):
    def __init__(self, main) -> None:
        super().__init__("Testing Flow", "How COOPER QA checks your backend, step by step. Click any box to learn "
                         "what it does. During an assessment the modules light up live.")
        self.main = main
        self.demo_queue: list[str] = []
        self.demo_timer = QTimer(self)
        self.demo_timer.timeout.connect(self._demo_step)
        self.run_index = (0, 0)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        for text, tone in (("Running", "YELLOW_DEEP"), ("Passed", "GREEN"), ("Warning", "AMBER"), ("Failed", "RED"),
                           ("Not selected", "GREY")):
            bar.addWidget(self._legend(text, tone))
        bar.addStretch(1)
        self.demo_btn = QPushButton("Play demo")
        self.demo_btn.setToolTip("Animates a pretend run. Nothing is tested and no project is needed.")
        set_icon(self.demo_btn, "play")
        self.demo_btn.clicked.connect(self.play_demo)
        bar.addWidget(self.demo_btn)
        self.body.addLayout(bar)

        canvas_card, cl = card(margins=18)
        self.canvas = FlowCanvas(self)
        cl.addWidget(self.canvas)
        self.body.addWidget(canvas_card)

        self.detail_card, dl = card(QHBoxLayout, spacing=14)
        self.detail_icon = QWidget()
        self.detail_icon_layout = QVBoxLayout(self.detail_icon)
        self.detail_icon_layout.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.detail_icon, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        head = QHBoxLayout()
        self.detail_title = label("", "sectionTitle")
        self.detail_state = chip("")
        head.addWidget(self.detail_title)
        head.addWidget(self.detail_state)
        head.addStretch(1)
        text.addLayout(head)
        self.detail_text = label("", wrap=True)
        self.detail_extra = label("", "muted", wrap=True)
        text.addWidget(self.detail_text)
        text.addWidget(self.detail_extra)
        dl.addLayout(text, 1)
        self.body.addWidget(self.detail_card)
        self.body.addStretch(1)
        self.show_details(self.canvas.nodes["orchestrator"])

    def _legend(self, text: str, tone: str) -> QWidget:
        w = QFrame()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(5)
        dot = label("•")

        def paint() -> None:
            dot.setStyleSheet(f"color: {getattr(theme, tone)}; font-size: 20pt; font-weight: 700;")
        paint()
        on_theme(dot, paint)
        lay.addWidget(dot)
        lay.addWidget(label(text, "muted"))
        return w

    # ------------------------------------------------------------------ details
    def show_details(self, n: Node) -> None:
        while self.detail_icon_layout.count():
            item = self.detail_icon_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.detail_icon_layout.addWidget(icon_label(n.icon, "ACCENT", 30))
        self.detail_title.setText(n.title)
        self.detail_text.setText(n.description)
        if n.engine:
            state = (n.status.value if n.state == "done" and n.status else STATE_TEXT.get(n.state, "Ready"))
            self.detail_state.setText(state)
            self.detail_state.show()
            extra = "Testing module" + (" · needs the running application address" if n.live else " · works from source code")
            if n.state == "done":
                extra += f" · score {'–' if n.score is None else f'{n.score:.0f}'}"
                if n.summary:
                    extra += f"\n{n.summary}"
            self.detail_extra.setText(extra)
        else:
            self.detail_state.hide()
            self.detail_extra.setText("Platform step")

    def status_text(self) -> str:
        done, total = self.run_index
        if self.canvas.running:
            return f"{done} of {total} modules finished"
        if total:
            return "Run complete"
        return f"{len(self.canvas.engine_keys)} testing modules"

    # ------------------------------------------------------------------ live run
    def begin(self, selected: list[str]) -> None:
        self.canvas.running = True
        self.canvas.pulses.clear()
        self.run_index = (0, len(selected))
        for key in self.canvas.engine_keys:
            n = self.canvas.nodes[key]
            n.state = "queued" if key in selected else "skipped"
            n.status, n.score, n.summary = None, None, ""
        self.demo_btn.setEnabled(False)
        self._refresh_selected()

    def engine_started(self, engine_id: str, _name: str = "", _index: int = 0, _total: int = 0) -> None:
        n = self.canvas.nodes.get(engine_id)
        if n:
            n.state = "running"
            n.started = self.canvas._now()
            self.canvas.pulses.append((engine_id, n.started, False))
            self._refresh_selected()

    def engine_finished(self, result, _index: int = 0, _total: int = 0) -> None:
        n = self.canvas.nodes.get(result.engine_id)
        if n:
            n.state = "done"
            n.status = result.status or Status.INCONCLUSIVE
            n.score = result.score
            n.summary = result.summary
            self.canvas.pulses.append((result.engine_id, self.canvas._now(), True))
            self.canvas.pulses = self.canvas.pulses[-20:]
        done, total = self.run_index
        self.run_index = (done + 1, total)
        self._refresh_selected()

    def finish(self, _cancelled: bool = False, _error: str = "") -> None:
        self.canvas.running = False
        for key in self.canvas.engine_keys:
            n = self.canvas.nodes[key]
            if n.state in ("queued", "running"):
                n.state = "notrun"
        self.demo_btn.setEnabled(True)
        self._refresh_selected()

    def reset(self) -> None:
        self.demo_timer.stop()
        self.canvas.running = False
        self.canvas.pulses.clear()
        self.run_index = (0, 0)
        for key in self.canvas.engine_keys:
            n = self.canvas.nodes[key]
            n.state, n.status, n.score, n.summary = "idle", None, None, ""
        self.demo_btn.setEnabled(True)
        self._refresh_selected()

    def _refresh_selected(self) -> None:
        self.show_details(self.canvas.nodes[self.canvas.selected])

    # ------------------------------------------------------------------ demo
    def play_demo(self) -> None:
        if self.main.is_busy():
            return
        keys = list(self.canvas.engine_keys)
        self.begin(keys)
        self.demo_queue = keys
        self.demo_current = None
        self.demo_timer.start(1100)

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

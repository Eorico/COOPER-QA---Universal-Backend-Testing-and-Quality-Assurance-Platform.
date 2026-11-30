"""H. Cat Workshop - a pixel-art isometric building where every testing module is a cat worker.

The number of cats always equals the number of testing modules (taken from the engine registry). The building
has an office (one desk per module) and four rooms - kitchen, coffee area, lobby and playground - joined by a
cross-shaped hallway with doorways. Cats with nothing to do wander: they stroll the hallway, visit the rooms and
take their time (snacking, sipping coffee, napping on the sofa or the cat tree, playing), then go back to their
desk, or hurry back as soon as an assessment needs their module. During a run each cat follows its module live.

The scene is drawn on a pixel canvas (one image pixel = one art pixel, no antialiasing) and shown enlarged with
nearest-neighbour scaling. Drag to pan, scroll to zoom. Text labels are drawn on top at full size.
"""
from __future__ import annotations

import heapq
import math
import random
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Optional

from PyQt5.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTime, QTimer
from PyQt5.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PyQt5.QtWidgets import (QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout,
                             QWidget)

from core.models import Status
from engines import all_engines
from ui import pixel, sprites, theme
from ui.mascot import paint_logo
from ui.widgets import Meter, Page, card, chip, label, on_theme, section_title, set_icon

# ---------------------------------------------------------------------- pixel isometric grid (art pixels)
TW, TH = 32, 16
NI, NJ = 28, 20
WALL = 64
OX, OY = 330, 74
AW, AH = 788, 476
DESK_H = 10
A = sprites.FRAME_ART
WALL_DIR = QPointF(TW / 2, TH / 2) / math.hypot(TW / 2, TH / 2)
WALL_UNIT = math.hypot(TW / 2, TH / 2)      # art pixels along a wall per tile

SHORT = {"layer_analysis": "Layers", "vulnerability": "Vulns", "security": "Security", "unit_testing": "Unit tests",
         "api_testing": "API", "functional": "Functional", "authentication": "Auth", "database": "Database",
         "penetration": "Pen test", "performance": "Perf", "crud": "CRUD", "workflow": "Workflows",
         "consistency": "Data", "custom": "Custom"}
STATE_TEXT = {"idle": "Free time", "queued": "Queued", "running": "Working...", "skipped": "Not selected",
              "notrun": "Did not run"}

# rooms: (i0, i1, j0, j1, name, two floor colours (light mode)); anything else is hallway
ZONES = {
    "office": (0, 14, 0, 8, "Office", ("#e3c99a", "#d8bd8b")),
    "kitchen": (16, NI, 0, 8, "Kitchen", ("#f4f1e6", "#cfc6b0")),
    "lobby": (0, 8, 10, NJ, "Lobby", ("#ffd84d", "#f2c62d")),
    "coffee": (8, 14, 10, NJ, "Coffee area", ("#c9a27a", "#bb9168")),
    "playground": (16, NI, 10, NJ, "Playground", ("#86cf72", "#74bf61")),
}
HALL = ("Hallway", ("#d9d3c5", "#cdc6b6"))

# room walls: (axis, position, start, end, doorways)
PARTITIONS = (
    ("j", 8.0, 0.0, 14.0, ((6.0, 7.5),)),          # office | hallway
    ("i", 14.0, 0.0, 8.0, ((3.5, 5.0),)),          # office | hallway
    ("i", 16.0, 0.0, 8.0, ((3.5, 5.0),)),          # kitchen | hallway
    ("j", 8.0, 16.0, NI, ((21.0, 22.5),)),         # kitchen | hallway
    ("j", 10.0, 0.0, 8.0, ((3.0, 4.5),)),          # lobby | hallway
    ("i", 8.0, 10.0, NJ, ((14.0, 15.5),)),         # lobby | coffee area
    ("j", 10.0, 8.0, 14.0, ((12.0, 13.5),)),       # coffee area | hallway
    ("i", 14.0, 10.0, NJ, ((14.0, 15.5),)),        # coffee area | hallway
    ("j", 10.0, 16.0, NI, ((21.0, 22.5),)),        # playground | hallway
    ("i", 16.0, 10.0, NJ, ((14.0, 15.5),)),        # playground | hallway
)
PART_H = 18
PART_T = 0.08


def iso(i: float, j: float, z: float = 0.0) -> QPointF:
    return QPointF(OX + (i - j) * TW / 2, OY + (i + j) * TH / 2 - z)


def poly(*pts: QPointF) -> QPolygonF:
    return QPolygonF([QPointF(round(p.x()), round(p.y())) for p in pts])


def tone(col: str) -> QColor:
    c = QColor(col)
    return c.darker(175) if theme.is_dark() else c


def zone_at(i: float, j: float) -> str:
    for key, (i0, i1, j0, j1, *_rest) in ZONES.items():
        if i0 <= i < i1 and j0 <= j < j1:
            return key
    return "hallway"


def zone_name(key: str) -> str:
    return ZONES[key][4] if key in ZONES else HALL[0]


def status_tone(status: Optional[Status]) -> str:
    return {Status.PASSED: "GREEN", Status.FAILED: "RED", Status.WARNING: "AMBER",
            Status.INCONCLUSIVE: "VIOLET", Status.NOT_TESTED: "GREY"}.get(status, "GREY")


GLYPHS = {
    "check": ["....#", "...##", "#.##.", "###..", ".#..."],
    "x": ["#...#", ".#.#.", "..#..", ".#.#.", "#...#"],
    "!": ["..#..", "..#..", "..#..", ".....", "..#.."],
    "heart": [".#.#.", "#####", "#####", ".###.", "..#.."],
    "note": ["..###", "..#.#", "..#..", "###..", "##..."],
    "z": ["####.", "..#..", ".#...", "####.", "....."],
    "?": [".###.", "...#.", "..#..", ".....", "..#.."],
}


def glyph(p: QPainter, name: str, x: float, y: float, color) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    for r, row in enumerate(GLYPHS[name]):
        for c, ch in enumerate(row):
            if ch == "#":
                p.drawRect(QRectF(round(x) + c, round(y) + r, 1, 1))


# ---------------------------------------------------------------------- furniture and activity spots
@dataclass
class Box:
    i0: float
    i1: float
    j0: float
    j1: float
    h: float
    top: str
    left: str
    right: str
    z: float = 0.0
    kind: str = ""

    @property
    def depth(self) -> float:
        return (self.i0 + self.i1) / 2 + (self.j0 + self.j1) / 2


@dataclass
class Spot:
    zone: str
    i: float
    j: float
    anim: str
    doing: str
    z: float = 0.0
    flip: bool = False
    depth: Optional[float] = None
    bubble: str = ""
    taken_by: Optional[str] = None
    stroll: bool = False


WOOD = ("#e9c88f", "#a8784a", "#c9925c")
YELLOW = ("#ffc91f", "#9c7000", "#c98f00")
POT = ("#7a4a26", "#a8572a", "#c96a35")
STEEL = ("#f4f1e6", "#b9b1a0", "#d6cfbe")


def furniture() -> list[Box]:
    return [
        # office
        Box(0.3, 0.8, 7.0, 7.5, 9, *POT, kind="plant"),
        Box(13.2, 13.7, 0.3, 0.8, 9, *POT, kind="plant"),
        Box(0.2, 1.2, 0.2, 0.8, 16, "#3a3a3a", "#1d1d1d", "#2b2b2b", kind="printer"),
        # kitchen
        Box(16.4, 25.6, 0.0, 0.9, 14, *STEEL, kind="counter"),
        Box(26.0, 27.2, 0.0, 1.1, 40, "#ffffff", "#c9d6e0", "#e6eef4", kind="fridge"),
        Box(20.0, 22.4, 3.0, 4.4, 11, *WOOD, kind="island"),
        Box(27.2, 27.7, 7.2, 7.7, 9, *POT, kind="plant"),
        # lobby
        Box(0.05, 1.0, 11.0, 14.0, 8, *YELLOW, kind="sofa"),
        Box(0.05, 0.35, 11.0, 14.0, 20, *YELLOW, kind="sofa_back"),
        Box(4.0, 6.6, 11.0, 11.8, 15, "#121212", "#2b2b2b", "#3a3a3a", kind="reception"),
        Box(3.5, 4.3, 17.5, 18.3, 7, *YELLOW, kind="armchair"),
        Box(7.3, 7.8, 19.2, 19.7, 9, *POT, kind="plant"),
        Box(0.3, 0.8, 19.2, 19.7, 9, *POT, kind="plant"),
        # coffee area
        Box(8.4, 11.2, 10.2, 10.9, 14, "#7a4a26", "#4e2c14", "#633a1b", kind="coffee_counter"),
        Box(9.5, 10.3, 13.0, 13.8, 11, "#fffdf4", "#8f8873", "#b9b1a0", kind="cafe_table"),
        Box(11.8, 12.6, 15.5, 16.3, 11, "#fffdf4", "#8f8873", "#b9b1a0", kind="cafe_table"),
        Box(9.5, 10.3, 17.5, 18.3, 11, "#fffdf4", "#8f8873", "#b9b1a0", kind="cafe_table"),
        # playground
        Box(25.0, 25.8, 11.0, 11.8, 46, "#d9c39a", "#9c7a4a", "#b8915c", kind="cat_tree"),
        Box(18.0, 18.4, 11.0, 11.4, 26, "#d9c39a", "#9c7a4a", "#b8915c", kind="scratch_post"),
        Box(24.0, 24.8, 15.0, 17.5, 12, "#c5282c", "#7a1a1c", "#9c2124", kind="tunnel"),
        Box(27.2, 27.7, 19.2, 19.7, 9, *POT, kind="plant"),
        # hallway
        Box(14.2, 14.6, 0.2, 0.6, 9, *POT, kind="plant"),
        Box(0.3, 0.7, 9.6, 9.9, 34, "#f4f4f4", "#cfcfcf", "#e6e6e6", kind="cooler"),
    ]


def spots() -> list[Spot]:
    return [
        # kitchen
        Spot("kitchen", 18.6, 6.0, "eat", "having a snack in the kitchen", bubble="heart"),
        Spot("kitchen", 19.7, 6.3, "eat", "having a snack in the kitchen", flip=True),
        Spot("kitchen", 26.5, 1.7, "idle", "checking the fridge in the kitchen", bubble="?"),
        Spot("kitchen", 21.0, 5.1, "idle", "waiting for lunch in the kitchen"),
        Spot("kitchen", 20.6, 2.5, "sip", "having tea at the kitchen island"),
        Spot("kitchen", 23.2, 2.4, "sip", "having tea at the kitchen island"),
        # coffee area
        Spot("coffee", 9.3, 11.5, "idle", "waiting for the coffee machine", bubble="note"),
        Spot("coffee", 9.0, 13.6, "sip", "sipping coffee in the coffee area"),
        Spot("coffee", 11.0, 13.3, "sip", "sipping coffee in the coffee area"),
        Spot("coffee", 11.3, 15.9, "sip", "sipping coffee in the coffee area"),
        Spot("coffee", 13.1, 16.9, "sip", "sipping coffee in the coffee area"),
        Spot("coffee", 9.0, 18.1, "sip", "sipping coffee in the coffee area"),
        # lobby
        Spot("lobby", 0.7, 11.7, "loaf", "napping on the lobby sofa", z=8, depth=13.05),
        Spot("lobby", 0.7, 13.0, "loaf", "napping on the lobby sofa", z=8, depth=13.1),
        Spot("lobby", 4.0, 16.0, "loaf", "lounging on the lobby rug"),
        Spot("lobby", 1.6, 16.8, "idle", "greeting visitors at the door", bubble="note"),
        Spot("lobby", 5.2, 12.5, "idle", "helping at the reception desk"),
        Spot("lobby", 3.9, 17.9, "loaf", "curled up in the lobby armchair", z=7, depth=21.85),
        # playground
        Spot("playground", 25.4, 11.4, "loaf", "napping on top of the cat tree", z=46, depth=36.9),
        Spot("playground", 25.4, 11.4, "idle", "sitting on the cat tree", z=28, depth=36.85),
        Spot("playground", 20.0, 15.0, "happy", "chasing the ball in the playground", bubble="heart"),
        Spot("playground", 21.4, 16.4, "happy", "playing with yarn in the playground"),
        Spot("playground", 18.8, 12.0, "happy", "using the scratching post"),
        Spot("playground", 23.3, 16.2, "loaf", "curled up next to the play tunnel"),
        Spot("playground", 17.6, 18.4, "idle", "watching the others play"),
        # hallway
        Spot("hallway", 0.8, 9.0, "idle", "looking out of the hallway window"),
        Spot("hallway", 15.0, 3.0, "idle", "stretching in the hallway"),
        Spot("hallway", 15.0, 16.5, "idle", "people-watching in the hallway"),
    ]


def partitions() -> list[Box]:
    boxes = []
    for axis, pos, start, end, doors in PARTITIONS:
        x = start
        while x < end - 1e-6:
            nxt = min(end, x + 0.5)
            mid = (x + nxt) / 2
            if not any(d0 <= mid <= d1 for d0, d1 in doors):
                if axis == "i":
                    boxes.append(Box(pos - PART_T, pos + PART_T, x, nxt, PART_H, "#121212", "#fffdf4", "#e7dcc1", kind="partition"))
                else:
                    boxes.append(Box(x, nxt, pos - PART_T, pos + PART_T, PART_H, "#121212", "#fffdf4", "#e7dcc1", kind="partition"))
            x = nxt
    return boxes


def desk_positions(n: int) -> list[tuple[float, float]]:
    """Desks in rows inside the office (0..14 x 0..8)."""
    rows = 1 if n <= 7 else 2 if n <= 14 else 3
    per_row = math.ceil(n / rows)
    step_i = min(1.65, 11.0 / max(1, per_row - 1))
    row_j = {1: [3.5], 2: [2.2, 5.4], 3: [1.9, 4.2, 6.5]}[rows]
    out = []
    for k in range(n):
        r, c = divmod(k, per_row)
        out.append((1.8 + c * step_i, row_j[r]))
    return out


# ---------------------------------------------------------------------- walking grid
CELL = 0.5
GI, GJ = int(NI / CELL), int(NJ / CELL)


def build_grid(boxes: list[Box], desks: list[tuple[float, float]]) -> list[list[bool]]:
    free = [[True] * GJ for _ in range(GI)]
    blocked = []
    for b in boxes:
        if b.kind == "partition":
            if b.i1 - b.i0 < b.j1 - b.j0:
                blocked.append((b.i0 - 0.22, b.i1 + 0.22, b.j0, b.j1 - 0.06))
            else:
                blocked.append((b.i0, b.i1 - 0.06, b.j0 - 0.22, b.j1 + 0.22))
        else:
            blocked.append((b.i0, b.i1, b.j0, b.j1))
    blocked += [(ci - 0.5, ci + 0.5, cj - 0.5, cj + 0.5) for ci, cj in desks]
    for gi in range(GI):
        for gj in range(GJ):
            ci, cj = (gi + 0.5) * CELL, (gj + 0.5) * CELL
            if ci < 0.3 or cj < 0.3 or ci > NI - 0.3 or cj > NJ - 0.3:
                free[gi][gj] = False
                continue
            for i0, i1, j0, j1 in blocked:
                if i0 - 0.05 <= ci <= i1 + 0.05 and j0 - 0.05 <= cj <= j1 + 0.05:
                    free[gi][gj] = False
                    break
    return free


def to_cell(i: float, j: float) -> tuple[int, int]:
    return max(0, min(GI - 1, int(i / CELL))), max(0, min(GJ - 1, int(j / CELL)))


def find_path(free, start: tuple[float, float], goal: tuple[float, float]) -> list[tuple[float, float]]:
    s, g = to_cell(*start), to_cell(*goal)
    open_set = [(0.0, s)]
    came: dict = {s: None}
    cost = {s: 0.0}
    while open_set:
        _, cur = heapq.heappop(open_set)
        if cur == g:
            break
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nxt = (cur[0] + di, cur[1] + dj)
            if not (0 <= nxt[0] < GI and 0 <= nxt[1] < GJ):
                continue
            if nxt != g and not free[nxt[0]][nxt[1]]:
                continue
            if di and dj and nxt != g and (not free[cur[0] + di][cur[1]] or not free[cur[0]][cur[1] + dj]):
                continue
            new = cost[cur] + (1.414 if di and dj else 1.0)
            if new < cost.get(nxt, 1e9):
                cost[nxt] = new
                came[nxt] = cur
                heapq.heappush(open_set, (new + math.hypot(g[0] - nxt[0], g[1] - nxt[1]), nxt))
    if g not in came:
        return [goal]
    cells = []
    node = g
    while node is not None:
        cells.append(node)
        node = came[node]
    cells.reverse()
    return [((ci + 0.5) * CELL, (cj + 0.5) * CELL) for ci, cj in cells[1:-1]] + [goal]


# ---------------------------------------------------------------------- workers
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
    i: float = 0.0
    j: float = 0.0
    z: float = 0.0
    mode: str = "desk"           # desk | walk | spot
    goal: str = "desk"
    path: list = field(default_factory=list)
    spot: Optional[Spot] = None
    until: float = 0.0
    nap: bool = False
    hurry: bool = False
    flip: bool = False

    @property
    def cat_name(self) -> str:
        return sprites.COATS[self.coat % len(sprites.COATS)].name

    @property
    def seat(self) -> tuple[float, float]:
        return self.ci - 0.62, self.cj - 0.62

    def needs_desk(self, t: float) -> bool:
        return self.state in ("queued", "running") or (self.state == "done" and t - self.changed < 4.5)

    def desk_anim(self, t: float) -> str:
        since = t - self.changed
        if self.state == "running":
            return "work"
        if self.state == "done":
            if self.status == Status.PASSED and since < 3.0:
                return "happy"
            if self.status == Status.FAILED and since < 4.5:
                return "sad"
        if self.state == "queued":
            return "idle"
        return "sleep" if self.nap else "idle"

    def anim(self, t: float) -> str:
        if self.mode == "walk":
            return "walk"
        if self.mode == "spot" and self.spot:
            return self.spot.anim
        return self.desk_anim(t)

    def doing(self, t: float) -> str:
        if self.mode == "walk":
            if self.hurry:
                return "hurrying back to the desk for testing"
            if self.goal == "desk":
                return "heading back to the desk"
            if self.spot and self.spot.stroll:
                return "exploring the hallway"
            return f"walking to the {zone_name(self.spot.zone).lower()}" if self.spot else "walking"
        if self.mode == "spot" and self.spot:
            return self.spot.doing
        if self.state == "running":
            return "running its tests at the desk"
        if self.state == "queued":
            return "waiting at the desk for its turn"
        return "napping at the desk" if self.nap else "relaxing at the desk"

    def where(self) -> str:
        if self.mode == "desk":
            return "Office (at desk)"
        return zone_name(zone_at(self.i, self.j))


class WorkshopScene(QWidget):
    def __init__(self, page: "WorkshopPage") -> None:
        super().__init__()
        self.page = page
        self.setMouseTracking(True)
        self.setMinimumSize(420, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.last = 0.0
        self.hover: Optional[str] = None
        self.selected: Optional[str] = None
        self.follow: Optional[str] = None
        engines = all_engines()
        desks = desk_positions(len(engines))
        self.workers: list[Worker] = []
        for n, (e, (ci, cj)) in enumerate(zip(engines, desks)):
            w = Worker(e.id, e.name, e.description, n, ci, cj, e.needs_target, random.random())
            w.i, w.j = w.seat
            w.until = random.uniform(2.0, 10.0)
            self.workers.append(w)
        self.by_key = {w.key: w for w in self.workers}
        self.boxes = furniture() + partitions()
        self.spots = spots()
        self.free = build_grid(self.boxes, desks)
        self.hall_cells = [((gi + 0.5) * CELL, (gj + 0.5) * CELL) for gi in range(GI) for gj in range(GJ)
                           if self.free[gi][gj] and zone_at((gi + 0.5) * CELL, (gj + 0.5) * CELL) == "hallway"]
        self.background: Optional[QImage] = None
        self.sprite_cache: dict = {}
        self.buffer = QImage(AW, AH, QImage.Format_ARGB32)
        self.zoom = 2
        self.cam = QPointF(iso(10, 8).x(), iso(10, 8).y() - 20)   # start on the office and the hallway
        self.drag_from: Optional[QPointF] = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(66)
        on_theme(self, self._invalidate)

    def _invalidate(self) -> None:
        self.background = None
        self.sprite_cache.clear()
        self.update()

    def now(self) -> float:
        return self.clock.elapsed() / 1000.0

    # ------------------------------------------------------------------ behaviour
    def _tick(self) -> None:
        t = self.now()
        dt = max(0.0, min(0.25, t - self.last))
        self.last = t
        for w in self.workers:
            self._think(w, t)
            self._move(w, dt, t)
        if self.follow and self.follow in self.by_key:
            target = self.cat_rect(self.by_key[self.follow], t).center()
            self.cam += (target - self.cam) * 0.15
            self._clamp()
        if self.isVisible() and not self.window().isMinimized():
            self.update()

    def _go(self, w: Worker, goal: str, spot: Optional[Spot] = None, hurry: bool = False) -> None:
        if w.spot and w.spot is not spot and not w.spot.stroll:
            w.spot.taken_by = None
        w.spot = spot
        if spot and not spot.stroll:
            spot.taken_by = w.key
        target = w.seat if goal == "desk" else (spot.i, spot.j)
        w.path = find_path(self.free, (w.i, w.j), target)
        w.goal, w.mode, w.hurry, w.z = goal, "walk", hurry, 0.0

    def _wander_target(self, w: Worker) -> Optional[Spot]:
        free = [s for s in self.spots if s.taken_by is None and s is not w.spot]
        if random.random() < 0.3 and self.hall_cells:      # stroll somewhere along the hallway
            i, j = random.choice(self.hall_cells)
            return Spot("hallway", i, j, "idle", "exploring the hallway", stroll=True)
        return random.choice(free) if free else None

    def _think(self, w: Worker, t: float) -> None:
        if w.needs_desk(t):
            if w.mode == "spot" or (w.mode == "walk" and w.goal != "desk"):
                self._go(w, "desk", hurry=True)
            elif w.mode == "walk":
                w.hurry = True
            else:
                w.nap = False
            return
        if t < w.until or w.mode == "walk":
            return
        if w.mode == "desk":
            target = self._wander_target(w) if random.random() < 0.8 else None
            if target:
                self._go(w, "spot", target)
            else:
                w.nap = random.random() < 0.5
                w.until = t + random.uniform(5, 12)
        else:
            target = self._wander_target(w) if random.random() < 0.6 else None
            if target:
                self._go(w, "spot", target)
            else:
                self._go(w, "desk")

    def _move(self, w: Worker, dt: float, t: float) -> None:
        if w.mode != "walk":
            return
        left = (3.8 if w.hurry else 1.8) * dt
        while left > 0 and w.path:
            ti, tj = w.path[0]
            di, dj = ti - w.i, tj - w.j
            dist = math.hypot(di, dj)
            if abs(di - dj) > 0.05:
                w.flip = (di - dj) < 0
            if dist <= left:
                w.i, w.j = ti, tj
                w.path.pop(0)
                left -= dist
            else:
                w.i += di / dist * left
                w.j += dj / dist * left
                left = 0
        if not w.path:
            if w.goal == "desk":
                w.mode, w.hurry, w.spot = "desk", False, None
                w.nap = random.random() < 0.3 and not w.needs_desk(t)
                w.until = t + random.uniform(5, 14)
            else:
                w.mode = "spot"
                w.z = w.spot.z if w.spot else 0.0
                w.until = t + (random.uniform(2, 5) if w.spot and w.spot.stroll else random.uniform(8, 18))

    def recall_all(self) -> None:
        t = self.now()
        for w in self.workers:
            if w.mode != "desk":
                self._go(w, "desk")
            w.until = t + random.uniform(10, 20)

    # ------------------------------------------------------------------ camera
    def set_zoom(self, z: int, anchor: Optional[QPointF] = None) -> None:
        z = max(1, min(5, z))
        if z == self.zoom:
            return
        if anchor is not None:
            art = self.to_art(anchor)
            self.zoom = z
            self.cam = art - (anchor - QPointF(self.width() / 2, self.height() / 2)) / z
        else:
            self.zoom = z
        self._clamp()
        self.update()

    def fit(self) -> None:
        self.zoom = max(1, int(min(self.width() / AW, self.height() / AH)))
        self.cam = QPointF(AW / 2, AH / 2)
        self.follow = None
        self._clamp()
        self.update()

    def focus(self, key: str) -> None:
        self.follow = key
        if self.zoom < 2:
            self.zoom = 2

    def _clamp(self) -> None:
        half_w, half_h = self.width() / (2 * self.zoom), self.height() / (2 * self.zoom)
        x = min(max(self.cam.x(), half_w - 40), AW - half_w + 40) if AW > 2 * half_w else AW / 2
        y = min(max(self.cam.y(), half_h - 40), AH - half_h + 40) if AH > 2 * half_h else AH / 2
        self.cam = QPointF(x, y)

    def to_screen(self, pt: QPointF) -> QPointF:
        return QPointF(self.width() / 2 + (pt.x() - self.cam.x()) * self.zoom,
                       self.height() / 2 + (pt.y() - self.cam.y()) * self.zoom)

    def to_art(self, pos: QPointF) -> QPointF:
        return QPointF(self.cam.x() + (pos.x() - self.width() / 2) / self.zoom,
                       self.cam.y() + (pos.y() - self.height() / 2) / self.zoom)

    def cat_rect(self, w: Worker, t: float) -> QRectF:
        if w.mode == "desk":
            a = iso(w.ci - 0.28, w.cj - 0.28, DESK_H)
            return QRectF(round(a.x() - A / 2), round(a.y() - A * 50 / 64), A, A)
        a = iso(w.i, w.j, w.z)
        bob = -1 if (w.mode == "spot" and w.spot and w.spot.anim == "happy" and int(t * 6) % 2) else 0
        return QRectF(round(a.x() - A / 2), round(a.y() - A + 3 + bob), A, A)

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = self.now()
        if self.background is None:
            self.background = self._render_background()
        self.buffer = self.background.copy()
        p = QPainter(self.buffer)
        p.setRenderHint(QPainter.Antialiasing, False)
        self._wall_live(p, t)
        items = [(b.depth, 0, (lambda p, b=b: self._furniture(p, b, t))) for b in self.boxes]
        for w in self.workers:
            items.append((w.ci + w.cj, 1, (lambda p, w=w: self._station(p, w, t))))
            if w.mode != "desk":
                d = w.spot.depth if (w.mode == "spot" and w.spot and w.spot.depth) else w.i + w.j + 0.05
                items.append((d, 2, (lambda p, w=w: self._roamer(p, w, t))))
        for _d, _k, draw in sorted(items, key=lambda it: (it[0], it[1])):
            draw(p)
        for w in self.workers:
            self._bubble(p, w, t)
        p.end()
        out = QPainter(self)
        out.fillRect(self.rect(), QColor(theme.DESK))
        origin = self.to_screen(QPointF(0, 0))
        pixel.blit(out, self.buffer, QRectF(origin.x(), origin.y(), AW * self.zoom, AH * self.zoom))
        self._overlay(out, t)
        out.end()

    # static layer ---------------------------------------------------------------
    def _render_background(self) -> QImage:
        img = QImage(AW, AH, QImage.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, False)
        self._floor(p)
        self._walls(p)
        p.end()
        return img

    def _floor(self, p: QPainter) -> None:
        dark = theme.is_dark()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawPolygon(poly(iso(0, NJ), iso(NI, NJ), iso(NI, NJ, -8), iso(0, NJ, -8)))
        p.setBrush(QColor("#1d1d1d"))
        p.drawPolygon(poly(iso(NI, 0), iso(NI, NJ), iso(NI, NJ, -8), iso(NI, 0, -8)))
        for i in range(NI):
            for j in range(NJ):
                key = zone_at(i + 0.5, j + 0.5)
                a, b = ZONES[key][5] if key in ZONES else HALL[1]
                pattern = (i + j) % 2 if key in ("kitchen", "coffee", "hallway") else (j % 2 if key == "office" else 0)
                col = tone(b if pattern else a)
                p.setBrush(col)
                p.setPen(QPen(col.darker(112), 1))
                p.drawPolygon(poly(iso(i, j), iso(i + 1, j), iso(i + 1, j + 1), iso(i, j + 1)))
        p.setPen(Qt.NoPen)                                   # hallway runners
        p.setBrush(tone("#ffc91f") if not dark else QColor("#6b5200"))
        p.drawPolygon(poly(iso(0.6, 8.85), iso(NI - 0.6, 8.85), iso(NI - 0.6, 9.15), iso(0.6, 9.15)))
        p.drawPolygon(poly(iso(14.85, 0.6), iso(15.15, 0.6), iso(15.15, NJ - 0.6), iso(14.85, NJ - 0.6)))
        self._decal(p, 2.0, 6.0, 14.0, 18.0, "#121212", "#ffc91f")     # lobby rug
        self._decal(p, 0.3, 1.6, 15.8, 17.8, "#121212", None)          # door mat
        self._decal(p, 19.0, 22.5, 14.0, 17.2, "#5aa8e0", "#ffffff")   # play mat
        self._decal(p, 18.0, 20.4, 5.6, 6.8, "#c5282c", "#fffdf4")     # food mat
        for axis, pos, _s, _e, doors in PARTITIONS:                    # doorway thresholds
            for d0, d1 in doors:
                if axis == "i":
                    self._decal(p, pos - 0.2, pos + 0.2, d0, d1, "#8f6b00", None)
                else:
                    self._decal(p, d0, d1, pos - 0.2, pos + 0.2, "#8f6b00", None)

    def _decal(self, p: QPainter, i0, i1, j0, j1, fill, edge) -> None:
        p.setPen(QPen(tone(edge), 1) if edge else Qt.NoPen)
        p.setBrush(tone(fill))
        p.drawPolygon(poly(iso(i0, j0), iso(i1, j0), iso(i1, j1), iso(i0, j1)))
        if edge:
            p.setPen(QPen(tone(edge), 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(poly(iso(i0 + 0.3, j0 + 0.3), iso(i1 - 0.3, j0 + 0.3), iso(i1 - 0.3, j1 - 0.3),
                               iso(i0 + 0.3, j1 - 0.3)))

    def _walls(self, p: QPainter) -> None:
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(tone("#fffdf4"))
        p.drawPolygon(poly(iso(0, 0), iso(NI, 0), iso(NI, 0, WALL), iso(0, 0, WALL)))
        p.setBrush(tone("#efe6cc"))
        p.drawPolygon(poly(iso(0, NJ), iso(0, 0), iso(0, 0, WALL), iso(0, NJ, WALL)))
        p.setBrush(tone("#d6ecf3"))      # kitchen tiles behind the counter
        p.drawPolygon(poly(iso(16, 0, 14), iso(NI, 0, 14), iso(NI, 0, 34), iso(16, 0, 34)))
        for a0, a1 in (((0, 0), (NI, 0)), ((0, NJ), (0, 0))):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.YELLOW) if not theme.is_dark() else QColor("#8f6b00"))
            p.drawPolygon(poly(iso(*a0, 40), iso(*a1, 40), iso(*a1, 43), iso(*a0, 43)))
            p.setBrush(QColor("#121212"))
            p.drawPolygon(poly(iso(*a0, 0), iso(*a1, 0), iso(*a1, 4), iso(*a0, 4)))
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor(theme.YELLOW))
        p.drawPolygon(poly(iso(0, 0, WALL), iso(NI, 0, WALL), iso(NI, -0.2, WALL), iso(-0.2, -0.2, WALL)))
        p.drawPolygon(poly(iso(0, NJ, WALL), iso(0, 0, WALL), iso(-0.2, -0.2, WALL), iso(-0.2, NJ, WALL)))
        self._right_wall_static(p)
        self._left_wall_static(p)

    def _on_wall(self, p: QPainter, right: bool) -> None:
        if right:
            base = iso(0, 0)
            p.setTransform(QTransform(WALL_DIR.x(), WALL_DIR.y(), 0, 1, base.x(), base.y()), True)
        else:
            base = iso(0, NJ)
            p.setTransform(QTransform(WALL_DIR.x(), -WALL_DIR.y(), 0, 1, base.x(), base.y()), True)

    @staticmethod
    def _u(tiles: float) -> float:
        return tiles * WALL_UNIT

    def _right_wall_static(self, p: QPainter) -> None:
        """Right wall runs along j=0 from i=0 (office) to i=NI (kitchen)."""
        u = self._u
        p.save()
        self._on_wall(p, True)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#121212"))
        p.drawRect(QRectF(u(2), -58, u(3), 34))          # office window frame (sky drawn live)
        p.drawRect(QRectF(u(6), -60, u(4.2), 36))        # status board
        p.setPen(QPen(QColor(theme.YELLOW), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(u(6) + 2, -58, u(4.2) - 4, 32))
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(tone("#fffdf4"))                      # whiteboard
        p.drawRect(QRectF(u(10.8), -54, u(2.6), 26))
        p.setPen(QPen(tone("#c5282c"), 1))
        p.drawLine(QPointF(u(11.0), -48), QPointF(u(12.6), -48))
        p.setPen(QPen(tone("#2f7fd6"), 1))
        p.drawLine(QPointF(u(11.0), -42), QPointF(u(13.0), -42))
        p.drawLine(QPointF(u(11.0), -36), QPointF(u(12.2), -36))
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#121212"))                    # hallway sign
        p.drawRect(QRectF(u(14.3), -50, u(1.4), 14))
        p.setBrush(QColor(theme.YELLOW))
        for k in range(3):
            p.drawRect(QRectF(u(14.5) + k * 6, -45, 4, 4))
        for x in (16.6, 18.4, 20.2, 22.0, 23.8):        # kitchen wall cabinets
            p.setBrush(tone("#e9c88f"))
            p.drawRect(QRectF(u(x), -60, u(1.6), 14))
            p.setBrush(QColor("#121212"))
            p.drawRect(QRectF(u(x + 0.8), -52, 2, 2))
        p.restore()

    def _left_wall_static(self, p: QPainter) -> None:
        """Left wall runs along i=0 from j=NJ (lobby, u=0) to j=0 (office)."""
        def u(j: float) -> float:
            return (NJ - j) * WALL_UNIT
        p.save()
        self._on_wall(p, False)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(tone("#8a5a2f"))                       # lobby front door
        p.drawRect(QRectF(u(17.6), -46, u(16.0) - u(17.6), 46))
        p.setBrush(tone("#b07a45"))
        p.drawRect(QRectF(u(17.6) + 3, -42, u(16.0) - u(17.6) - 6, 16))
        p.drawRect(QRectF(u(17.6) + 3, -22, u(16.0) - u(17.6) - 6, 18))
        p.setBrush(QColor(theme.YELLOW))
        p.drawRect(QRectF(u(16.0) - 6, -24, 2, 2))
        p.setBrush(QColor("#121212"))                     # portrait of Cooper, the boss
        p.drawRect(QRectF(u(13.8), -58, 30, 30))
        p.setBrush(QColor("#fffdf4"))
        p.drawRect(QRectF(u(13.8) + 2, -56, 26, 26))
        paint_logo(p, QRectF(u(13.8) + 3, -55, 24, 24))
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#121212"))                     # hallway window frame (sky drawn live)
        p.drawRect(QRectF(u(9.8), -56, u(8.2) - u(9.8), 32))
        p.setBrush(tone("#7a4a26"))                       # office shelf with binders
        p.drawRect(QRectF(u(5.0), -44, u(1.0) - u(5.0), 3))
        for k, col in enumerate(("#ffc91f", "#121212", "#fffdf4", "#5aa8e0", "#c5282c", "#86cf72", "#ffc91f")):
            p.setBrush(tone(col))
            p.drawRect(QRectF(u(5.0) + 4 + k * 9, -54, 6, 10))
        p.restore()

    # live wall parts ----------------------------------------------------------------
    def _sky(self, p: QPainter, win: QRectF, t: float) -> None:
        dark = theme.is_dark()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0c1330") if dark else QColor("#8fd3ff"))
        p.drawRect(win)
        p.save()
        p.setClipRect(win)
        if dark:
            p.setBrush(QColor("#fff6c4"))
            p.drawRect(QRectF(win.right() - 12, win.top() + 4, 6, 6))
            p.setBrush(QColor("#0c1330"))
            p.drawRect(QRectF(win.right() - 10, win.top() + 3, 5, 5))
            for k, (x, y) in enumerate(((6, 6), (18, 12), (28, 4), (10, 20), (24, 22), (36, 16))):
                if (int(t * 2) + k) % 3 and x < win.width():
                    p.setBrush(QColor("#ffffff"))
                    p.drawRect(QRectF(win.left() + x, win.top() + y, 1, 1))
        else:
            p.setBrush(QColor("#ffd23d"))
            p.drawRect(QRectF(win.left() + 5, win.top() + 4, 7, 7))
            cx = win.left() + ((t * 3) % (win.width() + 30)) - 15
            p.setBrush(QColor("#ffffff"))
            p.drawRect(QRectF(round(cx), win.top() + 14, 14, 4))
            p.drawRect(QRectF(round(cx) + 3, win.top() + 11, 8, 3))
        p.restore()
        p.setBrush(QColor("#121212"))
        p.drawRect(QRectF(round(win.center().x()) - 1, win.top(), 2, win.height()))
        p.drawRect(QRectF(win.left(), round(win.center().y()) - 1, win.width(), 2))

    def _wall_live(self, p: QPainter, t: float) -> None:
        u = self._u
        p.save()
        self._on_wall(p, True)
        self._sky(p, QRectF(u(2) + 2, -56, u(3) - 4, 30), t)
        done, total, _running = self.page.counts()
        per_row = math.ceil(len(self.workers) / 2)
        for k, w in enumerate(self.workers):
            col = {"running": theme.YELLOW, "skipped": "#3a3a3a", "queued": "#8f8873"}.get(w.state, "#555555")
            if w.state == "done":
                col = getattr(theme, status_tone(w.status))
            if w.state == "running" and int(t * 4) % 2:
                col = "#fff1a8"
            row, cidx = divmod(k, per_row)
            p.setBrush(QColor(col))
            p.drawRect(QRectF(u(6) + 6 + cidx * 9, -52 + row * 8, 6, 5))
        frac = done / total if total else 0
        p.setBrush(QColor("#333333"))
        p.drawRect(QRectF(u(6) + 4, -34, u(4.2) - 8, 5))
        p.setBrush(QColor(theme.YELLOW))
        p.drawRect(QRectF(u(6) + 4, -34, round((u(4.2) - 8) * frac), 5))
        c = QPointF(u(13.9), -44)
        p.setBrush(QColor("#000"))
        p.drawRect(QRectF(c.x() - 7, c.y() - 7, 14, 14))
        p.setBrush(QColor("#fffdf4"))
        p.drawRect(QRectF(c.x() - 6, c.y() - 6, 12, 12))
        now = QTime.currentTime()
        p.setPen(QPen(QColor("#121212"), 1))
        for value, length in (((now.hour() % 12 + now.minute() / 60) / 12, 3.5), (now.minute() / 60, 5)):
            ang = value * 2 * math.pi - math.pi / 2
            p.drawLine(c, c + QPointF(round(length * math.cos(ang)), round(length * math.sin(ang))))
        p.restore()
        p.save()
        self._on_wall(p, False)
        left = (NJ - 9.8) * WALL_UNIT
        self._sky(p, QRectF(left + 2, -54, (9.8 - 8.2) * WALL_UNIT - 4, 28), t + 7)
        p.restore()

    # furniture ----------------------------------------------------------------------
    def _box(self, p: QPainter, b: Box) -> None:
        z0, z1 = b.z, b.z + b.h
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(tone(b.left))
        p.drawPolygon(poly(iso(b.i0, b.j1, z0), iso(b.i1, b.j1, z0), iso(b.i1, b.j1, z1), iso(b.i0, b.j1, z1)))
        p.setBrush(tone(b.right))
        p.drawPolygon(poly(iso(b.i1, b.j1, z0), iso(b.i1, b.j0, z0), iso(b.i1, b.j0, z1), iso(b.i1, b.j1, z1)))
        p.setBrush(tone(b.top))
        p.drawPolygon(poly(iso(b.i0, b.j0, z1), iso(b.i1, b.j0, z1), iso(b.i1, b.j1, z1), iso(b.i0, b.j1, z1)))

    def _cached(self, p: QPainter, b: Box, draw) -> None:
        """Static pieces are rendered once into a small image and then just copied each frame."""
        key = (id(b), theme.MODE)
        hit = self.sprite_cache.get(key)
        if hit is None:
            pts = [iso(i, j, z) for i in (b.i0, b.i1) for j in (b.j0, b.j1) for z in (b.z, b.z + b.h)]
            x0, y0 = math.floor(min(q.x() for q in pts)) - 2, math.floor(min(q.y() for q in pts)) - 2
            x1, y1 = math.ceil(max(q.x() for q in pts)) + 2, math.ceil(max(q.y() for q in pts)) + 2
            img = QImage(x1 - x0, y1 - y0, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            q = QPainter(img)
            q.setRenderHint(QPainter.Antialiasing, False)
            q.translate(-x0, -y0)
            draw(q, b)
            q.end()
            hit = (x0, y0, img)
            self.sprite_cache[key] = hit
        p.drawImage(hit[0], hit[1], hit[2])

    def _wall_segment(self, p: QPainter, b: Box) -> None:
        h = b.h
        along_j = b.i1 - b.i0 < b.j1 - b.j0
        if along_j:
            col, pts = tone(b.right), (iso(b.i1, b.j1), iso(b.i1, b.j0), iso(b.i1, b.j0, h), iso(b.i1, b.j1, h))
        else:
            col, pts = tone(b.left), (iso(b.i0, b.j1), iso(b.i1, b.j1), iso(b.i1, b.j1, h), iso(b.i0, b.j1, h))
        p.setPen(QPen(col, 1))
        p.setBrush(col)
        p.drawPolygon(poly(*pts))
        p.setPen(QPen(QColor("#121212"), 1))
        p.setBrush(QColor("#121212"))
        p.drawPolygon(poly(iso(b.i0, b.j0, h), iso(b.i1, b.j0, h), iso(b.i1, b.j1, h), iso(b.i0, b.j1, h)))
        trim = QColor(theme.YELLOW) if not theme.is_dark() else QColor("#8f6b00")
        p.setPen(QPen(trim, 1))
        if along_j:
            p.drawLine(iso(b.i1, b.j0, h - 4), iso(b.i1, b.j1, h - 4))
            p.setPen(QPen(QColor("#000000"), 1))
            p.drawLine(iso(b.i1, b.j0), iso(b.i1, b.j1))
        else:
            p.drawLine(iso(b.i0, b.j1, h - 4), iso(b.i1, b.j1, h - 4))
            p.setPen(QPen(QColor("#000000"), 1))
            p.drawLine(iso(b.i0, b.j1), iso(b.i1, b.j1))

    def _furniture(self, p: QPainter, b: Box, t: float) -> None:
        ci, cj = (b.i0 + b.i1) / 2, (b.j0 + b.j1) / 2
        if b.kind == "partition":
            self._cached(p, b, self._wall_segment)
            return
        if b.kind == "cat_tree":
            self._box(p, Box(b.i0 - 0.1, b.i1 + 0.1, b.j0 - 0.1, b.j1 + 0.1, 3, *YELLOW))
            self._box(p, Box(ci - 0.1, ci + 0.1, cj - 0.1, cj + 0.1, b.h, b.top, b.left, b.right))
            for z in (14, 28, 43):
                self._box(p, Box(b.i0 - 0.1, b.i1 + 0.1, b.j0 - 0.1, b.j1 + 0.1, 3, *YELLOW, z=z))
            return
        if b.kind == "scratch_post":
            self._box(p, Box(b.i0 - 0.1, b.i1 + 0.1, b.j0 - 0.1, b.j1 + 0.1, 2, *YELLOW))
            self._box(p, Box(ci - 0.1, ci + 0.1, cj - 0.1, cj + 0.1, 24, "#e0cfa8", "#a88a5a", "#c4a774", z=2))
            p.setPen(QPen(QColor(0, 0, 0, 120), 1))
            for z in range(6, 24, 4):
                p.drawLine(iso(ci - 0.1, cj + 0.1, z), iso(ci + 0.1, cj + 0.1, z))
            return
        if b.kind == "cafe_table":
            self._box(p, Box(ci - 0.06, ci + 0.06, cj - 0.06, cj + 0.06, b.h, "#555555", "#2a2a2a", "#3a3a3a"))
            self._box(p, Box(b.i0, b.i1, b.j0, b.j1, 2, b.top, b.left, b.right, z=b.h))
            cup = iso(ci, cj, b.h + 2)
            p.setPen(QPen(QColor("#000"), 1))
            p.setBrush(QColor("#fffdf4"))
            p.drawRect(QRectF(round(cup.x()) - 1, round(cup.y()) - 3, 3, 3))
            return
        self._box(p, b)
        if b.kind == "tunnel":
            mouth = iso(ci, b.j1, 6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#000000"))
            p.drawRect(QRectF(round(mouth.x()) - 4, round(mouth.y()) - 3, 8, 7))
        elif b.kind == "plant":
            base = iso(ci, cj, b.h)
            p.setPen(QPen(QColor("#1d4d26"), 1))
            sway = 1 if int(t * 1.5 + b.i0) % 2 else 0
            for dx, h, col in ((-5, 10, "#3e9b4f"), (0, 15, "#58b866"), (5, 11, "#3e9b4f"), (-2, 8, "#58b866")):
                p.setBrush(tone(col))
                p.drawRect(QRectF(round(base.x()) + dx - 2 + sway, round(base.y()) - h, 4, h))
        elif b.kind == "fridge":
            p.setPen(QPen(QColor("#000"), 1))
            p.drawLine(iso(b.i0, b.j1, 26), iso(b.i1, b.j1, 26))
            h = iso(b.i0 + 0.2, b.j1, 32)
            p.setBrush(QColor("#8f8873"))
            p.drawRect(QRectF(round(h.x()), round(h.y()), 1, 5))
        elif b.kind == "counter":
            for i, col in ((b.i0 + 1.5, "#121212"), (b.i0 + 4.0, "#9fb8c4"), (b.i0 + 6.5, "#121212")):
                p.setPen(QPen(QColor("#000"), 1))
                p.setBrush(tone(col))
                p.drawPolygon(poly(iso(i - 0.35, b.j0 + 0.15, b.h), iso(i + 0.35, b.j0 + 0.15, b.h),
                                   iso(i + 0.35, b.j1 - 0.15, b.h), iso(i - 0.35, b.j1 - 0.15, b.h)))
                if col == "#121212":
                    c = iso(i, cj, b.h)
                    p.setBrush(QColor("#c5282c") if int(t * 2 + i) % 2 else QColor("#7a1a1c"))
                    p.drawRect(QRectF(round(c.x()) - 1, round(c.y()) - 1, 3, 2))
        elif b.kind == "island":
            for k in range(3):
                bowl = iso(b.i0 + 0.5 + k * 0.7, cj, b.h)
                p.setPen(QPen(QColor("#000"), 1))
                p.setBrush(tone(("#ffc91f", "#fffdf4", "#c5282c")[k]))
                p.drawRect(QRectF(round(bowl.x()) - 2, round(bowl.y()) - 2, 4, 2))
        elif b.kind == "coffee_counter":
            self._box(p, Box(b.i0 + 0.4, b.i0 + 1.0, b.j0 + 0.05, b.j1 - 0.05, 14, "#2b2b2b", "#121212", "#1d1d1d", z=b.h))
            light = iso(b.i0 + 1.0, cj, b.h + 9)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#c5282c") if int(t * 3) % 2 else QColor("#ffc91f"))
            p.drawRect(QRectF(round(light.x()) - 1, round(light.y()), 2, 2))
            steam = iso(b.i0 + 1.4, cj, b.h + 4)
            p.setBrush(QColor(255, 255, 255, 170))
            for k in range(3):
                s = (t * 0.8 + k / 3) % 1.0
                p.drawRect(QRectF(round(steam.x()) + (k % 2), round(steam.y() - 4 - 10 * s), 1, 2))
        elif b.kind == "sofa":
            p.setPen(QPen(QColor(0, 0, 0, 80), 1))
            p.drawLine(iso(0.35, cj, b.h), iso(b.i1, cj, b.h))
        elif b.kind == "reception":
            bell = iso(ci, cj, b.h)
            p.setPen(QPen(QColor("#000"), 1))
            p.setBrush(QColor(theme.YELLOW))
            p.drawRect(QRectF(round(bell.x()) - 2, round(bell.y()) - 3, 4, 3))
        elif b.kind == "printer":
            top = iso(ci, cj, b.h)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#fffdf4"))
            p.drawRect(QRectF(round(top.x()) - 4, round(top.y()) - 2, 8, 2))
        elif b.kind == "cooler":
            top = iso(ci, cj, b.h)
            p.setPen(QPen(QColor("#1f5f99"), 1))
            p.setBrush(QColor(120, 190, 255))
            p.drawRect(QRectF(round(top.x()) - 4, round(top.y()) - 10, 8, 10))

    # desks and cats --------------------------------------------------------------------
    def _selector(self, p: QPainter, c: QPointF) -> None:
        p.setPen(QPen(QColor(theme.YELLOW), 1))
        p.setBrush(QColor(255, 201, 31, 80))
        x, y = round(c.x()), round(c.y())
        p.drawPolygon(QPolygonF([QPointF(x - 12, y), QPointF(x, y - 6), QPointF(x + 12, y), QPointF(x, y + 6)]))

    def _station(self, p: QPainter, w: Worker, t: float) -> None:
        a = 0.5
        if w.key in (self.selected, self.hover) and w.mode == "desk":
            self._selector(p, iso(*w.seat))
        si, sj = w.seat
        self._box(p, Box(si - 0.25, si + 0.15, sj - 0.25, sj + 0.15, 6, "#2b2b2b", "#121212", "#1d1d1d"))
        anim = w.desk_anim(t) if w.mode == "desk" else None
        rect = self.cat_rect(w, t)
        k = sprites.frame_at(anim, t, w.phase) if anim else 0
        if anim:
            if w.state == "running":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 220, 90, 70))
                p.drawRect(rect.adjusted(6, 4, -2, 0))
            pixel.blit(p, sprites.frame(w.coat, anim, k, "body"), rect)
        self._box(p, Box(w.ci - a, w.ci + a, w.cj - a, w.cj + a, DESK_H, *WOOD))
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.drawLine(iso(w.ci - a + 0.15, w.cj + a, 5), iso(w.ci + a - 0.15, w.cj + a, 5))
        self._box(p, Box(w.ci - 0.38, w.ci - 0.08, w.cj - 0.42, w.cj - 0.02, 1, "#2b2b2b", "#121212", "#1a1a1a", z=DESK_H))
        if w.state == "running" and w.mode == "desk" and int(t * 10) % 2:
            key = iso(w.ci - 0.23, w.cj - 0.22, DESK_H + 1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.YELLOW))
            p.drawRect(QRectF(round(key.x()), round(key.y()), 2, 1))
        if anim:
            pixel.blit(p, sprites.frame(w.coat, anim, k, "paws"), rect)
        mug = iso(w.ci - 0.2, w.cj + 0.28, DESK_H)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#fffdf4") if w.coat % 2 else QColor(theme.YELLOW))
        p.drawRect(QRectF(round(mug.x()) - 1, round(mug.y()) - 3, 3, 3))
        self._monitor(p, w, t)

    def _monitor(self, p: QPainter, w: Worker, t: float) -> None:
        j = w.cj - 0.3
        i0, i1 = w.ci - 0.02, w.ci + 0.44
        z0, z1 = DESK_H + 3, DESK_H + 15
        stand = iso((i0 + i1) / 2, j + 0.05, DESK_H)
        p.setPen(QPen(QColor("#000"), 1))
        p.setBrush(QColor("#2b2b2b"))
        p.drawRect(QRectF(round(stand.x()) - 1, round(stand.y()) - 3, 2, 3))
        p.setBrush(QColor("#1a1a1a"))
        p.drawPolygon(poly(iso(i0, j, z0), iso(i1, j, z0), iso(i1, j, z1), iso(i0, j, z1)))
        if w.state == "running":
            col = theme.YELLOW if int(t * 4) % 2 else "#fff1a8"
        elif w.state == "done":
            col = getattr(theme, status_tone(w.status))
        else:
            col = "#8f8873" if w.mode == "desk" else "#555555"
        c = iso((i0 + i1) / 2, j, (z0 + z1) / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawRect(QRectF(round(c.x()) - 2, round(c.y()) - 2, 4, 4))

    def _roamer(self, p: QPainter, w: Worker, t: float) -> None:
        if w.key in (self.selected, self.hover):
            self._selector(p, iso(w.i, w.j, w.z))
        anim = w.anim(t)
        k = sprites.frame_at(anim, t, w.phase)
        rect = self.cat_rect(w, t)
        foot = iso(w.i, w.j, w.z)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRect(QRectF(round(foot.x()) - 6, round(foot.y()) - 1, 12, 2))
        flip = w.flip if anim == "walk" else bool(w.spot and anim == "eat" and w.spot.flip)
        pixel.blit(p, sprites.frame(w.coat, anim, k, "body", flip), rect)
        if anim not in sprites.SIDE and anim != "loaf":
            pixel.blit(p, sprites.frame(w.coat, anim, k, "paws"), rect)
        if anim == "happy" and w.spot and ("ball" in w.spot.doing or "yarn" in w.spot.doing):
            ball = "ball" in w.spot.doing
            hop = abs(math.sin(t * 5)) * 8 if ball else 0
            pt = iso(w.i + 0.4 + (0 if ball else 0.1 * math.sin(t * 3)), w.j + 0.25, hop)
            p.setPen(QPen(QColor("#000"), 1))
            p.setBrush(QColor("#c5282c" if ball else "#5aa8e0"))
            p.drawRect(QRectF(round(pt.x()) - 2, round(pt.y()) - 4, 4, 4))

    def _bubble(self, p: QPainter, w: Worker, t: float) -> None:
        rect = self.cat_rect(w, t)
        anim = w.anim(t)
        x, y = rect.center().x() + 4, rect.top() + 1
        if anim in ("sleep", "loaf"):
            for k in range(2):
                s = ((t * 0.6 + w.phase) + k / 2) % 1.0
                col = QColor("#fff1a8" if theme.is_dark() else "#121212")
                col.setAlpha(int(255 * (1 - s)))
                glyph(p, "z", x + 4 + 5 * s, y - 2 - 10 * s, col)
            return
        kind, col = "", "#121212"
        if w.mode == "desk":
            if w.state == "running":
                kind = "spin"
            elif w.state == "queued":
                kind = "dots"
            elif w.state == "done":
                kind = {Status.PASSED: "check", Status.FAILED: "x", Status.WARNING: "!"}.get(w.status, "?")
                col = {Status.PASSED: "#1d8a4b", Status.FAILED: "#c5282c", Status.WARNING: "#b36f00"}.get(w.status, "#555555")
        elif w.mode == "spot" and w.spot and w.spot.bubble and int(t / 3 + w.phase * 3) % 2 == 0:
            kind = w.spot.bubble
            col = "#c5282c" if kind == "heart" else "#121212"
        elif w.mode == "walk" and w.hurry:
            kind, col = "!", "#b36f00"
        if not kind:
            return
        bx, by = round(x), round(y - 12 + (1 if int(t * 2 + w.phase * 4) % 2 else 0))
        p.setPen(QPen(QColor("#000000"), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(QRectF(bx, by, 9, 9))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawRect(QRectF(bx + 1, by + 10, 2, 1))
        p.drawRect(QRectF(bx, by + 11, 1, 1))
        if kind == "spin":
            for k, (dx, dy) in enumerate(((2, 2), (5, 2), (5, 5), (2, 5))):
                p.setBrush(QColor(theme.YELLOW_DEEP) if int(t * 8) % 4 == k else QColor("#cccccc"))
                p.drawRect(QRectF(bx + dx, by + dy, 2, 2))
        elif kind == "dots":
            p.setBrush(QColor("#555555"))
            for k in range(3):
                lift = 1 if int(t * 5) % 3 == k else 0
                p.drawRect(QRectF(bx + 2 + k * 2, by + 5 - lift, 1, 1))
        else:
            glyph(p, kind, bx + 2, by + 2, col)

    # full-resolution labels --------------------------------------------------------------
    def _overlay(self, p: QPainter, t: float) -> None:
        z = self.zoom
        p.setRenderHint(QPainter.Antialiasing, False)
        signs = {"office": (1.6, 7.4), "kitchen": (17.8, 7.4), "lobby": (1.6, 19.4), "coffee": (9.6, 19.4),
                 "playground": (17.8, 19.4), "hallway": (15.0, 9.0)}
        p.setFont(pixel.font(max(11, int(5.5 * z)), bold=True))
        fm = p.fontMetrics()
        for key, (i, j) in signs.items():
            name = zone_name(key).upper()
            pt = self.to_screen(iso(i, j))
            w = fm.horizontalAdvance(name) + 14
            r = QRectF(round(pt.x() - w / 2), round(pt.y() - 9), w, fm.height() + 2)
            p.setPen(QPen(QColor("#000"), 2))
            p.setBrush(QColor("#121212"))
            p.drawRect(r)
            p.setPen(QColor(theme.YELLOW))
            p.drawText(r, Qt.AlignCenter, name)
        if z >= 2:
            p.setFont(pixel.font(max(10, int(4.6 * z))))
            fm = p.fontMetrics()
            for w in self.workers:
                pt = self.to_screen(iso(w.ci + 0.5, w.cj + 0.5, 0))
                text = SHORT.get(w.key, w.module)
                width = fm.horizontalAdvance(text) + 10
                r = QRectF(round(pt.x() - width / 2), round(pt.y() + 2), width, fm.height())
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 200))
                p.drawRect(r)
                col = QColor("#f4f1e6")
                if w.state == "done":
                    col = QColor({Status.PASSED: "#4ade80", Status.FAILED: "#ff6b6b",
                                  Status.WARNING: "#ffb13b"}.get(w.status, "#cccccc"))
                elif w.state == "running":
                    col = QColor(theme.YELLOW)
                p.setPen(col)
                p.drawText(r, Qt.AlignCenter, text)
        p.setFont(pixel.font(max(12, int(5.5 * z)), bold=True))
        fm = p.fontMetrics()
        for key in {self.hover, self.selected} - {None}:
            w = self.by_key[key]
            rect = self.cat_rect(w, t)
            pt = self.to_screen(QPointF(rect.center().x(), rect.top()))
            width = fm.horizontalAdvance(w.cat_name) + 12
            r = QRectF(round(pt.x() - width / 2), round(pt.y() - fm.height() - 6), width, fm.height() + 2)
            pixel.panel(p, r, theme.YELLOW, "#000000", QColor(0, 0, 0, 140), step=2, width=2)
            p.setPen(QColor("#000"))
            p.drawText(r, Qt.AlignCenter, w.cat_name)

    # ------------------------------------------------------------------ interaction
    def _hit(self, pos) -> Optional[str]:
        pt = self.to_art(QPointF(pos))
        t = self.now()
        best, depth = None, -1e9
        for w in self.workers:
            r = self.cat_rect(w, t).adjusted(4, 2, -4, 0)
            d = (w.i + w.j) if w.mode != "desk" else (w.ci + w.cj)
            desk = QRectF(iso(w.ci - 0.5, w.cj + 0.5).x(), iso(w.ci - 0.5, w.cj - 0.5, DESK_H).y(), TW, TH + DESK_H)
            if (r.contains(pt) or (w.mode == "desk" and desk.contains(pt))) and d > depth:
                best, depth = w.key, d
        return best

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.drag_from is not None:
            delta = QPointF(e.pos()) - self.drag_from
            self.drag_from = QPointF(e.pos())
            self.cam -= delta / self.zoom
            self.follow = None
            self._clamp()
            self.update()
            return
        key = self._hit(e.pos())
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.OpenHandCursor)

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self.hover = None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        key = self._hit(e.pos())
        if key:
            self.page.select(key)
        elif e.button() == Qt.LeftButton:
            self.drag_from = QPointF(e.pos())
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self.drag_from = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.follow = None
        self.set_zoom(self.zoom + (1 if e.angleDelta().y() > 0 else -1), QPointF(e.pos()))

    def resizeEvent(self, _e) -> None:  # noqa: N802
        self._clamp()


class SpritePreview(QWidget):
    def __init__(self, scene: WorkshopScene) -> None:
        super().__init__()
        self.scene = scene
        self.worker: Optional[Worker] = None
        self.setFixedSize(104, 104)
        on_theme(self, self.update)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        r = QRectF(2, 2, self.width() - 8, self.height() - 8)
        pixel.panel(p, r, theme.YELLOW, "#000000", QColor(0, 0, 0, 160), step=4, width=2)
        if self.worker:
            t = self.scene.now()
            anim = self.worker.anim(t)
            flip = self.worker.flip if anim == "walk" else False
            k = sprites.frame_at(anim, t, self.worker.phase)
            target = QRectF(r.left() + 2, r.top() - 2, 96, 96)
            pixel.blit(p, sprites.frame(self.worker.coat, anim, k, "body", flip, 32), target)
            if anim not in sprites.SIDE and anim != "loaf":
                pixel.blit(p, sprites.frame(self.worker.coat, anim, k, "paws", False, 32), target)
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
        scene_card, sc = card(margins=6, spacing=6, name="paperDesk")
        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.scene = WorkshopScene(self)
        for icon_name, tip, slot in (("zoom_out", "Zoom out", lambda: self.scene.set_zoom(self.scene.zoom - 1)),
                                     ("zoom_in", "Zoom in", lambda: self.scene.set_zoom(self.scene.zoom + 1)),
                                     ("fit", "Show the whole building", self.scene.fit)):
            b = set_icon(QPushButton(), icon_name)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            tools.addWidget(b)
        tools.addWidget(label("Drag to explore · scroll to zoom · click a cat", "muted"))
        tools.addStretch(1)
        sc.addLayout(tools)
        sc.addWidget(self.scene, 1)
        row.addWidget(scene_card, 1)

        side = QVBoxLayout()
        side.setSpacing(12)
        info, il = card(spacing=8)
        info.setFixedWidth(270)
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
        self.meter = Meter(16)
        il.addWidget(self.meter)
        self.cat_doing = label("", wrap=True)
        il.addWidget(self.cat_doing)
        self.cat_desc = label("", "muted", wrap=True)
        il.addWidget(self.cat_desc)
        side.addWidget(info)

        crew, cl = card(spacing=6)
        crew.setFixedWidth(270)
        cl.addLayout(section_title(f"Crew · {len(self.scene.workers)} cats", "grid"))
        cl.addWidget(label("One cat per testing module. Free cats explore the hallways and rooms. Click a name to "
                           "follow that cat.", "muted", wrap=True))
        self.roster = QListWidget()
        self.roster.setObjectName("outline")
        self.roster.setIconSize(QSize(32, 32))
        for w in self.scene.workers:
            item = QListWidgetItem(self._portrait(w), "")
            item.setData(Qt.UserRole, w.key)
            self.roster.addItem(item)
        self.roster.itemClicked.connect(self._roster_clicked)
        cl.addWidget(self.roster, 1)
        buttons = QHBoxLayout()
        self.demo_btn = QPushButton("Demo")
        self.demo_btn.setToolTip("Animates a pretend run. Nothing is tested and no project is needed.")
        set_icon(self.demo_btn, "play")
        self.demo_btn.clicked.connect(self.play_demo)
        self.recall_btn = QPushButton("Recall")
        self.recall_btn.setToolTip("Call every cat back to its desk for a while.")
        set_icon(self.recall_btn, "dashboard")
        self.recall_btn.clicked.connect(self.scene.recall_all)
        buttons.addWidget(self.demo_btn)
        buttons.addWidget(self.recall_btn)
        cl.addLayout(buttons)
        side.addWidget(crew, 1)
        row.addLayout(side)
        self.body.addLayout(row, 1)

        self._last_roster = 0.0
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(120)
        self.select(self.scene.workers[0].key)

    @staticmethod
    def _portrait(w: Worker) -> QIcon:
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        sprites.draw_preview(p, w.coat, "idle", 0, QRectF(0, 0, 64, 64))
        p.end()
        return QIcon(pm)

    def _roster_clicked(self, item: QListWidgetItem) -> None:
        key = item.data(Qt.UserRole)
        self.select(key, False)
        self.scene.focus(key)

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
        self.cat_doing.setText(f"Now: {w.doing(self.scene.now())}.")
        desc = w.description + ("  Needs the running application." if w.live else "")
        if w.summary:
            desc += f"\n\nLast result: {w.summary}"
        self.cat_desc.setText(desc)

    def _tick(self) -> None:
        if not self.isVisible():
            return
        self.preview.update()
        t = self.scene.now()
        if t - self._last_roster > 0.6:
            self._last_roster = t
            for row in range(self.roster.count()):
                item = self.roster.item(row)
                w = self.scene.by_key[item.data(Qt.UserRole)]
                text = f"{w.cat_name} · {SHORT.get(w.key, w.module)}\n{w.where()}"
                if item.text() != text:
                    item.setText(text)
            self._details()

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

    def play_demo(self) -> None:
        if self.main.is_busy():
            return
        keys = [w.key for w in self.scene.workers if random.random() < 0.8] or [self.scene.workers[0].key]
        self.begin(keys)
        self.demo_queue = keys
        self.demo_current = None
        self.demo_timer.start(1600)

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

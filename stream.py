"""One scroll surface for reflowed books and original documents."""

from bisect import bisect_right
from itertools import accumulate
from math import exp
from time import monotonic
from PyQt6.QtCore import pyqtSignal, QTimer
from PyQt6.QtWidgets import QWidget
from sheet import Sheet


def readingPath(boxes, height):
    """Map word progress onto a continuous path through the rendered lines.

    Each line spans the midpoints to its neighbours. Allocate that distance
    by word width so the page can move even while reading one long line.
    """
    lines = []
    path = [[None, None] for _ in boxes]
    for i, rects in enumerate(boxes):
        for r in rects:
            y = r.center().y()
            if not lines or abs(y - lines[-1][0]) > max(3, r.height() * 0.45):
                lines.append((y, r.height(), []))
            lines[-1][2].append((i, max(1, r.width())))
    for j, (y, lineHeight, words) in enumerate(lines):
        # Bound the influence of figures, page margins and column breaks.
        prev = lines[j - 1][0] if j else 0
        after = lines[j + 1][0] if j + 1 < len(lines) else height
        top = y - min(lineHeight * 1.35, max(0, y - prev) * 0.5)
        bottom = y + min(lineHeight * 1.35, max(0, after - y) * 0.5)
        step = (bottom - top) / sum(w for _, w in words)
        for i, width in words:
            if path[i][0] is None:
                path[i][0] = top
            top += step * width
            path[i][1] = top
    return path


class Stream(QWidget):
    picked = pyqtSignal(int, int)

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.bar = ui.area.verticalScrollBar()
        self.tiles = {}
        self.layoutKey = None
        self.heights = []
        self.offsets = []
        self.detached = False
        self.busy = False
        self.bar.valueChanged.connect(self.scrolled)
        self.resetMotion()
        self.idle = QTimer(self, interval=140, singleShot=True)
        self.idle.timeout.connect(self.remember)

    @property
    def page(self):
        return self.ui.book.page(self.ui.live.page) if self.ui.book else None

    @property
    def boxes(self):
        t = self.tiles.get(self.ui.live.page)
        return t.boxes if t else []

    @property
    def pdf(self):
        return self.ui.prefs["mode"] == "PDF"

    def index(self, y):
        return max(0, min(len(self.heights) - 1, bisect_right(self.offsets, y) - 1))

    def arrange(self):
        u = self.ui
        vp = u.area.viewport()
        key = (
            u.book,
            vp.width(),
            vp.height(),
            *(
                u.prefs[k]
                for k in ("mode", "size", "lead", "width", "font", "zoom", "clean")
            ),
        )
        if key != self.layoutKey:
            self.busy = True
            self.resetMotion()
            self.idle.stop()
            self.layoutKey = key
            for tile in self.tiles.values():
                tile.hide()
                tile.deleteLater()
            self.tiles = {}
            self.heights = [max(500, vp.height() + 160)] * u.book.n
            self.offsets = list(accumulate(self.heights, initial=0))
            self.busy = False
            self.follow(True)
        else:
            self.repaintVisible()

    def tile(self, i):
        if i not in self.tiles:
            t = Sheet(self.ui)
            t.setParent(self)
            t.arrange(i)
            t.readingPath = readingPath(t.boxes, t.height())
            t.picked.connect(lambda word, pg=i: self.picked.emit(word, pg))
            self.tiles[i] = t
            self.heights[i] = t.height()
            self.offsets = list(accumulate(self.heights, initial=0))
        return self.tiles[i]

    def fill(self, i, inside):
        # Keep the viewport pinned to this exact offset in the anchor page
        # while nearby estimated heights are replaced by measured ones.
        self.busy = True
        try:
            h = self.ui.area.viewport().height()
            here = self.tile(i)
            inside = min(here.height() - 1, inside)
            start = i
            while start and self.offsets[i] + inside - self.offsets[start] < 250:
                start -= 1
                self.tile(start)
            end = i
            while (
                end + 1 < len(self.heights)
                and self.offsets[end + 1] - self.offsets[i] - inside < h + 250
            ):
                end += 1
                self.tile(end)
            top = max(0, min(self.offsets[-1] - h, self.offsets[i] + inside))
            while start and self.offsets[start] > top:
                start -= 1
                self.tile(start)
                top = max(0, min(self.offsets[-1] - h, self.offsets[i] + inside))
            self.setFixedSize(
                max(340, self.ui.area.viewport().width()), max(h, self.offsets[-1])
            )
            for n, t in list(self.tiles.items()):
                if n < start - 1 or n > end + 1:
                    t.hide()
                    t.deleteLater()
                    del self.tiles[n]
                else:
                    t.move(0, self.offsets[n])
                    t.show()
            self.bar.setValue(round(top))
        finally:
            self.busy = False

    def scrollTo(self, y):
        if self.busy or not self.heights:
            return
        i = self.index(y)
        self.fill(i, y - self.offsets[i])

    def scrolled(self, y):
        if self.busy or not self.heights or self.layoutKey[0] is not self.ui.book:
            return
        self.resetMotion()
        self.scrollTo(y)
        if self.ui.live.active or self.detached:
            # Small adjustments choose a new reading height. Looking farther
            # away gives the user time to browse before following again.
            y = self.spokenY()
            h = self.ui.area.viewport().height()
            self.detached = y is None or not 0 <= y - self.bar.value() < h
            self.ui.catchup.setVisible(self.detached)
            self.resumeAt = monotonic() + (2.0 if self.detached else 0.16)
        else:
            self.idle.start()

    def spokenY(self):
        v = self.ui.live
        t = self.tiles.get(v.page)
        if not t or not 0 <= v.word < len(t.readingPath):
            return None
        start, end = t.readingPath[v.word]
        if start is None:
            return None
        return self.offsets[v.page] + start + (end - start) * v.wordFraction()

    def remember(self):
        # Silent reading updates resume position without starting narration.
        u = self.ui
        if not u.book or u.live.active or self.detached or not self.heights:
            return
        y = self.bar.value()
        i = self.index(y + min(60, u.area.viewport().height() // 6))
        t = self.tiles.get(i)
        if not t:
            return
        k = next(
            (
                n
                for n, boxes in enumerate(t.boxes)
                if boxes and boxes[0].bottom() + self.offsets[i] >= y + 6
            ),
            max(0, len(t.boxes) - 1),
        )
        if (u.live.page, u.live.word) != (i, k):
            u.highlight = False
            u.live.reset(u.book, i, k, False)
            u.saveTimer.start()
            u.refresh()

    def resetMotion(self):
        self.resumeAt = None
        self.anchor = 0.36
        self.returning = False
        self.lastFrame = None
        self.leadIn = None
        self.fractional = 0.0
        self.velocity = 0.0
        self.lastClock = None

    def follow(self, force=False):
        if not self.heights:
            return
        if force:
            self.resetMotion()
            self.idle.stop()
            self.detached = False
            self.ui.catchup.hide()
        if self.detached:
            return
        v = self.ui.live
        i, k = v.page, v.word
        if force or i not in self.tiles:
            self.resetMotion()
            tile = self.tile(i)
            h = self.ui.area.viewport().height()
            target = (
                tile.boxes[k][0].center().y()
                if k < len(tile.boxes) and tile.boxes[k]
                else 0
            )
            self.fill(i, 0 if not k else max(0, round(target - h * 0.36)))

    def roll(self, now):
        v = self.ui.live
        if self.busy or self.bar.isSliderDown() or not v.active or not v.running:
            self.lastFrame = None
            return
        if self.resumeAt is not None and now < self.resumeAt:
            return
        h = max(1, self.ui.area.viewport().height())
        top = self.bar.value()
        y = self.spokenY()
        if self.resumeAt is not None:
            # Avoid animating through many pages after a long drag. Nearby
            # returns use the same velocity filter as ordinary playback.
            if y is None or abs(y - top - h * 0.36) > h * 1.5:
                self.follow(True)
                return
            self.resumeAt = None
            self.detached = False
            self.ui.catchup.hide()
            self.anchor = (
                max(0.12, min(0.78, (y - top) / h)) if 0 <= y - top < h else 0.36
            )
            self.returning = True
        if y is None:
            return
        # Keep the viewport still when audio is buffering, paused or stalled.
        clock = (v.page, v.word, v.visualPos)
        if clock == self.lastClock:
            self.lastFrame = now
            return
        self.lastClock = clock
        dt = (
            min(0.05, max(0, now - self.lastFrame))
            if self.lastFrame is not None
            else 1 / 60
        )
        self.lastFrame = now
        target = y - h * self.anchor
        # Ease down from the start of a book, except when returning from
        # a look ahead where we need to move back towards the narration.
        if self.leadIn is None and not self.returning:
            self.leadIn = (top, y)
        if self.leadIn is not None:
            origin, first = self.leadIn
            if first - origin < h * self.anchor and y >= first:
                target = max(target, origin + 0.35 * (y - first))
        target = min(self.bar.maximum(), max(0, target))
        error = target - top - self.fractional
        # Allow deliberate backwards jumps in reading order (e.g. columns),
        # but ignore minor baseline changes and punctuation within a line.
        if abs(error) < 1 or error >= 0:
            self.returning = False
        if error < 0 and not self.returning and y - top > h * 0.12:
            error = 0
        # Low-pass filter velocity, retaining subpixel travel between frames.
        # The time constants are in seconds and independent of refresh rate.
        tau = 0.30 / max(0.8, min(v.speed, 2.0))
        limit = h * 1.1
        wanted = max(-limit, min(limit, error / tau))
        self.velocity += (wanted - self.velocity) * (1 - exp(-dt / (0.24 * tau)))
        step = self.velocity * dt
        if error * step < 0:
            step = 0
        step = max(min(error, 0), min(max(error, 0), step))
        self.fractional += step
        pixels = round(self.fractional)
        if pixels:
            self.fractional -= pixels
            self.scrollTo(top + pixels)

    def paintProgress(self):
        self.roll(monotonic())
        u = self.ui
        if not (u.prefs["fill"] and u.live.active and u.live.running):
            return
        tile = self.tiles.get(u.live.page)
        if tile and u.live.word < len(tile.boxes):
            for r in tile.boxes[u.live.word]:
                pad = max(4, round(r.height() * 0.18))
                tile.update(r.adjusted(-pad, -pad, pad, pad).toAlignedRect())

    def repaintVisible(self):
        for tile in self.tiles.values():
            tile.update()

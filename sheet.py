import math, unicodedata
from functools import lru_cache
from PyQt6.QtGui import QLinearGradient, QBrush
from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import (
    QFont,
    QPainter,
    QColor,
    QTextLayout,
    QTextOption,
    QImage,
    QPen,
    QFontMetricsF,
    QPixmap,
)
import pymupdf

THEMES = {
    "Paper": (
        "#FAF8F2",
        "#272E29",
        "#68716C",
        "#216659",
        "#E4EBE3",
        "#FFDA81",
        "#E0DED4",
        "#F1EFE7",
    ),
    "White": (
        "#FFFFFF",
        "#192731",
        "#67707D",
        "#285E7D",
        "#E5EFF8",
        "#FFD981",
        "#DFE5E8",
        "#F0F4F6",
    ),
    "Dusk": (
        "#202724",
        "#EBEBDF",
        "#ADB9B3",
        "#8BD2B0",
        "#30483F",
        "#846325",
        "#404843",
        "#2B3430",
    ),
    "Ink": (
        "#121319",
        "#EAE6EE",
        "#AEADBD",
        "#C8BBFC",
        "#343046",
        "#724F82",
        "#343440",
        "#22212C",
    ),
}
FONTS = [
    "Source Serif 4",
    "Literata",
    "Lora",
    "EB Garamond",
    "Atkinson Hyperlegible",
    "DM Sans",
    "Georgia",
    "Palatino Linotype",
    "Segoe UI",
    "Cambria",
]


def font(family, px, weight=400, spacing=0):
    f = QFont(family)
    f.setPixelSize(round(px))
    f.setWeight(QFont.Weight(weight))
    f.setKerning(True)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def highlightColor(ui):
    selection = ui.prefs["highlightColor"]
    color = QColor(selection)
    return color if color.isValid() else QColor(ui.colors[3])


@lru_cache(maxsize=64)
def spokenColor(name, light):
    # Keep the chosen hue, bringing very light or dark colors into a
    # readable contrast range on the selected background.
    c = QColor(name)
    h, s, l, _ = c.getHslF()
    if s < 0.08:
        return QColor("#555555" if light else "#dddddd")
    s = max(0.52, s)
    l = max(0.27, min(0.47, l)) if light else max(0.67, min(0.8, l))
    while True:
        c = QColor.fromHslF(h, s, l)
        values = (c.redF(), c.greenF(), c.blueF())
        lum = sum(
            weight * ((val + 0.055) / 1.055) ** 2.4
            for weight, val in zip((0.2126, 0.7152, 0.0722), values)
        )
        if light and lum > 0.168 and l > 0.15:
            l -= 0.015
        elif not light and lum < 0.36 and l < 0.90:
            l += 0.015
        else:
            return c


def rtl(text):
    for c in text:
        direction = unicodedata.bidirectional(c)
        if direction in ("R", "AL", "L"):
            return direction != "L"
    return False


def inkRange(start, end, brush):
    r = QTextLayout.FormatRange()
    r.start = start
    r.length = end - start
    r.format.setForeground(brush)
    return r


class Sheet(QWidget):
    picked = pyqtSignal(int)

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.page = None
        self.boxes = []
        self.layouts = []
        self.over = -1
        self.pix = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def arrange(self, index):
        u = self.ui
        if not u.book:
            return
        self.over = -1
        self.page = p = u.book.page(index)
        self.boxes = [[] for _ in p.words]
        self.layouts = []
        self.pix = None
        self.ornament = None
        vp = u.area.viewport()
        w = max(340, vp.width())
        height = vp.height()
        self.pdf = u.prefs["mode"] == "PDF" or not p.words
        if self.pdf:
            self.raster(w, height)
            return
        size = u.prefs["size"]
        lead = u.prefs["lead"]
        family = u.prefs["font"]
        scale = {
            "EB Garamond": 1.12,
            "Literata": 0.96,
            "Lora": 0.96,
            "Atkinson Hyperlegible": 0.94,
            "DM Sans": 0.95,
        }.get(family, 1)
        col = min(w - 80, u.prefs["width"] * size)
        x = (w - col) / 2
        y = 30 if index == 0 else 9
        title = p.paras and p.paras[0].style == "title"
        if title:
            y += 25
            self.ornament = (w * 0.5, y - 4)
            y += 22
        for j, para in enumerate(p.paras):
            kind = para.style
            main = kind == "title" and j < 2
            ishead = kind in ("head", "title")
            if j > 0:
                y += size * (
                    0.79 if ishead else 0.31 if p.paras[j - 1].style == "head" else 0.67
                )
            titlepx = min(57, size * 1.9)
            px = (
                titlepx
                if main
                else size * 1.15
                if ishead
                else size * 0.70
                if kind == "small"
                else size
            )
            f = font(
                "DM Sans" if kind == "small" else family,
                px * scale,
                600 if ishead else 500 if kind == "small" else 400,
                1.6 if kind == "small" else (-0.75 if main else 0),
            )
            start = para.start
            number = (
                para.stop - start > 1
                and p.words[start].text.strip(",.").isdigit()
                and len(p.words[start].text) <= 2
                and ishead
                and x > 55
            )
            if number:
                n = p.words[start].text
                nf = font("DM Sans", size * 0.65, 600)
                ww = QFontMetricsF(nf).horizontalAdvance(n)
                self.boxes[start].append(QRectF(x - ww - 14, y + size * 0.36, ww, size))
                self.layouts.append((n, nf, self.boxes[start][0], start))
                start += 1
            pieces = []
            spans = []
            fragments = []
            idx = 0
            for k in range(start, para.stop):
                word = p.words[k].text
                pieces.append(word)
                stop = idx + len(word.encode("utf-16-le")) // 2
                spans.append((idx, stop, k))
                idx = stop + 1
            txt = " ".join(pieces)
            layout = QTextLayout(txt, f)
            opt = QTextOption()
            opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            opt.setUseDesignMetrics(True)
            layout.setTextOption(opt)
            layout.setCacheEnabled(True)
            layout.beginLayout()
            pos = 0
            yy = 0
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(col)
                xx = (col - line.naturalTextWidth()) / 2 if main else 0
                line.setPosition(QPointF(xx, yy))
                lo = line.textStart()
                hi = lo + line.textLength()
                while pos < len(spans) and spans[pos][0] < hi:
                    a, b, k = spans[pos]
                    x1 = line.cursorToX(max(lo, a))[0]
                    x2 = line.cursorToX(min(hi, b))[0]
                    bh = min(line.height(), px * 1.24)
                    self.boxes[k].append(
                        QRectF(
                            x + min(x1, x2),
                            y + yy + (line.height() - bh) / 2,
                            abs(x2 - x1),
                            bh,
                        )
                    )
                    fragments.append((max(lo, a), min(hi, b), k, self.boxes[k][-1]))
                    if b > hi:
                        break
                    pos += 1
                yy += max(line.height(), px * (1.18 if ishead else lead))
            layout.endLayout()
            self.layouts.append((layout, kind, QPointF(x, y), fragments))
            y += yy
            if main:
                y += size * 0.54
        self.setFixedSize(w, math.ceil(y + (155 if index + 1 == u.book.n else 8)))
        self.update()

    def raster(self, w, h):
        page = self.page
        fit = min(w - 60, max(520, h * 1.13)) / page.width
        z = min((w - 22) / page.width, fit * self.ui.prefs["zoom"])
        if self.ui.prefs["zoom"] < 0:
            z = min((h - 30) / page.height, (w - 30) / page.width)
        pg = self.ui.book.doc[page.index]
        k = min(
            2,
            self.devicePixelRatioF() * 1.45,
            4500 / (max(page.width, page.height) * z),
        )
        pix = pg.get_pixmap(
            matrix=pymupdf.Matrix(z * k, z * k), colorspace=pymupdf.csRGB, alpha=False
        )
        self.pix = QPixmap.fromImage(
            QImage(
                pix.samples,
                pix.width,
                pix.height,
                pix.stride,
                QImage.Format.Format_RGB888,
            )
        )
        pw, ph = page.width * z, page.height * z
        x = (w - pw) / 2
        y = 9
        self.paper = QRectF(x, y, pw, ph)
        for i, word in enumerate(page.words):
            self.boxes[i] = [
                QRectF(x + a * z, y + b * z, (c - a) * z, (d - b) * z)
                for a, b, c, d in word.boxes
            ]
        self.setFixedSize(
            w, math.ceil(ph + y + (155 if self.page.index + 1 == self.ui.book.n else 9))
        )
        self.update()

    def hit(self, pt):
        for i, boxes in enumerate(self.boxes):
            if any(r.adjusted(-2, -2, 2, 2).contains(pt) for r in boxes):
                return i
        return -1

    def mouseMoveEvent(self, e):
        self.ui.wake()
        i = self.hit(e.position())
        if self.over != i:
            self.over = i
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if i >= 0
                else Qt.CursorShape.ArrowCursor
            )
            self.update()

    def leaveEvent(self, e):
        self.over = -1
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            i = self.hit(e.position())
            if i >= 0:
                self.picked.emit(i)

    def bands(self, q, start, stop, color, pad):
        q.setBrush(color)
        bands = []
        for group in self.boxes[start:stop]:
            for r in group:
                if (
                    bands
                    and abs(bands[-1].top() - r.top()) < 2
                    and -2 <= r.left() - bands[-1].right() < max(18, r.height() * 0.65)
                ):
                    bands[-1] = bands[-1].united(r)
                else:
                    bands.append(r)
        for r in bands:
            q.drawRoundedRect(r.adjusted(-pad, -1, pad, 1), 4, 4)

    def progress(self):
        """Return the count of completed words, active index and fraction."""
        u = self.ui
        pg, end = u.entry.get("readUntil", (-1, 0))
        count = (
            len(self.boxes)
            if self.page.index < pg
            else end
            if self.page.index == pg
            else 0
        )
        v = u.live
        if (
            v.page == self.page.index
            and v.word < len(self.boxes)
            and (u.highlight or v.active)
            and not v.done
        ):
            return v.word, v.word, v.wordFraction()
        return count, -1, 0.0

    def sweep(self, rect, idx, fraction, ink, pending):
        # Allocate the word duration over its total advance, including wrapped
        # fragments or a word hyphenated across two lines in the original PDF.
        rects = self.boxes[idx]
        distance = fraction * sum(box.width() for box in rects)
        for part in rects:
            if part is rect:
                break
            distance -= part.width()
        width = max(0.01, rect.width())
        if distance >= width:
            return QBrush(ink)
        if distance <= 0:
            return QBrush(pending)
        reverse = rtl(self.page.words[idx].text)
        x = rect.right() - distance if reverse else rect.left() + distance
        span = min(12.0, rect.height() * 0.32, width * 0.24)
        sign = -1 if reverse else 1
        g = QLinearGradient(x - sign * span, 0, x + sign * span * 0.26, 0)
        # A narrow, brighter edge travels through the letter shapes.
        peak = ink.lighter(
            138 if self.pdf or QColor(self.ui.colors[0]).lightnessF() > 0.5 else 125
        )
        g.setColorAt(0, ink)
        g.setColorAt(0.62, peak)
        g.setColorAt(0.79, peak)
        g.setColorAt(1, pending)
        return QBrush(g)

    def fillPDF(self, q, completed, idx, fraction, ink):
        # On a white page Screen leaves white paper unchanged and colors
        # the dark glyphs. Restrict compositing to the actual word bounds.
        q.save()
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        for group in self.boxes[:completed]:
            for rect in group:
                q.fillRect(rect, ink)
        if idx >= 0:
            for rect in self.boxes[idx]:
                q.fillRect(rect, self.sweep(rect, idx, fraction, ink, QColor("black")))
        q.restore()

    def drawInk(self, q, dirty):
        u = self.ui
        completed, idx, fraction = self.progress()
        ink = spokenColor(
            highlightColor(u).name(), self.pdf or QColor(u.colors[0]).lightnessF() > 0.5
        )
        if self.pdf:
            self.fillPDF(q, completed, idx, fraction, ink)
            return
        for lay, kind, origin, spans in self.layouts:
            if isinstance(lay, str):
                brush = QBrush(ink if spans < completed else QColor(u.colors[1]))
                if spans == idx:
                    brush = self.sweep(origin, idx, fraction, ink, QColor(u.colors[1]))
                q.setPen(QPen(brush, 1))
                q.setFont(kind)
                q.drawText(origin, Qt.AlignmentFlag.AlignCenter, lay)
                continue
            if not lay.boundingRect().translated(origin).intersects(QRectF(dirty)):
                continue
            pending = QColor(u.colors[2] if kind == "small" else u.colors[1])
            if spans and spans[-1][2] < completed:
                q.setPen(ink)
                lay.draw(q, origin)
                continue
            q.setPen(pending)
            selections = []
            prefix = 0
            for a, b, k, rect in spans:
                if k < completed:
                    prefix = b
                elif k == idx:
                    selections.append(
                        inkRange(a, b, self.sweep(rect, k, fraction, ink, pending))
                    )
                else:
                    break
            if prefix:
                selections.insert(0, inkRange(0, prefix, QBrush(ink)))
            lay.draw(q, origin, selections)

    def highlights(self, q):
        u = self.ui
        live = u.live
        idx = live.word

        active = (
            self.page.index == live.page
            and idx < len(self.boxes)
            and (u.highlight or live.active)
        )
        if not active:
            return
        color = highlightColor(u)
        # Blend a controlled amount of the selected hue into the paper so
        # high-contrast type is still legible on both light and dark themes.
        h, s, l, _ = color.getHslF()
        if self.pdf or QColor(u.colors[0]).lightnessF() > 0.5:
            color.setHslF(h, s, max(0.52, min(l, 0.71)))
        else:
            color.setHslF(h, s, min(0.55, max(0.41, l)))

        def wash(alpha):
            brush = QColor(color)
            brush.setAlpha(alpha)
            return brush

        q.save()
        q.setPen(Qt.PenStyle.NoPen)
        if self.pdf:
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        a, b = u.book.segment(live.page, idx)
        if u.prefs["phrase"]:
            self.bands(q, a, b, wash(28), 3)
        q.setBrush(wash(135))
        for rect in self.boxes[idx]:
            q.drawRoundedRect(rect.adjusted(-2, -1, 2, 1), 4, 4)
        q.restore()

    def paintEvent(self, e):
        u = self.ui
        bg, ink, muted, accent, tint, mark, border, panel = u.colors
        q = QPainter(self)
        q.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        q.fillRect(e.rect(), QColor(panel if self.pix else bg))
        if not self.page:
            return
        if self.pix:
            q.setPen(QPen(QColor(border), 1))
            q.drawRect(self.paper.adjusted(-1, -1, 1, 1))
            q.drawPixmap(self.paper, self.pix, QRectF(self.pix.rect()))
        elif self.ornament:
            x, y = self.ornament
            q.setPen(QPen(QColor(border), 1))
            q.drawLine(QPointF(x - 55, y), QPointF(x - 16, y))
            q.drawLine(QPointF(x + 16, y), QPointF(x + 55, y))
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(accent))
            for angle in (0, 90, 180, 270):
                q.save()
                q.translate(x, y)
                q.rotate(angle)
                q.rotate(45)
                q.drawEllipse(QRectF(-1.9, 1.1, 3.8, 6.7))
                q.restore()
        if u.prefs["fill"]:
            self.drawInk(q, e.rect())
        else:
            self.highlights(q)
        if 0 <= self.over < len(self.boxes):
            q.setPen(QPen(QColor(accent), 1.2))
            for r in self.boxes[self.over]:
                q.drawLine(r.bottomLeft(), r.bottomRight())
        if u.prefs["fill"]:
            q.end()
            return
        for lay, kind, origin, spans in self.layouts:
            if isinstance(lay, str):
                q.setFont(kind)
                q.setPen(QColor(accent))
                q.drawText(origin, Qt.AlignmentFlag.AlignCenter, lay)
            else:
                q.setPen(QColor(muted if kind == "small" else ink))
                lay.draw(q, origin)
        q.end()

"""Local bookshelf and automatically saved plain-text book drafts."""

import json, html
import uuid
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QSize, QRectF, QSaveFile, QIODevice
from PyQt6.QtGui import QColor, QPainter, QPen, QLinearGradient
from PyQt6.QtWidgets import (
    QFrame,
    QSizePolicy,
    QWidget,
    QStackedWidget,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStyledItemDelegate,
    QStyle,
    QLineEdit,
    QPlainTextEdit,
    QMessageBox,
    QAbstractItemView,
)
from imports import LIBRARY, plain, publish
from art import icon
from sheet import font

DRAFTS = LIBRARY / "Drafts"
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
PALETTE = ("#24564E", "#754240", "#354A65", "#735337", "#4A5140", "#5E4763")


def paintBook(p, rect, title, author="", large=False):
    """A cloth binding for entries without artwork. Does not open book files."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(rect.topLeft())
    p.scale(rect.width() / 184, rect.height() / 252)
    cover = QRectF(0, 0, 184, 252)
    color = QColor(PALETTE[sum(map(ord, title)) % len(PALETTE)])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 26))
    p.drawRoundedRect(cover.translated(3, 4), 6, 6)
    shade = QLinearGradient(0, 0, 184, 0)
    for pos, factor in [(0, 87), (0.03, 112), (0.065, 84), (0.085, 102), (1, 95)]:
        shade.setColorAt(pos, color.lighter(factor))
    p.setBrush(shade)
    p.drawRoundedRect(cover, 5, 5)
    gold = QColor("#E4CC93")
    p.setPen(QPen(gold, 0.85 if large else 2.4))
    p.drawLine(22, 18, 171, 18)
    p.drawLine(22, 234, 171, 234)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.save()
    p.translate(97, 169 if large else 126)
    if not large:
        p.scale(1.65, 1.65)
    for _ in range(12):
        p.rotate(30)
        p.drawEllipse(QRectF(-10, -35, 20, 35))
    p.restore()
    if large:
        p.setPen(QColor("#FFF5DF"))
        area = QRectF(24, 29, 145, 100)
        flags = CENTER | Qt.TextFlag.TextWordWrap
        for size in range(23, 13, -1):
            p.setFont(font("Source Serif 4", size, 600))
            bounds = p.boundingRect(area, flags, title)
            if bounds.height() <= area.height() and bounds.width() <= area.width():
                break
        else:
            title = title[:60].rstrip()
            while title:
                bounds = p.boundingRect(area, flags, title + "…")
                if bounds.height() <= area.height() and bounds.width() <= area.width():
                    break
                title = title[:-1].rstrip()
            title += "…"
        p.setClipRect(area)
        p.drawText(area, flags, title)
        p.setClipping(False)
        p.setFont(font("DM Sans", 10, 600, 0.5))
        p.setPen(gold)
        p.drawText(
            QRectF(24, 209, 145, 18),
            CENTER,
            p.fontMetrics().elidedText(
                author.upper(), Qt.TextElideMode.ElideRight, 143
            ),
        )
    p.restore()


class Cover(QPushButton):
    def __init__(self, entry, back):
        super().__init__()
        self.entry = entry
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(150, 140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Return to " + entry["title"])
        self.clicked.connect(back)

    def paintEvent(self, event):
        p = QPainter(self)
        h = min(270, self.height() - 10, (self.width() - 12) * 252 / 184)
        w = h * 184 / 252
        paintBook(
            p,
            QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h),
            self.entry["title"],
            self.entry.get("author", ""),
            True,
        )
        p.end()


class Row(QStyledItemDelegate):
    def __init__(self, shelf):
        super().__init__(shelf)
        self.shelf = shelf

    def sizeHint(self, option, index):
        return QSize(260, 86)

    def paint(self, p, opt, index):
        _, ink, muted, accent, tint, _, line, _ = self.shelf.ui.colors
        e = index.data(Qt.ItemDataRole.UserRole)
        r = QRectF(opt.rect)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if opt.state & (
            QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected
        ):
            p.setBrush(QColor(tint))
            p.drawRoundedRect(r.adjusted(0, 3, -3, -3), 10, 10)
        else:
            p.fillRect(r.adjusted(12, r.height() - 1, -14, 0), QColor(line))
        p.translate(r.topLeft())
        w = r.width()
        paintBook(p, QRectF(13, 15, 40, 55), e["title"])
        p.setFont(font("Source Serif 4", 18, 600))
        p.setPen(QColor(ink))

        def draw(text, y):
            limit = max(70, int(w - 175))
            p.drawText(
                QRectF(70, y, limit, 26),
                LEFT,
                p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, limit),
            )

        draw(e["title"], 16)
        p.setFont(font("DM Sans", 13))
        p.setPen(QColor(muted))
        draft = "draft" in e
        meta = e.get("author", "")
        kind = "Draft" if draft else Path(e["path"]).suffix[1:].upper()
        draw("   ·   ".join(filter(None, [kind, meta])), 44)
        p.setPen(QColor(accent))
        p.setFont(font("DM Sans", 13, 600))
        if draft:
            status = "Edit"
        elif "progress" in e:
            status = f"{e['progress']}%"
        else:
            status = f"Page {e.get('page', 0) + 1}"
        p.drawText(QRectF(w - 110, 29, 66, 26), RIGHT, status)
        icon("next", muted).paint(p, int(w) - 34, 35, 16, 16)
        p.restore()


class Library(QStackedWidget):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.draft = None
        self.dirty = False
        self.setObjectName("base")
        self.timer = QTimer(self, interval=550, singleShot=True)
        self.timer.timeout.connect(self.saveDraft)
        self.shelf = QWidget()
        self.addWidget(self.shelf)
        root = QVBoxLayout(self.shelf)
        root.setContentsMargins(0, 0, 0, 0)
        header = self.header(root)
        header.addWidget(self.action("Reader", ui.returnReader, "back"))
        header.addStretch()
        header.addWidget(self.action("Add book", ui.choose, "open"))
        header.addWidget(self.action("Paste a link", ui.article, "link"))
        self.new = self.action("New book", self.newBook, "plus", True)
        header.addWidget(self.new)
        main = QWidget()
        main.setMaximumWidth(1100)
        center = QHBoxLayout()
        center.setContentsMargins(18, 0, 18, 0)
        center.addWidget(main)
        root.addLayout(center, 1)
        col = QVBoxLayout(main)
        col.setContentsMargins(32, 28, 32, 25)
        col.setSpacing(22)
        row = QHBoxLayout()
        row.addWidget(self.title("Library", 34))
        self.count = QLabel()
        self.count.setObjectName("status")
        row.addWidget(self.count)
        row.addStretch()
        self.search = QLineEdit()
        self.search.setFixedWidth(235)
        self.search.setPlaceholderText("Search books and authors")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(
            icon("find", ui.colors[2]), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.firstMatch)
        row.addWidget(self.search)
        col.addLayout(row)
        body = QHBoxLayout()
        body.setSpacing(28)
        col.addLayout(body, 1)
        if ui.book:
            card = QFrame()
            card.setObjectName("currentBook")
            card.setStyleSheet(
                "QFrame#currentBook{background:"
                + ui.colors[7]
                + ";border-radius:17px;}"
            )
            card.setFixedWidth(250)
            side = QVBoxLayout(card)
            side.setContentsMargins(20, 22, 20, 22)
            side.setSpacing(11)
            current = QLabel("CONTINUE READING")
            current.setAlignment(CENTER)
            current.setStyleSheet(
                "font:600 11px 'DM Sans';letter-spacing:1.5px;color:"
                + ui.colors[3]
                + ";"
            )
            side.addWidget(current)
            side.addWidget(Cover(ui.entry, ui.returnReader), 1)
            status = QLabel(
                f"Page {ui.live.page + 1} of {ui.book.n}   ·   {ui.entry.get('progress', 0)}%"
            )
            status.setAlignment(CENTER)
            status.setObjectName("status")
            side.addWidget(status)
            side.addWidget(self.action("Continue", ui.returnReader, "book", True))
            body.addWidget(card)
        right = QVBoxLayout()
        right.setSpacing(7)
        body.addLayout(right, 1)
        strip = QHBoxLayout()
        strip.addWidget(self.title("All books", 21))
        strip.addStretch()
        self.order = self.action("Recent first", self.sort, "down")
        self.alpha = False
        strip.addWidget(self.order)
        right.addLayout(strip)
        self.list = QListWidget()
        self.list.setItemDelegate(Row(self))
        self.list.setMouseTracking(True)
        self.list.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setUniformItemSizes(True)
        self.list.itemClicked.connect(self.openItem)
        self.list.itemActivated.connect(self.openItem)
        right.addWidget(self.list, 1)
        self.empty = QLabel("No matching books")
        self.empty.setObjectName("status")
        self.empty.setAlignment(CENTER)
        right.addWidget(self.empty, 1)
        self.makeEditor()
        self.reload()

    def action(self, text, callback, symbol="", primary=False):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(37)
        if primary:
            b.setObjectName("primary")
        if symbol:
            b.setIcon(icon(symbol, self.ui.colors[0 if primary else 3]))
            b.setIconSize(QSize(18, 18))
        b.clicked.connect(lambda: callback())
        return b

    def title(self, text, size):
        caption = QLabel(text)
        caption.setStyleSheet(f"font:600 {size}px 'Source Serif 4';")
        return caption

    def header(self, root):
        top = QFrame()
        top.setObjectName("top")
        top.setFixedHeight(67)
        root.addWidget(top)
        row = QHBoxLayout(top)
        row.setContentsMargins(25, 0, 30, 0)
        row.setSpacing(14)
        return row

    def reload(self):
        books = self.ui.db["books"]
        ids = dict.fromkeys([*self.ui.hist, *reversed(books)])
        rows = [books[i] for i in ids if i in books]
        known = {str(Path(e["path"]).absolute()).casefold() for e in rows}
        for p in LIBRARY.glob("*.epub"):
            if str(p.absolute()).casefold() not in known:
                rows.append(dict(title=p.stem.rsplit(" - ", 1)[0], path=str(p)))
        self.rows = []
        for p in sorted(
            DRAFTS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
        ):
            try:
                data = json.loads(p.read_text("utf8"))
                self.rows.append(
                    dict(
                        title=data["title"].strip() or "Untitled book",
                        author=data["author"],
                        draft=str(p),
                    )
                )
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        self.rows.extend(rows)
        self.count.setText(
            f"  {len(self.rows)} " + ("book" if len(self.rows) == 1 else "books")
        )
        self.filter()

    def sort(self):
        self.alpha = not self.alpha
        self.order.setText("Title A–Z" if self.alpha else "Recent first")
        self.filter()

    def filter(self):
        q = self.search.text().casefold().strip()
        self.list.clear()
        rows = (
            sorted(self.rows, key=lambda e: e["title"].casefold())
            if self.alpha
            else self.rows
        )
        for e in rows:
            if q not in (e["title"] + " " + e.get("author", "")).casefold():
                continue
            item = QListWidgetItem(e["title"])
            item.setData(Qt.ItemDataRole.UserRole, e)
            item.setToolTip("<qt>" + html.escape(e["title"]) + "</qt>")
            self.list.addItem(item)
        self.empty.setVisible(not self.list.count())
        self.list.setVisible(bool(self.list.count()))

    def firstMatch(self):
        if self.list.count():
            self.openItem(self.list.item(0))

    def openItem(self, item):
        if self.draft or self.ui.shelf is not self:
            return
        e = item.data(Qt.ItemDataRole.UserRole)
        if "draft" in e:
            self.editDraft(Path(e["draft"]))
        elif e is self.ui.entry or (
            self.ui.book and e["path"] == self.ui.entry["path"]
        ):
            self.ui.returnReader()
        elif not Path(e["path"]).is_file():
            QMessageBox.information(
                self,
                "Book unavailable",
                "This file was moved or is offline. Use Add book to locate it again.",
            )
        else:
            self.ui.load(e["path"])

    def makeEditor(self):
        self.editor = QWidget()
        self.addWidget(self.editor)
        outer = QVBoxLayout(self.editor)
        outer.setContentsMargins(0, 0, 0, 0)
        header = self.header(outer)
        header.addWidget(self.action("Library", self.back, "back"))
        header.addStretch()
        self.state = QLabel()
        self.state.setObjectName("status")
        header.addWidget(self.state)
        header.addWidget(self.action("Discard draft", self.discard))
        self.read = self.action("Save and read", self.create, "book", True)
        header.addWidget(self.read)
        container = QHBoxLayout()
        outer.addLayout(container, 1)
        container.setContentsMargins(38, 22, 38, 28)
        page = QWidget()
        page.setMaximumWidth(760)
        container.addWidget(page)
        col = QVBoxLayout(page)
        col.setSpacing(8)
        self.name = QLineEdit()
        self.name.setMaxLength(200)
        self.name.setPlaceholderText("Book title")
        self.name.setStyleSheet(
            "font:600 33px 'Source Serif 4';background:transparent;border:0;"
        )
        self.author = QLineEdit()
        self.author.setPlaceholderText("Author (optional)")
        self.author.setStyleSheet(
            "font:16px 'DM Sans';background:transparent;border:0;color:"
            + self.ui.colors[2]
            + ";"
        )
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste your text here or start writing…")
        self.text.setStyleSheet(
            "font:20px 'Source Serif 4';border:0;border-top:1px solid "
            + self.ui.colors[6]
            + ";padding:13px 4px;"
        )
        for field in (self.name, self.author, self.text):
            col.addWidget(field)
            field.textChanged.connect(self.changed)
        self.words = QLabel()
        self.words.setObjectName("status")
        col.addWidget(self.words)

    def newBook(self):
        self.editDraft(DRAFTS / (uuid.uuid4().hex + ".json"))

    def editDraft(self, path):
        try:
            data = json.loads(path.read_text("utf8")) if path.exists() else {}
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot open draft", str(exc))
            return
        self.draft = path
        self.name.setText(data.get("title", ""))
        self.author.setText(data.get("author", ""))
        self.text.setPlainText(data.get("text", ""))
        self.setCurrentWidget(self.editor)
        self.text.setFocus()
        self.changed()
        self.saveDraft()

    def changed(self):
        self.dirty = True
        self.state.setText("Saving…")
        self.read.setEnabled(not self.text.document().isEmpty())
        self.timer.start()

    def saveDraft(self):
        self.timer.stop()
        if not self.draft or not self.dirty:
            return True
        data = dict(
            title=self.name.text(),
            author=self.author.text(),
            text=self.text.toPlainText(),
        )
        n = len(data["text"].split())
        self.read.setEnabled(n > 0)
        self.words.setText(
            f"{n:,} words    ·    About {max(1, round(n / 155))} min"
            if n
            else "Drafts are saved on this device"
        )
        try:
            DRAFTS.mkdir(exist_ok=True, parents=True)
            f = QSaveFile(str(self.draft))
            raw = json.dumps(data, ensure_ascii=False).encode()
            if (
                not f.open(QIODevice.OpenModeFlag.WriteOnly)
                or f.write(raw) != len(raw)
                or not f.commit()
            ):
                raise OSError(f.errorString())
        except OSError:
            self.state.setText("Couldn’t save draft")
            return False
        self.dirty = False
        self.state.setText("Draft saved")
        return True

    def back(self):
        if self.draft is None:
            self.ui.returnReader()
        elif self.saveDraft():
            self.draft = None
            self.search.clear()
            self.reload()
            self.setCurrentWidget(self.shelf)
            self.search.setFocus()

    def discard(self):
        if (
            QMessageBox.question(
                self,
                "Discard draft",
                "Delete this draft and its text?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            try:
                self.draft.unlink(missing_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "Couldn’t discard draft", str(exc))
                return
            self.dirty = False
            self.back()

    def create(self):
        if not self.saveDraft():
            return
        try:
            data = plain(self.text.toPlainText(), self.name.text().strip())
            data["author"] = self.author.text().strip()
            path = publish(data)
            draft = self.draft
            if self.ui.load(path):
                draft.unlink(missing_ok=True)
        except Exception as exc:
            QMessageBox.warning(self.ui, "Cannot save book", str(exc)[:300])

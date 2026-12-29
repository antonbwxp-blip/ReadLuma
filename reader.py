"""ReadLuma, a live read-along desktop reader. AGPL-3.0-or-later."""

import sys, os, json, traceback, bisect
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from packs import DATA, TEMP

TEMP.mkdir(parents=True, exist_ok=True)
os.environ.update(TEMP=str(TEMP), TMP=str(TEMP), TMPDIR=str(TEMP))
os.environ["QT_LOGGING_RULES"] = "qt.multimedia.ffmpeg.*=false"
from PyQt6.QtCore import Qt, QTimer, QSize, QEvent, QPoint, QUrl, QSaveFile, QIODevice
from PyQt6.QtGui import (
    QKeySequence,
    QShortcut,
    QFontDatabase,
    QColor,
    QPainter,
    QPalette,
    QRegion,
    QCursor,
)
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QFrame,
    QMenu,
    QFileDialog,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QInputDialog,
    QMessageBox,
)
from imports import DIRECT, SUFFIXES, LIBRARY, CONVERT
from packs import VOICES, CONVERTER, required
from narrators import Narrators, portrait
from downloads import ensure
from article import Task
from pages import Book
from sheet import THEMES, FONTS, font
from stream import Stream
from preferences import Preferences, DefaultCard
from association import is_default
from art import icon
from transport import AudioSlider
from live import Live

STORE = DATA / "reading.json"
C = Qt.AlignmentFlag.AlignCenter
POINT = Qt.CursorShape.PointingHandCursor


def horizontal(parent=None, gap=6, edges=(0, 0, 0, 0)):
    h = QHBoxLayout(parent)
    h.setContentsMargins(*edges)
    h.setSpacing(gap)
    return h


def column(parent=None, gap=6, edges=(0, 0, 0, 0)):
    h = QVBoxLayout(parent)
    h.setContentsMargins(*edges)
    h.setSpacing(gap)
    return h


def label(s, style=""):
    b = QLabel(s)
    b.setObjectName(style)
    b.setTextFormat(Qt.TextFormat.PlainText)
    return b


def btn(txt, call, tip="", name=""):
    b = QPushButton(txt)
    b.setCursor(POINT)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.clicked.connect(lambda checked=False: call())
    return b


def later(delay, f):
    t = QTimer()
    t.setInterval(delay)
    t.setSingleShot(True)
    t.timeout.connect(f)
    return t


class Track(QWidget):
    def __init__(self, app):
        super().__init__()
        self.ui = app
        self.setFixedHeight(13)
        self.setCursor(POINT)
        self.setMouseTracking(True)
        self.setToolTip("Jump to a position in this book")

    def paintEvent(self, e):
        u = self.ui
        if not u.book:
            return
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = (
            self.width()
            * (u.live.page + (u.live.word + 1) / max(1, len(u.sheet.page.words)))
            / u.book.n
        )
        thickness = 6 if self.underMouse() else 3
        top = self.height() - thickness
        q.fillRect(0, top, self.width(), thickness, QColor(u.colors[6]))
        q.fillRect(0, top, int(x), thickness, QColor(u.colors[3]))
        if self.underMouse():
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(u.colors[3]))
            q.drawEllipse(QPoint(round(x), self.height() - 5), 5, 5)

    def mouseReleaseEvent(self, e):
        if self.ui.book and e.button() == Qt.MouseButton.LeftButton:
            n = self.ui.book.n
            value = max(0, min(n - 0.000001, e.position().x() / self.width() * n))
            i = int(value)
            self.ui.go(i, int((value - i) * len(self.ui.book.page(i).words)))

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class Reader(QMainWindow):
    def __init__(self, sample=None):
        super().__init__()
        self.setWindowTitle("ReadLuma")
        if QApplication.platformName() == "windows":
            # Let Qt draw system controls in the safe area without drawing a
            # caption. Windows keeps the real title for taskbar and Alt+Tab.
            flags = Qt.WindowType
            self.setWindowFlags(
                self.windowFlags()
                | flags.CustomizeWindowHint
                | flags.ExpandedClientAreaHint
                | flags.NoTitleBarBackgroundHint
            )
            self.winId()
            self.windowHandle().setFlag(flags.WindowTitleHint, False)

        self.offer = None
        self.setAcceptDrops(True)
        self.setMinimumSize(780, 535)
        self.book = None
        self.highlight = False
        self.icons = {}
        self.popup = None
        self.timed = 0
        self.keylist = []
        self.drawerMode = "Contents"
        try:
            self.db = json.loads(STORE.read_text(encoding="utf8"))
        except (OSError, ValueError):
            self.db = {}
        self.prefs = self.db.setdefault("settings", {})
        for k, v in dict(
            font=FONTS[0],
            size=24,
            highlightColor="theme",
            fill=False,
            lead=1.6,
            width=29,
            theme="Paper",
            mode="Reader",
            voice="bm_george",
            speed=0.95,
            zoom=1.0,
            clean=True,
            phrase=True,
        ).items():
            self.prefs.setdefault(k, v)
        if self.prefs["voice"] not in VOICES:
            self.prefs["voice"] = "bm_george"
        self.prefs["speed"] = max(0.5, min(2.5, round(self.prefs["speed"], 2)))
        self.colors = THEMES[self.prefs["theme"]]
        self.prefs["volume"] = max(0, min(100, int(self.prefs.get("volume", 100))))
        self.prefs.setdefault("muted", False)
        self.prefs["expression"] = max(
            0, min(100, int(self.prefs.get("expression", 50)))
        )
        # Migrate the old global level to the last narrator only.
        self.prefs.setdefault(
            "expressions", {self.prefs["voice"]: self.prefs["expression"]}
        )
        self.prefs["expression"] = self.expressionFor(self.prefs["voice"])
        self.live = Live(
            self.prefs["voice"], self.prefs["speed"], self.prefs["expression"]
        )
        self.expressionTimer = later(
            200, lambda: self.live.setExpression(self.prefs["expression"])
        )
        self.live.audio.setVolume((self.prefs["volume"] / 100) ** 2)
        self.live.audio.setMuted(self.prefs["muted"])
        self.live.moved.connect(self.moved)
        self.live.changed.connect(self.refresh)
        self.live.failure.connect(self.failed)
        self.saveTimer = later(500, self.save)
        self.readjust = later(80, self.redraw)
        self.sleepTimer = later(1000, self.sleepNow)
        self.hideTimer = later(2700, self.hideBars)
        self.findTimer = later(190, self.findText)
        self.findBatch = later(1, self.scan)
        self.body = QWidget()
        self.body.setObjectName("base")
        self.shelf = None
        self.stack = QStackedWidget()
        self.stack.addWidget(self.body)
        self.setCentralWidget(self.stack)
        self.area = QScrollArea(self.body)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidgetResizable(False)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.sheet = Stream(self)
        self.dockTimer = later(1400, self.clearReadingLine)
        self.sheet.bar.actionTriggered.connect(self.requestClearance)
        self.dockHidden = False
        self.live.timer.timeout.connect(self.sheet.paintProgress)
        self.area.setWidget(self.sheet)
        self.sheet.picked.connect(self.pick)
        self.top = QFrame(self.body)
        self.top.setObjectName("top")
        self.bottom = QFrame(self.body)
        self.bottom.setObjectName("bottom")
        self.bars = True
        self.panel = QFrame(self.body)
        self.panel.setObjectName("panel")
        self.panel.hide()
        self.buildBars()
        self.buildPanel()
        self.notice = label("", "toast")
        self.notice.setParent(self.body)
        self.notice.hide()
        self.toastTimer = later(3400, self.notice.hide)
        self.style()
        geom = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1230, geom.width() - 50), min(920, geom.height() - 65))
        self.move(geom.center() - self.rect().center())
        self.body.installEventFilter(self)
        self.area.viewport().installEventFilter(self)
        self.keys()
        entries = self.db.setdefault("books", {})
        self.hist = self.db.setdefault("history", [])
        path = sample or next(
            (
                entries[i]["path"]
                for i in self.hist
                if i in entries and Path(entries[i]["path"]).is_file()
            ),
            None,
        )
        demo = ROOT / "Welcome.pdf"
        if not path and demo.is_file():
            path = demo
        if path:
            self.load(path)
        if not self.book and demo.is_file():
            self.load(demo)
        if not self.book:
            QTimer.singleShot(100, self.choose)
        self.checkpoint = QTimer(self, interval=3000)
        self.checkpoint.timeout.connect(self.check)
        self.checkpoint.start()

    def tool(self, name, call, tip, sz=20, box=38):
        b = btn("", call, tip)
        b.setFixedSize(box, box)
        b.setIconSize(QSize(sz, sz))
        self.icons[b] = name
        return b

    def buildBars(self):
        t = horizontal(self.top, 5, (22, 0, 22, 0))
        self.menu = self.tool(
            "list", self.drawer, "Contents, bookmarks and recent books  ·  Ctrl+B"
        )
        self.logo = btn(
            "",
            self.library,
            "Library  ·  Ctrl+Shift+L",
            "brand",
        )
        self.logo.setIconSize(QSize(25, 25))
        self.logo.setFixedSize(40, 38)
        t.addWidget(self.logo)
        t.addStretch()
        t.addWidget(self.menu)
        self.smaller = btn(
            "A−",
            lambda: self.resizeText(-1),
            "Smaller text or zoom out  ·  Ctrl+−",
            "sizeDown",
        )
        self.larger = btn(
            "A+",
            lambda: self.resizeText(1),
            "Larger text or zoom in  ·  Ctrl++",
            "sizeUp",
        )
        for b in (self.smaller, self.larger):
            b.setFixedSize(40, 37)
            b.setAutoRepeat(True)
        self.display = btn(
            "Aa", self.appearance, "Typography, spacing and themes  ·  T", "aa"
        )
        self.display.setFixedSize(44, 37)
        self.mode = btn(
            "PDF",
            self.modeChange,
            "Switch between the original and reading view  ·  V",
            "mode",
        )
        self.mode.setFixedSize(78, 34)
        self.mark = self.tool("bookmark", self.bookmark, "Bookmark this word  ·  B")
        self.other = self.tool("more", self.more, "More options")
        for b in (
            self.mode,
            self.smaller,
            self.larger,
            self.display,
            self.mark,
            self.other,
        ):
            t.addWidget(b)
        footer = column(self.bottom, 0)
        self.track = Track(self)
        self.track.setParent(self.bottom)
        row = horizontal(None, 4, (29, 6, 29, 8))
        footer.addLayout(row, 1)
        self.voice = btn("", self.voices, "Change narrator or expression", "voice")
        self.voice.setIconSize(QSize(20, 20))
        self.voice.setFixedSize(112, 37)
        self.voiceBack = self.tool(
            "back", lambda: self.cycleVoice(-1), "Previous voice  ·  Alt+Left", 17, 31
        )
        self.voiceNext = self.tool(
            "next", lambda: self.cycleVoice(1), "Next voice  ·  Alt+Right", 17, 31
        )
        self.voiceBack.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.voiceNext.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.speed = AudioSlider(self, True)
        self.volume = AudioSlider(self)
        self.mute = btn("", self.toggleMute, "Mute narration  ·  M")
        self.mute.setFixedSize(34, 34)
        self.mute.setIconSize(QSize(21, 21))
        self.mute.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.footerRow = row
        self.backplates = []
        for _ in range(2):
            plate = QFrame(self.bottom)
            plate.setObjectName("backplate")
            plate.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            plate.lower()
            self.backplates.append(plate)
        self.timer = self.tool("clock", self.sleep, "Sleep timer", 19, 35)
        row.addWidget(self.voiceBack)
        row.addWidget(self.voice)
        row.addWidget(self.voiceNext)
        row.addSpacing(5)
        row.addWidget(self.speed)
        self.status = label("", "status")
        self.status.setAlignment(C)
        self.status.hide()
        row.addStretch()
        row.addWidget(self.timer)
        row.addWidget(self.mute)
        row.addWidget(self.volume)
        row.addSpacing(5)
        self.catchup = btn(
            "Back to voice",
            lambda: self.sheet.follow(True),
            "Return to narration",
            "primary",
        )
        self.catchup.setParent(self.body)
        self.catchup.adjustSize()
        self.catchup.hide()
        self.play = self.tool("play", self.toggle, "Read or pause  ·  Space", 28, 56)
        self.play.setObjectName("play")
        self.play.setParent(self.body)
        self.expand = self.tool("full", self.fullscreen, "Full screen  ·  F11")
        row.addWidget(self.expand)
        self.track.raise_()

    def buildPanel(self):
        col = column(self.panel, 12, (15, 15, 15, 13))
        header = horizontal()
        header.addWidget(label("This book", "subhead"))
        header.addStretch()
        header.addWidget(self.tool("close", self.drawer, "Close sidebar"))
        col.addLayout(header)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Find in this book…")
        self.search.textChanged.connect(self.searchLater)
        self.search.returnPressed.connect(self.firstResult)
        col.addWidget(self.search)
        tabs = horizontal(None, 1)
        col.addLayout(tabs)
        self.tabs = {}
        for k in ["Contents", "Saved", "Recent"]:
            b = btn(k, lambda k=k: self.tab(k), name="tab")
            b.setCheckable(True)
            tabs.addWidget(b)
            self.tabs[k] = b
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.itemClicked.connect(self.openItem)
        self.list.itemActivated.connect(self.openItem)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        col.addWidget(self.list, 1)
        self.count = label("", "status")
        col.addWidget(self.count)

    def style(self):
        bg, ink, muted, accent, tint, mark, border, panel = self.colors = THEMES[
            self.prefs["theme"]
        ]
        from PyQt6.QtGui import QIcon

        self.setWindowIcon(
            QIcon(str(ROOT / "ReadLuma.ico"))
            if (ROOT / "ReadLuma.ico").exists()
            else icon("mark", accent)
        )
        # Paint the safe margins too. Windows keeps its normal caption
        # buttons and the taskbar keeps the actual book/window title.
        if QApplication.platformName() == "windows":
            # The Windows caption glyphs follow the application color scheme.
            scheme = (
                Qt.ColorScheme.Dark
                if QColor(bg).lightness() < 128
                else Qt.ColorScheme.Light
            )
            QApplication.styleHints().setColorScheme(scheme)
        base, dye = QColor(bg), QColor(accent)
        toolbar = QColor(
            *(
                round(a * 0.945 + b * 0.055)
                for a, b in zip(base.getRgb()[:3], dye.getRgb()[:3])
            )
        ).name()
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(toolbar))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(ink))
        self.setPalette(palette)
        self.setStyleSheet(f"""
        QWidget {{font: 14px 'DM Sans'; color:{ink};background:transparent;}}
        QWidget#base,QFrame#panel,QFrame#popup,QMenu,QDialog,QComboBox QAbstractItemView {{background:{bg};}}
        QFrame#panel {{border-right:1px solid {border};}}
        QMainWindow,QFrame#top {{background:{toolbar};border:0;}}
        QFrame#backplate {{background:{bg};border-radius:20px;}}
        QPushButton,QComboBox {{border:0;padding:6px;border-radius:7px;font-weight:500;}}
        QCheckBox {{spacing:9px;}}
        QCheckBox::indicator {{width:14px;height:14px;border:1px solid {muted};border-radius:4px;background:{bg};}}
        QCheckBox::indicator:checked {{background:{accent};border:1px solid {accent};}}
        QPushButton:hover,QComboBox:hover,QPushButton:checked {{background:{tint};color:{accent};}}
        QPushButton:disabled {{color:{border};}}
        QPushButton#brand {{font:600 15px 'DM Sans';color:{accent};}}
        QPushButton#sizeDown {{font:500 16px 'DM Sans';padding:2px;}}
        QPushButton#sizeUp {{font:500 19px 'DM Sans';padding:2px;}}
        QPushButton#aa {{font:500 20px 'Source Serif 4';}}
        QPushButton#mode {{font-weight:600;font-size:13px;background:{panel};border:1px solid {border};padding:6px 9px;}}
        QPushButton#mode:hover {{background:{tint};}}
        QPushButton#voice {{font-size:15px;font-weight:600;padding:7px 10px;}}
        QPushButton#play {{background:{accent};border-radius:28px;}}
        QPushButton#play:hover {{background:{ink};}}
        QPushButton#primary,QLabel#toast {{background:{accent};color:{bg};font-weight:600;padding:8px 15px;border-radius:8px;}}
        QLabel#doc {{font-weight:500;color:{muted};font-size:14px;}}
        QLabel#status {{font-size:12px;color:{muted};}}
        QLabel#subhead {{font:600 22px 'Source Serif 4';}}
        QLabel#tiny {{font-size:12px;font-weight:600;color:{muted};}}
        QPushButton#tab {{font-size:13px;padding:6px 10px;}}
        QLineEdit,QComboBox {{background:{panel};padding:8px;border:1px solid {border};border-radius:6px;}}
        QComboBox QAbstractItemView {{padding:4px;selection-background-color:{tint};selection-color:{ink};}}
        QMenu,QFrame#popup {{border:1px solid {border};padding:6px;}}
        QMenu::item {{padding:8px 25px 8px 18px;border-radius:5px;}}
        QMenu::item:selected {{background:{tint};}}
        QMenu::separator {{height:1px;background:{border};margin:5px;}}
        QListWidget {{border:0;outline:0;}}
        QListWidget::item {{padding:11px 8px;border-radius:6px;}}
        QListWidget::item:selected,QListWidget::item:hover {{background:{tint};color:{accent};}}
        QScrollBar:vertical {{background:transparent;width:9px;}}
        QScrollBar::handle:vertical {{background:{border};border-radius:3px;min-height:36px;}}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
        QToolTip {{background:{ink};color:{bg};border:0;padding:5px;}}
        """)
        self.logo.setIcon(icon("mark", accent))

        for b, name in self.icons.items():
            b.setIcon(icon(name, ink))
        self.refresh()

    def eventFilter(self, ob, e):
        if e.type() == QEvent.Type.Resize:
            if ob == self.body:
                self.position()
            elif self.sheet.page:
                self.readjust.start()
        return super().eventFilter(ob, e)

    def position(self):
        w, h = self.body.width(), self.body.height()
        x = 300 if not self.panel.isHidden() else 0
        bar = 54
        bt = 56
        inset = bt + 24
        self.play.move(w - inset - self.play.width(), h - inset - self.play.height())
        self.top.setGeometry(0, 0, w, bar)
        self.bottom.setGeometry(0, h - bt, w, bt)
        self.track.setGeometry(0, bt - self.track.height(), w, self.track.height())
        self.panel.setGeometry(0, bar, 300, h - bar - bt)
        # Full screen uses overlays, so controls can appear without text reflow.
        y = 0 if self.isFullScreen() else bar
        # The book extends through the gap between the floating controls.
        self.area.setGeometry(x, y, w - x, h - y)
        if self.offer:
            self.offer.reposition()
        self.catchup.move(
            (w - self.catchup.width()) // 2, h - bt - self.catchup.height() - 15
        )
        margin = 14 if w < 920 else 29
        self.footerRow.setContentsMargins(margin, 5, margin, 11)
        compact = w < 880
        self.logo.setText("" if compact else " Library")
        self.logo.setFixedWidth(40 if compact else 105)
        self.voice.setFixedWidth(98 if compact else 125)
        self.voice.setIconSize(QSize(0, 0) if compact else QSize(28, 28))
        self.speed.setFixedWidth(max(154, min(270, w // 2 - margin - 258)))
        self.volume.setFixedWidth(max(108, min(166, w // 4 - 92)))
        self.bottom.layout().activate()
        # Only the controls and thin timeline intercept the mouse. The
        # transparent center forwards scrolling and word clicks to the book.
        mask = QRegion(self.track.geometry())
        for plate, first, last in (
            (self.backplates[0], self.voiceBack, self.speed),
            (self.backplates[1], self.timer, self.expand),
        ):
            plate.setGeometry(
                first.x() - 6, 4, last.geometry().right() - first.x() + 13, 42
            )
            mask |= QRegion(plate.geometry())
        self.footerMask = mask
        self.bottom.setMask(mask)
        self.dockHidden = False
        if self.bars:
            self.play.show()
        self.moveNotice()

    def requestClearance(self, *_):
        if not self.dockHidden and not self.dockTimer.isActive():
            self.dockTimer.start()

    def clearReadingLine(self):
        # When the page is wider than the gap, clear the controls while
        # reading. Keep the timeline and restore controls on mouse movement.
        if (
            not self.bars
            or self.shelf
            or self.isFullScreen()
            or not self.book
            or self.dockHidden
        ):
            return
        if (
            self.bottom.underMouse()
            or self.play.underMouse()
            or QApplication.activePopupWidget()
            or self.sheet.bar.isSliderDown()
        ):
            return
        left, right = self.backplates
        width = self.area.viewport().width()
        column = self.prefs["width"] * self.prefs["size"]
        if self.sheet.pdf:
            tile = self.sheet.tiles.get(self.live.page)
            column = tile.paper.width() if tile and hasattr(tile, "paper") else width
        margin = max(0, (width - column) / 2)
        if (
            self.area.x() + margin > left.geometry().right() + 6
            and self.area.x() + width - margin < right.x() - 6
        ):
            return
        self.bottom.setMask(QRegion(self.track.geometry()))
        if margin < self.body.width() - self.play.x() + 6:
            self.play.hide()
        self.dockHidden = True

    def moveNotice(self):
        self.notice.move(
            (self.body.width() - self.notice.width()) // 2, self.body.height() - 157
        )

    def toast(self, s):
        self.notice.setText(s)
        self.notice.adjustSize()
        self.moveNotice()
        self.notice.show()
        self.notice.raise_()
        self.toastTimer.start()

    def fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            if self.previousMax:
                self.showMaximized()
        else:
            self.previousMax = self.isMaximized()
            self.panel.hide()
            self.showFullScreen()
        self.wake()
        self.position()
        self.redraw()
        self.refresh()

    def wake(self):
        if self.dockHidden:
            self.bottom.setMask(self.footerMask)
            self.play.show()
            self.dockHidden = False
        if self.live.active:
            self.dockTimer.start()
        if not self.bars:
            self.top.show()
            self.bottom.show()
            self.play.show()
            self.bars = True
        if self.isFullScreen():
            self.hideTimer.start()

    def hideBars(self):
        if (
            self.isFullScreen()
            and self.panel.isHidden()
            and not QApplication.activePopupWidget()
        ):
            self.top.hide()
            self.bottom.hide()
            self.play.hide()
            self.bars = False
        elif self.isFullScreen():
            self.hideTimer.start()

    def redraw(self):
        if not self.book:
            return
        self.sheet.arrange()

    def refresh(self):
        v = self.live
        if self.book and v.active:
            self.requestClearance()
            self.entry["readUntil"] = [v.page, v.word]
        color = self.colors[3]
        self.mark.setIcon(
            icon(
                "saved"
                if self.book and [v.page, v.word] in self.entry["marks"]
                else "bookmark",
                color,
            )
        )
        self.expand.setToolTip(
            "Exit full screen  ·  F11" if self.isFullScreen() else "Full screen  ·  F11"
        )
        self.expand.setAccessibleName(self.expand.toolTip())
        self.expand.setIcon(
            icon("exit" if self.isFullScreen() else "full", self.colors[1])
        )
        self.timer.setIcon(
            icon(
                "clock",
                color if self.sleepTimer.isActive() or v.endPage else self.colors[1],
            )
        )
        if self.dockHidden and not v.active:
            self.wake()
        self.voice.setText(" " + v.voice[3:].title())
        if self.voice.property("portrait") != v.voice:
            self.voice.setIcon(portrait(v.voice))
            self.voice.setProperty("portrait", v.voice)
        self.updateVolumeIcon()
        if self.timed == -1 and not v.endPage:
            self.timed = 0
        self.mode.setText(
            ("PDF" if not self.book or self.book.doc.is_pdf else "Original")
            if self.prefs["mode"] == "Reader"
            else "Reader"
        )
        self.play.setIcon(icon("pause" if v.active else "play", self.colors[0]))
        self.status.setText(
            "End of book"
            if v.done
            else "Loading voice…"
            if v.active and not v.ready
            else "Preparing speech…"
            if v.active and not v.running
            else ""
        )
        self.play.setToolTip(
            self.status.text()
            or ("Pause  ·  Space" if v.active else "Read aloud  ·  Space")
        )
        self.play.setAccessibleName("Pause" if v.active else "Read aloud")
        if self.book and self.sheet.page:
            if not self.sheet.page.words:
                self.status.setText("No text layer on this page")
            self.track.update()
            self.sheet.repaintVisible()

    def check(self):
        if self.live.active:
            self.save()
        if self.isFullScreen() and not self.bars:
            p = self.mapFromGlobal(QCursor.pos())
            if (p.y() < 15 or p.y() > self.height() - 15) and p != getattr(
                self, "lastpos", None
            ):
                self.wake()
            self.lastpos = p

    def save(self):
        if self.book:
            self.entry.update(page=self.live.page, word=self.live.word)
            page = self.live.page
            words = len(self.book.page(page).words)
            fraction = (page + self.live.word / max(1, words)) / self.book.n
            self.entry["progress"] = (
                100 if self.live.done else min(99, round(fraction * 100))
            )
        dest = QSaveFile(str(STORE))
        if dest.open(QIODevice.OpenModeFlag.WriteOnly):
            dest.write(json.dumps(self.db, ensure_ascii=False).encode())
            if dest.commit():
                return
        self.toast("Could not save your reading position")

    def closeEvent(self, e):
        if self.shelf and not self.shelf.saveDraft():
            e.ignore()
            return
        if self.sheet.idle.isActive():
            self.sheet.remember()
        self.save()
        self.live.close()
        if self.book:
            self.book.doc.close()
        e.accept()

    def failed(self, s):
        if not self.isVisible():
            return
        self.wake()
        QMessageBox.warning(self, "Read aloud", s[:600])

    def choose(self):
        path = QFileDialog.getOpenFileName(
            self,
            "Add book",
            str(Path.home() / "Documents"),
            "Books (" + " ".join("*" + x for x in SUFFIXES) + ");;All files (*)",
        )[0]
        if path:
            self.load(path)

    def article(self, url=""):
        if not isinstance(url, str):
            url = ""
        self.live.pause()
        win = Task(self, url=url)
        if win.exec() and win.result_file:
            self.load(win.result_file)

    def paste(self):
        if not self.search.hasFocus():
            s = QApplication.clipboard().text().strip()
            if s.startswith(("http://", "https://")):
                self.article(s)
            elif s:
                self.live.pause()
                win = Task(self)
                win.edit.setPlainText(s)
                if win.exec() and win.result_file:
                    self.load(win.result_file)

    def load(self, path):
        if self.shelf and not self.shelf.saveDraft():
            return
        path = str(Path(path).absolute())
        ext = Path(path).suffix.lower()[1:]
        if ext in CONVERT and not ensure(self, CONVERTER):
            return
        if ext not in DIRECT:
            self.live.pause()
            win = Task(self, path=path)
            if not win.exec() or not win.result_file:
                return
            path = win.result_file
        try:
            b = Book(path, self.prefs["clean"])
        except Exception as exc:
            QMessageBox.warning(self, "Cannot open this book", str(exc))
            return
        if self.shelf:
            self.returnReader()
        if self.book:
            self.save()
            self.book.doc.close()
        self.book = b
        self.entry = self.db["books"].setdefault(b.id, dict(marks=[]))
        self.entry.update(
            path=str(b.path), title=b.title, author=b.doc.metadata.get("author") or ""
        )
        self.hist[:] = [b.id] + [i for i in self.hist if i != b.id][:17]
        self.findBatch.stop()
        self.findTimer.stop()
        self.logo.setToolTip(b.title + "  ·  Library  ·  Ctrl+Shift+L")
        self.setWindowTitle(b.title + " · ReadLuma")
        self.setAccessibleName(self.windowTitle())
        if self.offer:
            self.offer.close()
        self.panel.hide()
        self.position()
        # The included sampler opens on its first lesson. Its cover is on page 1.
        sample = b.path == (ROOT / "Welcome.pdf").absolute()
        i = min(b.n - 1, self.entry.get("page", 1 if sample else 0))
        w = max(0, min(self.entry.get("word", 0), len(b.page(i).words) - 1))
        self.highlight = w > 0
        if w > 0:
            self.entry.setdefault("readUntil", [i, w])
        self.live.reset(b, i, w)
        self.redraw()
        self.refresh()
        self.save()
        if b.doc.is_pdf and not sample and not self.db.get("offeredDefault"):
            QTimer.singleShot(
                600, lambda: self.defaultPDF(True) if self.book is b else None
            )

        return True

    def defaultPDF(self, automatic=False):
        if self.offer:
            self.offer.close()
        if automatic and (
            self.db.get("offeredDefault")
            or is_default()
            or self.live.active
            or QApplication.activePopupWidget()
        ):
            return
        self.db["offeredDefault"] = True
        self.save()
        self.offer = DefaultCard(self)
        self.offer.reposition()
        self.offer.show()
        self.offer.raise_()

    def dragEnterEvent(self, e):
        if any(
            u.scheme() in ("https", "http")
            or u.toLocalFile().lower().endswith(SUFFIXES)
            for u in e.mimeData().urls()
        ):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.scheme() in ("https", "http"):
                self.article(u.toString())
                e.acceptProposedAction()
                return
            if u.toLocalFile().lower().endswith(SUFFIXES):
                self.load(u.toLocalFile())
                e.acceptProposedAction()
                return

    def go(self, i, w=0, play=None):
        if not self.book or i < 0 or i >= self.book.n:
            return
        play = self.live.active if play is None else play
        self.highlight = play or w > 0
        w = max(0, min(w, len(self.book.page(i).words) - 1))
        self.entry["readUntil"] = [i, w]
        self.live.reset(self.book, i, w, play)
        self.sheet.follow(True)
        self.refresh()
        self.saveTimer.start()

    def moved(self, i, w):
        self.entry["readUntil"] = [i, w + int(self.live.done)]
        self.highlight = self.live.active or w != 0 or self.live.done
        self.sheet.follow()
        self.refresh()

    def pick(self, i, page=None):
        if not ensure(self, self.live.voice):
            return
        target = self.live.page if page is None else page
        if target in self.sheet.tiles and not self.sheet.detached:
            self.sheet.idle.stop()
            self.sheet.resetMotion()
            self.highlight = True
            self.live.reset(self.book, target, i, True)
            self.sheet.follow()
            self.refresh()
            self.saveTimer.start()
        else:
            self.go(target, i, True)

    def toggle(self):
        if not self.book:
            self.choose()
            return
        if not self.live.active and not ensure(self, self.live.voice):
            return
        self.highlight = True
        if not self.live.active and self.sheet.idle.isActive():
            self.sheet.idle.stop()
            self.sheet.remember()
        self.live.toggle()
        if self.live.active:
            self.sheet.follow()
        self.saveTimer.start()

    def deltaPage(self, n):
        bar = self.area.verticalScrollBar()
        bar.setValue(bar.value() + round(n * self.area.viewport().height() * 0.88))

    def jump(self):
        if self.book:
            i, ok = QInputDialog.getInt(
                self, "Go to page", "Page number", self.live.page + 1, 1, self.book.n
            )
            if ok:
                self.go(i - 1)

    def step(self, d):
        if not self.book:
            return
        i = self.live.page
        start, end = self.book.segment(i, self.live.word)
        if d > 0:
            n = self.book.next(i, end)
            if n:
                self.go(*n)
        elif start:
            self.go(i, self.book.segment(i, start - 1)[0])
        elif i:
            i -= 1
            while i and not self.book.page(i).words:
                i -= 1
            self.go(i, self.book.segment(i, len(self.book.page(i).words) - 1)[0])
        else:
            self.go(i)

    def bookmark(self):
        if not self.book:
            return
        mark = [self.live.page, self.live.word]
        marks = self.entry["marks"]
        if mark in marks:
            marks.remove(mark)
            self.toast("Bookmark removed")
        else:
            marks.append(mark)
            marks.sort()
            self.toast("Saved to bookmarks")
        self.save()
        self.refresh()
        if self.panel.isVisible():
            self.tab("Saved")

    def drawer(self):
        self.panel.setVisible(self.panel.isHidden())
        if self.panel.isVisible():
            self.tab(self.drawerMode)
        else:
            self.findBatch.stop()
            self.findTimer.stop()
            self.setFocus()
        self.position()
        self.wake()

    def showtab(self, k):
        if self.panel.isHidden():
            self.drawer()
        self.tab(k)

    def tab(self, k):
        self.drawerMode = k
        self.search.clear()
        self.findTimer.stop()
        self.findBatch.stop()
        self.list.clear()
        for name, b in self.tabs.items():
            b.setChecked(name == k)
        self.count.clear()
        if k == "Recent":
            for i in self.hist:
                e = self.db["books"][i]
                self.item(e["title"] + "\nPage " + str(e.get("page", 0) + 1), e["path"])
        elif self.book and k == "Contents":
            entries = dict(self.book.outline)
            if entries:
                if 0 not in entries:
                    entries[0] = "Opening page"
                for i, title in sorted(entries.items()):
                    self.item(f"{i + 1}    {title}", (i, 0))
            else:
                for i in range(self.book.n):
                    self.item(f"Page {i + 1}", (i, 0))
            self.list.setCurrentRow(
                max(0, bisect.bisect_right(sorted(entries), self.live.page) - 1)
                if entries
                else self.live.page
            )
        elif self.book:
            for i, w in self.entry["marks"]:
                if i >= self.book.n:
                    continue
                text = " ".join(t.text for t in self.book.page(i).words[w : w + 8])
                self.item(f"Page {i + 1}   ·   {text}…", (i, w))
            if not self.list.count():
                self.count.setText("Press B to save the current word.")

    def item(self, text, ref):
        a = QListWidgetItem(text)
        a.setData(Qt.ItemDataRole.UserRole, ref)
        self.list.addItem(a)

    def openItem(self, item):
        ref = item.data(Qt.ItemDataRole.UserRole)
        if self.panel.isVisible():
            self.drawer()
        if isinstance(ref, str):
            self.load(ref)
        else:
            self.go(*ref)
            self.highlight = True
            self.sheet.repaintVisible()

    def searchLater(self):
        self.findBatch.stop()
        self.findTimer.start()

    def find(self):
        if self.panel.isHidden():
            self.drawer()
        self.search.setFocus()
        self.search.selectAll()

    def findText(self):
        if not self.book:
            return
        self.query = self.search.text().strip().casefold()
        if not self.query:
            self.tab(self.drawerMode)
            return
        self.list.clear()
        self.scanPage = 0
        self.scan()

    def scan(self):
        if self.panel.isHidden():
            return
        for _ in range(4):
            i = self.scanPage
            if i >= self.book.n or self.list.count() >= 120:
                self.count.setText(
                    f"{self.list.count()} matches"
                    + (" shown" if self.list.count() >= 120 else "")
                )
                return
            words = [w.text for w in self.book.page(i).words]
            line = " ".join(words).casefold()
            pos = line.find(self.query)
            while pos >= 0 and self.list.count() < 120:
                idx = line[:pos].count(" ")
                self.item(
                    f"{i + 1}    " + " ".join(words[max(0, idx - 2) : idx + 7]) + "…",
                    (i, idx),
                )
                pos = line.find(self.query, pos + len(self.query))
            self.scanPage += 1
        self.count.setText(f"Searching page {i + 1}…")
        self.findBatch.start()

    def firstResult(self):
        if self.list.count() and self.search.text().strip():
            self.openItem(self.list.item(0))

    def pop(self, m, button, above=False):
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.ensurePolished()
        m.adjustSize()
        pt = button.mapToGlobal(
            QPoint(0, -m.height() - 10 if above else button.height() + 8)
        )
        bounds = self.screen().availableGeometry()
        pt.setX(min(pt.x(), bounds.right() - m.width() - 9))
        pt.setY(max(bounds.top() + 2, pt.y()))
        if isinstance(m, QMenu):
            m.popup(pt)
        else:
            m.move(pt)
            m.show()

    def more(self):
        menu = QMenu(self)
        menu.addAction("Find in book     Ctrl+F", self.find)
        menu.addAction("Jump to page     Ctrl+G", self.jump)
        menu.addAction("Sleep timer", self.sleep)
        menu.addAction("Keyboard shortcuts", self.shortcuts)
        menu.addAction("Default PDF reader…", lambda: self.defaultPDF())
        menu.addSeparator()
        menu.addAction("Library     Ctrl+Shift+L", self.library)
        menu.addAction("Saved EPUB folder", self.libraryFolder)
        menu.addAction("Download voices for offline use…", self.offlineVoices)
        menu.addAction(
            "About ReadLuma",
            lambda: QMessageBox.information(
                self,
                "ReadLuma",
                "A local reader with live English narration by Kokoro. Inspired by Abogen.\n\nNo audio files are saved. Your reading position and preferences stay on this PC.\n\nSource code and open-source licenses are included with the app.",
            ),
        )
        self.pop(menu, self.other)

    def library(self):
        if self.shelf:
            self.shelf.back()
            return
        from library import Library

        if self.sheet.idle.isActive():
            self.sheet.idle.stop()
            self.sheet.remember()
        if self.live.active:
            self.live.pause()
        self.save()
        self.shelf = Library(self)
        self.stack.addWidget(self.shelf)
        self.stack.setCurrentWidget(self.shelf)
        self.setWindowTitle("Library · ReadLuma")
        self.shelf.search.setFocus()
        self.focusChange(None, self.shelf.search)

    def newBook(self):
        if not self.shelf:
            self.library()
        if not self.shelf.draft:
            self.shelf.newBook()

    def returnReader(self):
        if not self.shelf or not self.shelf.saveDraft():
            return
        old, self.shelf = self.shelf, None
        self.stack.setCurrentWidget(self.body)
        self.stack.removeWidget(old)
        old.deleteLater()
        self.setWindowTitle(
            self.book.title + " · ReadLuma" if self.book else "ReadLuma"
        )
        self.setFocus()
        self.focusChange(None, self)
        self.wake()

    def libraryFolder(self):
        from PyQt6.QtGui import QDesktopServices

        LIBRARY.mkdir(exist_ok=True, parents=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LIBRARY)))

    def voices(self):
        self.popup = Narrators(self)
        self.popup.openAt(self.voice)

    def offlineVoices(self):
        if not required(self.live.voice, True):
            self.toast("All voices are ready offline")
        elif ensure(self, self.live.voice, True):
            self.toast("Voices ready offline")

    def cycleVoice(self, delta):
        voices = sorted(VOICES, key=lambda v: (v[0] != "b", v[1], v[3:]))
        self.chooseVoice(voices[(voices.index(self.live.voice) + delta) % len(voices)])

    def chooseVoice(self, v):
        playing = False
        if required(v):
            playing = self.live.active
            if playing:
                self.live.pause()
            ready = ensure(self, v)
            if not ready:
                if playing:
                    self.live.toggle()
                return
        self.expressionTimer.stop()
        self.prefs["voice"] = v
        self.prefs["expression"] = self.expressionFor(v)
        self.live.switch(v, self.prefs["expression"])
        if playing:
            self.live.toggle()
        self.save()
        self.refresh()
        self.toast(
            v[3:].title()
            + "  ·  "
            + ("British English" if v[0] == "b" else "American English")
        )

    def expressionFor(self, voice):
        return max(0, min(100, int(self.prefs["expressions"].get(voice, 50))))

    def setExpression(self, value, voice=None):
        voice = voice or self.live.voice
        self.prefs["expressions"][voice] = value
        if voice == self.live.voice:
            self.prefs["expression"] = value
            self.expressionTimer.start()
        self.saveTimer.start()

    def setRate(self, v):
        ticks = max(50, min(250, round(v * 100)))
        if self.speed.value() != ticks:
            self.speed.setValue(ticks)
            return
        v = ticks / 100
        self.prefs["speed"] = v
        self.live.rate(v)
        self.saveTimer.start()

    def setVolume(self, value):
        if value == 0:
            self.prefs["lastVolume"] = self.prefs["volume"]
        self.prefs["volume"] = value
        self.prefs["muted"] = False
        self.live.audio.setVolume((value / 100) ** 2)
        self.live.audio.setMuted(False)
        self.updateVolumeIcon()
        self.saveTimer.start()

    def updateVolumeIcon(self):
        silent = self.prefs["muted"] or self.prefs["volume"] == 0
        name = (
            "muted" if silent else "quiet" if self.prefs["volume"] <= 50 else "speaker"
        )
        self.mute.setIcon(icon(name, self.colors[3 if silent else 1]))
        tip = "Unmute narration" if silent else "Mute narration"
        self.mute.setToolTip(tip + "  ·  M")
        self.mute.setAccessibleName(tip)
        self.volume.update()

    def toggleMute(self):
        if self.volume.value() == 0:
            self.volume.setValue(self.prefs.get("lastVolume", 50) or 50)
            return
        self.prefs["muted"] = not self.prefs["muted"]
        self.live.audio.setMuted(self.prefs["muted"])
        self.updateVolumeIcon()
        self.saveTimer.start()

    def sleep(self):
        m = QMenu(self)
        for v in [-1, 10, 20, 30, 45, 60, 0]:
            a = m.addAction(
                "End of this page" if v == -1 else "Off" if not v else f"{v} minutes",
                lambda ck=False, v=v: self.arm(v),
            )
            if self.timed == v:
                a.setCheckable(True)
                a.setChecked(True)
        self.pop(m, self.timer, True)

    def arm(self, v):
        self.timed = v
        self.live.endPage = v == -1
        self.sleepTimer.stop()
        if v > 0:
            self.sleepTimer.start(v * 60000)
        self.toast(
            "Pausing after this page"
            if v == -1
            else "Sleep timer off"
            if not v
            else f"Pausing in {v} minutes"
        )
        self.refresh()

    def sleepNow(self):
        self.live.pause()
        self.timed = 0
        self.toast("Sleep timer finished")

    def appearance(self):
        if self.offer:
            self.offer.close()
        self.popup = Preferences(self)
        self.popup.openAt(self.display)

    def setting(self, k, v):
        self.prefs[k] = v
        if k in ("size", "width", "mode", "zoom"):
            self.position()
        if k == "theme":
            self.style()
        if k == "clean" and self.book:
            i = self.live.page
            ref = (
                self.sheet.page.words[self.live.word].boxes[0]
                if self.sheet.page.words
                else None
            )
            self.live.recent.clear()
            self.book.clean = v
            self.book.pages.clear()
            idx = next(
                (j for j, w in enumerate(self.book.page(i).words) if w.boxes[0] == ref),
                0,
            )
            self.live.reset(self.book, i, idx, self.live.active)
        self.redraw()
        self.refresh()
        self.saveTimer.start()

    def modeChange(self):
        self.setting("mode", "Reader" if self.prefs["mode"] == "PDF" else "PDF")

    def resizeText(self, delta):
        if self.prefs["mode"] == "PDF":
            self.setting("zoom", min(2.5, max(0.55, self.prefs["zoom"] + delta * 0.1)))
        else:
            self.setting("size", min(52, max(16, self.prefs["size"] + delta)))

    def escape(self):
        if self.shelf:
            self.shelf.back()
        elif self.offer:
            self.offer.close()
        elif self.panel.isVisible():
            self.drawer()
        elif self.isFullScreen():
            self.fullscreen()

    def keys(self):
        cmds = {
            "Space": self.toggle,
            "M": self.toggleMute,
            "Alt+Left": lambda: self.cycleVoice(-1),
            "Alt+Right": lambda: self.cycleVoice(1),
            "Left": lambda: self.step(-1),
            "Right": lambda: self.step(1),
            "PgDown": lambda: self.deltaPage(1),
            "PgUp": lambda: self.deltaPage(-1),
            "F11": self.fullscreen,
            "Esc": self.escape,
            "Ctrl+O": self.choose,
            "Ctrl+N": self.newBook,
            "Ctrl+Shift+L": self.library,
            "Ctrl+L": self.article,
            "Ctrl+V": self.paste,
            "Ctrl+G": self.jump,
            "Ctrl+B": self.drawer,
            "Ctrl+F": self.find,
            "B": self.bookmark,
            "T": self.appearance,
            "V": self.modeChange,
            "Ctrl++": lambda: self.resizeText(1),
            "Ctrl+=": lambda: self.resizeText(1),
            "Ctrl+-": lambda: self.resizeText(-1),
            "[": lambda: self.setRate(self.live.speed - 0.01),
            "]": lambda: self.setRate(self.live.speed + 0.01),
        }
        for seq, call in cmds.items():
            sc = QShortcut(QKeySequence(seq), self)
            self.keylist.append(sc)
            sc.activated.connect(call)
        QApplication.instance().focusChanged.connect(self.focusChange)

    def focusChange(self, old, now):
        for sc in self.keylist:
            if self.shelf:
                allowed = ("Esc", "Ctrl+Shift+L", "F11")
                if self.shelf.draft is None:
                    allowed += ("Ctrl+N", "Ctrl+O", "Ctrl+L")
                sc.setEnabled(sc.key().toString() in allowed)
                continue
            sc.setEnabled(
                now != self.search or sc.key().toString() in ("Esc", "Ctrl+F")
            )

    def shortcuts(self):
        QMessageBox.information(
            self,
            "Keyboard shortcuts",
            "Space     Play or pause\n←   →       Previous or next phrase\n[     ]        Slow down or speed up\nM             Mute or unmute\nAlt+Left / Right     Switch voice\nPage Up / Down     Scroll one screen\nCtrl+G     Go to page\nCtrl+O     Add book\nCtrl+L     Paste a link\nCtrl+F     Find text\nCtrl+Shift+L     Library\nCtrl+N     New book\nCtrl+B     Contents and bookmarks\nB             Bookmark word\nT             Typography and themes\nCtrl + / −     Resize type or PDF\nV             Reader / original PDF\nF11         Full screen\nEsc          Exit full screen or library",
        )


def init():
    app = QApplication(sys.argv)
    app.setApplicationName("ReadLuma")
    app.setStyle("Fusion")
    for path in (ROOT / "fonts").rglob("*.ttf"):
        QFontDatabase.addApplicationFont(str(path))
    app.setFont(font("DM Sans", 14))
    return app


def run():
    app = init()

    def report(typ, e, tb):
        msg = "".join(traceback.format_exception(typ, e, tb))
        (DATA / "error.log").write_text(msg, encoding="utf8")
        QMessageBox.critical(None, "ReadLuma", str(e)[:450])

    sys.excepthook = report
    ui = Reader(sys.argv[1] if len(sys.argv) > 1 else None)
    ui.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run()

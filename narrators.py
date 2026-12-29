"""Local narrator chooser with an isolated preview player and a shared synthesizer."""

from functools import lru_cache
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QPoint, QSize, QRectF, QBuffer, QIODevice, QUrl
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
    QHBoxLayout,
)
from art import icon
from downloads import ensure
from packs import VOICES, installed, voice_key, required
from preferences import Card, row, action, POINTER, CENTER
from sheet import font
from transport import AudioSlider


@lru_cache(maxsize=1)
def faces():
    return QPixmap(str(Path(__file__).with_name("narrators.png")))


@lru_cache(maxsize=32)
def portrait(voice):
    n = VOICES.index(voice)
    return QIcon(faces().copy((n % 7) * 144, (n // 7) * 144, 144, 144))


class Name(QPushButton):
    def __init__(self, panel, v):
        super().__init__()
        self.panel = panel
        self.v = v
        self.title = v[3:].title()
        self.info = (
            ("British" if v[0] == "b" else "American")
            + "  ·  "
            + ("Female" if v[1] == "f" else "Male")
        )
        self.setAccessibleName(self.title + ", " + self.info)
        self.setCursor(POINTER)
        self.setFixedHeight(57)
        self.clicked.connect(lambda: panel.select(v))

    def paintEvent(self, event):
        p = QPainter(self)
        _, ink, muted, accent, tint, *_ = self.panel.ui.colors
        chosen = self.v == self.panel.ui.live.voice
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(tint))
            p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        portrait(self.v).paint(p, 8, 8, 41, 41)
        p.setPen(QColor(accent if chosen else ink))
        p.setFont(font("DM Sans", 15, 600))
        p.drawText(61, 24, self.title)
        if chosen:
            icon("accept", accent).paint(
                p, 68 + p.fontMetrics().horizontalAdvance(self.title), 10, 16, 16
            )
        p.setPen(QColor(muted))
        p.setFont(font("DM Sans", 12))
        p.drawText(61, 42, self.info)
        p.end()


class Narrators(Card):
    def __init__(self, ui):
        super().__init__(ui, True)
        self.setFixedWidth(422)
        self.sample = None
        self.resume = False
        self.pending = None
        self.buffer = None
        self.retry = QTimer(self, interval=380, singleShot=True)
        self.retry.timeout.connect(self.repeat)
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.player.mediaStatusChanged.connect(self.media)
        self.player.errorOccurred.connect(self.error)
        ui.live.sampleReady.connect(self.ready)
        self.favorites = ui.db.setdefault("favoriteVoices", [])
        self.layoutBox.addLayout(self.header("Narrators"))
        self.layoutBox.setContentsMargins(17, 14, 17, 13)
        self.layoutBox.setSpacing(8)
        self.paletteChanged()
        bg, ink, muted, accent, tint, _, line, panel = ui.colors
        self.body.setStyleSheet(
            self.body.styleSheet()
            + f"""
          QPushButton#filter {{padding:6px 10px;font-size:13px;border-radius:9px;}}
          QPushButton#filter:checked,QFrame#selected {{background:{tint};border-radius:11px;}}
          QPushButton#sample {{padding:4px;border-radius:16px;background:{panel};}}
          QPushButton#sample:checked {{background:{accent};}}
          QLabel#info {{font-size:12px;color:{muted};}}
          QLabel#expressionTitle {{font-size:14px;font-weight:600;}}
          QPushButton#downloadAll {{font-size:12px;color:{accent};padding:5px;}}
        """
        )
        self.filters = []
        group = row(4)
        for i, (name, key) in enumerate(
            [("All", ""), ("British", "b"), ("American", "a"), ("", "saved")]
        ):
            b = action(name, lambda i=i: self.filter(i), "filter")
            b.setCheckable(True)
            if key == "saved":
                b.setIcon(icon("heart", accent))
                b.setToolTip("Favorites")
                b.setAccessibleName("Favorites")
            group.addWidget(b, 1 if not name else 2)
            self.filters.append((b, key))
        self.layoutBox.addLayout(group)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.scroll.setFixedHeight(295)
        box = QWidget()
        self.scroll.setWidget(box)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(2)
        self.rows = {}
        self.names = {}
        self.love = {}
        self.listen = {}
        featured = [
            ui.live.voice,
            *self.favorites,
            "bm_george",
            "af_heart",
            "bf_emma",
            "am_michael",
            "af_jessica",
        ]
        for v in dict.fromkeys([*featured, *sorted(VOICES, key=lambda s: s[3:])]):
            if v not in VOICES:
                continue
            self.rows[v] = item = QFrame()
            item.setObjectName("selected" if v == ui.live.voice else "option")
            layout.addWidget(item)
            r = QHBoxLayout(item)
            r.setContentsMargins(0, 0, 7, 0)
            r.setSpacing(5)
            self.names[v] = name = Name(self, v)
            r.addWidget(name, 1)
            self.love[v] = love = action("", lambda v=v: self.favorite(v), "quiet")
            love.setFixedSize(29, 29)
            r.addWidget(love)
            self.listen[v] = play = action("", lambda v=v: self.preview(v), "sample")
            play.setCheckable(True)
            play.setFixedSize(32, 32)
            play.setIconSize(QSize(17, 17))
            r.addWidget(play)
            self.iconState(v)
        self.empty = QLabel("Tap a heart to save a narrator here.")
        self.empty.setAlignment(CENTER)
        self.empty.setObjectName("info")
        layout.addWidget(self.empty)
        layout.addStretch()
        self.layoutBox.addWidget(self.scroll)
        rule = QLabel()
        rule.setObjectName("rule")
        rule.setFixedHeight(1)
        self.layoutBox.addWidget(rule)
        level = row()
        caption = QLabel("Expression")
        caption.setObjectName("expressionTitle")
        level.addWidget(caption)
        self.slider = AudioSlider(ui, expression=True)
        self.caption = caption
        self.showLevel(ui.live.voice)
        self.slider.valueChanged.connect(self.adjust)
        level.addWidget(self.slider, 1)
        self.layoutBox.addLayout(level)
        footer = row(4)
        self.status = QLabel("Changes on the next phrase")
        self.status.setObjectName("info")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        footer.addWidget(self.status, 1)
        allVoices = action("Download all", self.downloadAll, "downloadAll")
        allVoices.setIcon(icon("download", accent))
        allVoices.setVisible(bool(required(ui.live.voice, True)))
        footer.addWidget(allVoices)
        self.layoutBox.addLayout(footer)
        self.filter(0)

    def iconState(self, v):
        bg, _, muted, accent, *_ = self.ui.colors
        saved = v in self.favorites
        love = self.love[v]
        love.setIcon(
            icon("heart" if not saved else "loved", accent if saved else muted)
        )
        description = "Remove from favorites" if saved else "Add to favorites"
        love.setToolTip(description)
        love.setAccessibleName(description + " · " + v[3:].title())
        b = self.listen[v]
        active = v == self.sample
        local = installed(voice_key(v))
        b.setChecked(active)
        key = "stop" if active else ("play" if local else "download")
        b.setIcon(icon(key, bg if active else accent))
        hint = (
            (
                "Stop preview"
                if active
                else "Preview"
                if local
                else "Download and preview"
            )
            + " · "
            + v[3:].title()
        )
        b.setToolTip(hint)
        b.setAccessibleName(hint)

    def favorite(self, v):
        if v in self.favorites:
            self.favorites.remove(v)
        else:
            self.favorites.append(v)
        self.ui.saveTimer.start()
        self.iconState(v)
        if self.current == 3:
            self.filter(3)

    def filter(self, i):
        self.current = i
        for n, (button, _) in enumerate(self.filters):
            button.setChecked(n == i)
        key = self.filters[i][1]
        for v, item in self.rows.items():
            item.setVisible(
                v in self.favorites if key == "saved" else v.startswith(key)
            )
        self.empty.setVisible(not any(not r.isHidden() for r in self.rows.values()))
        self.scroll.verticalScrollBar().setValue(0)

    def openAt(self, button):
        bounds = self.ui.screen().availableGeometry()
        self.scroll.setFixedHeight(
            max(118, min(295, bounds.height() - 256, self.ui.height() - 246))
        )
        self.ensurePolished()
        self.adjustSize()
        pt = button.mapToGlobal(QPoint(-36, 8 - self.height()))
        pt.setX(max(bounds.left(), min(pt.x(), bounds.right() - self.width())))
        pt.setY(max(bounds.top(), min(pt.y(), bounds.bottom() - self.height())))
        self.move(pt)
        # Let Qt settle the new scroll area before taking popup focus.
        QTimer.singleShot(12, self.show)

    def select(self, v):
        self.close()
        self.ui.chooseVoice(v)

    def downloadAll(self):
        self.close()
        self.ui.offlineVoices()

    def preview(self, v):
        if self.sample == v:
            self.stop()
            return
        u = self.ui
        if required(v):
            self.close()
            playing = u.live.active
            if playing:
                u.live.pause()
            if ensure(u, v):
                u.voices()
                u.popup.resume = playing
                u.popup.preview(v)
            elif playing:
                u.live.toggle()
            return
        self.stop(False)
        if u.live.active:
            self.resume = True
            u.live.pause()
        self.sample = v
        self.showLevel(v)
        self.iconState(v)
        self.repeat()

    def showLevel(self, voice):
        self.slider.expressionVoice = voice
        self.slider.blockSignals(True)
        self.slider.setValue(self.ui.expressionFor(voice))
        self.slider.blockSignals(False)
        self.slider.describe()
        self.caption.setText("Expression · " + voice[3:].title())

    def adjust(self, *_):
        if self.sample:
            self.retry.start()

    def repeat(self):
        if self.sample:
            self.release()
            self.status.setText("Preparing " + self.sample[3:].title() + "…")
            self.pending = self.ui.live.audition(self.sample, self.slider.value())

    def ready(self, token, clip, error):
        if token != self.pending or not self.sample:
            return
        self.pending = None
        if error or not clip:
            self.stop()
            self.status.setText("Preview unavailable")
            self.status.setToolTip(error)
            return
        v = self.ui.live
        self.output.setVolume(v.audio.volume())
        self.output.setMuted(v.audio.isMuted())
        self.buffer = QBuffer(self)
        self.buffer.setData(clip)
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.player.setSourceDevice(self.buffer, QUrl("memory:///preview.wav"))
        self.player.setPlaybackRate(v.speed)
        self.status.setText(
            "Preview muted"
            if self.output.isMuted() or not self.output.volume()
            else "Previewing " + self.sample[3:].title()
        )
        self.player.play()

    def release(self):
        if self.buffer:
            self.player.stop()
            self.player.setSource(QUrl())
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None

    def stop(self, resume=True):
        self.retry.stop()
        if self.sample:
            v, self.sample = self.sample, None
            self.pending = None
            self.ui.live.cancelSample()
            self.release()
            self.iconState(v)
            self.showLevel(self.ui.live.voice)
            self.status.setText("Changes on the next phrase")
        if resume and self.resume:
            self.resume = False
            if not self.ui.live.closed and not self.ui.live.active:
                self.ui.live.toggle()

    def media(self, state):
        if state == QMediaPlayer.MediaStatus.EndOfMedia and not self.retry.isActive():
            self.stop()

    def error(self, *_):
        if self.sample:
            self.stop()
            self.status.setText("Preview unavailable")

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

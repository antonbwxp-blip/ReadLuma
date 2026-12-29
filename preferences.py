"""Reader controls and the optional PDF association invitation."""

from PyQt6.QtCore import Qt, QPoint, QRectF, QSize
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QCheckBox,
    QSlider,
    QLineEdit,
    QHBoxLayout,
    QVBoxLayout,
    QGraphicsDropShadowEffect,
    QStackedWidget,
    QWidget,
)
from sheet import THEMES, FONTS, font, highlightColor
from art import icon
import association

CENTER = Qt.AlignmentFlag.AlignCenter
POINTER = Qt.CursorShape.PointingHandCursor


def row(gap=8):
    r = QHBoxLayout()
    r.setContentsMargins(0, 0, 0, 0)
    r.setSpacing(gap)
    return r


def action(title, fn, style=""):
    b = QPushButton(title)
    b.setCursor(POINTER)
    b.setObjectName(style)
    b.clicked.connect(lambda _: fn())
    return b


class Switch(QCheckBox):
    def __init__(self, u, title, key):
        super().__init__(title)
        self.ui = u
        self.setObjectName(key)
        self.setMinimumHeight(32)
        self.setCursor(POINTER)
        self.setChecked(u.prefs[key])
        self.toggled.connect(lambda v: u.setting(key, v))

    def hitButton(self, p):
        return self.rect().contains(p)

    def paintEvent(self, e):
        bg, ink, muted, accent, tint, _, line, _ = self.ui.colors
        p = QPainter(self)
        if not self.isEnabled():
            p.setOpacity(0.42)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(ink))
        p.setFont(font("DM Sans", 14, 500))
        p.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.text(),
        )
        x = self.width() - 39
        y = (self.height() - 21) / 2
        p.setPen(QPen(QColor(muted), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent if self.isChecked() else line))
        p.drawRoundedRect(QRectF(x, y, 38, 21), 10.5, 10.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(bg if self.isChecked() else ink))
        p.drawEllipse(QRectF(x + (20 if self.isChecked() else 3), y + 3, 15, 15))
        p.end()


class Sample(QPushButton):
    def __init__(self, panel, name):
        super().__init__()
        self.panel = panel
        self.theme = name
        self.setAccessibleName(name)
        self.setObjectName("sample" + name)
        self.setCursor(POINTER)
        self.setFixedHeight(73)
        self.setCheckable(True)
        self.setChecked(name == panel.ui.prefs["theme"])
        self.clicked.connect(self.select)

    def select(self):
        self.panel.ui.setting("theme", self.theme)
        self.panel.paletteChanged()

    def paintEvent(self, event):
        u = self.panel.ui
        paper, ink = THEMES[self.theme][:2]
        active = self.theme == u.prefs["theme"]
        accent = u.colors[3]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if active or self.underMouse() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(
                QPen(QColor(accent if active else u.colors[2]), 1.8 if active else 1)
            )
            p.drawRoundedRect(QRectF(1, 1, self.width() - 2, 50), 12, 12)
        r = QRectF(4.5, 4.5, self.width() - 9, 43)
        p.setPen(QPen(QColor(THEMES[self.theme][6]), 1))
        p.setBrush(QColor(paper))
        p.drawRoundedRect(r, 9, 9)
        p.setFont(font("Source Serif 4", 21, 500))
        p.setPen(QColor(ink))
        p.drawText(r, CENTER, "Aa")
        p.setFont(font("DM Sans", 12, 600 if active else 500))
        p.setPen(QColor(accent if active else u.colors[2]))
        p.drawText(QRectF(0, 53, self.width(), 20), CENTER, self.theme)
        p.end()


class Card(QFrame):
    def __init__(self, u, popup=False):
        flags = Qt.WindowType
        super().__init__(
            u if popup else u.body,
            flags.Popup | flags.FramelessWindowHint | flags.NoDropShadowWindowHint
            if popup
            else flags.Widget,
        )
        self.ui = u
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if popup:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(398)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 13, 18, 24)
        self.body = QFrame()
        self.body.setObjectName("surface")
        outer.addWidget(self.body)
        shadow = QGraphicsDropShadowEffect(self.body)
        shadow.setOffset(0, 5)
        shadow.setBlurRadius(22)
        shadow.setColor(QColor(12, 22, 18, 40))
        self.body.setGraphicsEffect(shadow)
        self.layoutBox = QVBoxLayout(self.body)
        self.layoutBox.setContentsMargins(22, 17, 22, 19)
        self.layoutBox.setSpacing(10)
        self.symbols = []

    def header(self, title, back=None):
        line = row()
        if back:
            line.addWidget(self.symbol("back", "Back", back))
        lab = QLabel(title)
        lab.setObjectName("cardHeading")
        line.addWidget(lab)
        line.addStretch()
        line.addWidget(self.symbol("close", "Close", self.close))
        return line

    def symbol(self, key, title, fn):
        b = action("", fn, "quiet")
        b.setAccessibleName(title)
        b.setToolTip(title)
        b.setFixedSize(29, 29)
        b.setIconSize(QSize(17, 17))
        self.symbols.append((b, key))
        return b

    def paletteChanged(self):
        bg, ink, muted, accent, tint, _, border, panel = self.ui.colors
        surface = {
            "Paper": "#FFFDF9",
            "White": "#FFFFFF",
            "Ink": "#1D1E26",
            "Dusk": "#262F2B",
        }[self.ui.prefs["theme"]]
        self.body.setStyleSheet(f"""
        QFrame#surface {{background:{surface}; border-radius:19px;border:1px solid {border};}}
        QLabel#cardHeading {{font:600 22px 'Source Serif 4';color:{ink};}}
        QLabel#value {{font:600 13px 'DM Sans';color:{accent};}}
        QLabel#rule {{background:{border};}}
        QLabel#detail {{color:{muted};font-size:14px;}}
        QPushButton#quiet {{border-radius:14px;padding:3px;}}
        QPushButton#family {{background:{panel};padding:6px 13px;text-align:left;border-radius:10px;}}
        QPushButton#family:hover,QPushButton#quiet:hover,QPushButton:focus {{background:{tint};}}
        QSlider::groove:horizontal {{background:{border};height:4px;border-radius:2px;}}
        QSlider::sub-page:horizontal {{background:{accent};border-radius:2px;}}
        QSlider::handle:horizontal {{background:{accent};width:14px;margin:-5px 0;border-radius:7px;}}
        QSlider::handle:horizontal:hover,QSlider::handle:horizontal:focus {{background:{ink};}}
        """)
        for b, key in self.symbols:
            b.setIcon(icon(key, muted))
        self.update()


class Preferences(Card):
    def __init__(self, u):
        super().__init__(u, True)
        self.stack = QStackedWidget()
        self.layoutBox.addWidget(self.stack)
        main = QWidget()
        self.stack.addWidget(main)
        col = QVBoxLayout(main)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        col.addLayout(self.header("Appearance"))
        samples = row(8)
        self.samples = []
        for name in THEMES:
            b = Sample(self, name)
            self.samples.append(b)
            samples.addWidget(b, 1)
        col.addLayout(samples)
        self.faces = []
        if u.prefs["mode"] == "Reader":
            self.family = action("", lambda: self.stack.setCurrentIndex(1), "family")
            self.family.setAccessibleName("Choose a typeface")
            self.family.setFixedHeight(45)
            layout = QHBoxLayout(self.family)
            layout.setContentsMargins(14, 0, 10, 0)
            self.face = QLabel()
            self.face.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(self.face, 1)
            self.arrow = QLabel()
            self.arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(self.arrow)
            col.addWidget(self.family)
            self.addFonts()
            self.addSlider(col, "lead", "Line spacing", 13, 21, 10)
            self.addSlider(col, "width", "Text width", 20, 39, 1)
        else:
            self.addSlider(col, "zoom", "Zoom", 11, 50, 20)
        line = QLabel()
        line.setObjectName("rule")
        line.setFixedHeight(1)
        col.addWidget(line)
        self.addColors(col)
        fill = Switch(u, "Fill as you read", "fill")
        fill.setToolTip(
            "Sweep the word color through the letters in sync with the voice."
        )
        phrase = Switch(u, "Highlight current phrase", "phrase")
        phrase.setToolTip("Turn off Fill as you read to use background highlighting.")
        phrase.setDisabled(fill.isChecked())
        fill.toggled.connect(phrase.setDisabled)
        col.addWidget(fill)
        col.addWidget(phrase)
        col.addWidget(Switch(u, "Skip headers and footers", "clean"))
        self.paletteChanged()

    def addColors(self, col):
        line = row(4)
        line.addWidget(QLabel("Word color"))
        line.addStretch()
        self.swatches = {}
        for name, code in (
            ("Theme", "theme"),
            ("Amber", "#edaf23"),
            ("Blue", "#488de2"),
            ("Violet", "#9b73dc"),
            ("Rose", "#e56689"),
            ("Custom", "custom"),
        ):
            button = action("", lambda c=code: self.selectColor(c))
            button.setToolTip(name + " color")
            button.setAccessibleName(name + " highlight")
            button.setFixedSize(29, 29)
            button.setCheckable(True)
            line.addWidget(button)
            self.swatches[code] = button
        col.addLayout(line)
        self.colorPage = QWidget()
        self.stack.addWidget(self.colorPage)
        palette = QVBoxLayout(self.colorPage)
        palette.setContentsMargins(0, 0, 0, 0)
        palette.setSpacing(14)
        palette.addLayout(self.header("Custom color", self.backFromColor))
        self.preview = QLabel("Read along")
        self.preview.setFixedHeight(77)
        self.preview.setAlignment(CENTER)
        palette.addWidget(self.preview)
        self.channels = []
        for label, maximum in [("Hue", 359), ("Saturation", 100), ("Lightness", 100)]:
            r = row(14)
            title = QLabel(label)
            title.setFixedWidth(80)
            r.addWidget(title)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, maximum)
            slider.setAccessibleName(label)
            slider.setCursor(POINTER)
            slider.setMinimumHeight(30)
            self.channels.append(slider)
            slider.valueChanged.connect(self.previewColor)
            r.addWidget(slider)
            palette.addLayout(r)
        r = row(12)
        r.addWidget(QLabel("Hex"))
        self.hexColor = QLineEdit()
        self.hexColor.setAccessibleName("Hex color")
        self.hexColor.setMaxLength(7)
        self.hexColor.textEdited.connect(self.hexEdited)
        self.hexColor.returnPressed.connect(self.commitColor)
        r.addWidget(self.hexColor)
        self.applyColor = action("Use color", self.commitColor, "primary")
        r.addWidget(self.applyColor)
        palette.addLayout(r)
        palette.addStretch()

    def backFromColor(self):
        self.stack.setCurrentIndex(0)
        self.paletteChanged()

    def selectColor(self, code):
        if code == "custom":
            self.setChannels(highlightColor(self.ui))
            self.stack.setCurrentWidget(self.colorPage)
        else:
            self.ui.setting("highlightColor", code)
        self.paletteChanged()

    def setChannels(self, color):
        h, s, l, _ = color.getHslF()
        for slider, v in zip(
            self.channels, [max(0, round(360 * h)), round(s * 100), round(l * 100)]
        ):
            slider.blockSignals(True)
            slider.setValue(v)
            slider.blockSignals(False)
        self.showColor(color)
        self.hexColor.setText(color.name())

    def showColor(self, color):
        self.selected = color
        self.applyColor.setEnabled(True)
        fg = (
            "#17201d"
            if color.lightnessF() > 0.57 or color.greenF() > 0.68
            else "#ffffff"
        )
        self.preview.setStyleSheet(
            f"background:{color.name()};color:{fg};border-radius:12px;font:600 24px 'Source Serif 4';"
        )

    def hexEdited(self, text):
        value = text.removeprefix("#")
        c = QColor("#" + value)
        if len(value) != 6 or not c.isValid():
            self.applyColor.setEnabled(False)
            return
        self.setChannels(c)

    def previewColor(self):
        h, s, l = [v.value() for v in self.channels]
        c = QColor.fromHslF(h / 360, s / 100, l / 100)
        self.showColor(c)
        self.hexColor.setText(c.name())

    def commitColor(self):
        if self.applyColor.isEnabled():
            self.ui.setting("highlightColor", self.selected.name())
            self.backFromColor()

    def updateSwatches(self):
        current = self.ui.prefs["highlightColor"]
        for code, button in self.swatches.items():
            custom = code == "custom"
            chosen = code == current or (custom and current not in self.swatches)
            color = (
                (current if chosen else self.ui.colors[7])
                if custom
                else self.ui.colors[3]
                if code == "theme"
                else code
            )
            stroke = self.ui.colors[1] if chosen else "transparent"
            button.setChecked(chosen)
            button.setText("+" if custom and not chosen else "")
            button.setStyleSheet(f"""QPushButton {{background:{color};padding:0;margin:3px;border-radius:11px;border:2px solid {stroke};font:600 16px 'DM Sans';color:{self.ui.colors[1]};}}
            QPushButton:hover,QPushButton:focus {{border:2px solid {self.ui.colors[2]};}}""")

    def addSlider(self, col, key, title, low, high, factor):
        line = row(12)
        lab = QLabel(title)
        lab.setFixedWidth(95)
        line.addWidget(lab)
        s = QSlider(Qt.Orientation.Horizontal)
        s.setAccessibleName(title)
        s.setObjectName(key)
        s.setRange(low, high)
        s.setPageStep(1)
        s.setCursor(POINTER)
        s.setFixedHeight(31)
        line.addWidget(s, 1)
        value = QLabel()
        value.setObjectName("value")
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value.setFixedWidth(41)
        line.addWidget(value)

        def change(i):
            v = i / factor if factor != 1 else i
            value.setText(f"{v * 100:.0f}%" if key == "zoom" else f"{v:g}")
            if v != self.ui.prefs[key]:
                self.ui.setting(key, v)

        s.setValue(round(self.ui.prefs[key] * factor))
        change(s.value())
        s.valueChanged.connect(change)
        col.addLayout(line)

    def addFonts(self):
        chooser = QWidget()
        self.stack.addWidget(chooser)
        col = QVBoxLayout(chooser)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        col.addLayout(self.header("Typeface", lambda: self.stack.setCurrentIndex(0)))
        for n in FONTS:
            b = action(n, lambda name=n: self.selectFont(name))
            b.setFixedHeight(32)
            self.faces.append(b)
            col.addWidget(b)
        col.addStretch()

    def selectFont(self, name):
        self.ui.setting("font", name)
        self.paletteChanged()
        self.stack.setCurrentIndex(0)
        self.family.setFocus()

    def paletteChanged(self):
        super().paletteChanged()
        self.updateSwatches()
        for b in self.samples:
            b.setChecked(b.theme == self.ui.prefs["theme"])
            b.update()
        if self.faces:
            family = self.ui.prefs["font"]
            self.face.setText(family)
            self.face.setStyleSheet(f"font: 18px '{family}';")
            self.arrow.setPixmap(icon("next", self.ui.colors[2]).pixmap(17, 17))
            for b in self.faces:
                bg = self.ui.colors[4] if b.text() == family else "transparent"
                b.setStyleSheet(
                    "QPushButton {font:17px '"
                    + b.text()
                    + "';text-align:left;padding:2px 12px;background:"
                    + bg
                    + "} QPushButton:hover,QPushButton:focus {background:"
                    + self.ui.colors[4]
                    + "}"
                )

    def openAt(self, anchor):
        self.ensurePolished()
        self.adjustSize()
        pt = anchor.mapToGlobal(
            QPoint(anchor.width() + 18 - self.width(), anchor.height() - 6)
        )
        bounds = self.ui.screen().availableGeometry()
        pt.setX(max(bounds.left(), min(pt.x(), bounds.right() - self.width())))
        pt.setY(max(bounds.top(), min(pt.y(), bounds.bottom() - self.height())))
        self.move(pt)
        self.show()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self.stack.currentIndex():
                self.stack.setCurrentIndex(0)
            else:
                self.close()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if not self.body.geometry().contains(e.position().toPoint()):
            self.close()
        else:
            super().mousePressEvent(e)


class DefaultCard(Card):
    def __init__(self, u):
        super().__init__(u)
        chosen = association.is_default()
        self.layoutBox.addLayout(
            self.header("Open PDFs with ReadLuma?" if not chosen else "PDF preferences")
        )
        self.detail = QLabel(
            "ReadLuma is your default PDF reader."
            if chosen
            else "In Windows Settings, select .pdf and choose ReadLuma. You can change this anytime."
        )
        self.detail.setWordWrap(True)
        self.detail.setObjectName("detail")
        self.layoutBox.addWidget(self.detail)
        buttons = row()
        buttons.addStretch()
        buttons.addWidget(action("Not now" if not chosen else "Close", self.close))
        buttons.addWidget(action("Open settings", self.setup, "primary"))
        self.layoutBox.addLayout(buttons)
        self.paletteChanged()

    def setup(self):
        try:
            association.configure()
        except OSError as exc:
            self.detail.setText("Could not open Windows Settings. " + str(exc))
            self.reposition()
            return
        self.close()

    def reposition(self):
        self.adjustSize()
        self.move(self.ui.body.width() - self.width() - 8, 56)

    def closeEvent(self, e):
        self.ui.offer = None
        super().closeEvent(e)

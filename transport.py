"""Inline controls for narration speed, expression and application volume."""

from PyQt6.QtCore import Qt, QEvent, QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QSlider
from sheet import font


class AudioSlider(QSlider):
    def __init__(self, reader, speed=False, *, expression=False):
        super().__init__(Qt.Orientation.Horizontal)
        self.ui = reader
        self.speed = speed
        self.expression = expression
        self.expressionVoice = reader.live.voice if expression else None
        self.accumulated = 0
        self.setObjectName(
            "expressionSlider"
            if expression
            else "rateSlider"
            if speed
            else "volumeSlider"
        )
        self.setRange(*((50, 250) if speed else (0, 100)))
        self.setPageStep(10)
        self.setFixedHeight(37)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Playback speed" if speed else "Narration volume")
        tip = (
            "Speed  ·  Right-click for 1×"
            if speed
            else "Volume  ·  Right-click for 100%"
        )
        if expression:
            self.setAccessibleName("Voice expression")
            tip = "Expression  ·  Right-click for 50%\n0% keeps the original voice. Changes start next phrase."
        self.setToolTip(tip + "\nDrag or scroll to adjust")
        self.setValue(
            round(reader.live.speed * 100)
            if speed
            else reader.prefs["expression" if expression else "volume"]
        )
        self.valueChanged.connect(self.applyValue)
        self.describe()

    def text(self):
        return f"{self.value() / 100:g}×" if self.speed else f"{self.value()}%"

    def describe(self):
        self.setAccessibleDescription(self.text() + ". " + self.toolTip())

    def applyValue(self, n):
        self.describe()
        if self.speed:
            self.ui.setRate(n / 100)
        elif self.expression:
            self.ui.setExpression(n, self.expressionVoice)
        else:
            self.ui.setVolume(n)

    def resetLevel(self):
        self.accumulated = 0
        if self.expression:
            self.setValue(50)
            return
        if not self.speed and self.ui.prefs["muted"]:
            self.ui.setVolume(100)
        self.setValue(100)

    def wheelEvent(self, e):
        e.accept()
        angle = e.angleDelta()
        delta = angle.y() or angle.x() or e.pixelDelta().y() * 4
        if not delta:
            return
        if self.accumulated * delta < 0:
            self.accumulated = 0
        self.accumulated += delta
        ticks = int(self.accumulated / 120)
        self.accumulated -= 120 * ticks
        if ticks:
            self.setValue(self.value() + ticks * (1 if self.speed else 5))

    def event(self, e):
        if (
            e.type() == QEvent.Type.ShortcutOverride
            and e.modifiers() == Qt.KeyboardModifier.NoModifier
            and e.key()
            in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End)
        ):
            e.accept()
            return True
        return super().event(e)

    def track(self):
        return (54, self.width() - 9) if self.speed else (8, self.width() - 50)

    def seek(self, x):
        left, right = self.track()
        ratio = max(0, min(1, (x - left) / max(1, right - left)))
        self.setValue(self.minimum() + round(ratio * (self.maximum() - self.minimum())))

    def mousePressEvent(self, e):
        e.accept()
        if e.button() == Qt.MouseButton.RightButton:
            self.setSliderDown(False)
            self.resetLevel()
        elif e.button() == Qt.MouseButton.LeftButton:
            left, right = self.track()
            x = e.position().x()
            if left - 8 <= x <= right + 8:
                self.setSliderDown(True)
                self.seek(x)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.seek(e.position().x())
        e.accept()

    def mouseReleaseEvent(self, e):
        if self.isSliderDown():
            self.seek(e.position().x())
            self.setSliderDown(False)
        e.accept()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        bg, ink, muted, accent, tint, _, line, _ = self.ui.colors
        p = QPainter(self)
        if not self.speed and not self.expression and self.ui.prefs["muted"]:
            accent = muted
            p.setOpacity(0.65)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right = self.track()
        y = self.height() / 2
        x = left + (right - left) * (self.value() - self.minimum()) / (
            self.maximum() - self.minimum()
        )
        p.setPen(QPen(QColor(line), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(left, y), QPointF(right, y))
        p.setPen(
            QPen(QColor(accent), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        p.drawLine(QPointF(left, y), QPointF(x, y))
        p.setPen(Qt.PenStyle.NoPen)
        if self.underMouse() or self.hasFocus() or self.isSliderDown():
            halo = QColor(accent)
            halo.setAlpha(32)
            p.setBrush(halo)
            p.drawEllipse(QPointF(x, y), 10, 10)
        p.setBrush(QColor(accent))
        p.drawEllipse(QPointF(x, y), 6.5, 6.5)
        p.setPen(QColor(accent if self.speed else ink))
        p.setFont(font("DM Sans", 14 if self.speed else 13, 600))
        r = QRectF(
            0 if self.speed else right + 8, 0, 46 if self.speed else 42, self.height()
        )
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()

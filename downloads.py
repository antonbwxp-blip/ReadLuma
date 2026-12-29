"""Opt-in downloads. Only Start starts the network worker."""

import json, sys
from pathlib import Path
from PyQt6.QtCore import QLockFile, QProcess, Qt
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QProgressBar,
    QCheckBox,
)
from packs import CACHE, CONVERTER, VOICES, MODEL, required, remaining, installed


def mb(n):
    return f"{n / 1_000_000:.1f} MB" if n > 999999 else f"{n / 1000:.0f} KB"


def ensure(parent, voice, all_voices=False):
    if not required(voice, all_voices):
        return True
    dialog = Download(parent, voice, all_voices)
    return bool(dialog.exec())


class Download(QDialog):
    def __init__(self, parent, voice, all_voices=False):
        super().__init__(parent)
        self.voice = voice
        self.converter = voice == CONVERTER
        self.job = None
        self.lock = None
        self.extracting = False
        self.setWindowTitle("ReadLuma")
        self.setFixedWidth(460)
        self.layout_ = layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(14)
        name = voice[3:].title()
        self.title = QLabel(
            "Open this book?"
            if self.converter
            else "Download English narration?"
            if not installed(MODEL)
            else "Download more voices?"
            if all_voices
            else f"Download {name}?"
        )
        self.title.setObjectName("subhead")
        layout.addWidget(self.title)
        text = (
            "This file needs the calibre converter. ReadLuma can download it from GitHub and prepare it here. Allow 1.5 GB of temporary space. Your book stays on this PC."
            if self.converter
            else (
                f"To read aloud with {name}, get the Kokoro speech model and voice from Hugging Face. "
                if not installed(MODEL)
                else "Get the selected Kokoro voice files from Hugging Face. "
            )
            + "They stay on this PC and work offline. Your text stays private."
        )
        info = QLabel(text)
        info.setWordWrap(True)
        info.setStyleSheet("font-size:14px;")
        layout.addWidget(info)
        self.all = QCheckBox(f"Keep all {len(VOICES)} voices available offline")
        self.all.setChecked(all_voices)
        self.all.setEnabled(not all_voices)
        self.all.setVisible(
            not self.converter and len(required(voice, True)) > len(required(voice))
        )
        layout.addWidget(self.all)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.progress.setFixedHeight(5)
        self.progress.setStyleSheet(
            "QProgressBar {border:0;background:"
            + parent.colors[6]
            + "} QProgressBar::chunk {background:"
            + parent.colors[3]
            + "}"
        )
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        row.addStretch()
        self.no = QPushButton("Not now")
        self.no.clicked.connect(self.reject)
        self.no.setAutoDefault(False)
        row.addWidget(self.no)
        self.yes = QPushButton()
        self.yes.setObjectName("primary")
        self.yes.setAutoDefault(False)
        self.yes.clicked.connect(self.start)
        row.addWidget(self.yes)
        self.all.toggled.connect(self.updateSize)
        self.updateSize()

    def updateSize(self):
        self.keys = required(self.voice, self.all.isChecked())
        n = sum(remaining(k) for k in self.keys)
        self.yes.setText("Download  ·  " + mb(n) if n else "Finish setup")
        self.status.setText("One-time download   ·   Saved in ReadLuma")

    def start(self):
        if self.job:
            return
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.lock = QLockFile(str(CACHE / "download.lock"))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            self.status.setText(
                "Another ReadLuma window is downloading. Try again in a moment."
            )
            return
        self.updateSize()
        if not self.keys:
            self.lock.unlock()
            self.accept()
            return
        self.job = p = QProcess(self)
        self.issue = ""
        self.yes.hide()
        self.all.setEnabled(False)
        self.no.setText("Cancel")
        self.status.setText("Connecting…")
        self.progress.setValue(0)
        self.progress.show()
        p.readyReadStandardOutput.connect(self.read)
        p.finished.connect(self.finishedJob)
        p.start(
            str(Path(sys.executable).with_name("python.exe")),
            ["-B", "-u", str(Path(__file__).with_name("packs.py")), *self.keys],
        )
        if not p.waitForStarted(3000) and self.job:
            self.issue = "The download service could not start."
            self.finishedJob(1)

    def read(self):
        while self.job and self.job.canReadLine():
            data = json.loads(bytes(self.job.readLine()))
            if isinstance(data, dict):
                self.issue = data["error"]
                continue
            name, n, size = data
            self.extracting = name.startswith("Preparing")
            self.no.setEnabled(not self.extracting)
            if self.extracting:
                self.progress.setRange(0, 0)
                self.status.setText(name)
            else:
                self.progress.setRange(0, 1000)
                self.progress.setValue(round(n * 1000 / size))
                self.status.setText(f"{name}   ·   {mb(n)} of {mb(size)}")

    def finishedJob(self, code, *args):
        self.read()
        self.extracting = False
        self.no.setEnabled(True)
        self.job.deleteLater()
        self.job = None
        self.lock.unlock()
        if code == 0 and all(installed(k) for k in self.keys):
            self.accept()
            return
        self.updateSize()
        self.all.setEnabled(True)
        self.yes.show()
        self.no.setText("Close")
        self.progress.hide()
        self.status.setText(
            self.issue or "Download paused. Check your connection and retry."
        )

    def reject(self):
        if self.extracting:
            return
        if self.job:
            job = self.job
            job.kill()
            job.waitForFinished(2000)
        super().reject()

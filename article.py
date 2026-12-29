"""Review a page and edit the text before saving the portable EPUB."""

import json, sys
from pathlib import Path
from PyQt6.QtCore import QProcess, QTimer, Qt
from PyQt6.QtWidgets import (
    QDialog,
    QLineEdit,
    QLabel,
    QPlainTextEdit,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QMessageBox,
)
from imports import publish, plain


class Task(QDialog):
    def __init__(self, parent, path=None, url=""):
        super().__init__(parent)
        self.path = path
        self.result_file = None
        self.data = {}
        self.setWindowTitle("Import book" if path else "New book")
        self.setMinimumWidth(530)
        col = QVBoxLayout(self)
        col.setContentsMargins(26, 22, 26, 24)
        col.setSpacing(14)
        title = QLabel("Opening your book…" if path else "Turn a page into a book")
        title.setObjectName("subhead")
        col.addWidget(title)
        self.job = None
        if not path:
            row = QHBoxLayout()
            self.url = QLineEdit(url)
            self.url.setPlaceholderText("Paste a public article link")
            self.url.setClearButtonEnabled(True)
            row.addWidget(self.url)
            self.get = QPushButton("Extract")
            self.get.setObjectName("primary")
            self.get.clicked.connect(self.run)
            self.get.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(self.get)
            col.addLayout(row)
            self.name = QLineEdit()
            self.name.setPlaceholderText("Book title")
            self.by = QLineEdit()
            self.by.setPlaceholderText("Author  ·  optional")
            col.addWidget(self.name)
            col.addWidget(self.by)
            self.edit = QPlainTextEdit()
            self.edit.setPlaceholderText(
                "Review the extracted article here, or paste your own text.\n\nUse # before a heading to start a section."
            )
            self.edit.setStyleSheet(
                "QPlainTextEdit {border:1px solid "
                + parent.colors[6]
                + '; padding:13px; font:17px "Source Serif 4";border-radius:7px;}'
            )
            self.edit.setMinimumHeight(195)
            col.addWidget(self.edit)
            self.edit.textChanged.connect(self.progress)
            self.resize(630, min(635, parent.height() - 14))
        self.status = QLabel(
            "Converting to EPUB locally…"
            if path
            else "A local EPUB will be saved in your library."
        )
        self.status.setWordWrap(True)
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        col.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        btn = QPushButton("Cancel")
        btn.clicked.connect(self.reject)
        row.addWidget(btn)
        if not path:
            self.save = QPushButton("Save and read")
            self.save.setObjectName("primary")
            self.save.clicked.connect(self.create)
            self.save.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(self.save)
            self.save.setEnabled(False)
        col.addLayout(row)
        if path:
            QTimer.singleShot(10, self.run)

    def progress(self):
        n = len(self.edit.toPlainText().split())
        self.save.setEnabled(n > 0 and not self.job)
        self.status.setText(
            f"{n:,} words   ·   About {max(1, round(n / 155))} min   ·   Saved locally as EPUB"
        )

    def run(self):
        if self.job:
            return
        if self.path:
            request = {"file": self.path}
        else:
            url = self.url.text().strip()
            if not url:
                self.url.setFocus()
                return
            if "://" not in url:
                url = "https://" + url
            request = {"url": url}
            if self.edit.document().isModified() and self.edit.toPlainText().strip():
                if (
                    QMessageBox.question(
                        self,
                        "Replace text",
                        "Replace your edited text with a new article?",
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
            self.status.setText("Finding the article and its headings…")
            self.get.setEnabled(False)
            self.save.setEnabled(False)
            self.url.setEnabled(False)
            self.edit.setReadOnly(True)
        self.job = p = QProcess(self)
        p.finished.connect(self.received)
        p.start(
            str(Path(sys.executable).with_name("python.exe")),
            ["-B", str(Path(__file__).with_name("imports.py"))],
        )
        if not p.waitForStarted(3000):
            self.status.setText("The import process could not start.")
            return
        p.write(json.dumps(request).encode())
        p.closeWriteChannel()

    def received(self, *_):
        p = self.job
        if not p:
            return
        self.job = None
        try:
            res = json.loads(bytes(p.readAllStandardOutput()))
        except Exception:
            res = {"error": "Import failed. Try opening an unlocked EPUB copy."}
        p.deleteLater()
        if not self.path:
            self.get.setEnabled(True)
            self.url.setEnabled(True)
            self.edit.setReadOnly(False)
            self.save.setEnabled(bool(self.edit.toPlainText().strip()))
        if "error" in res:
            self.status.setText(res["error"][:450])
            return
        if self.path:
            self.result_file = res["path"]
            self.accept()
            return
        self.data = res
        self.name.setText(res["title"])
        self.by.setText(res["author"])
        self.edit.setPlainText(
            "\n\n".join(("# " if k == "h" else "") + s for k, s in res["blocks"])
        )
        self.edit.document().setModified(False)
        self.progress()

    def create(self):
        try:
            a = plain(self.edit.toPlainText(), self.name.text().strip())
            a.update(
                author=self.by.text().strip(),
                source=self.data.get("source", ""),
                date=self.data.get("date", ""),
            )
            self.result_file = publish(a)
            self.accept()
        except Exception as e:
            self.status.setText(str(e)[:300])

    def done(self, r):
        if self.job:
            p = self.job
            self.job = None
            p.kill()
            p.waitForFinished(1500)
        super().done(r)

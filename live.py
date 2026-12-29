"""Bounded in-memory speech pipeline. Nothing from the player is written to disk."""

import sys, json, struct, bisect, time, io, wave
from collections import deque
from pathlib import Path
from PyQt6.QtCore import QObject, QProcess, QTimer, QBuffer, QIODevice, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput


def fromWord(passage, word, immediate=False):
    """Trim a cached mono PCM passage and keep both timing tracks aligned."""
    page, first, end, starts, data, stops = passage
    if first == word and not immediate:
        return passage
    index = word - first
    with wave.open(io.BytesIO(data), "rb") as source:
        rate = source.getframerate()
        if index:
            # Keep as much onset as possible without replaying the previous word.
            cut = max(stops[index - 1] if stops else 0, starts[index] - 24)
        else:
            # Skip only quiet lead-in on an explicit replay. Preserve pauses
            # between consecutive sentences during continuous listening.
            head = source.readframes(min(rate // 2, round(rate * starts[0] / 1000)))
            samples = struct.iter_unpack("<h", head)
            onset = next(
                (i for i, (v,) in enumerate(samples) if abs(v) > 64), len(head) // 2
            )
            cut = max(0, onset * 1000 // rate - 25)
            if not cut:
                return passage
        source.setpos(round(cut * rate / 1000))
        pcm = bytearray(source.readframes(source.getnframes()))
    # The cut may be in the middle of a waveform. Fade in over 3 ms.
    ramp = min(len(pcm) // 2, round(rate * 0.003))
    for i in range(ramp):
        sample = struct.unpack_from("<h", pcm, i * 2)[0]
        struct.pack_into("<h", pcm, i * 2, round(sample * i / ramp))
    out = io.BytesIO()
    with wave.open(out, "wb") as dest:
        dest.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        dest.writeframes(pcm)
    return (
        page,
        word,
        end,
        [t - cut for t in starts[index:]],
        out.getvalue(),
        [t - cut for t in stops[index:]],
    )


class Live(QObject):
    moved = pyqtSignal(int, int)
    changed = pyqtSignal()
    failure = pyqtSignal(str)
    sampleReady = pyqtSignal(int, bytes, str)

    def __init__(self, voice, rate, expression=50):
        super().__init__()
        self.voice = voice
        self.expression = expression
        self.recent = deque(maxlen=18)
        self.book = None
        self.page = self.word = 0
        self.speed = rate
        self.active = False
        self.done = False
        self.running = False
        self.ready = False
        self.generation = 0
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.mediaStatusChanged.connect(self.media)
        self.player.errorOccurred.connect(self.media_error)
        self.player.setPlaybackRate(self.speed)
        if hasattr(self.player, "setPitchCompensation"):
            self.player.setPitchCompensation(True)
        self.timer = QTimer(self, interval=16)
        self.resetClock()
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.proc = None
        self.job = None
        self.staged = []
        self.buffer = None
        self.cursor = None
        self.current = None
        self.endPage = False
        self.closed = False
        self.fault = ""
        self.engine = ""
        self.sample = None
        self.sampleID = 0

    def boot(self):
        if self.proc or self.closed:
            return
        self.fault = ""
        self.buf = bytearray()
        self.err = ""
        p = self.proc = QProcess(self)
        p.readyReadStandardOutput.connect(self.read)
        p.readyReadStandardError.connect(self.stderr)
        p.finished.connect(self.exited)
        p.errorOccurred.connect(
            lambda e: (
                self.fail("Could not launch the speech engine.")
                if e == QProcess.ProcessError.FailedToStart
                else None
            )
        )
        p.start(
            str(Path(sys.executable).with_name("python.exe")),
            ["-B", "-u", str(Path(__file__).with_name("speech.py")), self.voice],
        )

    def stderr(self):
        self.err = (
            self.err + bytes(self.proc.readAllStandardError()).decode(errors="replace")
        )[-1600:]

    def exited(self, *_):
        self.ready = False
        p = self.proc
        self.proc = None
        self.job = None
        if p:
            p.deleteLater()
        if not self.closed and not self.fault:
            self.fail(
                self.err[-500:] or "The speech engine stopped. Press play to retry."
            )

    def fail(self, msg):
        self.fault = msg
        self.active = False
        self.changed.emit()
        self.failure.emit(msg)

    def read(self):
        if not self.proc:
            return
        self.buf.extend(self.proc.readAllStandardOutput().data())
        while len(self.buf) >= 8:
            n, m = struct.unpack_from("<II", self.buf)
            if n > 100000 or m > 16000000:
                self.fail("Unexpected speech engine output.")
                self.proc.kill()
                return
            if len(self.buf) < 8 + n + m:
                return
            h = json.loads(self.buf[8 : 8 + n])
            data = bytes(self.buf[8 + n : 8 + n + m])
            del self.buf[: 8 + n + m]
            if "ready" in h:
                self.ready = True
                self.engine = h["ready"]
            else:
                job = self.job
                self.job = None
                if job and job[0] == "sample":
                    if job[1] == self.sampleID:
                        self.sampleReady.emit(job[1], data, h.get("error", ""))
                    self.pump()
                    continue
                if job and job[0] != self.generation:
                    self.pump()
                    continue
                if "error" in h:
                    if job:
                        self.cursor = job[1:3]
                    self.fail(h["error"])
                    return
                if job:
                    passage = (*job[1:], h["ms"], data, h.get("stops", []))
                    self.staged.append(passage)
                    self.recent.append(passage)
                    while sum(len(p[4]) for p in self.recent) > 12 * 1024 * 1024:
                        self.recent.popleft()
            self.pump()
            self.changed.emit()

    def audition(self, voice, expression):
        # Samples share the existing ONNX process, but never enter the book
        # queue or its replay history. Rapid changes keep only the last request.
        self.cancelSample()
        self.sample = (voice, expression)
        if not self.proc:
            self.boot()
        self.pump()
        return self.sampleID

    def cancelSample(self):
        self.sampleID += 1
        self.sample = None

    def pump(self):
        if self.closed:
            return
        if self.sample and self.ready and not self.job:
            voice, level = self.sample
            self.sample = None
            self.job = ("sample", self.sampleID)
            line = "Wait, did you hear that? The whole forest is waking up!"
            self.proc.write(json.dumps([voice, line.split(), level]).encode() + b"\n")
            return
        if not self.active or not self.book:
            return
        # A seek can hit the cache even while the worker is finishing an
        # obsolete job. Never wait for synthesis to replay available audio.
        while (
            self.cursor
            and len(self.staged) < 2 + int(not self.current)
            and (not self.job or self.job[0] != self.generation)
        ):
            pg, word = self.cursor
            hit = next(
                (
                    p
                    for p in reversed(self.recent)
                    if p[0] == pg and p[1] <= word < p[2]
                ),
                None,
            )
            if hit is None:
                break
            self.staged.append(
                fromWord(hit, word, immediate=not self.current and not self.staged)
            )
            self.cursor = self.book.next(pg, hit[2])
        if not self.current and self.staged:
            self.current = self.staged.pop(0)
            self.resetClock()
            pg, w, end, ms, data, _ = self.current
            self.running = False
            self.buffer = QBuffer(self)
            self.buffer.setData(data)
            self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            self.player.setSourceDevice(self.buffer, QUrl("memory:///passage.wav"))
            self.player.setPlaybackRate(self.speed)
            self.player.play()
            self.running = True
            self.changed.emit()
        if self.cursor is None:
            if not self.current and not self.staged and not self.job:
                self.active = False
                self.done = True
                self.changed.emit()
            return
        if self.job or not self.ready or len(self.staged) >= 2:
            return
        i, w = self.cursor
        a, end = self.book.segment(i, w)
        if end <= w:
            self.fail("There is no readable text on this page.")
            return
        segment = self.book.page(i).words[w:end]
        # Match a full phrase, without changing the words on screen.
        words = [x.text for x in segment]
        if not words[-1].endswith((".", "?", "!", ":", ";", ",", "”", "…")):
            words[-1] += "."
        self.job = (self.generation, i, w, end)
        self.cursor = self.book.next(i, end)
        self.proc.write(
            json.dumps([self.voice, words, self.expression]).encode() + b"\n"
        )

    def release(self):
        self.running = False
        self.current = None
        if self.buffer:
            self.player.stop()
            self.player.setSource(QUrl())
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None

    def reset(self, book, page, word, play=False):
        self.generation += 1
        self.active = False
        self.staged.clear()
        self.release()
        if book is not self.book:
            self.recent.clear()
        self.book = book
        self.page = page
        self.word = word
        self.cursor = (page, word) if book and book.page(page).words else None
        self.done = False
        self.changed.emit()
        if play and self.cursor:
            self.toggle()

    def switch(self, voice, expression=None):
        if expression is not None:
            if voice == self.voice:
                self.setExpression(expression)
            else:
                self.expression = expression
        if voice != self.voice:
            self.voice = voice
            self.recent.clear()
            self.reset(self.book, self.page, self.word, self.active)

    def setExpression(self, value):
        if self.expression == value:
            return
        self.expression = value
        self.recent.clear()
        if not self.book or self.done:
            return
        # Let the current phrase finish. Discard only the old lookahead,
        # leaving playback, position and any pending end-of-media event intact.
        self.staged.clear()
        if self.job and self.job[0] != "sample":
            self.job = (-1, *self.job[1:])
        if self.current:
            self.cursor = self.book.next(self.current[0], self.current[2])
        else:
            self.cursor = self.book.next(self.page, self.word)
        self.pump()

    def rate(self, speed):
        self.speed = speed
        self.player.setPlaybackRate(speed)
        self.changed.emit()

    def pause(self):
        self.active = False
        self.player.pause()
        self.changed.emit()

    def toggle(self):
        if not self.book:
            return
        if self.active:
            self.pause()
            return
        if self.done:
            self.reset(self.book, 0, 0)
            self.moved.emit(0, 0)
        if not self.book.page(self.page).words:
            nxt = self.book.next(self.page + 1, 0)
            if not nxt:
                self.fail("No more readable words were found. Choose a text page.")
                return
            self.reset(self.book, *nxt)
            self.moved.emit(*nxt)
        if not self.proc:
            self.boot()
        self.fault = ""
        self.active = True
        if self.current:
            self.lastUpdate = time.monotonic()
            self.player.play()
        self.pump()
        self.changed.emit()

    def media_error(self, *args):
        if self.current and not self.closed:
            self.running = False
            QTimer.singleShot(0, self.on_error)

    def on_error(self):
        if self.current:
            err = self.player.errorString()
            self.reset(self.book, self.page, self.word)
            self.fail(err or "Audio playback failed. Check the output device.")

    def media(self, state):
        if state == QMediaPlayer.MediaStatus.EndOfMedia and self.running:
            self.running = False
            g = self.generation
            QTimer.singleShot(
                0, lambda: self.advance() if g == self.generation else None
            )

    def advance(self):
        if not self.current:
            return
        pg, w, end, ms, data, _ = self.current
        self.release()
        nxt = self.book.next(pg, end)
        if nxt is None:
            self.done = True
            self.active = False
            self.word = end - 1
        else:
            if self.endPage and pg != nxt[0]:
                self.active = False
                self.endPage = False
            self.page, self.word = nxt
        self.moved.emit(self.page, self.word)
        self.pump()
        self.changed.emit()

    def resetClock(self):
        self.lastUpdate = time.monotonic()
        self.reported = 0
        self.visualPos = 0.0

    def syncClock(self):
        # Qt reports the media position less often than we paint. Interpolate
        # only between recent observations and never run through a stall.
        now = time.monotonic()
        position = self.player.position()
        if position != self.reported:
            self.reported = position
            self.lastUpdate = now
        extrapolate = min(65, (now - self.lastUpdate) * 1000) if position else 0
        self.visualPos = max(self.visualPos, position + extrapolate * self.speed)

    def wordFraction(self):
        if not self.current or not self.running:
            return 0.0 if self.active else 1.0
        page, start, _, edges, _, stops = self.current
        i = self.word - start
        if self.page != page or not 0 <= i < len(edges):
            return 1.0
        end = (
            stops[i]
            if i < len(stops)
            else edges[i + 1]
            if i + 1 < len(edges)
            else self.player.duration()
        )
        return min(1.0, max(0.0, (self.visualPos - edges[i]) / max(1, end - edges[i])))

    def tick(self):
        if not self.active or not self.running or not self.current:
            return
        self.syncClock()
        i, w, _, ms, _, _ = self.current
        idx = w + max(0, bisect.bisect_right(ms, self.visualPos) - 1)
        if i != self.page or idx != self.word:
            self.page, self.word = i, idx
            self.moved.emit(i, idx)

    def close(self):
        self.recent.clear()
        self.closed = True
        self.active = False
        self.timer.stop()
        self.release()
        if self.proc:
            p = self.proc
            p.kill()
            p.waitForFinished(2000)

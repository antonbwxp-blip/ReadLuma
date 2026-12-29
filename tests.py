"""Run against the built app with 'py -3.12 tests.py build/ReadLuma'."""

import os, sys, subprocess, tempfile, time
from pathlib import Path


def tests(root):
    sys.path.insert(0, str(root))
    from reader import Reader, init, FONTS, VOICES
    from PyQt6.QtTest import QTest
    from pages import Book
    from imports import extract, local, publish, fetch
    from packs import CACHE, EXE, CONVERTER, MODEL, installed, required, voice_key
    from PyQt6.QtCore import QTimer
    from downloads import Download
    import pymupdf

    assert len(VOICES) == 28
    assert not (root / "model").exists() and not (root / "converter").exists()
    assert not any(root.rglob("*.onnx"))
    for bad in (
        "file:///private",
        "http://127.0.0.1",
        "https://[::1]/",
        "http://user:pass@example.org/",
    ):
        try:
            fetch(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    s = (
        "<html><head><title>A book</title></head><body><nav>Sign up</nav><article><h1>A book</h1><p>"
        + ("A well-placed bookmark saves time on the next visit. " * 7)
        + "</p><h2>A new section</h2><p>"
        + ("This book is ready to read. " * 10)
        + "</p></article></body></html>"
    )
    a = extract(s.encode(), "https://example.org/book")
    assert "Sign up" not in str(a["blocks"])
    epub = publish(a)
    assert Book(epub).page(0).words
    print("Verified web extraction and EPUB")
    # Rasterize a line, then read a PDF that has no original text layer.
    scan = Path(os.environ["READLUMA_DATA"]) / "scan.pdf"
    with pymupdf.open() as original, pymupdf.open() as scanned:
        page = original.new_page(width=480, height=180)
        page.insert_text((30, 90), "A book about courage", fontsize=26)
        image = page.get_pixmap(matrix=pymupdf.Matrix(3, 3))
        sheet = scanned.new_page(width=480, height=180)
        sheet.insert_image(sheet.rect, pixmap=image)
        scanned.save(scan)
    assert "courage" in " ".join(w.text for w in Book(scan).page(0).words).lower()
    print("Verified offline OCR")
    app = init()
    app.setQuitOnLastWindowClosed(False)
    u = Reader(root / "Welcome.pdf")
    u.live.audio.setMuted(True)
    u.resize(1180, 820)
    u.show()
    QTest.qWait(150)

    def wait(cond, secs=105):
        stop = time.time() + secs
        while not cond() and time.time() < stop:
            app.processEvents()
            time.sleep(0.012)
        assert cond(), (u.live.fault, u.live.err)

    try:
        import association
        from unittest.mock import patch
        from PyQt6.QtWidgets import QSlider
        from preferences import Switch

        assert not u.offer and u.windowTitle() == u.book.title + " · ReadLuma"
        from PyQt6.QtCore import Qt, QPoint, QPointF
        from PyQt6.QtGui import QWheelEvent

        def wheel(control, x, angle):
            pos = QPoint(x, control.height() // 2)
            event = QWheelEvent(
                QPointF(pos),
                QPointF(control.mapToGlobal(pos)),
                QPoint(),
                QPoint(0, angle),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.ScrollUpdate,
                False,
            )
            app.sendEvent(control, event)
            assert event.isAccepted()

        for width in (780, 920, 1220):
            u.resize(width, 800)
            QTest.qWait(90)
            controls = [
                u.voiceBack,
                u.voice,
                u.voiceNext,
                u.speed,
                u.timer,
                u.mute,
                u.volume,
                u.expand,
            ]
            assert all(
                a.geometry().right() < b.x() for a, b in zip(controls, controls[1:])
            )
            assert u.expand.parentWidget() is u.bottom
            assert u.bottom.width() - u.expand.geometry().right() <= 32
            assert u.track.geometry().bottom() == u.bottom.height() - 1
            assert u.play.parentWidget() is u.body
            assert u.play.width() == u.play.height() == 56
            assert u.play.x() + u.play.width() == u.body.width() - 80
            assert u.play.geometry().bottom() < u.bottom.y()
            assert (
                u.body.width() - u.play.geometry().right()
                == u.body.height() - u.play.geometry().bottom()
            )
            assert u.logo.geometry().right() < u.menu.x() < u.mode.x()
            assert u.mode.x() - u.menu.geometry().right() <= 8
            assert u.area.geometry().bottom() == u.body.height() - 1
            assert not u.bottom.mask().contains(QPoint(width // 2, 25))
            for control in controls:
                assert u.bottom.mask().contains(control.geometry().center())
            assert not any(
                hasattr(u, name)
                for name in ("prev", "skip", "openBtn", "linkBtn", "numbers")
            )
        assert u.speed.minimum() == 50 and u.speed.maximum() == 250
        QTest.mouseClick(
            u.track,
            Qt.MouseButton.LeftButton,
            pos=QPoint(u.track.width() // 2, u.track.height() - 2),
        )
        assert u.live.page == u.book.n // 2
        u.go(1, 0)
        wheel(u.speed, 15, 120)
        assert u.live.speed == 0.96
        wheel(u.speed, 90, 60)
        wheel(u.speed, 90, 60)
        assert u.live.speed == 0.97
        wheel(u.speed, 90, -240)
        assert u.live.speed == 0.95
        for slider in (u.speed, u.volume):
            l, r = slider.track()
            QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(r, 16))
            QTest.mouseMove(slider, QPoint(l, 16))
            QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(l, 16))
            assert slider.value() == slider.minimum()
            if slider is u.speed:
                assert u.live.speed == 0.5
            QTest.mouseClick(slider, Qt.MouseButton.RightButton)
        assert u.live.speed == 1 and u.live.audio.volume() == 1
        wheel(u.volume, u.volume.width() - 10, -120)
        assert u.volume.value() == 95 and abs(u.live.audio.volume() - 0.95**2) < 0.001
        u.mute.click()
        assert u.live.audio.isMuted()
        u.mute.click()
        assert not u.live.audio.isMuted() and u.volume.value() == 95
        u.live.audio.setMuted(True)
        print("Verified window title, slider layout, dragging, wheel, reset and mute")
        u.voices()
        QTest.qWait(50)
        menu = app.activePopupWidget()
        from narrators import portrait

        assert len(menu.rows) == len(VOICES)
        assert all(not portrait(v).isNull() for v in VOICES)
        menu.filter(1)
        assert (
            menu.rows["af_heart"].isHidden() and not menu.rows["bm_george"].isHidden()
        )
        menu.love["bm_george"].click()
        menu.filter(3)
        assert not menu.rows["bm_george"].isHidden() and menu.rows["bf_emma"].isHidden()
        menu.love["bm_george"].click()
        assert not menu.empty.isHidden()
        menu.filter(0)
        expression = menu.findChild(QSlider, "expressionSlider")
        assert expression.isVisible() and expression.value() == 50
        wheel(expression, 70, 120)
        assert expression.value() == 55
        QTest.qWait(260)
        assert u.live.expression == 55 and u.prefs["expression"] == 55
        left, right = expression.track()
        QTest.mouseClick(expression, Qt.MouseButton.LeftButton, pos=QPoint(left, 16))
        assert expression.value() == 0
        QTest.mouseClick(expression, Qt.MouseButton.RightButton)
        QTest.qWait(260)
        assert u.live.expression == 50 and u.prefs["expression"] == 50
        menu.showLevel("af_bella")
        expression.setValue(100)
        menu.showLevel("bm_george")
        QTest.qWait(240)
        assert expression.value() == u.live.expression == 50
        assert u.expressionFor("af_bella") == 100
        assert u.expressionFor("af_heart") == 50
        assert u.volume.value() == 95 and u.live.audio.isMuted()
        menu.close()
        print("Verified expression control, wheel and reset")
        assert u.logo.toolTip().startswith(u.book.title)
        u.larger.click()
        assert u.prefs["size"] == 25
        u.smaller.click()
        assert u.prefs["size"] == 24
        u.setting("size", 51)
        u.larger.click()
        u.larger.click()
        assert u.prefs["size"] == 52
        u.setting("size", 24)
        u.appearance()
        popup = u.popup
        from sheet import highlightColor

        assert highlightColor(u).name() == u.colors[3].lower()
        popup.swatches["custom"].click()
        popup.hexEdited("#417cff")
        popup.commitColor()
        assert highlightColor(u).name() == "#417cff"
        popup.findChild(Switch, "fill").click()
        assert u.prefs["fill"]
        popup.swatches["theme"].click()
        popup.family.click()
        popup.faces[1].click()
        assert u.prefs["font"] == FONTS[1]
        popup.samples[2].click()
        assert u.prefs["theme"] == "Dusk"
        assert highlightColor(u).name() == u.colors[3].lower()
        popup.samples[0].click()
        popup.findChild(QSlider, "width").setValue(31)
        assert u.prefs["width"] == 31
        assert not popup.findChild(Switch, "phrase").isEnabled()
        popup.findChild(Switch, "fill").click()
        popup.findChild(Switch, "phrase").click()
        assert not u.prefs["phrase"]
        popup.findChild(Switch, "fill").click()
        popup.close()
        # Check both the text layout and the rasterized PDF. The leading
        # half must change first and the other half must remain uncolored.
        idx = next(
            i
            for i, word in enumerate(u.book.page(1).words)
            if word.text.startswith("consequences")
        )
        for _ in range(2):
            u.go(1, idx)
            tile = u.sheet.tiles[1]
            crop = tile.boxes[idx][0].toAlignedRect()
            frames = []
            for part in (0.0, 0.5, 1.0):
                with patch.object(u.live, "wordFraction", return_value=part):
                    frames.append(tile.grab(crop).toImage())
            first, middle, last = frames
            w = first.width()
            h = first.height()

            def difference(left, image1, image2):
                # Solid and gradient brushes round antialiased edges differently.
                return max(
                    abs(a - b)
                    for x in range(left, left + w // 3)
                    for y in range(h)
                    for a, b in zip(
                        image1.pixelColor(x, y).getRgb(),
                        image2.pixelColor(x, y).getRgb(),
                    )
                )

            assert difference(0, first, middle) > 20
            assert difference(2 * w // 3, first, middle) <= 4
            assert difference(0, middle, last) <= 4
            assert difference(2 * w // 3, middle, last) > 20
            u.modeChange()
        print("Verified directional word sweep on the reader and original PDF")

        # The Windows actions are mocked. Never change the tester's PDF defaults.
        with patch("association.configure") as setup:
            u.defaultPDF()
            u.offer.close()
            assert not setup.called
            u.defaultPDF(True)
            assert u.offer is None
            u.defaultPDF()
            u.offer.setup()
            setup.assert_called_once()
        records = association.entries(root.parent / "ReadLuma.exe")
        assert any(
            name == ".pdf" and value == association.PROGID for _, name, value in records
        )
        assert not any("userchoice" in k.lower() for k, _, _ in records)
        assert any(v.endswith('" "%1"') for _, _, v in records)
        print("Verified display controls and opt-in default PDF flow")
        s = u.sheet
        for mode in ("Reader", "PDF"):
            u.go(1)
            assert u.prefs["mode"] == mode
            # Replay the audio clock without downloading a voice model.
            from types import SimpleNamespace

            u.go(1, 19)
            voice = SimpleNamespace(
                page=1,
                word=19,
                active=True,
                running=True,
                visualPos=0,
                speed=1.0,
                wordFraction=lambda: (voice.visualPos % 24) / 24,
            )
            with patch.object(u, "live", voice):
                positions = []
                for frame in range(288):
                    voice.visualPos = frame
                    voice.word = 19 + frame // 24
                    s.roll(frame / 60)
                    positions.append(s.bar.value())
                steps = [b - a for a, b in zip(positions, positions[1:])]
                assert min(steps) >= 0 and max(steps) < 8 and len(set(positions)) > 6, (
                    mode,
                    min(steps),
                    max(steps),
                    len(set(positions)),
                )
                s.roll(5.0)
                assert s.bar.value() == positions[-1]
                voice.running = False
                voice.visualPos += 1
                s.roll(5.1)
                assert s.bar.value() == positions[-1]
                voice.running = True
                # A wheel nudge should move the line, then keep tracking it.
                with patch("stream.monotonic", return_value=6.0):
                    s.bar.setValue(positions[-1] - 45)
                assert not s.detached and u.catchup.isHidden()
                voice.visualPos += 1
                s.roll(6.1)
                assert s.bar.value() == positions[-1] - 45
                after = []
                for frame in range(144):
                    voice.visualPos = 288 + frame
                    voice.word = 31 + frame // 24
                    s.roll(6.2 + frame / 60)
                    after.append(s.bar.value())
                assert after[-1] > after[0] + 2 and after[0] == positions[-1] - 45
                assert max(abs(b - a) for a, b in zip(after, after[1:])) < 8

                # Scrolling out of view restarts the grace period on each
                # scroll and never seeks audio, even after a long drag.
                with patch("stream.monotonic", return_value=10.0):
                    s.bar.setValue(round(s.spokenY()) + 50)
                assert s.detached and not u.catchup.isHidden()
                with patch("stream.monotonic", return_value=11.0):
                    s.bar.setValue(s.bar.value() + 20)
                away = s.bar.value()
                s.roll(12.5)
                assert s.detached and s.bar.value() == away
                voice.running = False
                s.roll(13.5)
                assert s.detached and s.bar.value() == away
                voice.running = True
                for frame in range(120):
                    voice.visualPos += 1
                    s.roll(14 + frame / 60)
                assert not s.detached and u.catchup.isHidden()
                h = u.area.viewport().height()
                assert 0 < s.spokenY() - s.bar.value() < h
                with patch("stream.monotonic", return_value=17.0):
                    s.bar.setValue(s.bar.maximum())
                assert s.detached
                s.bar.setSliderDown(True)
                s.roll(19.5)
                assert s.detached
                s.bar.setSliderDown(False)
                s.roll(19.6)
                assert not s.detached and u.catchup.isHidden()
                assert 0 < s.spokenY() - s.bar.value() < h
                assert (voice.page, voice.word) == (1, 36)
            print("Verified smooth narration, pause and manual scrolling in", mode)
            u.go(1)
            s.bar.setValue(s.offsets[2] - 220)
            QTest.qWait(170)
            assert s.tiles[2].y() == s.tiles[1].y() + s.tiles[1].height()
            assert s.tiles[1].isVisible() and s.tiles[2].isVisible()
            s.bar.setValue(s.offsets[2] + 70)
            QTest.qWait(190)
            assert u.live.page == 2
            u.modeChange()
        print("Verified continuous scroll in both views")
        for i in range(u.book.n):
            u.go(i)
            for face in FONTS[:5]:
                u.setting("font", face)
                assert all(u.sheet.boxes)
            u.modeChange()
            assert all(u.sheet.boxes)
            u.modeChange()
        u.go(1, 19)
        u.bookmark()
        u.drawer()
        u.tab("Saved")
        assert u.list.count() == 1
        u.search.setText("courage")
        QTest.qWait(410)
        assert u.list.count()
        u.drawer()
        u.expand.click()
        QTest.qWait(160)
        u.hideBars()
        assert u.isFullScreen() and not u.top.isVisible() and not u.play.isVisible()
        u.wake()
        assert u.expand.isVisible() and u.play.isVisible()
        u.expand.click()
        assert not u.isFullScreen()
        print("Verified layouts, search, bookmarks and full screen")
        q = u.live
        assert q.proc is None and not CACHE.exists()
        seen = []

        def decline():
            dialog = app.activeModalWidget()
            seen.append(type(dialog))
            dialog.reject()

        for action in (
            u.toggle,
            lambda: u.pick(11),
            lambda: u.chooseVoice("af_heart"),
            u.voiceNext.click,
            u.voiceBack.click,
            lambda: u.load("test.mobi"),
        ):
            QTimer.singleShot(75, decline)
            action()
            assert (q.page, q.word, q.voice) == (1, 19, "bm_george")
            assert not q.active and not CACHE.exists()
        assert seen == [Download] * 6
        print("Verified download prompts and declining without changing position")
        # Exercise replay without installing a voice or opening an audio device.
        import io, wave
        from live import fromWord, Live
        from speech import delivery

        assert delivery(["Really?"], 0)["spread"] == 0
        assert delivery(["Really?"], 100)["lift"] > 0
        assert delivery(["Hello."], 100)["cap"] < 0.12
        assert delivery(["Hello."], 100, "af_bella")["spread"] > 1.1
        data = io.BytesIO()
        with wave.open(data, "wb") as f:
            f.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            f.writeframes(bytes(12000) + b"\x00\x10" * 18000)
        clip = (1, 19, 21, [250, 600], data.getvalue(), [540, 950])
        assert fromWord(clip, 19) is clip
        assert fromWord(clip, 19, True)[3][0] == 25
        part = fromWord(clip, 20)
        assert part[3] == [24] and part[5] == [374]
        with wave.open(io.BytesIO(part[4])) as wav:
            assert wav.getnframes() == 424 * 24
        from unittest.mock import Mock
        import live

        with patch.object(live, "QMediaPlayer", return_value=Mock()):
            replay = Live("bm_george", 1)
            replay.reset(u.book, 1, 20)
            replay.job = (-1, 1, 28, 36)
            replay.recent.append(clip)
            replay.active = True
            replay.pump()
            assert replay.current == part and replay.running
            replay.setExpression(85)
            assert replay.current == part and not replay.recent
            replay.recent.append(clip)
            replay.active = False
            replay.switch("af_heart")
            assert not replay.recent
            replay.close()
        print("Verified word replay during pending synthesis and settings changes")
        # Include a book older than the recent list. Drafts use the test profile.
        u.logo.click()
        shelf = u.shelf
        assert shelf and shelf.list.count() >= 1
        from PyQt6.QtWidgets import QPushButton

        actions = {b.text() for b in shelf.shelf.findChildren(QPushButton)}
        assert {"Add book", "Paste a link", "New book"} <= actions
        for i in range(24):
            u.db["books"][str(i)] = dict(title=f"Archive {i}", path=f"test{i}.pdf")
        shelf.reload()
        shelf.search.setText("Archive ")
        assert shelf.list.count() == 24
        for i in range(24):
            del u.db["books"][str(i)]
        shelf.new.click()
        draft = shelf.draft
        assert draft.is_file()
        shelf.back()
        shelf.firstMatch()
        assert shelf.draft == draft
        shelf.name.setText("A book of my own")
        shelf.author.setText("Test author")
        shelf.text.setPlainText(
            "The hills stood still.\n\nRain swept across the valley."
        )
        shelf.back()
        shelf.search.setText("test author")
        assert shelf.list.count() == 1
        shelf.firstMatch()
        assert "valley" in shelf.text.toPlainText()
        shelf.read.click()
        assert (
            u.shelf is None
            and not draft.exists()
            and u.book.title == "A book of my own"
        )
        u.library()
        u.shelf.search.setText("The Good Life")
        u.shelf.firstMatch()
        assert u.shelf is None and (u.live.page, u.live.word) == (1, 19)
        print("Verified full library, draft editing, EPUB creation and book resume")
        if "--downloads" not in sys.argv:
            print("All offline tests passed")
            return

        def download(key):
            d = Download(u, key)
            d.show()
            d.start()
            wait(lambda: d.job is None, 370)
            assert d.result() == 1, d.status.text()
            assert not required(key)

        download("bm_george")
        assert installed(MODEL) and not installed(voice_key("af_heart"))
        download("af_heart")
        print("Verified on-demand model and two voices")
        download(CONVERTER)
        mobi = Path(epub).with_suffix(".mobi")
        subprocess.run(
            [str(EXE), epub, str(mobi)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        assert Book(local(mobi)).n
        print("Verified web extraction, EPUB and MOBI")
        u.pick(11)
        wait(lambda: q.word >= 13)
        assert 0 <= q.wordFraction() <= 1 and u.entry["readUntil"] == [q.page, q.word]
        u.toggle()
        pos = q.player.position()
        QTest.qWait(320)
        assert not q.active and abs(q.player.position() - pos) < 100
        u.setRate(1.45)
        u.toggle()
        word = q.word
        u.chooseVoice("af_heart")
        wait(lambda: q.running and q.word > word)
        u.modeChange()
        assert q.active and u.sheet.pdf
        u.modeChange()
        u.toggle()
        u.go(1, len(u.book.page(1).words) - 1)
        u.toggle()
        wait(lambda: q.page == 2 and q.word >= 1)
        assert q.running and q.active and len(q.staged) <= 2
        u.toggle()
        print("Verified continuous narration across a page boundary")
        u.go(1, 19)
        u.save()
        assert not list(Path(os.environ["READLUMA_DATA"]).rglob("*.wav"))
        print("Verified audio clock, voice switching and pause")
    finally:
        u.close()
    u = Reader()
    assert (u.live.page, u.live.word) == (1, 19)
    u.close()
    print("All tests passed")


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        tests(Path(sys.argv[2]))
    else:
        folder = Path(sys.argv[1]).resolve() / "app"
        with tempfile.TemporaryDirectory(dir=folder.parent.parent) as td:
            env = dict(
                os.environ,
                READLUMA_DATA=td,
                TMP=td,
                TEMP=td,
                TMPDIR=td,
                QT_QPA_PLATFORM="offscreen",
                HF_HOME=td,
                HF_HUB_OFFLINE="1",
                CALIBRE_CONFIG_DIRECTORY=td,
                QT_PLUGIN_PATH=str(
                    folder / "runtime/Lib/site-packages/PyQt6/Qt6/plugins"
                ),
                PATH=str(folder / "runtime/Lib/site-packages/PyQt6/Qt6/bin")
                + ";"
                + os.environ["WINDIR"]
                + "/system32;"
                + os.environ["WINDIR"],
            )
            subprocess.run(
                [
                    str(folder / "runtime/python.exe"),
                    "-B",
                    "-u",
                    str(Path(__file__).resolve()),
                    "--child",
                    str(folder),
                    *sys.argv[2:],
                ],
                env=env,
                timeout=800,
                check=True,
            )

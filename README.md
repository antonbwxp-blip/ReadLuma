# ReadLuma

**ReadLuma is a free, open-source PDF and EPUB reader for Windows with offline text-to-speech.** Listen with 28 English Kokoro voices, follow each word as it lights up, and pick up where you left off.

[**Install for Windows x64**](https://github.com/antonbwxp-blip/ReadLuma/releases/latest/download/ReadLuma-Setup-x64.exe)  ·  [Portable ZIP](https://github.com/antonbwxp-blip/ReadLuma/releases/latest/download/ReadLuma-Windows-x64.zip)  ·  [**Listen to voice samples**](https://antonbwxp-blip.github.io/ReadLuma/#listen)  ·  [Releases and checksums](https://github.com/antonbwxp-blip/ReadLuma/releases)  ·  [Report an issue](https://github.com/antonbwxp-blip/ReadLuma/issues)

Click a word to start. Change narrator, expression and speed as you read. Switch between an adjustable reading layout and the original PDF. Save an article or pasted text as an EPUB. Narration runs locally after a one-time voice download. No account or API key is needed.

![ReadLuma showing the current sentence and word](docs/reader.png)

## Start reading

**Recommended** — Run **ReadLuma-Setup-x64.exe**, choose a folder and select **Install**. Setup adds ReadLuma to your Start menu and the PDF **Open with** list for your Windows account. On the last screen choose **Set up PDFs** to go to Windows Settings. Select **.pdf**, choose **ReadLuma** and confirm. On Windows 10, look under **Choose default apps by file type**. You can also do this later from **⋯ → Default PDF reader**. Setup never selects a default for you.

**Portable option** — Extract the entire Windows ZIP to a writable folder, then open **ReadLuma.exe**. Keep the app folder beside it. For an existing portable library, continue using the ZIP and keep the Data folder. Setup uses a separate folder and does not migrate a portable profile.

Both downloads are unsigned and target x64 Windows 10 and 11. Windows may show a publisher warning. Compare the SHA-256 checksum with the release notes. You can open PDFs and EPUBs offline on first launch. No administrator rights, extra software or account are required. To update an installed copy, close ReadLuma and run the new installer. Uninstall from Windows Settings → Apps. The Data folder containing saved books, voices and reading progress stays in place.

The first launch opens a short demonstration book on its first lesson. Click a word or press Space to hear it. Click the book icon at the upper left to open **Library**. Choose **Add book** for a file or **Paste a link** for an article. Search by title or author, sort by title or recency, or continue reading. The list includes all books you’ve opened and saved EPUBs from the Library folder. External books stay in their original location. If you move one, use **Add book** to locate it again. The list icon opens contents, bookmarks, search and recent books.

Choose **New book** to start a blank draft. Paste text, optionally add a title and author, then choose **Save and read** to make a local EPUB. Drafts, including blank ones, are saved automatically in `Data/Library/Drafts` until you publish or discard them. Press Esc to return to the library.

Scroll continuously through the book in either view. **A−** and **A+** shrink and enlarge the text or zoom the original page. **Aa** opens theme previews, font samples, spacing, text width and highlighting. Source Serif 4, Literata, Lora, EB Garamond and Atkinson Hyperlegible come first. Choose a paper colour, column width, type size and line spacing. Original view preserves the source layout. Its scale control replaces the typography controls.

Text can be set from 16 to 52 px. In **Aa → Word color**, the first swatch follows your theme. Pick a preset or use **+** to set a custom color with sliders or a hex code. The reader blends it with the background to keep text legible.

Turn on **Aa → Fill as you read** for a karaoke-style sweep through the letters. Spoken words retain their color. A narrow bright edge moves with the narration as the color travels across the word. The sweep follows the speech clock, stops on pause and moves back when you rewind. Scrolling ahead leaves it in place. Turn the effect off to use the usual word and phrase backgrounds. On original PDF pages the reader tints the printed text inside each word boundary. Scanned pages and colored backgrounds can look different.

![Example of a word filling mid-narration](docs/ink.png)

![Reading preferences](docs/preferences.png)

## Opening PDFs from Windows

The first time you open your own PDF, ReadLuma offers to be your PDF reader. Choose **Open settings** to register this copy of ReadLuma for your account. Select **.pdf** in Windows settings, choose **ReadLuma** and confirm. If Windows opens the general Default apps page, search for .pdf there. You can dismiss the offer and use **⋯ → Default PDF reader** later. Windows keeps your existing choice until you change it. If you move the portable folder, use that menu again to update its location.

## Optional downloads

ReadLuma asks before downloading. Choose **Not now** to stay on the current page. The progress window shows the transfer size and allows cancellation during download. An interrupted transfer can resume on retry if the server supports it. The app checks each download against its SHA-256 value before use.

| When you need it | Download | Size |
| --- | --- | --- |
| First play or first click on a word | English Kokoro model and one voice | 92.9 MB |
| Another narrator | One additional voice | 522 KB |
| All 28 voices, including the model | Optional checkbox or narrator menu | 107 MB total |
| MOBI, AZW3, DOCX and other formats needing conversion | Portable calibre converter | 264.8 MB |

The voice files come from Hugging Face and the converter comes from the calibre GitHub release. Allow 1.5 GB of temporary space for converter setup. Choose all voices for instant offline switching. Selecting an unavailable voice while listening pauses narration during the prompt and returns to the current word. No book content is sent to the download servers.

![First narration download](docs/download.png)

## Controls

| Key | Action |
| --- | --- |
| Space | Read or pause |
| Left or right | Previous or next phrase |
| Alt+Left / Alt+Right | Previous or next narrator |
| [ or ] | Adjust speed by 0.01× |
| M | Mute or restore narration volume |
| V | Switch reading and original views |
| T | Reading preferences |
| Ctrl + or Ctrl − | Zoom or change type size |
| F11 / Esc | Enter or leave full screen |
| Page Up / Page Down | Scroll one screen |
| Ctrl+G | Jump to a page |
| Ctrl+O | Add book |
| Ctrl+L | Import a public web page |
| Ctrl+V | Paste an article link or text |
| Ctrl+F | Search the current book |
| Ctrl+Shift+L / Ctrl+N | Library / new book |
| Ctrl+B / B | Contents and bookmarks / bookmark current word |

Click the narrator’s name to browse illustrated profiles. Filter by accent or use the heart to save favorites. Click a name to switch narrators. The play icon beside each name previews the same line without losing your book position. A download icon means a voice needs to be installed first. Previews use the same local speech engine, speed, volume and mute settings as your book.

Adjust **Expression** in the narrator panel. Each narrator remembers its own level, including adjustments made during previews. The reader reduces added pitch variation for phrases that already have a wide range. Bella has extra headroom at the top of the slider. At 0% you hear the original model delivery. Higher levels widen the narrator’s pitch range, emphasize stressed words, and vary pacing and pauses. Book playback changes on the next phrase. While a preview is playing, changing the slider replays that line. Drag or scroll to adjust, or right-click to restore 50%.

Click a word in a recently narrated sentence to replay it from that word. The reader keeps up to 18 passages (12 MiB total, including lookahead) in memory. Older passages are generated again. Switching books, changing the voice or expression, or changing header removal clears this audio history.

Use the arrows beside the voice name to cycle through narrators or click the name to choose a voice. In both views the page scrolls smoothly with the spoken words, adjusting to the narration speed and line spacing. Pausing also stops the scroll. Scroll a little to adjust the height of the spoken line. If you scroll it out of view, following resumes two seconds after your last scroll. **Back to voice** returns immediately. Neither changes your listening position. A voice change restarts at the current word. Playback speed ranges from 0.50× to 2.50×. Play floats above the controls with equal bottom and right margins. Full screen is in the bottom-right corner. When space is tight, the floating controls move out of the way during scrolling or narration. Move the mouse to reveal them. Click the timeline at the bottom edge to jump within the book. Drag either slider or roll the mouse wheel over its track or number. Each wheel step changes speed by 0.01× or volume by 5 percentage points. Right-click speed to restore 1× or volume to restore 100%. Click the speaker to mute or unmute ReadLuma independently of your Windows volume. The reader saves these preferences automatically. Speed changes use the playback clock. The moon opens a sleep timer. Move the mouse to reveal full-screen controls.

## Books and web pages

- PDF, EPUB, FB2, CBZ, XPS and OXPS open directly. The reader attempts English OCR when a page has no text. Scanned or decorative pages can be slow or inaccurate.
- TXT, HTML and Markdown become local EPUBs. The optional calibre conversion engine handles additional formats including MOBI, AZW3, AZW, DOCX, ODT, RTF, LIT and several older ebook formats. Conversion and chapter fidelity depend on the file. Use unlocked, DRM-free books. Proprietary formats such as KFX are outside this release.
- Paste a public HTTP or HTTPS article, choose **Extract**, check the editable title, author, text and headings, then **Save and read**. A line starting with # after a blank line becomes a heading. Use **Saved EPUB folder** in the menu to get the portable file. The importer does not sign in, run a browser or bypass website restrictions. Paste text manually if a page needs JavaScript or declines automated access.
- The spoken track follows the extracted text. Kokoro supplies phoneme durations. The reader maps them to printed English words and follows the audio clock. Tables, multi-column PDFs, footnotes, OCR, embedded symbols and complex typography can affect order or timing. The header filter can be switched off in reading preferences.

## Local storage and privacy

ReadLuma stores its files in the Data folder beside ReadLuma.exe. Extract into a writable folder on the drive you want to use. Temporary conversion files go in Data\Temp. Keep Data when updating the app. The reader synthesizes short passages in RAM, with at most two additional passages queued. It never renders a book-length recording. Books opened directly stay where they are. Progress, preferences, bookmarks and the recent list live in `Data\reading.json`. Web books and converted documents are stored as EPUBs in the Library subfolder. Optional components live in Data\Downloads. With the reader closed, you can remove the Downloads folder to reclaim that space. The library and reading positions are separate. A web import contacts the requested site and follows public redirects. The saved EPUB includes its source URL. Avoid private or token-bearing links. A failed import can be retried with pasted text.

## Build from source

On x64 Windows, install CPython 3.12 x64 and 7-Zip. The build uses Windows curl and the .NET Framework C# compiler. Run these commands from a fresh checkout.

```powershell
py -3.12 build.py
py -3.12 tests.py build/ReadLuma
```

The build downloads hash-verified dependencies and creates the Windows folder and ZIP under build. The build and default tests skip the speech model, voices and calibre. Run **py -3.12 tests.py build/ReadLuma --downloads** for the full integration test in a temporary profile. It downloads about 358 MB and exercises speech, voice changes and ebook conversion. The Windows workflow in GitHub Actions can be started manually to build and test a ZIP and installer. Use a short checkout path. Release builds belong in GitHub Releases, outside Git history. See [third-party notices](NOTICES.md) for source and license information.

To build the installer locally after testing, use [Inno Setup 7.1.1](https://jrsoftware.org/inno-setup/downloads) and run `ISCC.exe installer\ReadLuma.iss` from the repository root. Use a fresh distribution that has never been opened. The installer script rejects a distribution containing user data.

The original reader code is available under the [GNU AGPL v3 or later](LICENSE.txt). ReadLuma was inspired by [Abogen](https://github.com/denizsafak/abogen), developed independently of its desktop UI.


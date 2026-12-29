"""Offline book ingestion and deliberate, one-page article imports for ReadLuma."""

import sys, os, re, json, hashlib, subprocess, tempfile, html, uuid
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit, quote

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from packs import DATA, TEMP, EXE

LIBRARY = DATA / "Library"
DIRECT = "pdf epub kepub fb2 cbz xps oxps".split()
CONVERT = "azw azw3 azw4 mobi prc docx odt rtf lit lrf pdb pml rb snb tcr txtz htmlz fbz djvu djv cbr cb7 cbc chm textile".split()
TEXT = "md markdown txt html htm xhtml".split()
SUFFIXES = tuple("." + s for s in DIRECT + CONVERT + TEXT)


def fetch(url):
    import socket, ssl, ipaddress, http.client, time

    # No script execution, logged-in browser sessions, cookies or intranet requests.
    # Resolve once per hop and connect to the checked address, with TLS for the original host.
    start = time.monotonic()
    for _ in range(6):
        parts = urlsplit(url.strip())
        if (
            parts.scheme not in ("https", "http")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or "%" in parts.hostname
        ):
            raise ValueError("Enter a public http or https address.")
        host = parts.hostname.encode("idna").decode()
        port = 443 if parts.scheme == "https" else 80
        if parts.port not in (None, port):
            raise ValueError("Only standard HTTP and HTTPS ports are supported.")
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        for rec in addresses:
            addr = ipaddress.ip_address(rec[4][0])
            if (
                not addr.is_global
                or addr.is_multicast
                or addr.is_reserved
                or getattr(addr, "ipv4_mapped", None)
            ):
                raise ValueError("Only public web addresses can be imported.")
        addresses.sort(key=lambda x: x[0] != socket.AF_INET)
        raw = socket.create_connection(addresses[0][4][:2], timeout=13)
        c = http.client.HTTPConnection(host, port, timeout=13)
        try:
            c.sock = (
                ssl.create_default_context().wrap_socket(raw, server_hostname=host)
                if port == 443
                else raw
            )
            target = quote(
                urlunsplit(("", "", parts.path or "/", parts.query, "")),
                safe="/?%&=+;,:@!$'()*~-",
            )
            c.request(
                "GET",
                target,
                headers={
                    "User-Agent": "ReadLuma/1.0 (personal reading)",
                    "Accept-Encoding": "identity",
                    "Accept": "text/html, application/xhtml+xml, text/plain",
                },
            )
            r = c.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                url = urljoin(url, r.getheader("Location", ""))
                continue
            if r.status != 200:
                raise ValueError(
                    f"The site returned HTTP {r.status}. Paste the article text if you have access."
                )
            kind = r.headers.get_content_type()
            if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
                raise ValueError(
                    "That link is not an article. Open downloaded ebooks from your library."
                )
            data = bytearray()
            while True:
                piece = r.read(65536)
                if not piece:
                    break
                data.extend(piece)
                if len(data) > 8 * 1024 * 1024 or time.monotonic() - start > 35:
                    raise ValueError(
                        "Article is too large or took too long to download."
                    )
            return url, bytes(data), kind
        finally:
            c.close()
            raw.close()
    raise ValueError("This link redirected too many times.")


def clean(s):
    return " ".join(re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "").split())


def extract(data, url=""):
    from trafilatura import bare_extraction

    a = bare_extraction(
        data,
        url=url or None,
        output_format="xml",
        with_metadata=True,
        include_comments=False,
        include_links=False,
        include_images=False,
        include_tables=True,
        include_formatting=True,
        prune_xpath=[
            "//nav",
            "//aside",
            "//form",
            "//footer",
            "//script",
            "//style",
            "//noscript",
        ],
    )
    if not a or a.body is None:
        raise ValueError("No article found. Try pasting the text into the Text tab.")
    blocks = []
    for el in a.body.iter():
        if el.tag not in ("head", "p", "quote", "item", "row", "code"):
            continue
        if any(
            x.tag in ("head", "p", "quote", "item", "row", "code")
            for x in el.iterancestors()
        ):
            continue
        s = clean(
            "".join(el.itertext()) if el.tag != "row" else " · ".join(el.itertext())
        )
        if not s or re.fullmatch(
            r"(advertisement|share|sign up|subscribe|skip to content|accept cookies)",
            s,
            re.I,
        ):
            continue
        if blocks and blocks[-1][1] == s:
            continue
        blocks.append(("h" if el.tag == "head" else "p", s))
    title = (
        clean(a.title)
        or next((t for k, t in blocks if k == "h"), "")
        or urlsplit(url).hostname
        or "Imported article"
    )
    if (
        blocks
        and blocks[0][0] == "h"
        and title.casefold().startswith(blocks[0][1].casefold())
    ):
        blocks.pop(0)
    if sum(len(s) for k, s in blocks) < 90:
        raise ValueError(
            "The page had too little readable text. Paste article text instead."
        )
    return dict(title=title, author=clean(a.author), source=url, date="", blocks=blocks)


def plain(s, title=""):
    blocks = []
    for line in re.split(r"\n\s*\n", s.replace("\r", "")):
        t = clean(line)
        if not t:
            continue
        m = re.fullmatch(r"<<CHAPTER_MARKER:(.*?)>>", t)
        if m:
            blocks.append(("h", m[1]))
            continue
        if t.startswith("#") or re.fullmatch(r"(?i)(chapter|part|book)\s+.{1,68}", t):
            blocks.append(("h", t.lstrip("# ")))
        elif (
            blocks
            and blocks[-1][0] == "h"
            and t.rstrip(".") == blocks[-1][1].rstrip(".")
        ):
            continue
        else:
            blocks.append(("p", t))
    if not blocks:
        raise ValueError("No readable text found.")
    return dict(
        title=title or blocks[0][1][:75], blocks=blocks, author="", source="", date=""
    )


def publish(a):
    from ebooklib import epub

    title = clean(a["title"]) or "Untitled"
    esc = html.escape
    dest = LIBRARY
    dest.mkdir(parents=True, exist_ok=True)
    uid = hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()
    filename = re.sub(r"[^ \w-]", "", title)[:60].strip() or "Book"
    path = dest / (filename + " - " + uid[:10] + ".epub")
    if path.exists():
        return str(path)
    b = epub.EpubBook()
    b.set_identifier("urn:sha256:" + uid)
    b.set_title(title)
    b.set_language("en")
    if a["author"]:
        b.add_author(a["author"])
    if a["source"]:
        b.add_metadata("DC", "source", a["source"])
    if a.get("date"):
        b.add_metadata("DC", "date", a["date"])
    style = epub.EpubItem(
        uid="style",
        file_name="book.css",
        media_type="text/css",
        content=b"body{margin:5%;color:#22312b}h1{font-size:1.85em;font-weight:bold}h2{font-size:1.3em}p{line-height:1.5;margin:.65em 0}.byline{font-style:italic}",
    )
    b.add_item(style)
    chunks = []
    heading = title
    byline = " · ".join(
        s for s in [a["author"], urlsplit(a["source"]).hostname, a.get("date")] if s
    )
    content = [f'<p class="byline">{esc(byline)}</p>'] if byline else []
    for k, t in a["blocks"]:
        if k == "h" and (len(content) > 1 or chunks):
            chunks.append((heading, content))
            heading = t
            content = []
        elif k == "h" and t.casefold() == title.casefold():
            continue
        else:
            tag = "h2" if k == "h" else "p"
            content.append(f"<{tag}>{esc(t)}</{tag}>")
    chunks.append((heading, content))
    pages = []
    for n, (head, parts) in enumerate(chunks):
        ch = epub.EpubHtml(title=head, file_name=f"section-{n}.xhtml", lang="en")
        ch.content = "<h1>" + esc(head) + "</h1>" + "".join(parts)
        ch.add_item(style)
        b.add_item(ch)
        pages.append(ch)
    b.toc = pages
    b.spine = pages
    b.add_item(epub.EpubNcx())
    b.add_item(epub.EpubNav())
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    epub.write_epub(str(tmp), b, {"raise_exceptions": True})
    tmp.replace(path)
    return str(path)


def local(filename):
    p = Path(filename).resolve()
    ext = p.suffix.lower()[1:]
    if ext in TEXT:
        from charset_normalizer import from_bytes

        data = p.read_bytes()
        if ext in ("html", "htm", "xhtml"):
            return publish(extract(data))
        try:
            s = data.decode("utf-8-sig")
        except UnicodeError:
            s = str(from_bytes(data).best())
        if ext in ("md", "markdown"):
            import markdown

            data = markdown.markdown(s)
            try:
                return publish(extract(data))
            except ValueError:
                pass
        return publish(plain(s, p.stem))
    if ext not in CONVERT:
        raise ValueError("Unsupported file. Try a DRM-free EPUB, PDF or text copy.")
    converter = EXE

    if not converter.exists():
        raise FileNotFoundError("Download the book converter to open this format.")
    LIBRARY.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha256((str(p) + str(p.stat().st_mtime_ns)).encode()).hexdigest()[:14]
    out = LIBRARY / (p.stem[:48] + " - " + tag + ".epub")
    if out.exists():
        return str(out)
    TEMP.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TEMP) as folder:
        temp = Path(folder) / "book.epub"
        env = dict(
            os.environ,
            CALIBRE_CONFIG_DIRECTORY=str(Path(folder) / "config"),
            CALIBRE_TEMP_DIR=folder,
        )
        result = subprocess.run(
            [str(converter), str(p), str(temp), "--no-default-epub-cover"],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            timeout=220,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode or not temp.is_file():
            raise ValueError(
                "This book could not be converted. Check that it is an intact DRM-free file.\\n"
                + result.stdout.decode(errors="replace")[-215:]
            )
        import shutil

        shutil.copyfile(temp, out)
    return str(out)


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin.buffer)
        if payload.get("url"):
            url, data, kind = fetch(payload["url"])
            if kind == "text/plain":
                result = plain(data.decode("utf8", "replace"))
                result["source"] = url
            else:
                result = extract(data, url)
        else:
            result = {"path": local(payload["file"])}
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))

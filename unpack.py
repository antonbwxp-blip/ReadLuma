import lzma, zipfile, sys, shutil
from pathlib import Path


def unpack(src, out):
    src = Path(src)
    # The pinned 9.21.0 portable installer stores an LZIP member in its
    # EXTRA resource. Read its data without executing the installer.
    archive = Path(out).parent / "books.zip"
    with src.open("rb") as stream, archive.open("wb") as dst:
        stream.seek(244040)
        hdr = stream.read(6)
        if hdr[:5] != b"LZIP\0":
            raise ValueError("Unexpected converter package")
        size = 1 << (hdr[5] & 31)
        with lzma.LZMAFile(
            stream,
            "rb",
            format=lzma.FORMAT_RAW,
            filters=[dict(id=lzma.FILTER_LZMA1, dict_size=size, lc=3, lp=0, pb=2)],
        ) as read:
            shutil.copyfileobj(read, dst)
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            if entry.is_dir():
                continue
            name = entry.filename.replace("\\", "/")
            if not name.startswith("Calibre Portable/Calibre/"):
                continue
            p = Path(out).joinpath(*name.split("/")[2:])
            if not p.resolve().is_relative_to(Path(out).resolve()):
                raise ValueError("Invalid converter archive entry")
            p.parent.mkdir(exist_ok=True, parents=True)
            with z.open(entry) as r, p.open("wb") as f:
                shutil.copyfileobj(r, f)


if __name__ == "__main__":
    unpack(*sys.argv[1:])

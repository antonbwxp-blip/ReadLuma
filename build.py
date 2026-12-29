"""Build the Windows x64 distribution using hash-checked public inputs."""

import argparse, hashlib, os, shutil, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
FILES = [
    "reader.py",
    "narrators.py",
    "narrators.png",
    "library.py",
    "transport.py",
    "preferences.py",
    "association.py",
    "stream.py",
    "packs.py",
    "downloads.py",
    "unpack.py",
    "tokenizer.json",
    "art.py",
    "article.py",
    "imports.py",
    "live.py",
    "pages.py",
    "sheet.py",
    "speech.py",
    "Welcome.pdf",
    "ReadLuma.ico",
]
NOTICES = [
    "LICENSE.txt",
    "ABOGEN-LICENSE.txt",
    "NOTICES.md",
    "requirements.lock",
    "assets.json",
]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, path, sha):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or digest(path) != sha:
        subprocess.run(
            [
                "curl.exe",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--retry",
                "3",
                "--proto",
                "=https",
                url,
                "-o",
                str(path),
            ],
            check=True,
        )
    if digest(path) != sha:
        raise RuntimeError("Integrity check failed for " + path.name)


def tools():
    archiver = shutil.which("7z.exe") or str(
        Path(os.environ["ProgramFiles"]) / "7-Zip/7z.exe"
    )
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    return archiver, str(csc)


def prepare(stage, cache):
    cache.mkdir(exist_ok=True, parents=True)
    stage.mkdir(exist_ok=True, parents=True)
    # Keep dependency caches and scratch files on the checkout drive.
    for name, subdir in (
        ("PIP_CACHE_DIR", "pip"),
        ("TEMP", "temp"),
        ("TMP", "temp"),
        ("TMPDIR", "temp"),
    ):
        path = cache / subdir
        path.mkdir(exist_ok=True)
        os.environ[name] = str(path)
    runtime = stage / "runtime"
    fetch(
        PYTHON,
        cache / "python.zip",
        "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3",
    )
    with zipfile.ZipFile(cache / "python.zip") as z:
        z.extractall(runtime)
    (runtime / "python312._pth").write_text(
        "python312.zip\n.\nLib\\site-packages\nimport site\n", encoding="ascii"
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-compile",
            "--no-deps",
            "--require-hashes",
            "--target",
            str(runtime / "Lib/site-packages"),
            "-r",
            str(ROOT / "requirements.lock"),
        ],
        check=True,
    )


def package(stage, out):
    if out.exists():
        raise FileExistsError("Use a new output directory: " + str(out))
    app = out / "app"
    app.mkdir(parents=True)

    # Keep the DLLs, data and extensions used for reading and local audio.
    # Omit the Qt designer, QML, unrelated plugins and document-layout ML models.
    def ignore(path, files):
        here = Path(path)
        skip = {"__pycache__", "direct_url.json", ".pytest_cache"}
        skip.update(n for n in files if n.endswith((".onnx", ".lib", ".pdb", ".pyi")))
        if here.name == "site-packages":
            skip.add("bin")
        if here.name == "PyQt6":
            keep = {
                "__init__.py",
                "Qt6",
                "sip.cp312-win_amd64.pyd",
                "QtCore.pyd",
                "QtGui.pyd",
                "QtWidgets.pyd",
                "QtNetwork.pyd",
                "QtMultimedia.pyd",
                "QtTest.pyd",
                "QtSvg.pyd",
            }
            skip.update(n for n in files if n not in keep)
        if here.name == "Qt6":
            skip.update(
                n
                for n in files
                if n not in {"bin", "plugins", "translations", "licenses"}
            )
        if here.name == "translations" and here.parent.name == "Qt6":
            skip.update(n for n in files if not n.startswith("qtbase_"))
        if here.name == "plugins" and here.parent.name == "Qt6":
            keep = {
                "platforms",
                "multimedia",
                "styles",
                "imageformats",
                "tls",
                "networkinformation",
                "iconengines",
            }
            skip.update(n for n in files if n not in keep)
        if here.name == "bin" and here.parent.name == "Qt6":
            keep = {
                "Core",
                "Gui",
                "Svg",
                "Widgets",
                "Network",
                "Multimedia",
                "Test",
                "OpenGL",
                "Xml",
            }
            skip.update(
                n
                for n in files
                if (n.startswith("Qt6") and n[3:-4] not in keep)
                or n == "opengl32sw.dll"
            )
        if here.name == "espeak-ng-data":
            skip.update(n for n in files if n.endswith("_dict") and n != "en_dict")
        return skip

    shutil.copytree(stage / "runtime", app / "runtime", ignore=ignore)
    for name in ("fonts", "tessdata"):
        shutil.copytree(ROOT / name, app / name)
    for name in FILES + NOTICES:
        shutil.copy2(ROOT / name, app / name)
    shutil.copy2(ROOT / "README.md", out / "README.md")
    shutil.copytree(ROOT / "licenses", out / "licenses")
    (out / "docs").mkdir()
    for image in (ROOT / "docs").glob("*.png"):
        shutil.copy2(image, out / "docs" / image.name)
    for name in NOTICES:
        shutil.copy2(ROOT / name, out / name)
    subprocess.run(
        [
            tools()[1],
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            "/reference:System.Windows.Forms.dll",
            "/win32icon:" + str(ROOT / "ReadLuma.ico"),
            "/out:" + str(out / "ReadLuma.exe"),
            str(ROOT / "ReadLuma.cs"),
        ],
        check=True,
    )


def archive(out):
    target = out.parent / (out.name + "-Windows-x64.zip")
    if target.exists():
        raise FileExistsError(target)
    subprocess.run(
        [tools()[0], "a", "-tzip", "-mx=7", "-mmt=4", str(target), out.name],
        cwd=out.parent,
        check=True,
    )
    print(target, digest(target))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument(
        "--prepared",
        type=Path,
        help="Existing local runtime, model and converter staging directory",
    )
    args.add_argument("--out", type=Path, default=ROOT / "build/ReadLuma")
    args.add_argument("--no-zip", action="store_true")
    opt = args.parse_args()
    stage = (opt.prepared or ROOT / "build/stage").resolve()
    if not opt.prepared:
        if sys.version_info[:2] != (3, 12) or os.name != "nt" or sys.maxsize <= 2**32:
            raise RuntimeError("Build on x64 Windows using Python 3.12 x64.")
        prepare(stage, ROOT / "build/cache")
    package(stage, opt.out.resolve())
    if not opt.no_zip:
        archive(opt.out.resolve())

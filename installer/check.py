"""Exercise the isolated /DSmokeTest installer. Run on Windows after compiling it."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile
import winreg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import association

build = Path(sys.argv[1] if len(sys.argv) > 1 else "build").resolve()
setup = build / "ReadLuma-Test.exe"
test_root = r"Software\ReadLumaInstallerTest"


def get(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def silent(exe, *args):
    subprocess.run([str(exe), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES", *args],
                   check=True, timeout=180)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


if not setup.exists() or get(test_root + r"\RegisteredApplications", "ReadLuma"):
    raise RuntimeError("Build the isolated test installer and remove any earlier test installation first.")

with tempfile.TemporaryDirectory(dir=build, prefix="Setup check ") as folder:
    target = Path(folder) / "ReadLuma"
    silent(setup, "/DIR=" + str(target))
    uninstall = target / "unins000.exe"
    try:
        for file in (build / "ReadLuma").rglob("*"):
            if file.is_file():
                assert digest(file) == digest(target / file.relative_to(build / "ReadLuma")), file
        assert (target / "TestMenu/ReadLuma.lnk").is_file()
        assert not (target / "TestDesktop/ReadLuma.lnk").exists()
        print("Installed payload matches the portable build", flush=True)
        checks = []
        for key, name, value in association.entries(target / "ReadLuma.exe"):
            key = test_root + key[len("Software"):]
            if key.endswith("RegisteredApplications"):
                value = test_root + value[len("Software"):]
            assert get(key, name) == value, (key, name)
            checks.append((key, name))
        print("All PDF registration values match the app", flush=True)
        marker = target / "Data/Library/example.txt"
        marker.parent.mkdir(parents=True)
        marker.write_text("keep me")
        silent(setup, "/DIR=" + str(target))
        assert marker.read_text() == "keep me"
        print("Upgrade preserved the library", flush=True)
    finally:
        silent(uninstall)
    assert not (target / "ReadLuma.exe").exists()
    assert not (target / "TestMenu/ReadLuma.lnk").exists()
    assert marker.read_text() == "keep me"
    assert all(get(key, name) is None for key, name in checks)
    for path in (r"\Classes\.pdf\OpenWithProgids", r"\Classes\.pdf", r"\Classes\Applications",
                 r"\Classes", r"\RegisteredApplications", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, test_root + path)
        except FileNotFoundError:
            pass
    print("Uninstalled the app and PDF registration, kept the library")

"""Opt-in per-user PDF registration. Windows owns the final default choice."""

import ctypes
import os
import winreg
from pathlib import Path

EXE = Path(__file__).resolve().parent.parent / "ReadLuma.exe"
PROGID = "ReadLuma.Document.PDF"
SETTINGS = "ms-settings:defaultapps?registeredAppUser=ReadLuma"


def is_default():
    # Ask the shell for the effective handler, including a user override.
    buf = ctypes.create_unicode_buffer(32768)
    length = ctypes.c_uint(len(buf))
    result = ctypes.windll.shlwapi.AssocQueryStringW(
        0, 2, ".pdf", "open", buf, ctypes.byref(length)
    )
    return result == 0 and Path(buf.value) == EXE


def entries(exe):
    if not exe.is_file():
        raise FileNotFoundError("Keep ReadLuma.exe beside the app folder.")
    command = f'"{exe}" "%1"'
    icon = f'"{exe}",0'
    cls = "Software\\Classes\\"
    app = cls + r"Applications\ReadLuma.exe"
    cap = r"Software\ReadLuma\Capabilities"
    return [
        (cls + PROGID, "", "ReadLuma PDF document"),
        (cls + PROGID + r"\DefaultIcon", "", icon),
        (cls + PROGID + r"\shell\open\command", "", command),
        (cls + PROGID + r"\Application", "ApplicationName", "ReadLuma"),
        (cls + PROGID + r"\Application", "ApplicationIcon", icon),
        (app, "FriendlyAppName", "ReadLuma"),
        (app + r"\shell\open\command", "", command),
        (app + r"\SupportedTypes", ".pdf", ""),
        (cls + r".pdf\OpenWithProgids", PROGID, ""),
        (cap, "ApplicationName", "ReadLuma"),
        (
            cap,
            "ApplicationDescription",
            "Read PDFs and listen with synchronized highlighting.",
        ),
        (cap, "ApplicationIcon", icon),
        (cap + r"\FileAssociations", ".pdf", PROGID),
        (r"Software\RegisteredApplications", "ReadLuma", cap),
    ]


def configure():
    for subkey, name, value in entries(EXE):
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE
        ) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    try:
        os.startfile(SETTINGS)
    except OSError:
        os.startfile("ms-settings:defaultapps")

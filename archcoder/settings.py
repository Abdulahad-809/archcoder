"""Remember the form between runs. The API key is only stored encrypted, using Windows DPAPI,
so another Windows account cannot read it. On other systems the key is never stored."""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path


def _folder() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "ArchCoder"


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    source, target = Blob(len(data), ctypes.create_string_buffer(data, len(data))), Blob()
    crypt = ctypes.windll.crypt32
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):  # 1 = never show a dialog
        raise OSError("Windows could not process the stored key.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(target.data, ctypes.c_void_p))


def can_store_key() -> bool:
    return sys.platform == "win32"


def load() -> dict:
    try:
        data = json.loads((_folder() / "settings.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
    except (OSError, ValueError):
        return {}
    protected = data.pop("protected_key", "")
    if protected and can_store_key():
        try:
            data["api_key"] = _dpapi(base64.b64decode(protected), False).decode("utf-8")
        except (OSError, ValueError):
            pass  # written by another account or damaged: ask for the key again
    return data


def save(values: dict, remember_key: bool) -> None:
    data = {k: v for k, v in values.items() if k != "api_key"}
    if remember_key and can_store_key() and values.get("api_key"):
        data["protected_key"] = base64.b64encode(_dpapi(values["api_key"].encode("utf-8"), True)).decode("ascii")
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

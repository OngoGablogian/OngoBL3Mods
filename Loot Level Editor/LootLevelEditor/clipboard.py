"""Clipboard access. The BL3 version of ui_utils doesn't have any, so go straight to Windows."""

from __future__ import annotations

import ctypes
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.OpenClipboard.argtypes = (wintypes.HWND,)
_user32.OpenClipboard.restype = wintypes.BOOL
_user32.CloseClipboard.argtypes = ()
_user32.CloseClipboard.restype = wintypes.BOOL
_user32.EmptyClipboard.argtypes = ()
_user32.EmptyClipboard.restype = wintypes.BOOL
_user32.GetClipboardData.argtypes = (wintypes.UINT,)
_user32.GetClipboardData.restype = wintypes.HANDLE
_user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
_user32.SetClipboardData.restype = wintypes.HANDLE
_kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
_kernel32.GlobalFree.restype = wintypes.HGLOBAL
_kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
_kernel32.GlobalLock.restype = wintypes.LPVOID
_kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
_kernel32.GlobalUnlock.restype = wintypes.BOOL
_kernel32.GlobalSize.argtypes = (wintypes.HGLOBAL,)
_kernel32.GlobalSize.restype = ctypes.c_size_t


@contextmanager
def _open_clipboard() -> Iterator[None]:
    # Only one program can have it open at a time
    for _ in range(10):
        if _user32.OpenClipboard(None):
            break
        time.sleep(0.01)
    else:
        raise OSError("another program is using the clipboard")
    try:
        yield
    finally:
        _user32.CloseClipboard()


def copy(text: str) -> None:
    """Puts some text on the clipboard."""
    data = text.encode("utf-16-le") + b"\0\0"
    handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise OSError("couldn't allocate memory for the clipboard")
    try:
        address = _kernel32.GlobalLock(handle)
        if not address:
            raise OSError("couldn't write to the clipboard")
        ctypes.memmove(address, data, len(data))
        _kernel32.GlobalUnlock(handle)
        with _open_clipboard():
            _user32.EmptyClipboard()
            if not _user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise OSError("couldn't write to the clipboard")
            # Windows owns the memory now
            handle = None
    finally:
        if handle:
            _kernel32.GlobalFree(handle)


def paste() -> str:
    """Gets the text on the clipboard, or an empty string if there isn't any."""
    with _open_clipboard():
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        address = _kernel32.GlobalLock(handle)
        if not address:
            return ""
        try:
            raw = ctypes.string_at(address, _kernel32.GlobalSize(handle))
        finally:
            _kernel32.GlobalUnlock(handle)
    return raw.decode("utf-16-le", errors="ignore").split("\0", 1)[0]

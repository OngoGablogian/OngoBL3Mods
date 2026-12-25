"""Reads text from the Windows clipboard, since the BL3 mod manager has no helper for it."""

import ctypes
import time

__all__: tuple[str, ...] = ("read_clipboard_text",)

CF_UNICODETEXT = 13


def read_clipboard_text() -> str:
    """
    Gets the text on the clipboard.

    Returns:
        The text, or an empty string if the clipboard doesn't hold any.
    Raises:
        OSError: If the clipboard can't be accessed.
    """
    if not hasattr(ctypes, "WinDLL"):
        raise OSError("The clipboard is only available on Windows.")

    # Our own handles, so these types aren't changed for any other mod using ctypes.windll.
    # They're required: without them, 64-bit handles get cut down to 32 bits.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = (ctypes.c_void_p,)
    user32.GetClipboardData.argtypes = (ctypes.c_uint,)
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = (ctypes.c_void_p,)
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = (ctypes.c_void_p,)

    # Only one program can have the clipboard open at a time, so give others a moment to finish
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        raise OSError("Another program is using the clipboard.")

    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()

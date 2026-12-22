"""Windows DPAPI and AES-GCM primitives shared by the Cursor and Claude Desktop readers."""

from __future__ import annotations


_CURSOR_KEY_PREFIX = b"DPAPI"
_CURSOR_AES_PREFIX = b"v10"

def _windows_dpapi_unprotect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    in_buf = ctypes.create_string_buffer(data)
    blob_in = DATA_BLOB(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _windows_aes_gcm_decrypt(key: bytes, nonce: bytes, cipher_and_tag: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    if len(cipher_and_tag) < 16:
        raise OSError("AES-GCM payload is truncated")

    class AUTH_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.ULONG),
            ("dwInfoVersion", wintypes.ULONG),
            ("pbNonce", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbNonce", wintypes.ULONG),
            ("pbAuthData", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbAuthData", wintypes.ULONG),
            ("pbTag", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbTag", wintypes.ULONG),
            ("pbMacContext", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbMacContext", wintypes.ULONG),
            ("cbAAD", wintypes.ULONG),
            ("cbData", ctypes.c_ulonglong),
            ("dwFlags", wintypes.ULONG),
        ]

    data = cipher_and_tag[:-16]
    tag = cipher_and_tag[-16:]
    bcrypt = ctypes.WinDLL("bcrypt", use_last_error=True)
    alg = ctypes.c_void_p()
    status = bcrypt.BCryptOpenAlgorithmProvider(
        ctypes.byref(alg), "AES", "Microsoft Primitive Provider", 0
    )
    if status != 0:
        raise OSError(f"BCryptOpenAlgorithmProvider {status:#x}")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        status = bcrypt.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0)
        if status != 0:
            raise OSError(f"BCryptSetProperty {status:#x}")
        key_handle = ctypes.c_void_p()
        key_buf = ctypes.create_string_buffer(key)
        status = bcrypt.BCryptGenerateSymmetricKey(
            alg, ctypes.byref(key_handle), None, 0, key_buf, len(key), 0
        )
        if status != 0:
            raise OSError(f"BCryptGenerateSymmetricKey {status:#x}")
        try:
            nonce_buf = (ctypes.c_ubyte * len(nonce)).from_buffer_copy(nonce)
            tag_buf = (ctypes.c_ubyte * len(tag)).from_buffer_copy(tag)
            info = AUTH_INFO()
            info.cbSize = ctypes.sizeof(AUTH_INFO)
            info.dwInfoVersion = 1
            info.pbNonce = ctypes.cast(nonce_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbNonce = len(nonce)
            info.pbTag = ctypes.cast(tag_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbTag = len(tag)
            in_buf = ctypes.create_string_buffer(data)
            out_buf = ctypes.create_string_buffer(len(data))
            written = wintypes.ULONG(0)
            status = bcrypt.BCryptDecrypt(
                key_handle,
                in_buf,
                len(data),
                ctypes.byref(info),
                None,
                0,
                out_buf,
                len(data),
                ctypes.byref(written),
                0,
            )
            if status != 0:
                raise OSError(f"BCryptDecrypt {status:#x}")
            return out_buf.raw[: written.value]
        finally:
            bcrypt.BCryptDestroyKey(key_handle)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(alg, 0)


def _windows_aes_gcm_encrypt(key: bytes, nonce: bytes, plain: bytes) -> bytes:
    """Return ciphertext plus the 16-byte GCM tag."""
    import ctypes
    from ctypes import wintypes

    class AUTH_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.ULONG),
            ("dwInfoVersion", wintypes.ULONG),
            ("pbNonce", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbNonce", wintypes.ULONG),
            ("pbAuthData", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbAuthData", wintypes.ULONG),
            ("pbTag", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbTag", wintypes.ULONG),
            ("pbMacContext", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbMacContext", wintypes.ULONG),
            ("cbAAD", wintypes.ULONG),
            ("cbData", ctypes.c_ulonglong),
            ("dwFlags", wintypes.ULONG),
        ]

    bcrypt = ctypes.WinDLL("bcrypt", use_last_error=True)
    alg = ctypes.c_void_p()
    status = bcrypt.BCryptOpenAlgorithmProvider(
        ctypes.byref(alg), "AES", "Microsoft Primitive Provider", 0
    )
    if status != 0:
        raise OSError(f"BCryptOpenAlgorithmProvider {status:#x}")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        status = bcrypt.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0)
        if status != 0:
            raise OSError(f"BCryptSetProperty {status:#x}")
        key_handle = ctypes.c_void_p()
        key_buf = ctypes.create_string_buffer(key)
        status = bcrypt.BCryptGenerateSymmetricKey(
            alg, ctypes.byref(key_handle), None, 0, key_buf, len(key), 0
        )
        if status != 0:
            raise OSError(f"BCryptGenerateSymmetricKey {status:#x}")
        try:
            nonce_buf = (ctypes.c_ubyte * len(nonce)).from_buffer_copy(nonce)
            tag_buf = (ctypes.c_ubyte * 16)()
            info = AUTH_INFO()
            info.cbSize = ctypes.sizeof(AUTH_INFO)
            info.dwInfoVersion = 1
            info.pbNonce = ctypes.cast(nonce_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbNonce = len(nonce)
            info.pbTag = ctypes.cast(tag_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbTag = 16
            in_buf = ctypes.create_string_buffer(plain)
            out_buf = ctypes.create_string_buffer(len(plain))
            written = wintypes.ULONG(0)
            status = bcrypt.BCryptEncrypt(
                key_handle,
                in_buf,
                len(plain),
                ctypes.byref(info),
                None,
                0,
                out_buf,
                len(plain),
                ctypes.byref(written),
                0,
            )
            if status != 0:
                raise OSError(f"BCryptEncrypt {status:#x}")
            return out_buf.raw[: written.value] + bytes(tag_buf)
        finally:
            bcrypt.BCryptDestroyKey(key_handle)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(alg, 0)

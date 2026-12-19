"""Local credential protection on macOS and Linux. Windows uses DPAPI."""
from __future__ import annotations

import ctypes as ct
from functools import lru_cache
import hashlib
import http.client
import io
import os
from pathlib import Path
import platform
import secrets
import stat
import zipfile

import ledger as L
import platform_support as host

# NuGet repository signature checked with dotnet nuget verify --all.
# Fetch only on first use. Verify the archive and the exact platform binary.
ARCHIVE = "f66eac31ea413c1d5d068b46ade11d3295c86ec9d6cd29ff158ba58ef51db51a"
BINARIES = {
    "linux-x64": "963416833246938fd6983e4aa96248dbccb2f95b30095c4a94678d6fb903404b",
    "linux-arm64": "54f416a70e0d982a63e7f2402ff6f2a8666bf0a430404a4205ed8eee1868b9db",
    "osx-x64": "337dd2134ad26cf76bf585c0d2e22520ec409d518308f8d89b77eaad3b51f46b",
    "osx-arm64": "337dd2134ad26cf76bf585c0d2e22520ec409d518308f8d89b77eaad3b51f46b",
}


def private_dir(path):
    if not path.is_absolute() or path.is_symlink() or (not host.WINDOWS and path.resolve()!=path):
        raise L.PluginError("Use a fixed local key folder.")
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not host.safe_folder(path):
        raise L.PluginError("Check the private key folder.")
    if not host.WINDOWS:
        info=path.stat()
        if info.st_uid!=os.getuid() or info.st_mode & 0o077:
            raise L.PluginError("The key folder must belong to this user and have mode 0700.")
    return path


def download():
    conn=http.client.HTTPSConnection("api.nuget.org",timeout=25)
    try:
        conn.request("GET","/v3-flatcontainer/libsodium/1.0.22/libsodium.1.0.22.nupkg")
        response=conn.getresponse()
        if response.status!=200:
            raise L.PluginError("Could not fetch libsodium from NuGet.")
        return response.read(8*1024*1024)
    except (OSError,http.client.HTTPException):
        raise L.PluginError("Allow access to api.nuget.org for one-time encryption setup.") from None
    finally:
        conn.close()


def runtime():
    arch={"amd64":"x64","x86_64":"x64","aarch64":"arm64","arm64":"arm64"}.get(platform.machine().lower())
    target=("osx-" if host.MAC else "linux-")+(arch or "")
    if target not in BINARIES or ct.sizeof(ct.c_void_p)!=8:
        raise L.PluginError("Use a 64-bit Python runtime on x64 or ARM64.")
    root=private_dir(private_dir(L.HOME)/"sodium-1.0.22")
    name="libsodium.dylib" if host.MAC else "libsodium.so"
    path=root/name
    expected=BINARIES[target]
    if not path.exists():
        raw=download()
        if hashlib.sha256(raw).hexdigest()!=ARCHIVE:
            raise L.PluginError("Encryption package verification failed.")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            data=archive.read("runtimes/"+target+"/native/"+name)
            license_text=archive.read("LICENSE")
        if hashlib.sha256(data).hexdigest()!=expected:
            raise L.PluginError("Encryption library verification failed.")
        for dest,contents in ((root/"LICENSE",license_text),(path,data)):
            tmp=dest.with_name(secrets.token_hex(16)+".tmp")
            try:
                with tmp.open("xb") as f:
                    f.write(contents)
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
    if path.is_symlink() or path.resolve().parent!=root.resolve() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
        raise L.PluginError("Unexpected encryption library. Reinstall the verified runtime.")
    return path


@lru_cache(maxsize=1)
def sodium():
    try:
        lib=ct.CDLL(str(runtime()))
    except OSError:
        raise L.PluginError("Cannot load the verified libsodium runtime on this computer.") from None
    if lib.sodium_init()<0:
        raise L.PluginError("Could not initialize encryption.")
    ptr=ct.c_void_p
    lib.crypto_secretbox_easy.argtypes=[ptr,ptr,ct.c_ulonglong,ptr,ptr]
    lib.crypto_secretbox_open_easy.argtypes=[ptr,ptr,ct.c_ulonglong,ptr,ptr]
    return lib


def box(data,key,*,opening=False):
    if (not isinstance(data,bytes) or not isinstance(key,bytes) or len(key)!=32
            or not (40 if opening else 0)<len(data)<=16384):
        raise L.PluginError("Invalid protected record.")
    op=sodium().crypto_secretbox_open_easy if opening else sodium().crypto_secretbox_easy
    nonce,body=(data[:24],data[24:]) if opening else (secrets.token_bytes(24),data)
    result=ct.create_string_buffer(len(body)+(-16 if opening else 16))
    try:
        if op(result,body,len(body),nonce,key)!=0:
            raise L.PluginError("Could not authenticate the local key record.")
        return (b"" if opening else nonce)+result.raw
    finally:
        ct.memset(result,0,len(result))


_KEYCHAIN_TAG=b"API-in-Codex:Keychain:"
_KEYCHAIN_V1=_KEYCHAIN_TAG+b"1\0"
_ITEM_NOT_FOUND=-25300
_DUPLICATE_ITEM=-25299


@lru_cache(maxsize=1)
def _security():
    # Cache only the bindings. Every access must still go through Keychain.
    try:
        api=ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
        ptr,size=ct.c_void_p,ct.c_uint32
        selector=[ptr,size,ct.c_char_p,size,ct.c_char_p]
        api.SecKeychainFindGenericPassword.argtypes=selector+[ct.POINTER(size),ct.POINTER(ptr),ct.POINTER(ptr)]
        api.SecKeychainAddGenericPassword.argtypes=selector+[size,ptr,ct.POINTER(ptr)]
        api.SecKeychainItemFreeContent.argtypes=[ptr,ptr]
        for fn in (api.SecKeychainFindGenericPassword,api.SecKeychainAddGenericPassword,api.SecKeychainItemFreeContent):
            fn.restype=ct.c_int32
        return api
    except (OSError,AttributeError):
        raise L.PluginError("macOS Keychain is unavailable.") from None


def _keychain_key(create):
    api=_security()
    service,account=b"API in Codex",b"local.wrap.v1"
    selector=(None,len(service),service,len(account),account)
    size,raw=ct.c_uint32(),ct.c_void_p()
    operation="read from"
    status=api.SecKeychainFindGenericPassword(*selector,ct.byref(size),ct.byref(raw),None)
    if status==_ITEM_NOT_FOUND and create:
        operation="write to"
        candidate=ct.create_string_buffer(secrets.token_bytes(32),32)
        try:
            status=api.SecKeychainAddGenericPassword(*selector,32,candidate,None)
        finally:
            ct.memset(candidate,0,32)
        if status in (0,_DUPLICATE_ITEM):
            # Verify the stored key, including when a concurrent writer won.
            return _keychain_key(create=False)
    if status==_ITEM_NOT_FOUND:
        raise L.PluginError("The API in Codex wrapping key is missing from macOS Keychain.")
    if status:
        raise L.PluginError(f"Cannot {operation} macOS Keychain (OSStatus {status}). Unlock it and check access for Python.")
    try:
        if not raw or size.value!=32:
            raise L.PluginError("Invalid API in Codex wrapping key in macOS Keychain.")
        key=ct.string_at(raw,32)
        ct.memset(raw,0,32)
        return key
    finally:
        if raw:
            api.SecKeychainItemFreeContent(None,raw)


def _file_key(create):
    # Headless Linux storage and read-only access to older macOS records.
    folder=private_dir(Path.home()/".config"/"api-in-codex")
    path=folder/"local.wrap"
    flags=os.O_NOFOLLOW|os.O_CLOEXEC
    if create and not path.exists():
        try:
            fd=os.open(path,flags|os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,"wb") as output:
                output.write(secrets.token_bytes(32))
                output.flush()
                os.fsync(output.fileno())
        except FileExistsError:
            pass
    try:
        with os.fdopen(os.open(path,flags|os.O_RDONLY|os.O_NONBLOCK),"rb") as f:
            info=os.fstat(f.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1
                    or info.st_mode & 0o077 or info.st_size!=32):
                raise L.PluginError("Unsafe local wrapping key permissions.")
            return f.read(32)
    except OSError:
        raise L.PluginError("The private wrapping key is unavailable.") from None


def local_protect(data,decrypt):
    private_dir(L.HOME)
    if host.MAC and not decrypt:
        return _KEYCHAIN_V1+box(data,_keychain_key(create=True))
    if decrypt and isinstance(data,bytes) and data.startswith(_KEYCHAIN_TAG):
        if not host.MAC:
            raise L.PluginError("This record requires the original macOS Keychain.")
        if not data.startswith(_KEYCHAIN_V1):
            raise L.PluginError("Unsupported macOS Keychain record version.")
        return box(data[len(_KEYCHAIN_V1):],_keychain_key(create=False),opening=True)
    return box(data,_file_key(create=not decrypt),opening=decrypt)

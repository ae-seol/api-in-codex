"""Small bindings to the authenticated boxes provided by libsodium 1.0.22."""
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
    "win-x64": "64a1f143868309069f0a0a3c8141c0853c4f17243ddf734e92b11c5411739771",
    "win-arm64": "1616d5625f8721c9914ee7276f3ce63bc873eab530dfcf04e8c4184e2e77052c",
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
    target=("win-" if host.WINDOWS else "osx-" if host.MAC else "linux-")+(arch or "")
    if target not in BINARIES or ct.sizeof(ct.c_void_p)!=8:
        raise L.PluginError("Key transfer requires 64-bit Windows, Linux or macOS on x64 or ARM64.")
    root=private_dir(private_dir(L.HOME)/"sodium-1.0.22")
    name="libsodium.dll" if host.WINDOWS else "libsodium.dylib" if host.MAC else "libsodium.so"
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
    lib.crypto_box_keypair.argtypes=[ptr,ptr]
    lib.crypto_box_seal.argtypes=[ptr,ptr,ct.c_ulonglong,ptr]
    lib.crypto_box_seal_open.argtypes=[ptr,ptr,ct.c_ulonglong,ptr,ptr]
    for prefix in ("crypto_box","crypto_secretbox"):
        args=[ptr,ptr,ct.c_ulonglong,ptr,ptr]+([ptr] if prefix=="crypto_box" else [])
        for suffix in ("_easy","_open_easy"):
            getattr(lib,prefix+suffix).argtypes=args
    return lib


def pair():
    public,private=ct.create_string_buffer(32),ct.create_string_buffer(32)
    try:
        if sodium().crypto_box_keypair(public,private)!=0:
            raise L.PluginError("Could not create a transfer offer.")
        return public.raw,private.raw
    finally:
        ct.memset(private,0,32)


def box(data,key,peer=None,*,opening=False):
    if not isinstance(data,bytes) or not isinstance(key,bytes) or len(key)!=32 or (
            peer is not None and (not isinstance(peer,bytes) or len(peer)!=32)):
        raise L.PluginError("Invalid encryption parameters.")
    if opening and len(data)<=40 or not 0<len(data)<=16384:
        raise L.PluginError("Invalid protected message.")
    prefix="crypto_box" if peer is not None else "crypto_secretbox"
    op=getattr(sodium(),prefix+("_open_easy" if opening else "_easy"))
    nonce,body=(data[:24],data[24:]) if opening else (secrets.token_bytes(24),data)
    result=ct.create_string_buffer(len(body)+(-16 if opening else 16))
    try:
        params=(peer,key) if peer is not None else (key,)
        if op(result,body,len(body),nonce,*params)!=0:
            raise L.PluginError("Authentication failed. Check the selected device and request.")
        return (b"" if opening else nonce)+result.raw
    finally:
        ct.memset(result,0,len(result))


def sealed(data,public,private=None):
    """libsodium sealed boxes for a single recipient, with a fresh ephemeral sender."""
    if (not isinstance(data,bytes) or not 0<len(data)<=2048 or not isinstance(public,bytes)
            or len(public)!=32 or private is not None and
            (not isinstance(private,bytes) or len(private)!=32 or len(data)<=48)):
        raise L.PluginError("Invalid device package.")
    out=ct.create_string_buffer(len(data)+(48 if private is None else -48))
    try:
        if private is None:
            status=sodium().crypto_box_seal(out,data,len(data),public)
        else:
            status=sodium().crypto_box_seal_open(out,data,len(data),public,private)
        if status:
            raise L.PluginError("Cannot verify the device package.")
        return out.raw
    finally:
        ct.memset(out,0,len(out))


def local_protect(data,decrypt):
    # A headless owner-only store. It protects a copied SQLite file, not the
    # same user or root. No X11, session bus or system-wide service required.
    private_dir(L.HOME)
    folder=private_dir(Path.home()/".config"/"api-in-codex")
    path=folder/"local.wrap"
    flags=os.O_NOFOLLOW|os.O_CLOEXEC
    if not decrypt and not path.exists():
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
            secret=f.read(32)
    except OSError:
        raise L.PluginError("The private wrapping key is unavailable.") from None
    return box(data,secret,opening=decrypt)

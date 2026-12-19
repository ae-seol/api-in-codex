"""Mock Security.framework and the authenticated box. No live keys or Keychain."""
from contextlib import closing, ExitStack
import ctypes as ct
from pathlib import Path
import sqlite3
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import keybox as k
import ledger as L


class Keychain(unittest.TestCase):
    selector=(None,12,b"API in Codex",13,b"local.wrap.v1")

    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(k.host,"MAC",True))
        stack.enter_context(patch.object(k,"private_dir"))
        self.file=stack.enter_context(patch.object(k,"_file_key",return_value=b"f"*32))
        self.box=stack.enter_context(patch.object(k,"box",return_value=b"ciphertext"))
        self.load=stack.enter_context(patch.object(k.ct,"CDLL"))
        k._security.cache_clear()
        self.addCleanup(k._security.cache_clear)
        self.api=self.load.return_value
        self.api.SecKeychainFindGenericPassword.side_effect=self.find
        self.api.SecKeychainAddGenericPassword.side_effect=self.add
        self.saved=None

    def find(self,*args):
        self.assertEqual(args[:5],self.selector)
        size,data,item=args[5:]
        self.assertIsNone(item)
        if self.saved is None:
            return -25300
        self.buffer=ct.create_string_buffer(self.saved)
        ct.cast(size,ct.POINTER(ct.c_uint32))[0]=len(self.saved)
        ct.cast(data,ct.POINTER(ct.c_void_p))[0]=ct.addressof(self.buffer)
        return 0

    def add(self,*args):
        self.assertEqual(args[:5],self.selector)
        size,data,item=args[5:]
        self.assertIsNone(item)
        self.saved=ct.string_at(data,size)
        return 0

    def test_keychain_reuses_wrapping_key_across_saves(self):
        key=bytes(range(32))  # Includes a NUL, so a C string would truncate it.
        with patch.object(k.secrets,"token_bytes",return_value=key):
            record=k.local_protect(b"project key",False)
        self.assertEqual(self.saved,key)
        self.assertEqual(record,b"API-in-Codex:Keychain:1\0ciphertext")
        self.box.assert_called_once_with(b"project key",key)
        self.box.return_value=b"project key"
        self.assertEqual(k.local_protect(record,True),b"project key")
        self.box.assert_called_with(b"ciphertext",key,opening=True)
        self.box.return_value=b"new ciphertext"
        self.assertEqual(k.local_protect(b"replacement key",False),k._KEYCHAIN_V1+b"new ciphertext")
        self.box.assert_called_with(b"replacement key",key)
        self.load.assert_called_once_with("/System/Library/Frameworks/Security.framework/Security")
        self.api.SecKeychainAddGenericPassword.assert_called_once()
        self.assertEqual(self.api.SecKeychainItemFreeContent.call_count,3)
        self.assertEqual(self.buffer.raw[:32],bytes(32))
        self.file.assert_not_called()

    def test_concurrent_creation_uses_stored_key(self):
        def race(*args):
            self.saved=b"w"*32
            return -25299
        self.api.SecKeychainAddGenericPassword.side_effect=race
        k.local_protect(b"data",False)
        self.box.assert_called_once_with(b"data",self.saved)
        self.file.assert_not_called()

    def test_missing_denied_or_invalid_key_never_replaced(self):
        record=k._KEYCHAIN_V1+b"ciphertext"
        with self.assertRaisesRegex(L.PluginError,"missing"):
            k.local_protect(record,True)
        self.saved=b"short"
        with self.assertRaisesRegex(L.PluginError,"Invalid"):
            k.local_protect(b"data",False)
        self.api.SecKeychainItemFreeContent.assert_called_once()
        self.api.SecKeychainFindGenericPassword.side_effect=lambda *args:-25308
        for decrypt in (True,False):
            with self.assertRaisesRegex(L.PluginError,"OSStatus -25308"):
                k.local_protect(record,decrypt)
        self.api.SecKeychainAddGenericPassword.assert_not_called()
        self.file.assert_not_called()
        self.box.assert_not_called()

    def test_failed_write_or_unavailable_framework_never_downgrades(self):
        self.api.SecKeychainAddGenericPassword.side_effect=lambda *args:-25293
        with self.assertRaisesRegex(L.PluginError,"OSStatus -25293"):
            k.local_protect(b"data",False)
        k._security.cache_clear()
        self.load.side_effect=OSError("unavailable")
        with self.assertRaisesRegex(L.PluginError,"Keychain is unavailable"):
            k.local_protect(b"data",False)
        self.file.assert_not_called()
        self.box.assert_not_called()

    def test_failed_save_keeps_legacy_record_readable(self):
        with closing(sqlite3.connect(":memory:")) as con,patch.object(L,"db",return_value=con),\
                patch.object(L,"os",SimpleNamespace(name="posix")):
            con.execute("CREATE TABLE kv (name TEXT PRIMARY KEY, val BLOB)")
            con.execute("CREATE TABLE calls (id TEXT, created INTEGER, amount INTEGER, state TEXT)")
            L.put(con,"key",b"legacy")
            con.commit()
            self.api.SecKeychainFindGenericPassword.side_effect=lambda *args:-25308
            with self.assertRaisesRegex(L.PluginError,"OSStatus -25308"):
                L.preferences(dict(action="save",key="sk-proj-"+"x"*24,revision=0))
            self.assertEqual(L.get(con,"key"),b"legacy")
            self.box.return_value=b"sk-proj-"+b"y"*24
            self.assertEqual(L.begin("fixture",0),self.box.return_value.decode("ascii"))
            self.box.assert_called_once_with(b"legacy",b"f"*32,opening=True)
            self.file.assert_called_once_with(create=False)

    def test_authentication_or_version_failure_never_retries_with_file(self):
        self.saved=b"k"*32
        self.box.side_effect=L.PluginError("Authentication failed.")
        with self.assertRaisesRegex(L.PluginError,"Authentication failed"):
            k.local_protect(k._KEYCHAIN_V1+b"changed",True)
        with self.assertRaisesRegex(L.PluginError,"Unsupported"):
            k.local_protect(k._KEYCHAIN_TAG+b"2\0ciphertext",True)
        self.box.assert_called_once_with(b"changed",self.saved,opening=True)
        self.file.assert_not_called()

    def test_legacy_mac_read_and_linux_read_write(self):
        old=b"unmarked record"
        k.local_protect(old,True)
        self.file.assert_called_once_with(create=False)
        self.box.assert_called_once_with(old,b"f"*32,opening=True)
        with patch.object(k.host,"MAC",False):
            self.assertEqual(k.local_protect(b"data",False),b"ciphertext")
            self.box.assert_called_with(b"data",b"f"*32,opening=False)
            k.local_protect(old,True)
            with self.assertRaisesRegex(L.PluginError,"original macOS Keychain"):
                k.local_protect(k._KEYCHAIN_V1+b"ciphertext",True)
        self.assertEqual(self.file.call_args_list,[call(create=False),call(create=True),call(create=False)])
        self.load.assert_not_called()


class WrappingFile(unittest.TestCase):
    @patch.object(k,"private_dir")
    @patch.object(k,"os")
    def test_creation_mode_and_read_permissions(self,system,private):
        path=private.return_value/"local.wrap"
        path.exists.return_value=False
        system.getuid.return_value=42
        info=system.fstat.return_value
        info.st_mode,info.st_uid,info.st_nlink,info.st_size=stat.S_IFREG|0o600,42,1,32
        handle=system.fdopen.return_value.__enter__.return_value
        handle.read.return_value=b"f"*32
        with patch.object(k.secrets,"token_bytes",return_value=b"f"*32):
            self.assertEqual(k._file_key(create=True),b"f"*32)
        self.assertEqual(system.open.call_args_list[0].args[2],0o600)
        handle.write.assert_called_once_with(b"f"*32)
        for mode,owner in ((0o640,42),(0o600,43)):
            info.st_mode,info.st_uid=stat.S_IFREG|mode,owner
            with self.assertRaisesRegex(L.PluginError,"permissions"):
                k._file_key(create=False)
        handle.read.assert_called_once_with(32)
        handle.write.assert_called_once()


if __name__=="__main__":
    unittest.main()

"""Synthetic transfers. No real profile, key, remote device or API is used."""
from pathlib import Path
import os
import sys
import secrets
import tempfile
import unittest
import uuid
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"plugins/api-in-codex"))
import device_keys as k
import enrollment as e
import remote
import desktop as d
import keybox
import ledger as L
import projects
import server_run as s


class Devices(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.base=Path(self.dir.name).resolve()
        self.tid=str(uuid.uuid4())
        self.device="remote-control:env_test"
        self.key="sk-proj-"+secrets.token_urlsafe(32)
        env=patch.dict(os.environ,{"CODEX_THREAD_ID":self.tid,s.SERVER_KEY:""})
        env.start()
        self.addCleanup(env.stop)
        paths=patch.object(Path,"home",side_effect=lambda:self.base/self.machine)
        paths.start()
        self.addCleanup(paths.stop)
        self.use("a")
        L.preferences(dict(action="save",key=self.key,revision=0))

    def use(self,name):
        self.machine=name
        L.HOME=self.base/name/"settings"
        d.HOME=self.base/name/"primary"
        s.ROOT=L.HOME/"remote"

    def offer(self):
        self.use("a")
        q=k.start(self.device,self.tid)
        self.use("b")
        r=k.offer(q)
        self.assertEqual(k.offer(q),r)
        self.assertFalse(L.state()["ready"])
        return q,r

    def approve(self):
        q,r=self.offer()
        self.use("a")
        with patch.object(k,"confirm",return_value=True) as confirm:
            c=k.seal(self.device,self.tid,r["reply"],"Test")
            confirm.assert_called_once_with("Test",self.tid,r["fingerprint"])
        self.assertNotIn(self.key,str((q,r,c)))
        return r,c

    def test_approved_copy_replay_and_peer(self):
        r,c=self.approve()
        with self.assertRaises(L.PluginError):
            k.seal(self.device,self.tid,r["reply"],"Test")
        self.use("b")
        self.assertEqual(k.accept(c)["fingerprint"],r["fingerprint"])
        with self.assertRaises(L.PluginError):
            k.accept(c)
        self.assertEqual(L.begin("test",L.state()["revision"]),self.key)
        L.finish("test","done")
        self.assertNotIn(self.key.encode(),(L.HOME/"settings.sqlite3").read_bytes())
        with patch.object(s,"RunServer",side_effect=AssertionError("inactive relay")):
            with self.assertRaises(L.PluginError):
                s.run("ordinary input")
        q=k.start("remote-control:env_third",self.tid)
        self.use("third")
        r=k.offer(q)
        self.use("b")
        with patch.object(k,"confirm",return_value=True):
            c=k.seal("remote-control:env_third",self.tid,r["reply"],"Third")
        self.use("third")
        k.accept(c)
        self.assertEqual(L.begin("third",L.state()["revision"]),self.key)
        L.finish("third","done")

    def test_automatic_public_reply_is_bound_and_never_approved(self):
        import visible
        q,r=self.offer()
        self.use("a")
        prefix=k.reply_prefix(self.device,self.tid)
        self.assertEqual(prefix,r["reply"][:27])
        self.assertIsNone(k.reply_prefix(self.device,str(uuid.uuid4())))
        with patch.object(remote,"entry",return_value=("project",self.device,"folder","Name",1)),\
             patch.object(remote,"chats",return_value=[{"id":self.tid}]),patch.object(remote.host,"WINDOWS",True),\
             patch.object(k,"confirm",side_effect=AssertionError("automatic approval")),\
             patch.object(visible,"read",return_value=r["reply"]) as read:
            result=remote.device_setup("project",self.tid)
            read.assert_called_once_with(prefix)
            self.assertEqual(result,dict(invitations=[],reply=r["reply"],fingerprint=r["fingerprint"]))
            self.assertEqual(k.reply_prefix(self.device,self.tid),prefix)
            self.assertNotIn(self.key,str(result))
            read.return_value="AIC1R_"+"A"*160
            self.assertEqual(remote.device_setup("project",self.tid),{"invitations":[]})
            raw=k.unpack("R",r["reply"])
            read.return_value=k.token("R",raw[:-1]+bytes([raw[-1]^1]))
            with self.assertRaises(L.PluginError):
                remote.device_setup("project",self.tid)
            read.reset_mock()
            with self.assertRaises(L.PluginError):
                remote.device_setup("project",str(uuid.uuid4()))
            read.assert_not_called()

    def test_other_chat_device_and_altered_package(self):
        r,c=self.approve()
        self.use("b")
        with patch.dict(os.environ,{"CODEX_THREAD_ID":str(uuid.uuid4())}):
            with self.assertRaises(L.PluginError):
                k.accept(c)
        with patch.object(projects,"_local_metadata",return_value={"electron-local-remote-control-environment-id":"env_wrong"}):
            with self.assertRaises(L.PluginError):
                k.accept(c)
        altered=k.unpack("C",c)
        with self.assertRaises(L.PluginError):
            k.accept(k.token("C",altered[:-1]+bytes([altered[-1]^1])))
        self.assertFalse(L.state()["ready"])
        self.use("other")
        with self.assertRaises(L.PluginError):
            k.accept(c)
        self.use("b")
        k.accept(c)

    def test_expired_or_cancelled(self):
        q,r=self.offer()
        self.use("a")
        with patch.object(k,"confirm",return_value=False):
            with self.assertRaisesRegex(L.PluginError,"Cancelled"):
                k.seal(self.device,self.tid,r["reply"],"Test")
        with patch.object(k.time,"time",return_value=k.time.time()+k.TTL+100):
            with self.assertRaises(L.PluginError):
                k.seal(self.device,self.tid,r["reply"],"Test")
            self.use("b")
            with self.assertRaises(L.PluginError):
                k.offer(q)

    def test_invalid_reply_cannot_reach_approval(self):
        q,r=self.offer()
        self.use("a")
        with patch.object(k,"confirm",side_effect=AssertionError("bad reply")):
            with self.assertRaises(L.PluginError):
                k.seal("remote-control:other",self.tid,r["reply"],"Wrong")
            with self.assertRaises(L.PluginError):
                k.seal(self.device,str(uuid.uuid4()),r["reply"],"Wrong")
            proof=k.unpack("R",r["reply"])
            with self.assertRaises(L.PluginError):
                k.seal(self.device,self.tid,k.token("R",proof[:45]+b"x"*75),"Wrong")
            k.start(self.device,self.tid)
            with self.assertRaises(L.PluginError):
                k.seal(self.device,self.tid,r["reply"],"Stale")

    def test_current_field_is_limited_to_last_user_message(self):
        q,r=self.offer()
        marker=q[:22]
        with patch.object(projects,"ProjectClient") as rpc:
            client=rpc.return_value.__enter__.return_value
            def message(value):
                return {"type":"userMessage","content":[{"type":"text","text":value}]}
            turns=[message("Earlier "+q),message("remote offer "+q+"\nUse current:"+marker)]
            client.call.return_value={"data":[{"items":turns}]}
            self.assertEqual(s.current_code(marker,"remote-offer"),q)
            turns.append(message("Not the transfer request"))
            with self.assertRaises(L.PluginError):
                s.current_code(marker,"remote-offer")
            turns.append(message(q+" "+q))
            with self.assertRaises(L.PluginError):
                s.current_code(marker,"remote-offer")
            with self.assertRaises(L.PluginError):
                s.current_code(marker,"remote-accept")

    def test_do_not_overwrite_existing_key(self):
        r,c=self.approve()
        self.use("b")
        L.preferences(dict(action="save",key="sk-proj-"+"y"*34,revision=0))
        with self.assertRaises(L.PluginError):
            k.accept(c)

    def test_bound_relay(self):
        r,c=self.approve()
        self.use("b")
        with self.assertRaises(L.PluginError):
            s.mode(True)
        k.accept(c)
        self.assertTrue(s.mode(True)["active"])
        self.assertTrue(s.command("remote-status")["active"])
        with patch.dict(os.environ,{"CODEX_THREAD_ID":str(uuid.uuid4())}):
            self.assertFalse(s.command("remote-status")["active"])
            with self.assertRaises(L.PluginError):
                s.run("another thread",follow=True)
        self.assertFalse(s.mode(False)["active"])
        with self.assertRaises(L.PluginError):
            s.run("off",follow=True)
        with self.assertRaises(L.PluginError):
            s.run(c)

    def public_setup(self,host="env_test"):
        self.use("b")
        with patch.object(projects,"_local_metadata",return_value={
                "electron-local-remote-control-environment-id":host} if host else {}):
            title,mark=e._issue(self.tid)
        self.assertLessEqual(len(title),80)
        self.assertNotIn(self.key,title)
        entry=(self.tid,None,title,0,None)
        self.use("a")
        info=e.inspect(self.device,self.tid,title)
        self.assertEqual(info["fingerprint"],mark)
        return entry,info

    def authorized(self,host="env_test"):
        entry,info=self.public_setup(host)
        with patch.object(remote,"index",return_value=[entry]),patch.object(k,"confirm",return_value=True) as consent:
            self.assertEqual(e.pending(self.device),[info])
            tid,code=e.approve(self.device,info["ref"],"Fixture")
            consent.assert_called_once_with("Fixture",self.tid,info["fingerprint"])
        self.assertEqual(tid,self.tid)
        self.assertTrue(code.startswith("AIC1D_"))
        self.assertNotIn(self.key,code)
        self.use("b")
        return info,code

    def test_single_send_roundtrip_and_replay(self):
        info,code=self.authorized()
        with patch.object(projects,"_local_metadata",return_value={"electron-local-remote-control-environment-id":"env_test"}),\
                patch.object(s,"Starter",side_effect=L.PluginError("unavailable")):
            self.assertEqual(e.receive(code)["fingerprint"],info["fingerprint"])
            with self.assertRaises(L.PluginError):
                e.receive(code)
            self.assertTrue(e.prepare()["configured"])
            self.assertEqual(L.begin("new",L.state()["revision"]),self.key)
            L.finish("new","done")

    def test_reject_unapproved_or_unpublished_invitation(self):
        entry,info=self.public_setup()
        with patch.object(remote,"index",return_value=[entry]),patch.object(k,"confirm",return_value=False),\
                patch.object(k.keybox,"sealed",side_effect=AssertionError("cannot send")):
            with self.assertRaisesRegex(L.PluginError,"Cancelled"):
                e.approve(self.device,info["ref"],"Fixture")
            self.assertFalse(e.pending("remote-control:other"))
        with patch.object(remote,"index",side_effect=[[entry],[]]),patch.object(k,"confirm",return_value=True):
            with self.assertRaisesRegex(L.PluginError,"changed"):
                e.approve(self.device,info["ref"],"Fixture")
        with patch.object(remote,"index",return_value=[entry]),patch.object(k.time,"time",return_value=info["expires"]+1):
            self.assertFalse(e.pending(self.device))
        with patch.object(remote,"index",return_value=[]),patch.object(k,"confirm",side_effect=AssertionError()):
            with self.assertRaises(L.PluginError):
                e.approve(self.device,info["ref"],"Fixture")

    def test_registration_routing_tamper_expiry_or_key_change(self):
        info,code=self.authorized()
        metadata=lambda h:{"electron-local-remote-control-environment-id":h}
        with patch.object(projects,"_local_metadata",return_value=metadata("env_wrong")):
            with self.assertRaises(L.PluginError):
                e.receive(code)
        with patch.object(projects,"_local_metadata",return_value=metadata("env_test")):
            with patch.dict(os.environ,{"CODEX_THREAD_ID":str(uuid.uuid4())}):
                with self.assertRaises(L.PluginError):
                    e.receive(code)
            contents=k.unpack("D",code)
            with self.assertRaises(L.PluginError):
                e.receive(k.token("D",contents[:-1]+bytes([contents[-1]^1])))
            with patch.object(k.time,"time",return_value=info["expires"]+1):
                with self.assertRaises(L.PluginError):
                    e.receive(code)
            self.assertFalse(L.state()["ready"])
            L.preferences(dict(action="save",key=self.key,revision=0))
            with self.assertRaises(L.PluginError):
                e.receive(code)

    def test_no_device_metadata_requires_matching_private_half_and_chat(self):
        info,code=self.authorized(host=None)
        with patch.object(s,"Starter",side_effect=L.PluginError("unavailable")):
            self.assertEqual(e.receive(code)["fingerprint"],info["fingerprint"])
        for field in (code,"AIC1P_"+"x"*50):
            with self.assertRaisesRegex(L.PluginError,"without credentials"):
                s.run(field)

    def test_only_signed_in_standard_profile_can_start_invitation(self):
        client=e.SetupClient(d.HOME)
        with patch.object(client,"call",return_value={"account":{"type":"apiKey"}}) as call:
            with self.assertRaises(L.PluginError):
                client.notice(self.base)
            self.assertEqual(call.call_count,1)
        result=[{"account":{"type":"chatgpt"}},{"thread":dict(id=self.tid,modelProvider="other",cwd=str(self.base))}]
        with patch.object(client,"call",side_effect=result) as call:
            with self.assertRaises(L.PluginError):
                client.notice(self.base)
            self.assertEqual(call.call_count,2)

    def test_encrypted_marker_must_match_the_latest_user_draft(self):
        info,code=self.authorized(host=None)
        prefix=code[:22]
        draft=remote.MENTION+" remote-import "+code+"\nUse stdin current:"+prefix+" with the installed remote-import action."
        with patch.object(projects,"ProjectClient") as rpc:
            app=rpc.return_value.__enter__.return_value
            def latest(text):
                item={"type":"userMessage","content":[{"type":"text","text":text}]}
                app.call.return_value={"data":[{"items":[item]}]}
            latest(draft)
            self.assertEqual(s.current_code(prefix,"remote-import"),code)
            for wrong in (code,draft+"\n"+code,draft.replace("remote-import","remote-status"),"Another task"):
                latest(wrong)
                with self.assertRaises(L.PluginError):
                    s.current_code(prefix,"remote-import")


if __name__=="__main__":
    unittest.main()

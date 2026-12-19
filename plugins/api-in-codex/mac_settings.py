"""Small native Mac dialogs. No GUI imports on a headless server."""
from __future__ import annotations

import ctypes as c
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import api_in_codex as api
import ledger as L
import native
import projects
import remote

ID=c.c_void_p


class Point(c.Structure):
    _fields_=[("x",c.c_double),("y",c.c_double)]


class Rect(c.Structure):
    _fields_=[("origin",Point),("size",Point)]


class Cocoa:
    def __init__(self):
        self.kit=c.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        self.objc=c.CDLL("/usr/lib/libobjc.A.dylib")
        for method in (self.objc.objc_getClass,self.objc.sel_registerName):
            method.argtypes=[c.c_char_p]
            method.restype=ID
        self.pool=self.send("NSAutoreleasePool","new")
        self.app=self.send("NSApplication","sharedApplication")

    def send(self,obj,selector,*args,types=None,ret=ID):
        if isinstance(obj,str):
            obj=self.objc.objc_getClass(obj.encode("ascii"))
        if not obj:
            raise L.PluginError("A required Mac control is unavailable.")
        # Fixed signatures matter for struct arguments and arm64 objc_msgSend.
        signature=c.CFUNCTYPE(ret,ID,ID,*(types or [ID]*len(args)))
        return signature(("objc_msgSend",self.objc))(obj,self.objc.sel_registerName(selector.encode("ascii")),*args)

    def string(self,value):
        return self.send("NSString","stringWithUTF8String:",value.encode("utf8"),types=[c.c_char_p])

    def control(self,kind):
        frame=Rect(Point(),Point(350,28))
        if isinstance(kind,list):
            field=self.send(self.send("NSPopUpButton","alloc"),"initWithFrame:pullsDown:",
                            frame,False,types=[Rect,c.c_bool])
            for n,label in enumerate(kind):
                # Popup item titles must be unique, even for identically named chats.
                self.send(field,"addItemWithTitle:",self.string(f"{n+1}   {label}"),ret=None)
            return field
        cls="NSSecureTextField" if kind=="secret" else "NSTextField"
        return self.send(self.send(cls,"alloc"),"initWithFrame:",frame,types=[Rect])

    def present(self,alert):
        self.send(self.app,"activateIgnoringOtherApps:",True,types=[c.c_bool],ret=None)
        return self.send(alert,"runModal",ret=c.c_long)-1000

    def ask(self,title,info,buttons,kind=None):
        alert=self.send("NSAlert","new")
        field=None
        try:
            self.send(alert,"setMessageText:",self.string(title),ret=None)
            self.send(alert,"setInformativeText:",self.string(info),ret=None)
            for label in buttons:
                self.send(alert,"addButtonWithTitle:",self.string(label))
            if kind:
                field=self.control(kind)
                self.send(alert,"setAccessoryView:",field,ret=None)
            pos=self.present(alert)
            action=buttons[pos] if 0<=pos<len(buttons) else "Cancel"
            value=None
            if field and action not in ("Cancel","Back","Close"):
                if isinstance(kind,list):
                    value=self.send(field,"indexOfSelectedItem",ret=c.c_long)
                    if not 0<=value<len(kind):
                        value=None
                else:
                    raw=self.send(self.send(field,"stringValue"),"UTF8String",ret=c.c_char_p)
                    value=(raw or b"").decode("utf8")
            return action,value
        finally:
            if field:
                if kind=="secret":
                    self.send(field,"setStringValue:",self.string(""),ret=None)
                self.send(field,"release",ret=None)
            self.send(alert,"release",ret=None)

    def browse(self):
        panel=self.send("NSOpenPanel","openPanel")
        for option,value in (("setCanChooseDirectories:",True),("setCanChooseFiles:",False),
                             ("setAllowsMultipleSelection:",False)):
            self.send(panel,option,value,types=[c.c_bool],ret=None)
        if self.send(panel,"runModal",ret=c.c_long)==1:
            path=self.send(self.send(panel,"URL"),"path")
            return self.send(path,"UTF8String",ret=c.c_char_p).decode("utf8")


_ui=None


def ui():
    global _ui
    if _ui is None:
        _ui=Cocoa()
    return _ui


def approve(message):
    return ui().ask("Approve device",message,["Cancel","Approve"])[0]=="Approve"


def key_settings():
    state=L.state()
    options=["Save","Cancel"]
    if state["ready"]:
        options.append("Remove")
    action,value=ui().ask("Project key","Saved on this Mac" if state["ready"] else "Enter your project key here.",
                          options,"secret")
    if action=="Save":
        L.preferences(dict(action="save",revision=state["revision"],key=value))
        return True
    if action=="Remove" and ui().ask("Remove project key?","This Mac only.",["Cancel","Remove"])[0]=="Remove":
        L.preferences(dict(action="forget",revision=state["revision"]))
    return False


def opened(result):
    if result.get("error"):
        raise L.PluginError(result["error"])
    return True


def local_chats(folder,desired=None):
    rows=projects.chats(native.PROFILE,folder,unassigned=bool(desired))
    if desired:
        rows=[r for r in rows if r["id"]==desired]
    if not rows:
        raise L.PluginError("No chat found in this folder.")
    action,i=ui().ask("Chats",str(folder),["Open","Fork","Back"],
                      [r["profile"]+" · "+r["name"] for r in rows])
    if i is None:
        return False
    row=rows[i]
    if action=="Fork":
        to="API" if row["profile"]=="Codex" else "Codex"
        confirm,_=ui().ask("Fork to "+to+"?","This copies chat history and tool results. "
                          "They may be sent to that provider when you continue.",["Cancel","Fork"])
        if confirm!="Fork":
            return False
    return opened(api.preferences(dict(action="branch" if action=="Fork" else "open",
                  project=str(folder),auto=False,profile=row["profile"],id=row["id"])))


def device(project,tid):
    if not L.state()["ready"]:
        raise L.PluginError("Save a key on this Mac first.")
    ref=project["ref"]
    while True:
        invitations=remote.device_setup(ref)["invitations"]
        if invitations:
            action,i=ui().ask("Device "+project["device"],"Compare with the receiving computer. "
                              "After approval, send the encrypted draft once.",["Review","Back"],
                              [row["fingerprint"] for row in invitations])
            if action=="Review" and i is not None:
                return opened(remote.launch(ref,None,"register",invitation=invitations[i]["ref"]))
            return False
        action,_=ui().ask("Device setup","No invitation yet. Receive mode creates one setup chat "
                          "using a regular Codex turn.",["Refresh","Prepare","Back"] if tid else ["Refresh","Back"])
        if action=="Prepare":
            remote.launch(ref,tid,"prepare")
            ui().ask("Send the setup request","Refresh here after the receiving computer responds.",["OK"])
        elif action!="Refresh":
            return False


def paired(project,desired=None):
    ref=project["ref"]
    rows=remote.chats(ref)
    if desired:
        rows=[r for r in rows if r["id"]==desired]
    if not rows:
        action,_=ui().ask("Remote","Start a chat in this project in Codex, then try again.",["Back","Device setup"])
        return device(project,None) if action=="Device setup" else False
    options=["Run here","Open","Back"] if desired else ["Run","Existing","Device setup","Back"]
    info="Add a task to the draft, then send it." if desired else "Send the new chat request here, then open the returned link."
    action,i=ui().ask(project["name"]+" · Remote",info,options,[r["name"] for r in rows])
    if i is None:
        return False
    tid=rows[i]["id"]
    if action=="Device setup":
        return device(project,tid)
    if action=="Existing":
        return paired(project,tid)
    speed=None
    if action in ("Run","Run here"):
        selected,_=ui().ask("API speed","Fast costs more. This setting applies to the server API chat.",
                            ["Standard","Fast","Back"])
        if selected not in ("Standard","Fast"):
            return False
        speed=selected.lower()
    return opened(remote.launch(ref,tid,{"Run":"new","Run here":"run","Open":"open"}[action],speed=speed))


def change(folder):
    rows=projects.choices(native.PROFILE)
    options=["Select","Browse","Chat link","Back"] if rows else ["Browse","Chat link","Back"]
    labels=[r["kind"]+" · "+r.get("device","")+" "+r["name"]+" · "+r["path"] for r in rows]
    action,pos=ui().ask("Project","Choose a local or paired project.",options,labels)
    if action=="Browse":
        path=ui().browse()
        if path:
            return api.project_path(path),False
    if action=="Chat link":
        action,value=ui().ask("Chat link","Paste a plain Codex chat link.",["Find","Cancel"],"link")
        if action=="Find":
            row=remote.resolve_link(value.strip())
            if row["kind"]=="remote":
                return folder,paired(row["project"],row["id"])
            path=api.project_path(row["path"])
            return path,local_chats(path,row["id"])
    if action=="Select" and pos is not None:
        if rows[pos]["kind"]=="Remote":
            return folder,paired(rows[pos])
        return api.project_path(rows[pos]["path"]),False
    return folder,False


def main(chats=False):
    folder=api.project_path(os.getenv("API_IN_CODEX_PROJECT") or str(Path.home()))
    while True:
        try:
            if chats:
                chats=False
                if local_chats(folder):
                    return
            status="Key saved" if L.state()["ready"] else "Key required"
            action,_=ui().ask("API in Codex",str(folder)+"\n\nNew chat · Project API · "+status+
                              "\n"+native.status()["speedNotice"],
                              ["Run","Change","Chats","Key","Close"])
            if action=="Run":
                if (L.state()["ready"] or key_settings()) and opened(api.launch(folder)):
                    return
            elif action=="Change":
                folder,done=change(folder)
                if done:
                    return
            elif action=="Chats":
                chats=True
            elif action=="Key":
                key_settings()
            else:
                return
        except (L.PluginError,OSError) as exc:
            ui().ask("API in Codex",str(exc) if isinstance(exc,L.PluginError) else "Check the selected folder.",["OK"])


if __name__=="__main__":
    main(sys.argv[1:]==["--chats"])

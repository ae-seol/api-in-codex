// Read-only Windows fallback for the dedicated API in Codex Remote window.
// No input, focus changes, clipboard, screenshots or transcript export.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Automation;

internal static class RemoteReader {
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
    static extern int GetPackageFamilyName(IntPtr process,ref uint length,StringBuilder value);

    internal static AutomationElement Window() {
        string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string path=Path.Combine(home,@".api-in-codex\remote\desktop");
        if(!Directory.Exists(path))return null;
        var profile=new Regex(@"(?:^|\s)""?--user-data-dir=""?"+Regex.Escape(path)+@"""?(?=\s|$)",RegexOptions.IgnoreCase);
        int pid=0;
        using(var query=new ManagementObjectSearcher(
              "SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='ChatGPT.exe'"))
        using(var rows=query.Get()) {
            foreach(ManagementObject row in rows)using(row) {
                string command=row["CommandLine"] as string;
                if(String.IsNullOrEmpty(command) || command.Contains("--type=") || !profile.IsMatch(command))continue;
                if(pid!=0)return null;
                pid=Convert.ToInt32(row["ProcessId"]);
            }
        }
        if(pid==0)return null;
        using(var p=Process.GetProcessById(pid)) {
            uint size=256;
            var family=new StringBuilder((int)size);
            if(GetPackageFamilyName(p.Handle,ref size,family)!=0 ||
               family.ToString()!="OpenAI.Codex_2p2nqsd0c76g0" || p.MainWindowHandle==IntPtr.Zero)return null;
            var win=AutomationElement.FromHandle(p.MainWindowHandle);
            if(win==null || win.Current.ProcessId!=pid)return null;
            var condition=new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Document);
            for(int i=0;i<4;i++){
                var docs=win.FindAll(TreeScope.Descendants,condition);
                if(docs.Count==1)return docs[0];
                if(docs.Count!=0)return null;
                Thread.Sleep(250);
            }
        }
        return null;
    }

    internal static IEnumerable<string> Texts(AutomationElement doc) {
        var condition=new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Text);
        var texts=doc.FindAll(TreeScope.Descendants,condition);
        for(int i=Math.Max(0,texts.Count-320);i<texts.Count;i++){
            string value=texts[i].Current.Name;
            if(!String.IsNullOrEmpty(value) && value.Length<=8192 &&
                !Regex.IsMatch(value,@"sk-|Bearer\s|AIC1[CD]_",RegexOptions.IgnoreCase))
                yield return value;
        }
    }

    static readonly Regex ProofQuery=new Regex(@"\AAIC1R_[a-zA-Z0-9_-]{21}\z");
    static readonly Regex CheckQuery=new Regex(@"\A[a-f0-9]{10}\z");
    static readonly Regex Fields=new Regex(
        @"(?<!\w)(requestRef|serviceTier|requestedTier|http|requests|resumed|effort|verified|indexed)\b"+
        @"[\s""'|,:=*\x60-]{1,24}([a-f0-9]{12}|default|fast|priority|ultrafast|true|false|max|high|xhigh|medium|low|[0-9]{1,4})(?![\w-])",
        RegexOptions.CultureInvariant|RegexOptions.IgnoreCase);

    internal static string Extract(string query,IEnumerable<string> texts) {
        if(ProofQuery.IsMatch(query)) {
            var code=new Regex(@"(?<![a-zA-Z0-9_-])"+Regex.Escape(query)+@"[a-zA-Z0-9_-]{139}(?![a-zA-Z0-9_-])");
            string found=null;
            foreach(string name in texts)foreach(Match m in code.Matches(name)){
                if(found!=null && found!=m.Value)return "";
                found=m.Value;
            }
            return found??"";
        }
        if(query!="receipts" && !CheckQuery.IsMatch(query))return "";
        // Visible receipt fields are informational and never authorize an action.
        bool active=query=="receipts";
        var tail=new StringBuilder();
        foreach(string name in texts) {
            if(query!="receipts" && name.Contains(query)){
                active=true;
                tail.Clear();
            }
            if(!active)continue;
            tail.Append(name).Append(' ');
            if(tail.Length>16384)tail.Remove(0,tail.Length-16384);
        }
        if(!active)return "";
        var output=new StringBuilder();
        foreach(Match match in Fields.Matches(tail.ToString())){
            string key=match.Groups[1].Value.ToLowerInvariant(),value=match.Groups[2].Value.ToLowerInvariant();
            if(key=="requestref"? !Regex.IsMatch(value,@"\A[0-9a-f]{12}\z") : value.Length==12)continue;
            output.Append(key).Append('=').Append(value).Append('\n');
            if(output.Length>4096)return "";
        }
        return output.ToString();
    }

    internal static int Read() {
        try {
            string query=Console.ReadLine()??"";
            if(query!="receipts" && !ProofQuery.IsMatch(query) && !CheckQuery.IsMatch(query))return 1;
            var doc=Window();
            if(doc==null)return 1;
            Console.Write(Extract(query,Texts(doc)));
            return 0;
        } catch(Exception) {
            // Never include desktop data in error output.
            return 1;
        }
    }
}

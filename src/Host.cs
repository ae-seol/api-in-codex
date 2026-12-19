using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;

// A console entry point for Codex. Keep the caller's working directory for outputs.
internal static class Host {
    const string Url="https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip";
    const string Hash="52B9775FE08EB7344068FB2EA161482CD78FDCCBBE921603271CD60AAAEC5964";

    internal static string InstallRuntime() {
        if (!Environment.Is64BitOperatingSystem)
            throw new Exception("Install a supported Windows Python (3.11+) before running Install.cmd.");
        var target=Launcher.RuntimeDirectory;
        if (Directory.Exists(target)) {
            string installed=Launcher.Check(target);
            if (installed!=null) return installed;
            throw new Exception("The private Python runtime could not start. Check "+target);
        }
        var parent=Path.GetDirectoryName(target);
        Directory.CreateDirectory(parent);
        string id=Guid.NewGuid().ToString("N");
        var zip=Path.Combine(parent,id+".zip");
        var stage=Path.Combine(parent,id);
        Console.WriteLine("Downloading private Python 3.14.11 (x64) from python.org...");
        try {
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            using(var client=new WebClient()) client.DownloadFile(Url,zip);
            using(var sha=SHA256.Create())
            using(var stream=File.OpenRead(zip)) {
                string actual=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","");
                if(!String.Equals(actual,Hash,StringComparison.Ordinal))
                    throw new Exception("Python archive checksum mismatch. No runtime was installed.");
            }
            ZipFile.ExtractToDirectory(zip,stage);
            if(Launcher.Check(stage)==null)
                throw new Exception("The verified Python runtime could not start on this PC.");
            Directory.Move(stage,target);
            return Path.Combine(target,"pythonw.exe");
        } finally {
            if(File.Exists(zip)) File.Delete(zip);
        }
    }

    static int Main(string[] args) {
        try {
            if(args.Length!=1)
                throw new Exception("Use Install.cmd for setup or @API in Codex inside Codex.");
            string action=args[0];
            if(action=="read-window")return RemoteReader.Read();
            if(action=="tool-window")return ToolWindow.Run();
            bool setup=action=="install" || action=="install-quiet" || action=="install-receiver" || action=="install-shortcut";
            bool maintenance=setup || action=="verify" || action=="remove" || action=="server-key";
            if(!maintenance && action!="run" && action!="chats" && action!="diagnose" && action!="update" && action!="setup"
                && action!="status" && action!="receipts" && action!="window" && action!="hook"
                && action!="remote-status" && action!="remote-new" && action!="remote-run"
                && action!="remote-tool" && action!="paired-tools" && action!="paired-status"
                && action!="remote-new-standard" && action!="remote-new-fast"
                && action!="remote-on-standard" && action!="remote-on-fast"
                && action!="remote-edit" && action!="remote-reset" && action!="remote-on"
                && action!="remote-off" && action!="remote-next" && action!="remote-next-edit"
                && action!="remote-offer" && action!="remote-accept" && action!="remote-accept-test"
                && action!="remote-prepare" && action!="remote-import"
                && action!="remote-check" && action!="share" && action!="remote-settings" && action!="remote-diagnose")
                throw new Exception("Unsupported command.");
            if(action=="hook") {Console.WriteLine("{}");return 0;}
            string root=AppDomain.CurrentDomain.BaseDirectory;
            string script=maintenance?Path.GetFullPath(Path.Combine(root,@"..\..\install.py")):Path.Combine(root,"api_in_codex.py");
            if(!File.Exists(script)) throw new Exception("Missing "+Path.GetFileName(script)+". Extract the complete package.");
            string py=Launcher.Python();
            if(py==null && setup) py=InstallRuntime();
            if(py==null)throw new Exception("Python 3.11+ unavailable. Run Install.cmd.");
            var info=new ProcessStartInfo {
                FileName=Path.Combine(Path.GetDirectoryName(py),"python.exe"),
                Arguments="-I -B -X utf8 \""+script+"\" "+(action=="setup"?"connect":action),
                WorkingDirectory=maintenance?Path.GetDirectoryName(script):Environment.CurrentDirectory,
                UseShellExecute=false
            };
            using(var process=Process.Start(info)) {
                process.WaitForExit();
                return process.ExitCode;
            }
        } catch(Exception e) {
            Console.Error.WriteLine("API in Codex: "+e.Message);
            return 1;
        }
    }
}

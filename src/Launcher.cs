// Shared Windows Python discovery for the native settings window and installer.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

using Microsoft.Win32;

[assembly: AssemblyTitle("API in Codex")]
[assembly: AssemblyDescription("API in Codex for Windows")]
[assembly: AssemblyProduct("API in Codex")]
[assembly: AssemblyVersion("0.13.0.0")]

internal static class Launcher {
    internal static string Check(string folder) {
        if (String.IsNullOrWhiteSpace(folder)) return null;
        try {
            folder = folder.Trim().Trim('"');
            if (String.Equals(Path.GetFullPath(folder).TrimEnd('\\'), Path.GetFullPath(Environment.CurrentDirectory).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase)) return null;
            if (folder.Length < 3 || folder[1] != ':' || folder[2] != '\\') return null;
            string windowed = Path.Combine(folder, "pythonw.exe");
            string console = Path.Combine(folder, "python.exe");
            if (!File.Exists(windowed) || !File.Exists(console)) return null;
            FileVersionInfo version = FileVersionInfo.GetVersionInfo(windowed);
            if (!(version.ProductMajorPart == 3 && version.ProductMinorPart >= 11) &&
                !(version.FileMajorPart == 3 && version.FileMinorPart >= 11)) return null;
            // Some Windows Store registry entries name a read-only package
            // executable that cannot be launched directly. Try the next one.
            var probe = new ProcessStartInfo {
                FileName=console, WorkingDirectory=folder,
                Arguments="-I -B -X utf8 -c \"import sys,sqlite3,ctypes,http.client,ssl;sys.exit(int(sys.version_info < (3,11)))\"",
                UseShellExecute=false, CreateNoWindow=true
            };
            using (var child=Process.Start(probe)) {
                if (child==null) return null;
                if (!child.WaitForExit(5000)) {child.Kill(); return null;}
                if (child.ExitCode==0) return windowed;
            }
        } catch (Exception) { }
        return null;
    }
    internal static string RuntimeDirectory {
        get { return Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), "API in Codex", "runtime", "python-3.14.11-x64"); }
    }
    internal static string Python() {
        string embedded = Check(RuntimeDirectory);
        if (embedded != null) return embedded;
        string profile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string fromEnv = Environment.GetEnvironmentVariable("USERPROFILE");
        foreach (string root in new [] {profile, String.Equals(profile,fromEnv,StringComparison.OrdinalIgnoreCase)?null:fromEnv}) {
            if(String.IsNullOrWhiteSpace(root)) continue;
            foreach (string name in new [] { @".cache\codex-runtimes\codex-primary-runtime\dependencies\python", "anaconda3", "miniconda3" }) {
                string found = Check(Path.Combine(root, name));
                if (found != null) return found;
            }
        }
        foreach (RegistryKey hive in new [] { Registry.CurrentUser, Registry.LocalMachine }) {
            using (var core = hive.OpenSubKey(@"Software\Python\PythonCore")) {
                if (core == null) continue;
                foreach (string tag in core.GetSubKeyNames()) {
                    using (var key = core.OpenSubKey(tag + @"\InstallPath")) {
                        if (key == null) continue;
                        string found = Check(key.GetValue(null) as string);
                        if (found != null) return found;
                    }
                }
            }
        }
        foreach (string path in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';')) {
            string found = Check(path);
            if (found != null) return found;
        }
        return null;
    }
}

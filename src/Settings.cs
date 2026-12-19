using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Collections.Generic;

internal sealed class Settings {
    readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    readonly string python;
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    internal readonly Window win;
    readonly PasswordBox key;
    readonly TextBlock hint;
    readonly Button forget;
    readonly RadioButton sol, astra, newest, single, all;
    int revision;

    internal T Find<T>(string name) where T:class {
        return (T)win.FindName(name);
    }

    internal Settings() {
        string py=Launcher.Python();
        if (py==null) throw new Exception("Python 3.10 or newer is required. Run Install.cmd again.");
        python=Path.Combine(Path.GetDirectoryName(py),"python.exe");
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Settings.xaml")) {
            win=(Window)XamlReader.Load(stream);
        }
        win.MaxHeight=Math.Max(300,SystemParameters.WorkArea.Height-24);
        key=Find<PasswordBox>("Secret");
        hint=Find<TextBlock>("Hint");
        forget=Find<Button>("Forget");
        sol=Find<RadioButton>("Sol");
        astra=Find<RadioButton>("Astra");
        newest=Find<RadioButton>("NewAstra");
        single=Find<RadioButton>("Single");
        all=Find<RadioButton>("All");
        foreach(var radio in new[]{sol,astra,newest}) radio.Checked+=(s,e)=>UpdateSpeed();
        all.Checked+=(s,e)=>Find<TextBlock>("ScopeNote").Text="Includes earlier prompts and final replies in this thread.";
        single.Checked+=(s,e)=>Find<TextBlock>("ScopeNote").Text="Only your current prompt is sent to OpenAI.";
        key.PasswordChanged+=(s,e)=>hint.Visibility=key.SecurePassword.Length==0?Visibility.Visible:Visibility.Hidden;
        forget.Click+=(s,e)=>{
            if(MessageBox.Show(win,"Remove the saved key and local settings?\nYour files and the key issued by OpenAI will be kept.",
                               "API in Codex",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes)
                Apply("forget");
        };
        Find<Button>("Save").Click+=(s,e)=>Apply("save");
        Find<Button>("Cancel").Click+=(s,e)=>win.Close();
        win.Closed+=(s,e)=>key.Clear();
        Load(Exchange(new { action="read" }));
    }

    Dictionary<string,object> Exchange(object request) {
        var script=Path.Combine(root,"api_in_codex.py");
        if(!File.Exists(script)) throw new Exception("Cannot find api_in_codex.py. Run Install.cmd again.");
        var info=new ProcessStartInfo {
            FileName=python, WorkingDirectory=root,
            Arguments="-I -B -X utf8 \""+script+"\" preferences",
            RedirectStandardInput=true, RedirectStandardOutput=true, RedirectStandardError=true,
            UseShellExecute=false, CreateNoWindow=true,
            StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8
        };
        using(var p=Process.Start(info)) {
            var answer=p.StandardOutput.ReadToEndAsync();
            var errors=p.StandardError.ReadToEndAsync();
            byte[] data=Encoding.UTF8.GetBytes(json.Serialize(request));
            try {
                p.StandardInput.BaseStream.Write(data,0,data.Length);
                p.StandardInput.Close();
            } finally {Array.Clear(data,0,data.Length);}
            if(!p.WaitForExit(12000)) {p.Kill();throw new Exception("Local settings timed out.");}
            if(p.ExitCode!=0 || errors.Result.Length!=0 || answer.Result.Length==0)
                throw new Exception("Cannot open settings. Check your Python runtime and installation.");
            var output=json.Deserialize<Dictionary<string,object>>(answer.Result);
            if(output.ContainsKey("error"))throw new Exception((string)output["error"]);
            return output;
        }
    }

    void UpdateSpeed() {
        var ultra=Find<RadioButton>("Ultrafast");
        bool available=newest.IsChecked!=true;
        if(!available && ultra.IsChecked==true) Find<RadioButton>("Standard").IsChecked=true;
        ultra.IsEnabled=available;
        ultra.ToolTip=available?"Requires API access to Ultrafast.":"Unavailable on GPT-6.3 Astra.";
        Find<TextBlock>("SpeedNote").Text=available
            ?"Fast and Ultrafast cost more per token."
            :"Fast costs more. GPT-6.3 Astra does not support Ultrafast.";
    }

    string Selected(string group) {
        foreach(RadioButton item in Find<Panel>(group).Children) {
            if(item.IsChecked==true && item.IsEnabled) return (string)item.Tag;
        }
        return "default";
    }

    void SelectOption(string group, string value) {
        RadioButton fallback=null;
        foreach(RadioButton item in Find<Panel>(group).Children) {
            if((string)item.Tag=="default") fallback=item;
            if((string)item.Tag==value && item.IsEnabled) {item.IsChecked=true;return;}
        }
        fallback.IsChecked=true;
    }

    void Load(Dictionary<string,object> state) {
        revision=Convert.ToInt32(state["revision"]);
        bool stored=(bool)state["key"];
        Find<TextBlock>("Status").Text=stored ? "Key saved" : "No key saved";
        Find<System.Windows.Shapes.Ellipse>("Dot").Fill=new SolidColorBrush(stored ?
            Color.FromRgb(12,141,101):Color.FromRgb(145,161,158));
        hint.Text=stored?"Leave blank to keep your saved key":"sk-proj-…";
        forget.Visibility=stored?Visibility.Visible:Visibility.Collapsed;
        key.Clear();
        string m=(string)state["model"];
        (m=="gpt-6.3-astra"?newest:m=="gpt-6.2-astra"?astra:sol).IsChecked=true;
        UpdateSpeed();
        SelectOption("Speed",(string)state["service_tier"]);
        SelectOption("Effort",(string)state["effort"]);
        ((string)state["history"]=="all"?all:single).IsChecked=true;
        Find<TextBlock>("Problem").Visibility=Visibility.Collapsed;
    }

    internal void Apply(string action) {
        try {
            var state=Exchange(new { action=action, revision=revision,
                key=action=="save"?key.Password:"",
                model=newest.IsChecked==true?"gpt-6.3-astra":astra.IsChecked==true?"gpt-6.2-astra":"gpt-6.2-sol",
                service_tier=Selected("Speed"),effort=Selected("Effort"),
                history=all.IsChecked==true?"all":"single" });
            Load(state);
            if(action=="save")win.Close();
        } catch(Exception ex) {
            key.Clear();
            var note=Find<TextBlock>("Problem");
            note.Text=ex.Message;
            note.Visibility=Visibility.Visible;
        }
    }

    [STAThread]
    static int Main() {
        try {
            var app=new Application();
            return app.Run(new Settings().win);
        } catch(Exception e) {
            MessageBox.Show(e.Message, "API in Codex", MessageBoxButton.OK, MessageBoxImage.Warning);
            return 1;
        }
    }
}

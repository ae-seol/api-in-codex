using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;

internal sealed class Settings {
    readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    readonly string python;
    readonly List<Dictionary<string,object>> catalog=new List<Dictionary<string,object>>();
    internal readonly Window win;
    readonly PasswordBox key;
    readonly TextBlock hint, modelStatus;
    readonly ComboBox models;
    readonly Button forget, refresh;
    int revision, generation;
    bool stored, closed, populating;

    internal T Find<T>(string name) where T:class {
        return (T)win.FindName(name);
    }

    internal Settings() {
        var py=Launcher.Python();
        if(py==null) throw new Exception("Python 3.10+ required. Run Install.cmd.");
        python=Path.Combine(Path.GetDirectoryName(py),"python.exe");
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Settings.xaml")) {
            win=(Window)XamlReader.Load(stream);
        }
        win.MaxHeight=Math.Max(300,SystemParameters.WorkArea.Height-24);
        key=Find<PasswordBox>("Secret");
        hint=Find<TextBlock>("Hint");
        models=Find<ComboBox>("Models");
        modelStatus=Find<TextBlock>("ModelStatus");
        forget=Find<Button>("Forget");
        refresh=Find<Button>("Refresh");
        Find<TextBlock>("Version").Text="v"+Assembly.GetExecutingAssembly().GetName().Version.ToString(3);
        Find<Grid>("TitleBar").MouseLeftButtonDown+=(s,e)=>{
            if(!e.Handled && e.LeftButton==System.Windows.Input.MouseButtonState.Pressed) win.DragMove();
        };
        Find<Button>("CloseWindow").Click+=(s,e)=>win.Close();
        models.SelectionChanged+=(s,e)=>{if(!populating)UpdateChoices();};
        Find<RadioButton>("All").Checked+=(s,e)=>Find<TextBlock>("FullNote").Visibility=Visibility.Visible;
        Find<RadioButton>("Single").Checked+=(s,e)=>Find<TextBlock>("FullNote").Visibility=Visibility.Collapsed;
        key.PasswordChanged+=(s,e)=>{
            generation++;
            bool empty=key.SecurePassword.Length==0;
            hint.Visibility=empty?Visibility.Visible:Visibility.Hidden;
            refresh.IsEnabled=stored || !empty;
            modelStatus.Text="";
        };
        DataObject.AddPastingHandler(key,(s,e)=>{
            win.Dispatcher.BeginInvoke(new Action(()=>{
                if(!closed && key.SecurePassword.Length>=24) RefreshModels();
            }));
        });
        refresh.Click+=(s,e)=>RefreshModels();
        forget.Click+=(s,e)=>{
            if(MessageBox.Show(win,"Remove the saved key, settings and compacted history on this PC?",
                               "API in Codex",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes)
                Apply("forget");
        };
        Find<Button>("Recommend").Click+=(s,e)=>{
            SelectOption("Scope","full");
            SelectOption("Images","request");
        };
        Find<Button>("Save").Click+=(s,e)=>Apply("save");
        Find<Button>("Cancel").Click+=(s,e)=>win.Close();
        win.Closed+=(s,e)=>{closed=true;generation++;key.Clear();};
        Load(Exchange(new {action="read"}));
        win.Loaded+=(s,e)=>{if(stored)RefreshModels();};
    }

    Dictionary<string,object> Exchange(object request) {
        var json=new JavaScriptSerializer();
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
            if(!p.WaitForExit(15000)) {p.Kill();throw new Exception("Local settings timed out.");}
            if(p.ExitCode!=0 || errors.Result.Length!=0 || answer.Result.Length==0)
                throw new Exception("Cannot open settings. Check your Python runtime and installation.");
            var output=json.Deserialize<Dictionary<string,object>>(answer.Result);
            if(output.ContainsKey("error"))throw new Exception((string)output["error"]);
            return output;
        }
    }

    string Model {
        get { return (string)catalog[models.SelectedIndex]["id"]; }
    }

    void UpdateChoices() {
        if(models.SelectedIndex<0)return;
        var row=catalog[models.SelectedIndex];
        Enable("Speed",(IList)row["speeds"]);
        Enable("Effort",(IList)row["efforts"]);
        models.ToolTip=Model;
    }

    void Enable(string group,IList options) {
        string selected=Selected(group);
        foreach(RadioButton item in Find<Panel>(group).Children)
            item.IsEnabled=options.Contains(item.Tag);
        SelectOption(group,selected);
    }

    string Selected(string group) {
        foreach(RadioButton item in Find<Panel>(group).Children)
            if(item.IsChecked==true && item.IsEnabled)return (string)item.Tag;
        return "default";
    }

    void SelectOption(string group,string value) {
        RadioButton fallback=null;
        foreach(RadioButton item in Find<Panel>(group).Children) {
            if(fallback==null || (string)item.Tag=="default")fallback=item;
            if((string)item.Tag==value && item.IsEnabled) {item.IsChecked=true;return;}
        }
        fallback.IsChecked=true;
    }

    void Populate(IList rows,string selected) {
        var previous=models.SelectedIndex<0?null:catalog[models.SelectedIndex];
        populating=true;
        try {
            catalog.Clear();
            models.Items.Clear();
            int index=-1;
            foreach(Dictionary<string,object> row in rows) {
                if((string)row["id"]==selected)index=catalog.Count;
                catalog.Add(row);
                models.Items.Add(row["label"]);
            }
            // A background refresh must never silently change the selected model.
            if(index<0 && previous!=null && (string)previous["id"]==selected) {
                index=catalog.Count;
                catalog.Add(previous);
                models.Items.Add(previous["label"]);
            }
            models.SelectedIndex=Math.Max(0,index);
        } finally {populating=false;}
        UpdateChoices();
    }

    async void RefreshModels() {
        if(closed || (!stored && key.SecurePassword.Length==0))return;
        int stamp=++generation;
        refresh.IsEnabled=false;
        modelStatus.Text="Refreshing…";
        var request=new {action="models",revision=revision,key=key.Password};
        try {
            var next=await Task.Run(()=>Exchange(request));
            if(closed || stamp!=generation)return;
            Populate((IList)next["models"],Model);
            modelStatus.Text=((IList)next["listed"]).Contains(Model)?"":"Saved model not listed";
        } catch(Exception ex) {
            if(!closed && stamp==generation) {
                modelStatus.Text="Offline list";
                modelStatus.ToolTip=ex.Message;
            }
        } finally {
            if(!closed && stamp==generation) refresh.IsEnabled=true;
        }
    }

    void Load(Dictionary<string,object> state) {
        generation++;
        revision=Convert.ToInt32(state["revision"]);
        stored=(bool)state["key"];
        hint.Text=stored?"••••••••••••":"sk-proj-…";
        forget.Visibility=stored?Visibility.Visible:Visibility.Collapsed;
        key.Clear();
        refresh.IsEnabled=stored;
        modelStatus.Text="";
        Populate((IList)state["models"],(string)state["model"]);
        SelectOption("Speed",(string)state["service_tier"]);
        SelectOption("Effort",(string)state["effort"]);
        SelectOption("Scope",(string)state["history"]=="single"?"single":"full");
        SelectOption("Images",(string)state["images"]);
        Find<TextBlock>("Problem").Visibility=Visibility.Collapsed;
    }

    internal void Apply(string action) {
        generation++;
        try {
            var state=Exchange(new {action=action,revision=revision,
                key=action=="save"?key.Password:"",model=Model,
                service_tier=Selected("Speed"),effort=Selected("Effort"),
                history=Selected("Scope"),images=Selected("Images")});
            Load(state);
            if(action=="save")win.Close();
        } catch(Exception ex) {
            key.Clear();
            refresh.IsEnabled=stored;
            modelStatus.Text="";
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

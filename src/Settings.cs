using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;
using Row=System.Collections.Generic.Dictionary<string,object>;

internal sealed partial class Settings {
    readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    readonly string python;
    readonly PasswordBox secret;
    readonly ListBox chats;
    readonly DispatcherTimer timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(25)};
    internal readonly Window win;
    string project,requestedChat;
    bool ready,busy,loading,closed,editing;
    int revision,version;

    T Find<T>(string name) where T:class {return (T)win.FindName(name);}
    Button Button(string name) {return Find<Button>(name);}
    TextBlock Label(string name) {return Find<TextBlock>(name);}
    static string Text(Row row,string field){return Convert.ToString(row[field]);}
    static Brush Paint(string hex){return (Brush)new BrushConverter().ConvertFromString(hex);}

    internal Settings(bool openChats) {
        var py=Launcher.Python();
        if(py==null)throw new Exception("Python 3.11+ required. Run Install.cmd.");
        python=Path.Combine(Path.GetDirectoryName(py),"python.exe");
        using(var source=Assembly.GetExecutingAssembly().GetManifestResourceStream("Settings.xaml"))
            win=(Window)XamlReader.Load(source);
        win.MaxHeight=Math.Max(400,SystemParameters.WorkArea.Height-32);
        secret=Find<PasswordBox>("Secret");
        chats=Find<ListBox>("Chats");
        project=Environment.GetEnvironmentVariable("API_IN_CODEX_PROJECT");
        if(String.IsNullOrWhiteSpace(project)||!Directory.Exists(project))
            project=Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        SetFolder(project);
        InitializePicker();
        secret.PasswordChanged+=(s,e)=>Controls();
        Button("EditKey").Click+=(s,e)=>{editing=!editing;secret.Clear();Controls();if(editing)secret.Focus();};
        Button("KeyAction").Click+=(s,e)=>KeyAction();
        Button("Run").Click+=(s,e)=>Start(false);
        Button("Expand").Click+=(s,e)=>Toggle();
        Button("Refresh").Click+=(s,e)=>Refresh(true);
        Find<CheckBox>("Related").Click+=(s,e)=>Refresh();
        Button("Open").Click+=(s,e)=>Start(true);
        Button("Branch").Click+=(s,e)=>Start(true,true);
        chats.SelectionChanged+=(s,e)=>Controls();
        chats.MouseDoubleClick+=(s,e)=>{
            if(Button("Open").IsEnabled && ItemsControl.ContainerFromElement(chats,e.OriginalSource as DependencyObject)!=null)
                Start(true);
        };
        chats.KeyDown+=(s,e)=>{if(e.Key==Key.Enter && Button("Open").IsEnabled)Start(true);};
        timer.Tick+=(s,e)=>{if(win.IsActive && !busy && !choosing)Refresh();};
        win.Loaded+=(s,e)=>{if(openChats)Toggle();};
        win.Activated+=(s,e)=>{if(timer.IsEnabled && !choosing)Refresh();};
        win.Closed+=(s,e)=>{closed=true;timer.Stop();secret.Clear();};
        Load(Exchange(new {action="read"}));
    }

    void SetFolder(string path) {
        requestedChat=null;
        project=Path.GetFullPath(path);
        Label("Folder").Text=new DirectoryInfo(project).Name;
        Label("PathLabel").Text=project;
        Label("PathLabel").ToolTip=project;
        var related=Find<CheckBox>("Related");
        related.IsChecked=false;
        related.Content=String.Equals(project.TrimEnd('\\'),Path.GetPathRoot(project).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase)
            ?"Include drive subfolders and unassigned chats":"Include unassigned chats";
        version++;
        chats.Items.Clear();
        if(timer.IsEnabled && !choosing)Refresh();
    }

    void Controls() {
        bool entered=secret.SecurePassword.Length>0;
        Label("Hint").Visibility=entered?Visibility.Hidden:Visibility.Visible;
        Button("Run").IsEnabled=!busy && (ready||entered);
        Button("Run").Content=busy?"Working…":entered?"Save and run  ↗":"Run  ↗";
        Button("EditKey").Visibility=ready?Visibility.Visible:Visibility.Collapsed;
        Button("EditKey").Content=editing?"Cancel":"Edit";
        Button("EditKey").IsEnabled=!busy;
        Find<DockPanel>("KeyPanel").Visibility=!ready||editing?Visibility.Visible:Visibility.Collapsed;
        Button("Expand").IsEnabled=!busy;
        Button("Browse").IsEnabled=!busy && !choosingBusy;
        Button("KeyAction").Content=entered||!ready?"Save":"Remove";
        Button("KeyAction").IsEnabled=!busy && (entered||ready);
        secret.IsEnabled=!busy;
        Button("Open").IsEnabled=!busy && !loading && chats.SelectedItem!=null;
        var selected=chats.SelectedItem as ListBoxItem;
        bool api=selected!=null && Text((Row)selected.Tag,"profile")=="API";
        string source=api?"API":"Codex",target=api?"Codex":"API";
        Button("Open").ToolTip="Resume this chat in "+source+". No copy.";
        Button("Branch").IsEnabled=Button("Open").IsEnabled && (api||ready);
        Button("Branch").Content="Fork to "+target;
        Button("Branch").ToolTip="Create a separate "+target+" chat with this history.";
        if(selected!=null)Label("ListInfo").Text="Fork copies the selected history to "+target+".";
        Find<CheckBox>("Return").Visibility=selected!=null&&!api?Visibility.Visible:Visibility.Collapsed;
        Button("Refresh").IsEnabled=!busy && !loading;
        Find<CheckBox>("Related").IsEnabled=!busy && !loading;
    }

    void Load(Row state) {
        revision=Convert.ToInt32(state["revision"]);
        ready=(bool)state["ready"];
        editing=false;
        Label("KeyState").Text=ready?"Saved":"Required";
        Label("SpeedNotice").Text=Text(state,"speedNotice");
        Label("Hint").Text=ready?"••••••••••••":"sk-proj-…";
        secret.Clear();
        Controls();
    }

    static Row Execute(string python,string root,object request) {
        var json=new JavaScriptSerializer{MaxJsonLength=8000000};
        var info=new ProcessStartInfo {
            FileName=python,WorkingDirectory=root,
            Arguments="-I -B -X utf8 \""+Path.Combine(root,"api_in_codex.py")+"\" preferences",
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            UseShellExecute=false,CreateNoWindow=true,
            StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8
        };
        using(var p=Process.Start(info)) {
            var output=p.StandardOutput.ReadToEndAsync();
            p.BeginErrorReadLine();
            var bytes=Encoding.UTF8.GetBytes(json.Serialize(request));
            try { p.StandardInput.BaseStream.Write(bytes,0,bytes.Length);p.StandardInput.Close(); }
            finally {Array.Clear(bytes,0,bytes.Length);}
            if(!p.WaitForExit(180000)){p.Kill();throw new Exception("Local action timed out.");}
            if(p.ExitCode!=0 || String.IsNullOrWhiteSpace(output.Result))throw new Exception("Check the installation.");
            var reply=json.Deserialize<Row>(output.Result);
            if(reply.ContainsKey("error"))throw new Exception(Text(reply,"error"));
            return reply;
        }
    }
    Row Exchange(object request) {return Execute(python,root,request);}

    void Notice(string text,bool error=false) {
        Label("Notice").Text=text;
        Label("Notice").Foreground=Paint(error?"#111111":"#444444");
        Label("Notice").Visibility=String.IsNullOrEmpty(text)?Visibility.Collapsed:Visibility.Visible;
    }

    void KeyAction() {
        bool remove=ready && secret.SecurePassword.Length==0;
        if(remove && MessageBox.Show(win,"Remove the project key from this PC?","API in Codex",
            MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)!=MessageBoxResult.Yes)return;
        try {Save(remove);Notice(remove?"Key removed.":"Key saved.");}
        catch(Exception ex) {Notice(ex.Message,true);}
    }

    void Save(bool remove) {
        Load(Exchange(new {action=remove?"forget":"save",revision=revision,key=remove?"":secret.Password}));
    }

    async void Start(bool selected,bool branch=false) {
        if(busy || (selected && chats.SelectedItem==null))return;
        Row row=selected?(Row)((ListBoxItem)chats.SelectedItem).Tag:null;
        bool auto=branch && Text(row,"profile")=="Codex" && Find<CheckBox>("Return").IsChecked==true;
        if(branch && MessageBox.Show(win,
            "Fork to "+(Text(row,"profile")=="API"?"Codex":"API")+"? This copies the conversation and its required parent history. Earlier messages and tool results may be sent to that provider when you continue."+
            (auto?"\n\nWhen the API window closes, a new Codex branch will include your additional turns.":"")+
            "\n\nThe original stays unchanged.","Continue chat",MessageBoxButton.OKCancel,
            MessageBoxImage.Information,MessageBoxResult.Cancel)!=MessageBoxResult.OK)return;
        busy=true;Controls();Notice("");
        try {
            if(!selected && secret.SecurePassword.Length>0)Save(false);
            var request=new {action=branch?"branch":selected?"open":"run",project=project,auto=auto,
                profile=selected?Text(row,"profile"):"API",id=selected?Text(row,"id"):null};
            var result=await Task.Run(()=>Exchange(request));
            if(!closed){Notice(Text(result,"answer"));win.Close();}
        } catch(Exception ex) {if(!closed)Notice(ex.Message,true);}
        finally {busy=false;if(!closed)Controls();}
    }

    void Toggle() {
        var panel=Find<StackPanel>("ChatPanel");
        bool active=panel.Visibility==Visibility.Collapsed;
        panel.Visibility=active?Visibility.Visible:Visibility.Collapsed;
        Button("Expand").Content=active?"Chats  ⌃":"Chats  ⌄";
        if(active){timer.Start();Refresh();}else{timer.Stop();Label("Count").Text="Codex + API";}
    }

    async void Refresh(bool rescan=false) {
        if(loading || closed || choosing || !timer.IsEnabled)return;
        loading=true;Controls();
        int id=version;
        string folder=project;
        bool unassigned=Find<CheckBox>("Related").IsChecked==true;
        Label("Count").Text=rescan?"Scanning…":"Updating…";
        try {
            var result=await Task.Run(()=>Exchange(new {action="chats",project=folder,rescan=rescan,unassigned=unassigned}));
            if(closed||id!=version||!timer.IsEnabled)return;
            Display((IList)result["chats"]);
            Notice(Text(result,"notice"),true);
        } catch(Exception ex) {
            if(!closed && id==version) {Label("ListInfo").Text=ex.Message;Label("Count").Text="Unavailable";}
        } finally {
            loading=false;
            if(!closed){Controls();if(id!=version)Refresh();}
        }
    }

    void Display(IList rows) {
        var current=chats.SelectedItem as ListBoxItem;
        string selected=requestedChat??(current==null?Environment.GetEnvironmentVariable("CODEX_THREAD_ID"):Text((Row)current.Tag,"id"));
        chats.Items.Clear();
        foreach(Row row in rows) {
            bool api=Text(row,"profile")=="API";
            var layout=new DockPanel();
            var source=new Border{Background=Paint(api?"#171717":"#EEEEEE"),CornerRadius=new CornerRadius(5),
                Width=52,Padding=new Thickness(0,3,0,3),Child=new TextBlock {Text=Text(row,"profile"),
                FontWeight=FontWeights.SemiBold,FontSize=11,TextAlignment=TextAlignment.Center,
                Foreground=Paint(api?"#FFFFFF":"#333333")}};
            DockPanel.SetDock(source,Dock.Left);layout.Children.Add(source);
            var when=new TextBlock{Text=Text(row,"date"),FontSize=11,Foreground=Paint("#666666"),
                VerticalAlignment=VerticalAlignment.Center};
            DockPanel.SetDock(when,Dock.Right);layout.Children.Add(when);
            var desc=new StackPanel{VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(9,0,8,0)};
            desc.Children.Add(new TextBlock{Text=Text(row,"name"),TextTrimming=TextTrimming.CharacterEllipsis});
            var path=row.ContainsKey("folder")?Text(row,"folder"):"";
            if(row.ContainsKey("match") && Text(row,"match")!="folder")
                desc.Children.Add(new TextBlock{Text=(Text(row,"match")=="unassigned"?"Unassigned · ":"")+path,
                    Foreground=Paint("#666666"),FontSize=11,TextTrimming=TextTrimming.CharacterEllipsis});
            layout.Children.Add(desc);
            var item=new ListBoxItem{Tag=row,Content=layout,ToolTip=Text(row,"name")+"\n"+path};
            chats.Items.Add(item);
            if(Text(row,"id")==selected){chats.SelectedItem=item;requestedChat=null;}
        }
        Label("Count").Text=rows.Count+(rows.Count==1?" chat":" chats");
        if(chats.SelectedItem==null)Label("ListInfo").Text=rows.Count==0?"No conversations in this folder.":"Select a chat to resume it or continue in the other profile.";
    }

    static int Watch() {
        string root=AppDomain.CurrentDomain.BaseDirectory;
        string thread=Environment.GetEnvironmentVariable("API_IN_CODEX_WATCH");
        string project=Environment.GetEnvironmentVariable("API_IN_CODEX_PROJECT");
        int pid;
        Guid id;
        if(!Int32.TryParse(Environment.GetEnvironmentVariable("API_IN_CODEX_PID"),out pid) ||
           !Guid.TryParse(thread,out id) || !Directory.Exists(project))return 1;
        using(var single=new Mutex(false,@"Local\APIinCodexReturn-"+id.ToString("N"))) {
            if(!single.WaitOne(0))return 0;
            bool seen=false;
            int hidden=0;
            using(var proc=Process.GetProcessById(pid)) {
                if(!proc.ProcessName.Equals("ChatGPT",StringComparison.OrdinalIgnoreCase))return 1;
                while(!proc.WaitForExit(2500)){
                    proc.Refresh();
                    if(proc.MainWindowHandle!=IntPtr.Zero){seen=true;hidden=0;}
                    else if(seen && ++hidden>=4)break;
                }
            }
            string py=Launcher.Python();
            if(py==null)return 1;
            for(int i=0;i<12;i++){
                try {
                    Execute(Path.Combine(Path.GetDirectoryName(py),"python.exe"),root,
                        new {action="return",profile="API",project=project,id=thread});
                    return 0;
                } catch(Exception e) {
                    if(!e.Message.StartsWith("Wait for the chat") && !e.Message.StartsWith("The conversation is changing") &&
                       !e.Message.StartsWith("Another transfer"))break;
                    Thread.Sleep(5000);
                }
            }
            return 1;
        }
    }

    [STAThread]
    static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--watch"){
            try{return Watch();}catch(Exception){return 1;}
        }
        try {
            var app=new Application();
            var settings=new Settings(args.Length==1 && args[0]=="--chats");
            if(args.Length==1 && args[0]=="--projects")
                settings.win.Loaded+=(s,e)=>settings.ShowProjects(true);
            return app.Run(settings.win);
        } catch(Exception e) {
            MessageBox.Show(e.Message,"API in Codex",MessageBoxButton.OK,MessageBoxImage.Warning);
            return 1;
        }
    }
}

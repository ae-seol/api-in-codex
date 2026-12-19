using System;
using System.Collections;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using Row=System.Collections.Generic.Dictionary<string,object>;

internal sealed partial class Settings {
    bool choosing, choosingBusy;
    int pickerGeneration;
    IList projectRows=new ArrayList();
    ListBox projects;
    TextBox search;
    void InitializePicker() {
        InitializeRemote();
        projects=Find<ListBox>("Projects");
        search=Find<TextBox>("Search");
        Button("Browse").Click+=(s,e)=>{if(remote!=null)BackToProjects();else ShowProjects(!choosing);};
        Button("PickFolder").Click+=(s,e)=>{
            try {
                var path=FolderPicker.Show(win,project);
                if(!String.IsNullOrEmpty(path))SelectFolder(path);
            } catch(Exception) {Notice("Enter a local or WSL folder path instead.",true);}
        };
        Button("UseProject").Click+=(s,e)=>Choose();
        Button("Devices").Click+=(s,e)=>Devices(null);
        Button("CopyInstall").Click+=async(s,e)=>{
            var row=Picked();
            if(row==null || Text(row,"kind")!="Remote")return;
            try {
                Row result=await Task.Run(()=>Exchange(new {action="remote-setup-text"}));
                if(!closed){Clipboard.SetText(Text(result,"text"));Notice("Paste the setup request into a chat on that device.");}
            } catch(Exception ex){if(!closed)Notice(ex.Message,true);}
        };
        Button("CopyProject").Click+=(s,e)=>{
            var row=Picked();
            if(row==null || Text(row,"kind")!="Remote")return;
            try {
                Clipboard.SetText(Text(row,"name"));
                Notice("Name copied. Use Ctrl+Alt+Shift+O in Codex to search for it.");
            } catch(System.Runtime.InteropServices.COMException){Notice("Clipboard is busy.",true);}
        };
        projects.SelectionChanged+=(s,e)=>ProjectControls();
        projects.MouseDoubleClick+=(s,e)=>{
            if(ItemsControl.ContainerFromElement(projects,e.OriginalSource as DependencyObject)!=null)Choose();
        };
        search.TextChanged+=(s,e)=>FilterProjects();
        win.PreviewKeyDown+=(s,e)=>{
            if(!choosing || choosingBusy)return;
            if(remote!=null){
                if(e.Key==Key.Escape){BackToProjects();e.Handled=true;}
                return;
            }
            if(e.Key==Key.Escape){ShowProjects(false);e.Handled=true;}
            else if(e.Key==Key.Enter && (projects.IsKeyboardFocusWithin||search.IsKeyboardFocused)){
                Choose();e.Handled=true;
            } else if(e.Key==Key.Down && search.IsKeyboardFocused && projects.Items.Count>0) {
                projects.SelectedIndex=0;projects.Focus();((ListBoxItem)projects.Items[0]).Focus();e.Handled=true;
            }
        };
    }

    async void ShowProjects(bool open) {
        int generation=++pickerGeneration;
        choosing=open;Notice("");
        Find<StackPanel>("ProjectPicker").Visibility=open?Visibility.Visible:Visibility.Collapsed;
        Find<StackPanel>("MainPanel").Visibility=open?Visibility.Collapsed:Visibility.Visible;
        Button("Browse").Content=open?"Cancel":"Change";
        if(!open) {
            if(timer.IsEnabled)Refresh();
            return;
        }
        search.Clear();search.Focus();
        FilterProjects();
        Label("PickerInfo").Text="Loading projects…";
        try {
            Row data=await Task.Run(()=>Exchange(new {action="projects"}));
            if(closed || generation!=pickerGeneration)return;
            projectRows=(IList)data["projects"];
            FilterProjects();
        } catch(Exception ex) {
            if(!closed && generation==pickerGeneration)Notice(ex.Message,true);
        }
    }

    static bool TypedPath(string text) {
        return (text.Length>=3 && Char.IsLetter(text[0]) && text[1]==':' && (text[2]=='\\'||text[2]=='/'))
            || text.StartsWith(@"\\wsl$\",StringComparison.OrdinalIgnoreCase)
            || text.StartsWith(@"\\wsl.localhost\",StringComparison.OrdinalIgnoreCase);
    }

    void FilterProjects() {
        string term=search.Text.Trim();
        Label("SearchHint").Visibility=term.Length==0?Visibility.Visible:Visibility.Collapsed;
        projects.Items.Clear();
        int current=-1;
        foreach(Row row in projectRows){
            var kind=Text(row,"kind");
            var name=Text(row,"name");
            var path=Text(row,"path");
            if((name+" "+kind+" "+path).IndexOf(term,StringComparison.OrdinalIgnoreCase)<0)continue;
            bool selected=kind!="Remote" && String.Equals(path.TrimEnd('\\'),project.TrimEnd('\\'),StringComparison.OrdinalIgnoreCase);
            var line=new DockPanel();
            var tag=new Border{Width=62,Padding=new Thickness(1,3,1,3),Margin=new Thickness(0,0,10,0),
                VerticalAlignment=VerticalAlignment.Center,CornerRadius=new CornerRadius(5),
                Background=Paint(kind=="Remote"?"#191919":"#EAEAEA"),
                Child=new TextBlock {Text=kind,FontWeight=FontWeights.SemiBold,FontSize=11,
                    Foreground=Paint(kind=="Remote"?"#FFFFFF":"#333333"),TextAlignment=TextAlignment.Center}};
            DockPanel.SetDock(tag,Dock.Left);line.Children.Add(tag);
            var desc=new StackPanel{VerticalAlignment=VerticalAlignment.Center};
            desc.Children.Add(new TextBlock{Text=name,FontWeight=FontWeights.SemiBold,TextTrimming=TextTrimming.CharacterEllipsis});
            string detail=kind=="Remote" && row.ContainsKey("device")?"Device "+Text(row,"device")+"  ·  "+path:path;
            desc.Children.Add(new TextBlock{Text=detail,Foreground=Paint("#646464"),FontSize=12,TextTrimming=TextTrimming.CharacterEllipsis});
            line.Children.Add(desc);
            var item=new ListBoxItem{Content=line,Tag=row,ToolTip=path};
            if(selected)current=projects.Items.Count;
            projects.Items.Add(item);
        }
        if(projects.Items.Count>0 && (!TypedPath(term) ||
            (projects.Items.Count==1 && Text((Row)((ListBoxItem)projects.Items[0]).Tag,"kind")=="Remote" &&
            String.Equals(Text((Row)((ListBoxItem)projects.Items[0]).Tag,"path"),term,StringComparison.OrdinalIgnoreCase)))) {
            projects.SelectedIndex=term.Length==0 && current>=0?current:0;
            projects.ScrollIntoView(projects.SelectedItem);
        }
        ProjectControls();
    }

    Row Picked() {
        var item=projects.SelectedItem as ListBoxItem;
        return item==null?null:(Row)item.Tag;
    }

    void ProjectControls() {
        var row=Picked();
        bool typed=TypedPath(search.Text.Trim());
        bool linked=search.Text.Trim().StartsWith("codex://threads/",StringComparison.Ordinal);
        bool remote=row!=null && Text(row,"kind")=="Remote";
        Button("UseProject").Content=linked?"Find chat":remote?"View chats":typed?"Use folder":"Use project";
        Button("UseProject").IsEnabled=!choosingBusy && (linked||typed||row!=null);
        Button("Devices").Visibility=remote?Visibility.Collapsed:Visibility.Visible;
        Button("PickFolder").Visibility=remote?Visibility.Collapsed:Visibility.Visible;
        Button("CopyInstall").Visibility=remote?Visibility.Visible:Visibility.Collapsed;
        Button("CopyProject").Visibility=remote?Visibility.Visible:Visibility.Collapsed;
        projects.IsEnabled=search.IsEnabled=Button("Devices").IsEnabled=Button("CopyInstall").IsEnabled=Button("CopyProject").IsEnabled=Button("PickFolder").IsEnabled=!choosingBusy;
        Label("PickerInfo").Text=choosingBusy?"Opening…":linked?"Press Enter to select this conversation.":remote?
            "View chats to open a conversation on this paired device.":
            typed?"Press Enter to select this folder.":projects.Items.Count==0?
            "No matches. Browse or enter a folder path.":"Select a project or browse a Windows or WSL folder.";
    }

    void Choose() {
        if(choosingBusy || !Button("UseProject").IsEnabled)return;
        if(search.Text.Trim().StartsWith("codex://threads/",StringComparison.Ordinal)){
            FindLinkedChat(search.Text.Trim());return;
        }
        var row=Picked();
        if(row!=null && Text(row,"kind")=="Remote"){ShowRemote(row);return;}
        string path=row!=null?Text(row,"path"):search.Text.Trim();
        if(row!=null && Text(row,"kind")=="WSL" && path.TrimEnd('\\').Split('\\').Length==4) {
            try {path=FolderPicker.Show(win,path);}
            catch(Exception) {Notice("Open WSL and enter its project path.",true);return;}
        }
        if(!String.IsNullOrEmpty(path))SelectFolder(path);
    }

    async void FindLinkedChat(string link) {
        choosingBusy=true;ProjectControls();Controls();Notice("");
        Row data=null;
        try {data=await Task.Run(()=>Exchange(new {action="resolve-link",link=link}));}
        catch(Exception ex) {if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed){ProjectControls();Controls();}}
        if(closed || data==null)return;
        search.Clear();
        if(Text(data,"kind")=="remote"){
            ShowRemote((Row)data["project"],Text(data,"id"));
            return;
        }
        SetFolder(Text(data,"path"));
        requestedChat=Text(data,"id");
        ShowProjects(false);
        if(!timer.IsEnabled)Toggle();
    }

    async void SelectFolder(string path) {
        choosingBusy=true;ProjectControls();Controls();
        try {
            var result=await Task.Run(()=>Exchange(new {action="folder",project=path}));
            if(!closed){SetFolder(Text(result,"path"));ShowProjects(false);}
        } catch(Exception ex) {if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed){ProjectControls();Controls();}}
    }

    async void Devices(string reference) {
        if(choosingBusy)return;
        choosingBusy=true;ProjectControls();Controls();
        try {
            Row r=await Task.Run(()=>Exchange(new {action="devices",@ref=reference}));
            if(!closed)Notice(Text(r,"answer"));
        } catch(Exception ex) {if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed){ProjectControls();Controls();}}
    }
}

using System;
using System.Collections;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using Row=System.Collections.Generic.Dictionary<string,object>;

internal sealed partial class Settings {
    Row remote;
    ListBox remoteChats;
    TextBox remoteLink;

    void InitializeRemote() {
        remoteChats=Find<ListBox>("RemoteChats");
        remoteLink=Find<TextBox>("RemoteLink");
        Button("RemoteOpen").Click+=(s,e)=>RemoteAction("open");
        Button("RemoteRun").Click+=(s,e)=>RemoteAction("run");
        Button("RemoteSetup").Click+=(s,e)=>RemoteAction("setup");
        Button("RemoteNew").Click+=(s,e)=>RemoteAction("new");
        Button("RemoteRefresh").Click+=(s,e)=>RefreshRemote();
        remoteLink.TextChanged+=(s,e)=>RemoteControls();
        remoteChats.SelectionChanged+=(s,e)=>RemoteControls();
        remoteChats.MouseDoubleClick+=(s,e)=>{
            if(ItemsControl.ContainerFromElement(remoteChats,e.OriginalSource as DependencyObject)!=null)
                RemoteAction("open");
        };
        KeyEventHandler enter=(s,e)=>{if(e.Key==Key.Enter){RemoteAction("open");e.Handled=true;}};
        remoteLink.KeyDown+=enter;
        remoteChats.KeyDown+=enter;
    }

    void ShowRemote(Row row) {
        remote=row;
        secret.Clear();
        remoteChats.Items.Clear();
        remoteLink.Clear();
        Button("Browse").Content="Back";
        Label("Subtitle").Text="Remote  ·  Connected desktop";
        Label("Folder").Text=Text(row,"name");
        Label("PathLabel").Text=Text(row,"path");
        Label("PathLabel").ToolTip=Text(row,"path");
        Find<StackPanel>("ProjectPicker").Visibility=Visibility.Collapsed;
        Find<StackPanel>("RemotePanel").Visibility=Visibility.Visible;
        RefreshRemote();
    }

    void BackToProjects() {
        if(choosingBusy)return;
        remote=null;
        remoteChats.Items.Clear();remoteLink.Clear();Notice("");
        Label("Folder").Text=new DirectoryInfo(project).Name;
        Label("PathLabel").Text=project;
        Label("PathLabel").ToolTip=project;
        Label("Subtitle").Text="Separate desktop profile  ·  Project API billing";
        Button("Browse").Content="Cancel";
        Find<StackPanel>("RemotePanel").Visibility=Visibility.Collapsed;
        Find<StackPanel>("ProjectPicker").Visibility=Visibility.Visible;
        projects.Focus();
    }

    string SelectedRemoteId() {
        var selected=remoteChats.SelectedItem as ListBoxItem;
        return selected==null?null:Text((Row)selected.Tag,"id");
    }

    void RemoteControls() {
        if(remote==null)return;
        bool link=remoteLink.Text.Trim().Length>0;
        bool selected=remoteChats.SelectedItem!=null;
        Label("LinkHint").Visibility=link?Visibility.Hidden:Visibility.Visible;
        remoteChats.IsEnabled=!choosingBusy && !link;
        remoteLink.IsEnabled=Button("RemoteRefresh").IsEnabled=Button("Browse").IsEnabled=
            Find<CheckBox>("SeparateRemote").IsEnabled=!choosingBusy;
        Button("RemoteOpen").IsEnabled=!choosingBusy && (selected||link);
        Button("RemoteRun").IsEnabled=Button("RemoteNew").IsEnabled=Button("RemoteSetup").IsEnabled=
            !choosingBusy && selected && !link;
        Button("RemoteOpen").Content=link?"Open link  ↗":"Open chat  ↗";
        Label("RemoteInfo").Text=link?"Opens the ID on this device. Confirm the folder in Codex.":
            !selected?"Select a chat or paste a link. For a first chat, open the project in Codex.":
            "Run, New chat and Set up server prepare a draft. Review it and press Send. Run uses the server key for that request.";
    }

    void DisplayRemote(IList rows,string id) {
        foreach(Row chat in rows) {
            var line=new DockPanel();
            var date=new TextBlock {Text=Text(chat,"date"),FontSize=11,Foreground=Paint("#666666"),
                Margin=new Thickness(8,0,0,0),VerticalAlignment=VerticalAlignment.Center};
            DockPanel.SetDock(date,Dock.Right);
            line.Children.Add(date);
            line.Children.Add(new TextBlock {Text=Text(chat,"name"),TextTrimming=TextTrimming.CharacterEllipsis});
            var item=new ListBoxItem {Content=line,Tag=chat,ToolTip=Text(chat,"name")};
            remoteChats.Items.Add(item);
            if(Text(chat,"id")==id)remoteChats.SelectedItem=item;
        }
        int count=remoteChats.Items.Count;
        Label("RemoteCount").Text=count+(count==1?" chat":" chats")+"  ·  On this PC";
        if(count==1)remoteChats.SelectedIndex=0;
        if(remoteChats.SelectedItem!=null)remoteChats.ScrollIntoView(remoteChats.SelectedItem);
    }

    async void RefreshRemote() {
        if(choosingBusy || remote==null)return;
        string id=SelectedRemoteId(),reference=Text(remote,"ref");
        choosingBusy=true;RemoteControls();Notice("");
        remoteChats.Items.Clear();
        Label("RemoteCount").Text="Updating…";
        try {
            Row data=await Task.Run(()=>Exchange(new {action="remote-chats",@ref=reference}));
            if(closed)return;
            DisplayRemote((IList)data["chats"],id);
        } catch(Exception ex) {
            if(!closed){Label("RemoteCount").Text="Unavailable";Notice(ex.Message,true);}
        } finally {choosingBusy=false;if(!closed)RemoteControls();}
    }

    async void RemoteAction(string intent) {
        if(choosingBusy || remote==null)return;
        string id=SelectedRemoteId(),link=remoteLink.Text.Trim();
        if(id==null && link.Length==0 || intent!="open" && link.Length>0)return;
        var request=new {action="remote-open",@ref=Text(remote,"ref"),id=id,intent=intent,link=link,
            separate=Find<CheckBox>("SeparateRemote").IsChecked==true};
        choosingBusy=true;RemoteControls();Notice("Opening…");
        try {
            Row result=await Task.Run(()=>Exchange(request));
            if(!closed){Notice(Text(result,"answer"));win.Close();}
        } catch(Exception ex){if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed)RemoteControls();}
    }
}

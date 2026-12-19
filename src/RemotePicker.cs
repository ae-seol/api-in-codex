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
    TextBox deviceReply;
    bool sharing;

    void InitializeRemote() {
        remoteChats=Find<ListBox>("RemoteChats");
        remoteLink=Find<TextBox>("RemoteLink");
        deviceReply=Find<TextBox>("DeviceReply");
        DataObject.AddPastingHandler(deviceReply,(s,e)=>{
            string text=e.SourceDataObject.GetData(DataFormats.UnicodeText) as string;
            e.CancelCommand();
            if(text==null || text.Length>4096 || text.Contains("sk-")){Notice("Paste only a public AIC1R_ reply.",true);return;}
            var codes=System.Text.RegularExpressions.Regex.Matches(text,@"(?<![a-zA-Z0-9_-])AIC1R_[a-zA-Z0-9_-]{160}(?![a-zA-Z0-9_-])");
            if(codes.Count!=1){Notice("Paste a single complete public reply.",true);return;}
            deviceReply.Text=codes[0].Value;Notice("");
        });
        deviceReply.TextChanged+=(s,e)=>RemoteControls();
        Button("ShareKey").Click+=(s,e)=>ShowTransfer(!sharing);
        Button("RequestCode").Click+=(s,e)=>RemoteAction("offer");
        Button("ApproveKey").Click+=(s,e)=>RemoteAction("approve");
        Button("RemoteOpen").Click+=(s,e)=>RemoteAction("open");
        Button("RemoteRun").Click+=(s,e)=>RemoteAction("run");
        Button("RemoteSetup").Click+=(s,e)=>RemoteAction("setup");
        Button("RemoteNew").Click+=(s,e)=>RemoteAction("new");
        Button("RemoteRefresh").Click+=(s,e)=>RefreshRemote(null);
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

    void ShowRemote(Row row,string desired=null) {
        remote=row;
        ShowTransfer(false);
        secret.Clear();
        remoteChats.Items.Clear();
        remoteLink.Clear();
        Button("Browse").Content="Back";
        Label("Subtitle").Text="Remote  ·  Paired device";
        Label("Folder").Text=Text(row,"name");
        Label("PathLabel").Text=Text(row,"path");
        Label("PathLabel").ToolTip=Text(row,"path");
        Find<StackPanel>("ProjectPicker").Visibility=Visibility.Collapsed;
        Find<StackPanel>("RemotePanel").Visibility=Visibility.Visible;
        RefreshRemote(desired);
    }

    void BackToProjects() {
        if(choosingBusy)return;
        ShowTransfer(false);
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

    void ShowTransfer(bool show) {
        sharing=show;
        deviceReply.Clear();
        Find<CheckBox>("VerifyCopy").IsChecked=Find<CheckBox>("StartCopy").IsChecked=false;
        Find<StackPanel>("Transfer").Visibility=show?Visibility.Visible:Visibility.Collapsed;
        Button("ShareKey").Content=show?"Cancel":"Share key";
        if(show) {
            Label("TransferDevice").Text="Device "+Text(remote,"device");
            Button("RequestCode").BringIntoView();
        }
        RemoteControls();
    }

    void RemoteControls() {
        if(remote==null)return;
        bool link=remoteLink.Text.Trim().Length>0;
        bool selected=remoteChats.SelectedItem!=null;
        Label("LinkHint").Visibility=link?Visibility.Hidden:Visibility.Visible;
        remoteChats.IsEnabled=!choosingBusy && !link && !sharing;
        remoteLink.IsEnabled=Button("RemoteRefresh").IsEnabled=!choosingBusy && !sharing;
        Button("Browse").IsEnabled=Find<CheckBox>("SeparateRemote").IsEnabled=!choosingBusy;
        Button("RemoteOpen").IsEnabled=!choosingBusy && !sharing && (selected||link);
        bool pairedLink=link && remoteLink.Text.Trim().StartsWith("codex://threads/",StringComparison.Ordinal)
            && remoteLink.Text.Contains("?hostId=");
        Button("RemoteRun").IsEnabled=!choosingBusy && !sharing && ((selected && !link) || pairedLink);
        Button("RemoteNew").IsEnabled=Button("RemoteSetup").IsEnabled=!choosingBusy && !sharing && selected && !link;
        Button("ShareKey").IsEnabled=!choosingBusy && (sharing || (ready && selected && !link));
        Button("ShareKey").ToolTip=ready?"Copy to this paired computer":"Save a project key on this PC first.";
        deviceReply.IsEnabled=Button("RequestCode").IsEnabled=Find<CheckBox>("VerifyCopy").IsEnabled=
            Find<CheckBox>("StartCopy").IsEnabled=!choosingBusy && sharing;
        Label("ReplyHint").Visibility=deviceReply.Text.Length==0?Visibility.Visible:Visibility.Hidden;
        Button("ApproveKey").IsEnabled=!choosingBusy && sharing &&
            System.Text.RegularExpressions.Regex.IsMatch(deviceReply.Text.Trim(),@"^AIC1R_[a-zA-Z0-9_-]{160}$");
        Button("RemoteOpen").Content=link?"Open link  ↗":"Open chat  ↗";
        Label("RemoteInfo").Text=link?"Confirm the folder in Codex. A full link from this device also supports a Run draft.":
            !selected?"Select a chat or paste a link. For a first chat, open the project in Codex.":
            "Add your first task to the Run draft and send it. Codex relays text to the server API. Type API off to stop.";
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
        Label("RemoteCount").Text=count+(count==1?" chat":" chats")+"  ·  Cached here";
        if(count==1)remoteChats.SelectedIndex=0;
        if(remoteChats.SelectedItem!=null)remoteChats.ScrollIntoView(remoteChats.SelectedItem);
    }

    async void RefreshRemote(string desired) {
        if(choosingBusy || remote==null)return;
        string id=desired??SelectedRemoteId(),reference=Text(remote,"ref");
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
        if(id==null && link.Length==0 || intent!="open" && intent!="run" && link.Length>0)return;
        var request=new {action="remote-open",@ref=Text(remote,"ref"),id=id,intent=intent,link=link,
            reply=intent=="approve"?deviceReply.Text.Trim():null,check=Find<CheckBox>("VerifyCopy").IsChecked==true,
            activate=Find<CheckBox>("StartCopy").IsChecked==true,
            separate=Find<CheckBox>("SeparateRemote").IsChecked==true};
        choosingBusy=true;RemoteControls();Notice("Opening…");
        try {
            Row result=await Task.Run(()=>Exchange(request));
            if(!closed){
                Notice(Text(result,"answer"));
                if(intent=="offer")deviceReply.Clear();
                else win.Close();
            }
        } catch(Exception ex){if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed)RemoteControls();}
    }
}

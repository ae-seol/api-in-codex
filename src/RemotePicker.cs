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
    ComboBox remoteChats, invitations;
    TextBox remoteLink,deviceReply;
    bool sharing,checking;
    string waitingChat,verifiedFingerprint;
    int setupGeneration;
    readonly System.Windows.Threading.DispatcherTimer waitForDevice=
        new System.Windows.Threading.DispatcherTimer {Interval=TimeSpan.FromSeconds(5)};
    DateTime waitUntil;

    void InitializeRemote() {
        remoteChats=Find<ComboBox>("RemoteChats");
        invitations=Find<ComboBox>("Invitations");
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
        deviceReply.TextChanged+=(s,e)=>{
            verifiedFingerprint=null;
            if(deviceReply.Text.Length>0)waitForDevice.Stop();
            RemoteControls();
        };
        Button("DeviceSetup").Click+=(s,e)=>ShowTransfer(!sharing);
        Button("RequestCode").Click+=(s,e)=>RemoteAction("prepare");
        Button("ApproveKey").Click+=(s,e)=>RemoteAction("approve");
        Button("RemoteOpen").Click+=(s,e)=>RemoteAction("open");
        Button("RemoteRun").Click+=(s,e)=>RemoteAction(Linked()?"linked":Existing()?"run":"new");
        Button("RemoteSetup").Click+=(s,e)=>RemoteAction("setup");
        Button("InstallTools").Click+=(s,e)=>RemoteAction("setup");
        Button("RemoteRefresh").Click+=(s,e)=>RefreshRemote(null);
        Button("PrepareDevice").Click+=(s,e)=>RemoteAction(invitations.Items.Count>0?"register":
            verifiedFingerprint!=null?"approve":"offer");
        Button("CheckDevice").Click+=(s,e)=>CheckDevice();
        Find<RadioButton>("Fresh").Checked+=(s,e)=>{remoteLink.Clear();RemoteControls();};
        Find<RadioButton>("Linked").Checked+=(s,e)=>{remoteLink.Clear();RemoteControls();};
        Find<RadioButton>("Existing").Checked+=(s,e)=>RemoteControls();
        Find<RadioButton>("Fast").Checked+=(s,e)=>RemoteControls();
        Find<RadioButton>("Standard").Checked+=(s,e)=>RemoteControls();
        invitations.SelectionChanged+=(s,e)=>RemoteControls();
        remoteLink.TextChanged+=(s,e)=>RemoteControls();
        remoteChats.SelectionChanged+=(s,e)=>RemoteControls();
        waitForDevice.Tick+=(s,e)=>{
            if(closed || !sharing || DateTime.UtcNow>waitUntil){
                waitForDevice.Stop();
                if(!closed)RemoteControls();
                return;
            }
            CheckDevice();
        };
        win.Closed+=(s,e)=>waitForDevice.Stop();
    }

    bool Existing() {return Find<RadioButton>("Existing").IsChecked==true;}
    bool Linked() {return Find<RadioButton>("Linked").IsChecked==true;}

    void ShowRemote(Row row,string desired=null) {
        remote=row;
        ShowTransfer(false);
        secret.Clear();
        remoteChats.Items.Clear();
        remoteLink.Clear();
        Find<RadioButton>(desired!=null?"Existing":ready?"Linked":"Fresh").IsChecked=true;
        Find<CheckBox>("AutoRead").IsChecked=true;
        Find<RadioButton>("Standard").IsChecked=true;
        Button("Browse").Content="Change";
        Label("Folder").Text=Text(row,"name");
        Label("PathLabel").Text="Device "+Text(row,"device")+"  ·  "+Text(row,"path");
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
        Label("Subtitle").Text="New chat  ·  Project API";
        Button("Browse").Content="Cancel";
        Find<StackPanel>("RemotePanel").Visibility=Visibility.Collapsed;
        Find<StackPanel>("ProjectPicker").Visibility=Visibility.Visible;
        projects.Focus();
    }

    string SelectedRemoteId() {
        var selected=remoteChats.SelectedItem as ComboBoxItem;
        return selected==null?null:Text((Row)selected.Tag,"id");
    }

    void ShowTransfer(bool show) {
        sharing=show;
        waitForDevice.Stop();
        setupGeneration++;
        waitingChat=verifiedFingerprint=null;
        invitations.Items.Clear();
        deviceReply.Clear();
        Find<Expander>("Manual").IsExpanded=false;
        Find<CheckBox>("VerifyCopy").IsChecked=Find<CheckBox>("StartCopy").IsChecked=false;
        Find<StackPanel>("SetupPanel").Visibility=show?Visibility.Visible:Visibility.Collapsed;
        Find<DockPanel>("RemoteActions").Visibility=show?Visibility.Collapsed:Visibility.Visible;
        Find<DockPanel>("RemoteSpeed").Visibility=show?Visibility.Collapsed:Visibility.Visible;
        Button("DeviceSetup").Content=show?"Close setup  ⌃":"Device setup  ⌄";
        Notice("");RemoteControls();
        if(show)CheckDevice();
    }

    async void CheckDevice() {
        if(choosingBusy || checking || remote==null || !sharing || closed)return;
        Row selected=remote;
        string reference=Text(selected,"ref");
        int generation=setupGeneration;
        string waiting=waitingChat,previous=deviceReply.Text;
        checking=true;RemoteControls();
        try {
            Row result=await Task.Run(()=>Exchange(new {action="device-setup",@ref=reference,waiting=waiting}));
            if(closed || !sharing || remote!=selected || generation!=setupGeneration || previous!=deviceReply.Text)return;
            if(waiting!=null && waiting==SelectedRemoteId() && result.ContainsKey("reply")){
                deviceReply.Text=Text(result,"reply");
                verifiedFingerprint=Text(result,"fingerprint");
                waitForDevice.Stop();
                Notice("");
            }
            invitations.Items.Clear();
            foreach(Row item in (IList)result["invitations"]) {
                invitations.Items.Add(new ComboBoxItem{Tag=item,Content="Fingerprint   "+Text(item,"fingerprint")});
            }
            if(invitations.Items.Count==1)invitations.SelectedIndex=0;
            if(invitations.Items.Count>0){waitForDevice.Stop();Notice("");}
        } catch(Exception ex) {
            if(!closed && sharing && selected==remote && generation==setupGeneration){
                waitForDevice.Stop();invitations.Items.Clear();Notice(ex.Message,true);
            }
        } finally {checking=false;if(!closed)RemoteControls();}
    }

    void RemoteControls() {
        if(remote==null)return;
        bool existing=Existing(),linked=Linked(),link=existing && remoteLink.Text.Trim().Length>0;
        bool selected=remoteChats.SelectedItem!=null;
        bool available=!choosingBusy && !sharing;
        Label("LinkHint").Visibility=link?Visibility.Hidden:Visibility.Visible;
        Find<Border>("PasteLink").Visibility=existing && !sharing?Visibility.Visible:Visibility.Collapsed;
        Label("Subtitle").Text=linked?"Local API  ·  Remote tools":"Remote  ·  Text relay";
        Label("RemoteLabel").Text=linked?"Send tools via":existing?"Chat":"Send request via";
        Find<RadioButton>("Linked").IsEnabled=available && ready;
        Find<CheckBox>("AutoRead").Visibility=linked && !sharing?Visibility.Visible:Visibility.Collapsed;
        Find<CheckBox>("AutoRead").IsEnabled=available;
        Find<DockPanel>("RemoteSpeed").Visibility=!linked && !sharing?Visibility.Visible:Visibility.Collapsed;
        remoteChats.IsEnabled=available && !link;
        remoteLink.IsEnabled=Button("RemoteRefresh").IsEnabled=available;
        Button("Browse").IsEnabled=!choosingBusy;
        Find<RadioButton>("Fresh").IsEnabled=Find<RadioButton>("Existing").IsEnabled=available;
        Find<RadioButton>("Fast").IsEnabled=Find<RadioButton>("Standard").IsEnabled=available;
        Label("RateHint").Text=Find<RadioButton>("Fast").IsChecked==true?"Higher API rate":"Fast costs more";
        Button("RemoteOpen").Visibility=existing?Visibility.Visible:Visibility.Collapsed;
        Button("RemoteOpen").IsEnabled=available && (selected||link);
        bool pairedLink=link && remoteLink.Text.Trim().StartsWith("codex://threads/",StringComparison.Ordinal)
            && remoteLink.Text.Contains("?hostId=");
        Button("RemoteRun").IsEnabled=available && ((selected && !link) || pairedLink);
        Button("RemoteRun").Content=existing?"Run here  ↗":"Run  ↗";
        Button("RemoteSetup").IsEnabled=!choosingBusy && !checking && sharing && selected && !link;
        Button("InstallTools").Visibility=linked && !sharing?Visibility.Visible:Visibility.Collapsed;
        Button("InstallTools").IsEnabled=linked && available && selected;
        Button("DeviceSetup").Visibility=linked?Visibility.Collapsed:Visibility.Visible;
        Button("DeviceSetup").IsEnabled=!choosingBusy && !link;
        bool manual=!choosingBusy && !checking && sharing && ready && selected && !link;
        deviceReply.IsEnabled=Button("RequestCode").IsEnabled=Find<CheckBox>("VerifyCopy").IsEnabled=
            Find<CheckBox>("StartCopy").IsEnabled=manual;
        Label("ReplyHint").Visibility=deviceReply.Text.Length==0?Visibility.Visible:Visibility.Hidden;
        Button("ApproveKey").IsEnabled=manual &&
            System.Text.RegularExpressions.Regex.IsMatch(deviceReply.Text.Trim(),@"^AIC1R_[a-zA-Z0-9_-]{160}$");
        Label("RemoteInfo").Text=sharing?"Confirm that this is your device.":
            link?"Open resumes this chat. Run here needs a full link from this device.":
            !selected?"Start a chat in this project in Codex, then refresh. You can also paste a link under Existing chat.":
            linked?"Chat on this PC. Tool requests and results appear in this remote chat. Review commands there before Send.":
            existing?"Run here prepares an API draft. Add a task and send it. Open resumes the chat as it is.":
            "Send the draft here, then follow the link to your new API chat.";
        bool pending=invitations.Items.Count>0,matched=verifiedFingerprint!=null && waitingChat==SelectedRemoteId();
        bool waiting=waitForDevice.IsEnabled;
        invitations.Visibility=pending?Visibility.Visible:Visibility.Collapsed;
        invitations.IsEnabled=Button("CheckDevice").IsEnabled=!checking && !choosingBusy;
        Button("PrepareDevice").IsEnabled=ready && !checking && !choosingBusy && !waiting &&
            (pending?invitations.SelectedItem!=null:selected);
        Button("PrepareDevice").Content=pending||matched?"Review device  ↗":waiting?"Waiting…":"Prepare device  ↗";
        Label("SetupText").Text=!ready?"Save a key in local Settings before sharing it.":
            matched?"Fingerprint   "+verifiedFingerprint+"\nCompare it on the receiving device before approval.":
            pending?"Compare all four groups with the receiving computer. Approve once, then send the encrypted draft in the setup chat.":
            waiting?(waitingChat==null?"Send the setup request. Waiting for an invitation…":
                "Send the draft and leave the reply visible. Checking this Remote window for the matching public code…"):
            checking?"Checking this device…":
            waitingChat!=null?"No automatic match. Refresh or paste the public reply under Other options.":
            "No invitation yet. Prepare device opens a setup draft here and checks the separate Remote window for its public reply for up to 4 minutes.";
    }

    void DisplayRemote(IList rows,string id) {
        foreach(Row chat in rows) {
            string title=Text(chat,"name");
            var item=new ComboBoxItem{Content=new TextBlock{Text=title,MaxWidth=365,TextTrimming=TextTrimming.CharacterEllipsis},
                                      Tag=chat,ToolTip=title+"\n"+Text(chat,"date")};
            remoteChats.Items.Add(item);
            if(Text(chat,"id")==id)remoteChats.SelectedItem=item;
        }
        if(remoteChats.Items.Count>0 && id==null)remoteChats.SelectedIndex=0;
        if(id!=null && remoteChats.SelectedItem==null)Notice("This chat is no longer indexed. Paste the link or select another chat.",true);
    }

    async void RefreshRemote(string desired) {
        if(choosingBusy || remote==null)return;
        string id=desired??SelectedRemoteId(),reference=Text(remote,"ref");
        choosingBusy=true;RemoteControls();Notice("Loading chats…");
        remoteChats.Items.Clear();
        try {
            Row data=await Task.Run(()=>Exchange(new {action="remote-chats",@ref=reference}));
            if(closed)return;
            Notice("");DisplayRemote((IList)data["chats"],id);
        } catch(Exception ex) {
            if(!closed)Notice(ex.Message,true);
        } finally {choosingBusy=false;if(!closed)RemoteControls();}
    }

    async void RemoteAction(string intent) {
        if(choosingBusy || remote==null)return;
        string id=SelectedRemoteId(),link=remoteLink.Text.Trim();
        var device=invitations.SelectedItem as ComboBoxItem;
        if(intent=="register"){
            if(device==null || checking || !sharing)return;
            id=null;link="";
        } else if(id==null && link.Length==0 || intent!="open" && intent!="run" && link.Length>0)return;
        object request=new {action="remote-open",@ref=Text(remote,"ref"),id=id,intent=intent,link=link,
            speed=intent=="run"||intent=="new"?(Find<RadioButton>("Fast").IsChecked==true?"fast":"standard"):null,
            invitation=intent=="register"?Text((Row)device.Tag,"ref"):null,
            reply=intent=="approve"?deviceReply.Text.Trim():null,check=Find<CheckBox>("VerifyCopy").IsChecked==true,
            activate=Find<CheckBox>("StartCopy").IsChecked==true,separate=true};
        if(intent=="linked"){
            if(!Linked() || !ready || sharing || link.Length>0 || id==null)return;
            request=new {action="linked-project",@ref=Text(remote,"ref"),id=id,automatic=Find<CheckBox>("AutoRead").IsChecked==true};
        }
        choosingBusy=true;RemoteControls();Notice("Opening…");
        try {
            Row result=await Task.Run(()=>Exchange(request));
            if(!closed){
                Notice(Text(result,"answer"));
                if(intent=="offer" || intent=="prepare"){
                    setupGeneration++;
                    waitingChat=intent=="offer"?id:null;
                    verifiedFingerprint=null;
                    deviceReply.Clear();
                    invitations.Items.Clear();
                    Find<Expander>("Manual").IsExpanded=false;
                    waitUntil=DateTime.UtcNow.AddMinutes(4);waitForDevice.Start();
                } else win.Close();
            }
        } catch(Exception ex){if(!closed)Notice(ex.Message,true);}
        finally {choosingBusy=false;if(!closed)RemoteControls();}
    }
}

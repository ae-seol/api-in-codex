// Build against the plugin's WPF sources. All Python calls are answered by the fixture.
using System;
using System.IO;
using System.Diagnostics;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

internal sealed partial class Settings {
    static void Check(bool value,string label) {
        if(!value)throw new Exception("Unexpected "+label);
    }

    static void Settle(Func<bool> wait) {
        var timeout=Stopwatch.StartNew();
        do {
            var frame=new DispatcherFrame();
            Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.ApplicationIdle,new Action(()=>frame.Continue=false));
            Dispatcher.PushFrame(frame);
            Thread.Sleep(12);
            Check(timeout.Elapsed.TotalSeconds<16,"timeout");
        } while(wait());
    }

    void Preview(string name) {
        Settle(()=>loading || choosingBusy || checking);
        win.UpdateLayout();
        var content=(FrameworkElement)win.Content;
        int w=(int)Math.Ceiling(content.ActualWidth),h=(int)Math.Ceiling(content.ActualHeight);
        Check(w>395 && h>=150,"layout");
        var pixels=new RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
        pixels.Render(content);
        var output=new PngBitmapEncoder();
        output.Frames.Add(BitmapFrame.Create(pixels));
        using(var fs=File.Create(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,name+".png")))output.Save(fs);
        Console.WriteLine(name+" "+w+" x "+h);
    }

    void Click(string name) {
        Console.WriteLine("Click "+name);
        var button=Button(name);
        Check(button!=null && button.IsEnabled && button.IsVisible,name);
        button.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Button.ClickEvent));
        Settle(()=>loading || choosingBusy || checking);
    }

    [STAThread]
    public static int PreviewMain() {
        string[] requests=File.ReadAllLines(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"requests.txt"));
        Check(requests.Length==4,"real tool requests");
        for(int i=0;i<requests.Length;i++) {
            string tag=requests[i].Substring(0,20),text=requests[i].Substring(21);
            Check(ToolWindow.Automatic(text,tag)==(i!=3),"automatic tool "+i);
            Check(!ToolWindow.Automatic(text+" additional message",tag),"edited draft");
            Check(!ToolWindow.Automatic(text,tag.Substring(1)),"wrong id");
            Check(!ToolWindow.Automatic(text.Replace("remote-tool","remote-edit"),tag),"wrong action");
        }
        string prefix="AIC1R_"+new String('a',21),reply=prefix+new String('Z',139);
        Check(RemoteReader.Extract(prefix,new[]{"private text",reply,"other text"})==reply,"match public transaction");
        Check(RemoteReader.Extract(prefix,new[]{reply,prefix+new String('X',139)})=="","ambiguous code");
        Check(RemoteReader.Extract(prefix,new[]{"AIC1D_"+new String('Z',160)})=="","ignore encrypted input");
        string[] demo={"private", "requestRef=111111111111", "deadbeef00", "http", "200", "requestRef", "abcdef123456", "serviceTier=fast"};
        Check(RemoteReader.Extract("deadbeef00",demo)=="http=200\nrequestref=abcdef123456\nservicetier=fast\n","safe receipt");
        Check(RemoteReader.Extract("deadbeef11",demo)=="","different test tag");
        var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        Environment.SetEnvironmentVariable("API_IN_CODEX_PROJECT",Environment.CurrentDirectory);
        var t=new Settings(false);
        t.win.ShowInTaskbar=false;
        t.win.WindowStartupLocation=WindowStartupLocation.Manual;
        t.win.Left=-25000;t.win.Top=-25000;
        t.win.Show();
        t.Label("Folder").Text="workspace";t.Label("PathLabel").Text=@"C:\Projects\workspace";
        t.Preview("settings");
        Check(t.Label("SpeedNotice").Text.EndsWith("Max · Fast"),"speed receipt");
        Check(t.ready && !t.secret.IsVisible && !t.timer.IsEnabled,"initial state");
        t.Click("EditKey");Check(t.secret.IsVisible,"key edit");
        t.Click("EditKey");
        t.Click("Expand");
        t.chats.SelectedIndex=0;t.Preview("chats");
        Check(t.Button("Branch").IsEnabled && t.timer.IsEnabled,"fork");
        t.Click("Expand");Check(!t.timer.IsEnabled,"hidden chat timer");
        t.Click("Browse");
        Settle(()=>t.projects.Items.Count!=3);
        t.Preview("projects");
        t.projects.SelectedIndex=2;
        t.Preview("remote");
        t.Click("UseProject");
        Check(t.remote!=null && !t.Existing() && t.SelectedRemoteId()!=null,"new remote chat "+t.Label("Notice").Text);
        Check(t.Linked() && t.Find<CheckBox>("AutoRead").IsVisible && !t.Find<DockPanel>("RemoteSpeed").IsVisible,"local API");
        Check(t.Button("InstallTools").IsVisible && !t.Button("DeviceSetup").IsVisible,"tools without key sharing");
        t.Preview("linked");
        t.Find<RadioButton>("Fresh").IsChecked=true;
        Check(!t.Linked() && !t.Find<CheckBox>("AutoRead").IsVisible && t.Find<DockPanel>("RemoteSpeed").IsVisible,"server mode");
        Check(t.Find<RadioButton>("Standard").IsChecked==true,"remote Standard by default");
        t.Preview("remote-chats");
        t.Find<RadioButton>("Existing").IsChecked=true;
        t.Find<RadioButton>("Fast").IsChecked=true;
        Check(t.Button("RemoteOpen").IsVisible,"existing chat");
        t.Preview("existing");
        t.Click("DeviceSetup");
        Check(t.invitations.SelectedIndex==0 && t.Button("PrepareDevice").IsEnabled,"setup invitation");
        t.Preview("share-key");
        t.Find<Expander>("Manual").IsExpanded=true;
        t.Preview("manual");
        t.Find<Expander>("Manual").IsExpanded=false;
        t.invitations.Items.Clear();
        t.RemoteControls();
        t.Preview("prepare");
        t.Click("PrepareDevice");
        Check(t.waitForDevice.IsEnabled && t.waitingChat==t.SelectedRemoteId(),"wait for matching request");
        t.Click("CheckDevice");
        Check(!t.waitForDevice.IsEnabled && t.verifiedFingerprint=="AE12-3478-BC89-43DE","auto read");
        Check(!t.closed && t.Button("PrepareDevice").Content.ToString().StartsWith("Review"),"still needs approval");
        t.Preview("matched");
        t.Click("DeviceSetup");t.Click("Browse");
        Check(t.waitingChat==null && t.verifiedFingerprint==null && t.deviceReply.Text=="","cleared reply");
        t.search.Text="codex://threads/00000000-0000-4000-9000-000000000002";
        t.Click("UseProject");
        Settle(()=>t.choosingBusy);
        Check(t.Existing() && t.SelectedRemoteId().EndsWith("2"),"deep link selection");
        Check(t.Find<RadioButton>("Standard").IsChecked==true,"speed reset for new project");
        t.Find<RadioButton>("Fast").IsChecked=true;
        t.Click("RemoteRun");
        Check(t.closed,"launch");
        var w=new Settings(false);
        w.win.ShowInTaskbar=false;
        w.win.WindowStartupLocation=WindowStartupLocation.Manual;
        w.win.Left=-25000;w.win.Top=-25000;
        w.win.Show();
        w.Click("Browse");
        Settle(()=>w.projects.Items.Count!=3);
        w.projects.SelectedIndex=2;
        w.Click("UseProject");
        Check(w.Linked(),"linked by default");
        w.Find<CheckBox>("AutoRead").IsChecked=false;
        w.Click("RemoteRun");
        Check(w.closed,"linked project launch");
        app.Shutdown();
        Console.WriteLine("SETTINGS_OK");
        return 0;
    }
}

internal static class PreviewEntry {
    [STAThread]
    static int Main(){
        try{return Settings.PreviewMain();}
        catch(Exception ex){Console.Error.WriteLine(ex.GetType().Name+" "+ex.Message);return 1;}
    }
}

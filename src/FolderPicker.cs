using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

// Windows' native folder picker, including the address bar for WSL paths.
internal static class FolderPicker {
    const uint PickFolders=0x20, ForceFileSystem=0x40, PathMustExist=0x800, NoChangeDirectory=0x8;
    const int Cancelled=unchecked((int)0x800704C7);

    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem {
        void BindToHandler(IntPtr context,ref Guid handler,ref Guid id,out IntPtr result);
        void GetParent(out IShellItem parent);
        void GetDisplayName(uint format,[MarshalAs(UnmanagedType.LPWStr)]out string name);
        void GetAttributes(uint mask,out uint value);
        void Compare(IShellItem other,uint hint,out int order);
    }
    [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(uint count,IntPtr specs);
        void SetFileTypeIndex(uint index);
        void GetFileTypeIndex(out uint index);
        void Advise(IntPtr events,out uint cookie);
        void Unadvise(uint cookie);
        void SetOptions(uint options);
        void GetOptions(out uint options);
        void SetDefaultFolder(IShellItem folder);
        void SetFolder(IShellItem folder);
        void GetFolder(out IShellItem folder);
        void GetCurrentSelection(out IShellItem item);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)]string name);
        void GetFileName([MarshalAs(UnmanagedType.LPWStr)]out string name);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)]string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)]string label);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)]string label);
        void GetResult(out IShellItem result);
    }

    [DllImport("shell32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
    static extern int SHCreateItemFromParsingName(string path,IntPtr context,ref Guid id,out IShellItem item);

    internal static string Show(Window owner,string initial) {
        var clsid=new Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7");
        var dialog=(IFileDialog)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        IShellItem folder=null,result=null;
        try {
            uint options;
            dialog.GetOptions(out options);
            dialog.SetOptions(options|PickFolders|ForceFileSystem|PathMustExist|NoChangeDirectory);
            dialog.SetTitle("Open project");
            dialog.SetOkButtonLabel("Use folder");
            var id=typeof(IShellItem).GUID;
            if(SHCreateItemFromParsingName(initial,IntPtr.Zero,ref id,out folder)==0)dialog.SetFolder(folder);
            int status=dialog.Show(new WindowInteropHelper(owner).Handle);
            if(status==Cancelled)return null;
            Marshal.ThrowExceptionForHR(status);
            dialog.GetResult(out result);
            string path;
            result.GetDisplayName(0x80058000,out path);
            return path;
        } finally {
            if(result!=null)Marshal.ReleaseComObject(result);
            if(folder!=null)Marshal.ReleaseComObject(folder);
            Marshal.ReleaseComObject(dialog);
        }
    }
}

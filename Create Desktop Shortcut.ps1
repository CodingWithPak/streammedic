# Writes "PC Health Check.lnk" into the current user's Desktop folder.
# Started by "Create Desktop Shortcut.bat". Everything is worked out from
# this file's own folder and from Windows; no path is written down here.
$ErrorActionPreference = 'Stop'

$idCode = @'
using System;
using System.Runtime.InteropServices;

public static class ShortcutAppId
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    struct PropertyKey { public Guid Format; public uint Id; }

    [StructLayout(LayoutKind.Explicit, Size = 24)]
    struct PropVariant
    {
        [FieldOffset(0)] public ushort Type;
        [FieldOffset(8)] public IntPtr Text;
    }

    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore
    {
        void GetCount(out uint count);
        void GetAt(uint index, out PropertyKey key);
        void GetValue(ref PropertyKey key, out PropVariant value);
        void SetValue(ref PropertyKey key, ref PropVariant value);
        void Commit();
    }

    [ComImport, Guid("0000010B-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPersistFile
    {
        void GetClassID(out Guid id);
        [PreserveSig] int IsDirty();
        void Load([MarshalAs(UnmanagedType.LPWStr)] string file, uint mode);
        void Save([MarshalAs(UnmanagedType.LPWStr)] string file,
                  [MarshalAs(UnmanagedType.Bool)] bool remember);
        void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string file);
        void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string file);
    }

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLink { }

    [DllImport("ole32.dll")]
    static extern int PropVariantClear(ref PropVariant value);

    public static void Set(string path, string id)
    {
        object link = new ShellLink();
        ((IPersistFile)link).Load(path, 2);
        var store = (IPropertyStore)link;
        // System.AppUserModel.ID: {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5
        var key = new PropertyKey
        {
            Format = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),
            Id = 5
        };
        var value = new PropVariant
        {
            Type = 31,
            Text = Marshal.StringToCoTaskMemUni(id)
        };
        try
        {
            store.SetValue(ref key, ref value);
            store.Commit();
        }
        finally
        {
            PropVariantClear(ref value);
        }
        ((IPersistFile)link).Save(path, true);
    }
}
'@
try {
    $root = $PSScriptRoot
    $python = Join-Path $root '.venv\Scripts\pythonw.exe'
    $built = Join-Path $root 'dist\PC Health Check\PC Health Check.exe'
    $icon = Join-Path $root 'src\pchealth\assets\pchealth.ico'
    # The same name the window gives itself (APP_ID in window\app.py); a
    # test keeps the two equal.
    $appId = 'PCHealthCheck.Window'
    $useBuilt = Test-Path -LiteralPath $built -PathType Leaf
    $needed = @($icon)
    if (-not $useBuilt) {
        $needed += $python
    }
    foreach ($file in $needed) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Missing file: $file"
        }
    }
    if (-not $useBuilt) {
        Write-Host 'The program is not built yet, so the shortcut will use the Python interpreter instead.'
        Write-Host 'To build it: double-click Build Program.bat, then run this file again.'
    }
    # Windows knows where this user's Desktop really is, even when it has
    # been moved (for example by OneDrive).
    $folder = $env:PCHEALTH_SHORTCUT_DIR
    if (-not $folder) {
        $folder = [Environment]::GetFolderPath('Desktop')
    }
    if (-not $folder) {
        throw 'Windows did not give a Desktop folder.'
    }
    # The script writes one file and nothing else: a missing folder is an
    # error, not something to create.
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) {
        throw 'The folder for the shortcut does not exist.'
    }
    $path = Join-Path $folder 'PC Health Check.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($path)
    if ($useBuilt) {
        $link.TargetPath = $built
        $link.Arguments = ''
    } else {
        $link.TargetPath = $python
        # Same arguments as "PC Health Check.bat": isolated mode.
        $link.Arguments = '-I -m pchealth'
    }
    $link.WorkingDirectory = $root
    $link.IconLocation = "$icon,0"
    $link.WindowStyle = 1
    $link.Description = 'PC Health Check'
    $link.Save()
    # The taskbar identifier is a property of the shortcut file that
    # WScript.Shell cannot set, so it is written through Windows' own
    # property store. Windows PowerShell compiles this small helper in
    # memory; no other software is used.
    Add-Type -TypeDefinition $idCode
    [ShortcutAppId]::Set($path, $appId)
    Write-Host 'Shortcut written: PC Health Check.lnk (on the Desktop).'
    exit 0
} catch {
    Write-Host "Could not make the shortcut: $($_.Exception.Message)"
    exit 1
}

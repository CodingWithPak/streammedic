; The Inno Setup script for the program's installer.
;
; It holds no facts of its own. build_installer.py passes every name,
; identifier and the version as /D definitions, read from
; src/streammedic/release_facts.py and pyproject.toml, passes the logo files
; and the program folder as full paths, and chooses the output
; folder and file name with /O and /F. Compile it through that script:
;
;     python build_installer.py
;
; The install is per user and needs no administrator rights.

; Refuse to compile when a fact is missing, so a hand-run compile cannot
; quietly make an installer with empty names.
#ifndef ReleaseVersion
  #error ReleaseVersion is not defined: compile with build_installer.py
#endif
#ifndef DisplayName
  #error DisplayName is not defined: compile with build_installer.py
#endif
#ifndef TaskbarId
  #error TaskbarId is not defined: compile with build_installer.py
#endif
#ifndef InstallerId
  #error InstallerId is not defined: compile with build_installer.py
#endif
#ifndef MutexName
  #error MutexName is not defined: compile with build_installer.py
#endif
#ifndef SourceFolder
  #error SourceFolder is not defined: compile with build_installer.py
#endif
#ifndef SetupIcon
  #error SetupIcon is not defined: compile with build_installer.py
#endif
#ifndef WizardLogo
  #error WizardLogo is not defined: compile with build_installer.py
#endif
#ifndef WizardPicture
  #error WizardPicture is not defined: compile with build_installer.py
#endif

[Setup]
; The identifier starts with "{", which Inno Setup reads as the start of a
; constant; a doubled "{{" stands for one literal brace.
AppId={{#InstallerId}
AppName={#DisplayName}
AppVersion={#ReleaseVersion}

; Per user, never elevated, and no dialog offering an all-users install.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=

; One fixed folder, so there is no folder page and no Start menu folder page.
DefaultDirName={localappdata}\Programs\{#DisplayName}
DisableDirPage=yes
DisableProgramGroupPage=yes

; Windows 11 (version 10.0, build 22000) on x64; ARM64 runs it emulated.
MinVersion=10.0.22000
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; The program holds this mutex while it runs; install and uninstall wait
; until it is closed.
AppMutex={#MutexName}

; The uninstall entry in "Installed apps".
UninstallDisplayName={#DisplayName}
UninstallDisplayIcon={app}\{#DisplayName}.exe

; The installer file's own properties: no company, no person.
VersionInfoVersion={#ReleaseVersion}
VersionInfoProductName={#DisplayName}
VersionInfoCompany=
VersionInfoCopyright=

; The program's logo: the setup file's icon, the small square image in
; the wizard's top corner, and the large picture on the left of the first
; and last pages.
SetupIconFile={#SetupIcon}
WizardSmallImageFile={#WizardLogo}
WizardImageFile={#WizardPicture}

[Messages]
; Inno Setup 6.7.3 shows this one message both when Windows is older than
; MinVersion and when the processor is not in ArchitecturesAllowed
; (InitializeSetup in Projects/Src/Setup.MainFunc.pas), so the sentence
; covers both.
WindowsVersionNotSupported=This program needs Windows 11. This PC runs an older version of Windows or has a processor it does not support, so nothing was installed.

[Tasks]
; Checked by default: there is no "unchecked" flag.
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; The old support folder goes first, so files from two versions never mix.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceFolder}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
; Both shortcuts carry the taskbar identity the window sets for itself.
Name: "{autoprograms}\{#DisplayName}"; Filename: "{app}\{#DisplayName}.exe"; AppUserModelID: "{#TaskbarId}"
Name: "{autodesktop}\{#DisplayName}"; Filename: "{app}\{#DisplayName}.exe"; AppUserModelID: "{#TaskbarId}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#DisplayName}.exe"; Description: "{cm:LaunchProgram,{#DisplayName}}"; Flags: nowait postinstall skipifsilent

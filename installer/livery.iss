; livery installer (Inno Setup 6). installer\build.ps1 stages the code and an embeddable Python
; with textual into build\stage first. Per-user, no admin: %LOCALAPPDATA%\Programs\livery.
; Silent installs (winget) work with /VERYSILENT; the extras are opt-in tasks, off by default.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{2B7A9E41-5C3D-4F18-A6E2-8D0F1B4C7A93}
AppName=livery
AppVersion={#AppVersion}
AppVerName=livery {#AppVersion}
AppPublisher=PantoYT
AppPublisherURL=https://github.com/PantoYT/livery
AppSupportURL=https://github.com/PantoYT/livery/issues
AppUpdatesURL=https://github.com/PantoYT/livery/releases
DefaultDirName={autopf}\livery
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
OutputDir=..\build
OutputBaseFilename=livery-setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
UninstallDisplayName=livery
UninstallDisplayIcon={app}\python\pythonw.exe
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "autostart"; Description: "Start the hotkey listener when I log on (needed for hotkeys and picture switching)"
Name: "termwall"; Description: "termwall - a live system-stats wallpaper for a second monitor"; Flags: unchecked
Name: "vencord"; Description: "Vencord - lets livery color Discord (modifies your Discord install)"; Flags: unchecked
Name: "spicetify"; Description: "Spicetify - lets livery color Spotify (modifies your Spotify install)"; Flags: unchecked
Name: "ffmpeg"; Description: "ffmpeg - video wallpapers and baking Wallpaper Engine scenes"; Flags: unchecked
Name: "foldericons"; Description: "folder-icons (experimental) - Explorer folder icons in the pack's colors (also installs Node.js and git)"; Flags: unchecked

[Messages]
FinishedLabel=Setup has finished installing [name] on your computer.%n%nThe livery command works in terminals opened from now on: close every open terminal window (all of Windows Terminal, not just a tab) and open a new one.

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Run]
; a listener still running from an earlier livery (same settings, other folder) stops first
Filename: "{app}\python\python.exe"; Parameters: """{app}\livery.py"" stop"; Flags: runhidden waituntilterminated
Filename: "{app}\python\python.exe"; Parameters: """{app}\livery.py"" autostart on"; Flags: runhidden waituntilterminated; Tasks: autostart
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\extras.ps1"" -DoTermwall -Python ""{app}\python\python.exe"""; Flags: runhidden waituntilterminated; Tasks: termwall; StatusMsg: "Installing termwall..."
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\extras.ps1"" -DoVencord -Python ""{app}\python\python.exe"""; Flags: waituntilterminated; Tasks: vencord; StatusMsg: "Installing Vencord..."
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\extras.ps1"" -DoSpicetify -Python ""{app}\python\python.exe"""; Flags: waituntilterminated; Tasks: spicetify; StatusMsg: "Installing Spicetify..."
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\extras.ps1"" -DoFfmpeg -Python ""{app}\python\python.exe"""; Flags: runhidden waituntilterminated; Tasks: ffmpeg; StatusMsg: "Installing ffmpeg..."
; a visible console: winget and git report progress there, and it says what to run next
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""& '{app}\tools\extras.ps1' -DoFolderIcons -Python '{app}\python\python.exe'; Read-Host 'Press Enter to close'"""; Flags: waituntilterminated; Tasks: foldericons; StatusMsg: "Installing folder-icons..."
; the first-run questions in a console window (monitors, engine, hotkeys, a first pack)
Filename: "{cmd}"; Parameters: "/k ""{app}\livery.cmd"" setup"; Description: "Answer livery's setup questions now (monitors, wallpaper app, hotkeys)"; Flags: postinstall nowait skipifsilent
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\livery.py"" listen"; Flags: runhidden nowait; Tasks: autostart; Check: LiverySetUp

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: """{app}\livery.py"" apps off all"; Flags: runhidden waituntilterminated; RunOnceId: "appsoff"
Filename: "{app}\python\python.exe"; Parameters: """{app}\livery.py"" stop"; Flags: runhidden waituntilterminated; RunOnceId: "stop"
Filename: "{app}\python\python.exe"; Parameters: """{app}\livery.py"" autostart off"; Flags: runhidden waituntilterminated; RunOnceId: "autostartoff"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\liverylib\__pycache__"
Type: filesandordirs; Name: "{app}\integrations\__pycache__"

[Code]
const
  EnvKey = 'Environment';

// `livery` in new terminals: {app} on the user's PATH (livery.cmd lives there)
procedure PathAdd(Dir: string);
var
  Paths: string;
begin
  if not RegQueryStringValue(HKCU, EnvKey, 'Path', Paths) then Paths := '';
  if Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';') > 0 then exit;
  if (Paths <> '') and (Copy(Paths, Length(Paths), 1) <> ';') then Paths := Paths + ';';
  RegWriteExpandStringValue(HKCU, EnvKey, 'Path', Paths + Dir);
end;

procedure PathRemove(Dir: string);
var
  Paths: string;
  P: Integer;
begin
  if not RegQueryStringValue(HKCU, EnvKey, 'Path', Paths) then exit;
  Paths := ';' + Paths + ';';
  P := Pos(';' + Uppercase(Dir) + ';', Uppercase(Paths));
  if P = 0 then exit;
  Delete(Paths, P, Length(Dir) + 1);
  Paths := Copy(Paths, 2, Length(Paths) - 2);
  RegWriteExpandStringValue(HKCU, EnvKey, 'Path', Paths);
end;

// the listener starts right away only when there is something to listen for (packs.json)
function LiverySetUp: Boolean;
begin
  Result := FileExists(ExpandConstant('{userappdata}\livery\packs.json'));
end;

// an update replaces python.exe: stop the running listener of this install first
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\python\python.exe')) then
    Exec(ExpandConstant('{app}\python\python.exe'), '"' + ExpandConstant('{app}\livery.py') + '" stop',
         '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

// a livery installed earlier from a ZIP (install.ps1) leaves PATH: this one takes over
procedure PathDropOtherLiveries(Keep: string);
var
  Paths, Rest, Entry, Kept: string;
  P: Integer;
begin
  if not RegQueryStringValue(HKCU, EnvKey, 'Path', Paths) then exit;
  Rest := Paths + ';';
  Kept := '';
  while Rest <> '' do
  begin
    P := Pos(';', Rest);
    Entry := Copy(Rest, 1, P - 1);
    Delete(Rest, 1, P);
    if Entry = '' then continue;
    if (Uppercase(RemoveBackslashUnlessRoot(Entry)) <> Uppercase(Keep)) and FileExists(AddBackslash(Entry) + 'livery.py') then
      Log('older livery left PATH: ' + Entry)
    else
    begin
      if Kept <> '' then Kept := Kept + ';';
      Kept := Kept + Entry;
    end;
  end;
  if Kept <> Paths then RegWriteExpandStringValue(HKCU, EnvKey, 'Path', Kept);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    PathDropOtherLiveries(ExpandConstant('{app}'));
    PathAdd(ExpandConstant('{app}'));
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then PathRemove(ExpandConstant('{app}'));
end;

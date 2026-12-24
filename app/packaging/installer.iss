; Inno Setup script: per-user install, no admin rights needed.
#define AppName "Générateur d'examens"
#ifndef AppVersion
  #define AppVersion "3.6.0"
#endif

[Setup]
AppId={{7B1C1E52-4C1E-4E55-9C2B-3E8A0F6D2B41}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Cégep de Valleyfield
DefaultDirName={localappdata}\Programs\ExamGen
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=ExamGen-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le bureau"; GroupDescription: "Raccourcis :"

[Files]
Source: "dist\ExamGen\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\ExamGen.exe"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\ExamGen.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ExamGen.exe"; Description: "Lancer {#AppName}"; Flags: nowait postinstall skipifsilent
; the app updating itself (see backend/examgen/updater.py) asks for the new version to be opened
Filename: "{app}\ExamGen.exe"; Flags: nowait; Check: RelaunchAsked

[Code]
function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall';

function RelaunchAsked: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;

{ /WAITPID=n: the app that started this update is closing, its files are free once it is gone. }
function InitializeSetup: Boolean;
var
  Pid: Integer;
  Handle: THandle;
begin
  Pid := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if Pid > 0 then begin
    Handle := OpenProcess($00100000, False, Pid);
    if Handle <> 0 then begin
      WaitForSingleObject(Handle, 60000);
      CloseHandle(Handle);
    end;
  end;
  Result := True;
end;

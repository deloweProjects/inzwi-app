; Inno Setup script for Inzwi. Build with packaging\build.ps1 (it runs PyInstaller first).
; Output: installer\Inzwi-Setup-<version>.exe
;
; The installer can take an optional CAIMEx API key (most people leave it blank: the spoken
; first-run setup offers AI credit) and writes it to %APPDATA%\Inzwi\.env (per user,
; never inside the installer itself). Leaving it blank installs Inzwi in offline mode; the key can
; be added later by editing that file.

#define AppName "Inzwi"
#ifndef AppVersion
  #define AppVersion "0.1.1"
#endif
#define SourceDir "..\dist\Inzwi"

[Setup]
AppId={{6F1B7D2E-3C9A-4E55-9B1E-1A2B3C4D5E6F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Inzwi team
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\installer
OutputBaseFilename=Inzwi-Setup-{#AppVersion}
Compression=lzma2/fast
SolidCompression=no
DiskSpanning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
UninstallDisplayIcon={app}\Inzwi.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start Inzwi when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\Inzwi.exe"
Name: "{group}\Inzwi log file"; Filename: "{localappdata}\Inzwi\inzwi.log"
Name: "{group}\Inzwi settings (CAIMEx key)"; Filename: "notepad.exe"; Parameters: """{userappdata}\Inzwi\.env"""
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Inzwi.exe"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\Inzwi.exe"; Tasks: startup

[Run]
Filename: "{app}\Inzwi.exe"; Description: "Start Inzwi now"; Flags: nowait postinstall skipifsilent

[Code]
var
  KeyPage: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  KeyPage := CreateInputQueryPage(wpSelectTasks,
    'AI key (optional)',
    'Most people leave this blank.',
    'When Inzwi first starts it talks you through setup by voice, including AI credit. ' +
    'Only paste a key here if you already have your own CAIMEx key. Blank is fine: ' +
    'Inzwi works offline (basic commands and on-PC speech) until AI credit is set up.');
  KeyPage.Add('Your own CAIMEx key (optional):', True);
end;

function EnvFile: String;
begin
  Result := ExpandConstant('{userappdata}\Inzwi\.env');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
  Key: String;
begin
  if CurStep <> ssPostInstall then
    exit;
  Key := Trim(KeyPage.Values[0]);
  { Keep an existing settings file (upgrade / reinstall) unless a new key was typed. }
  if FileExists(EnvFile) and (Key = '') then
    exit;
  ForceDirectories(ExpandConstant('{userappdata}\Inzwi'));
  SetArrayLength(Lines, 14);
  Lines[0] := '# Inzwi settings. Restart Inzwi after editing.';
  Lines[1] := 'CAIMEX_API_KEY=' + Key;
  Lines[2] := 'CAIMEX_BASE_URL=https://api.caimex.ai/v1';
  Lines[3] := 'CAIMEX_FAST_MODEL=caimex/auto';
  Lines[4] := 'CAIMEX_FAST_ROUTING_POLICY=latency-first';
  Lines[5] := 'CAIMEX_REASONING_MODEL=caimex/auto';
  Lines[6] := 'CAIMEX_REASONING_ROUTING_POLICY=quality-first';
  Lines[7] := 'CAIMEX_TRANSLATE_MODEL=gemini-3.6-flash';
  Lines[8] := 'CAIMEX_STT_MODEL=languages-lab-stt-large-1.3';
  Lines[9] := 'CAIMEX_TTS_MODEL=languages-lab-tts-large-1.3';
  Lines[10] := 'CAIMEX_TTS_VOICE=alloy';
  Lines[11] := 'EDGE_TTS_VOICE_EN=en-ZA-LeahNeural';
  Lines[12] := 'EDGE_TTS_VOICE_ZU=zu-ZA-ThandoNeural';
  Lines[13] := '';
  SaveStringsToFile(EnvFile, Lines, False);
end;

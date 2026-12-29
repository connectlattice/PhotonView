; Inno Setup script for the PhotonView installer.
; tools\build_windows.ps1 calls it like this:  ISCC.exe /DAppVersion=1.1 PhotonView.iss
#ifndef AppVersion
  #error Give the version: ISCC.exe /DAppVersion=1.1 PhotonView.iss
#endif

[Setup]
; Never change AppId: Windows uses it to recognize older versions and replace them.
AppId={{7A49D833-CC43-428A-9400-66D7E9555CA9}
AppName=PhotonView
AppVersion={#AppVersion}
AppVerName=PhotonView {#AppVersion}
AppPublisher=Team connectlattice.net
AppPublisherURL=https://connectlattice.net
AppSupportURL=https://github.com/connectlattice/PhotonView/issues
AppUpdatesURL=https://github.com/connectlattice/PhotonView/releases
AppCopyright=Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
; Installs for the current user, so no administrator password is needed. The user can choose "all users".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\PhotonView
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=photonview.ico
WizardSmallImageFile=assets\installer.bmp
; The left side of the last page, for a screen at 100, 125, 150, 200 and 250 %. Setup takes the one with the best size, so the small letters stay sharp
WizardImageFile=assets\installer_side_100.bmp,assets\installer_side_125.bmp,assets\installer_side_150.bmp,assets\installer_side_200.bmp,assets\installer_side_250.bmp
UninstallDisplayIcon={app}\PhotonView.exe
UninstallDisplayName=PhotonView
Compression=lzma2/max
SolidCompression=yes
OutputDir=dist\release
OutputBaseFilename=PhotonView_{#AppVersion}_Setup

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Files of an older version that the new one no longer has
Type: filesandordirs; Name: "{app}\_internal"
; Shortcuts of older versions: their names had no version, or another one
Type: files; Name: "{autodesktop}\PhotonView.lnk"
Type: files; Name: "{autodesktop}\PhotonView ?.*.lnk"
Type: files; Name: "{autoprograms}\PhotonView.lnk"
Type: files; Name: "{autoprograms}\PhotonView ?.*.lnk"

[Files]
Source: "dist\PhotonView_app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\PhotonView {#AppVersion}"; Filename: "{app}\PhotonView.exe"
Name: "{autodesktop}\PhotonView {#AppVersion}"; Filename: "{app}\PhotonView.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PhotonView.exe"; Description: "{cm:LaunchProgram,PhotonView}"; Flags: nowait postinstall skipifsilent

[Code]
{ Only one PhotonView on a PC. Setup itself replaces an older version in the same folder. The code below removes an older one
  that is somewhere else: in another folder, or installed for all users while this one is for the current user (or the
  other way round). The settings of PhotonView are not touched. }
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7A49D833-CC43-428A-9400-66D7E9555CA9}_is1';

function RemoveOther(Root: Integer): String;
var
  Folder, Exe, Version: String;
  Code, I: Integer;
begin
  Result := '';
  if not RegQueryStringValue(Root, UninstallKey, 'Inno Setup: App Path', Folder) then
    Exit;
  if CompareText(RemoveBackslash(Folder), RemoveBackslash(ExpandConstant('{app}'))) = 0 then
    Exit;
  if not RegQueryStringValue(Root, UninstallKey, 'UninstallString', Exe) then
    Exit;
  Exe := RemoveQuotes(Exe);
  if not FileExists(Exe) then
    Exit;
  RegQueryStringValue(Root, UninstallKey, 'DisplayVersion', Version);
  Log('Removing PhotonView ' + Version + ' in ' + Folder);
  if ShellExec('', Exe, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
    for I := 1 to 60 do
    begin
      if not FileExists(Exe) then
        Exit;
      Sleep(500);
    end;
  Result := 'PhotonView ' + Version + ' is still installed in ' + Folder + ' and could not be removed.' + #13#10 + #13#10 +
    'Close PhotonView, uninstall it in the Windows settings under Apps, then run this setup again.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := RemoveOther(HKCU);
  if Result = '' then
    Result := RemoveOther(HKLM64);
end;

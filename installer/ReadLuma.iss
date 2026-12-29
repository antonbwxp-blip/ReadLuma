; Build from a fresh, tested Windows distribution. Never include a user's Data.
#ifndef Dist
  #define Dist "..\build\ReadLuma"
#endif
#if DirExists(Dist + "\Data")
  #error The distribution contains private Data. Create a clean build first.
#endif
#define Version "1.0.1"
#define Home "https://antonbwxp-blip.github.io/ReadLuma/"
#define Repo "https://github.com/antonbwxp-blip/ReadLuma"
#ifdef SmokeTest
  ; Isolate all test keys and shortcuts from the user's real associations.
  #define Hive "Software\ReadLumaInstallerTest\"
  #define Id "ReadLumaInstallerTest"
  #define Menu "{app}\TestMenu"
  #define Desktop "{app}\TestDesktop"
#else
  #define Hive "Software\"
  #define Id "ReadLuma"
  #define Menu "{userprograms}"
  #define Desktop "{userdesktop}"
#endif
#define Classes Hive + "Classes\"
#define Cap Hive + "ReadLuma\Capabilities"
#define PDF Classes + "ReadLuma.Document.PDF"
#define Apps Classes + "Applications\ReadLuma.exe"

[Setup]
AppId={#Id}
AppName=ReadLuma
AppVersion={#Version}
AppVerName=ReadLuma {#Version}
AppPublisher=ReadLuma
AppPublisherURL={#Home}
AppSupportURL={#Repo}/issues
AppUpdatesURL={#Repo}/releases
VersionInfoVersion={#Version}.0
VersionInfoDescription=ReadLuma for Windows
VersionInfoProductName=ReadLuma
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#Id}
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
UninstallDisplayIcon={app}\ReadLuma.exe
UninstallDisplayName=ReadLuma
SetupIconFile=..\ReadLuma.ico
WizardStyle=modern dynamic windows11
WizardImageFile=lake.png
WizardSmallImageFile=icon.png
WizardSizePercent=110
WizardResizable=no
OutputDir=..\build
#ifdef SmokeTest
OutputBaseFilename=ReadLuma-Test
#else
OutputBaseFilename=ReadLuma-Setup-x64
#endif
Compression=lzma2/fast
SolidCompression=yes
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
SetupMutex={#Id}Setup

[Messages]
ClickNext=Windows x64   ·   Version {#Version}   ·   Free and open source
ClickFinish=
WelcomeLabel1=Install ReadLuma
WelcomeLabel2=Read and listen to your books on this PC. Voice downloads are optional and start only with your permission.
FinishedHeadingLabel=ReadLuma is ready
FinishedLabel=Want PDFs to open in ReadLuma? In Windows Settings, select .pdf, choose ReadLuma and confirm.%n%nYou can also do this later from the reader menu.
FinishedLabelNoIcons=ReadLuma is installed.
ButtonFinish=&Done

[Files]
Source: "{#Dist}\*"; DestDir: "{app}"; Excludes: "\Data,\Data\*,*.log,*.pyc,__pycache__,unins*.exe,unins*.dat"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{#Menu}\ReadLuma"; Filename: "{app}\ReadLuma.exe"; WorkingDir: "{app}"
Name: "{#Desktop}\ReadLuma"; Filename: "{app}\ReadLuma.exe"; WorkingDir: "{app}"; Check: AddDesktop

[Registry]
; Match association.entries(). Windows remains responsible for the default choice.
Root: HKCU; Subkey: "{#PDF}"; ValueType: string; ValueData: "ReadLuma PDF document"
Root: HKCU; Subkey: "{#PDF}\DefaultIcon"; ValueType: string; ValueData: """{app}\ReadLuma.exe"",0"
Root: HKCU; Subkey: "{#PDF}\shell\open\command"; ValueType: string; ValueData: """{app}\ReadLuma.exe"" ""%1"""
Root: HKCU; Subkey: "{#PDF}\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "ReadLuma"
Root: HKCU; Subkey: "{#PDF}\Application"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: """{app}\ReadLuma.exe"",0"
Root: HKCU; Subkey: "{#Apps}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "ReadLuma"
Root: HKCU; Subkey: "{#Apps}\shell\open\command"; ValueType: string; ValueData: """{app}\ReadLuma.exe"" ""%1"""
Root: HKCU; Subkey: "{#Apps}\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKCU; Subkey: "{#Classes}.pdf\OpenWithProgids"; ValueType: string; ValueName: "ReadLuma.Document.PDF"; ValueData: ""
Root: HKCU; Subkey: "{#Cap}"; ValueType: string; ValueName: "ApplicationName"; ValueData: "ReadLuma"
Root: HKCU; Subkey: "{#Cap}"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Read PDFs and listen with synchronized highlighting."
Root: HKCU; Subkey: "{#Cap}"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: """{app}\ReadLuma.exe"",0"
Root: HKCU; Subkey: "{#Cap}\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "ReadLuma.Document.PDF"
Root: HKCU; Subkey: "{#Hive}RegisteredApplications"; ValueType: string; ValueName: "ReadLuma"; ValueData: "{#Cap}"

[Code]
var
  Shortcut, LaunchReader: TNewCheckBox;
  Folder: TNewEdit;
  PickFolder, PdfButton: TNewButton;

procedure ChangeFolder(Sender: TObject);
var
  Path: String;
begin
  Path := ExtractFileDir(Folder.Text);
  if BrowseForFolder('Choose where to add the ReadLuma folder', Path, True) then
  begin
    if CompareText(ExtractFileName(Path), 'ReadLuma') <> 0 then
      Path := AddBackslash(Path) + 'ReadLuma';
    Folder.Text := Path;
    WizardForm.DirEdit.Text := Path;
  end;
end;

procedure PDFSettings(Sender: TObject);
var
  ErrorCode: Integer;
  URI: String;
begin
  URI := 'ms-settings:defaultapps';
  if GetWindowsVersion >= $0A0055F0 then
    URI := URI + '?registeredAppUser=ReadLuma';
  if ShellExec('', URI, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode) then Exit;
  if not ShellExec('', 'ms-settings:defaultapps', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode) then
    MsgBox('Open Windows Settings, then Apps and Default apps. Choose ReadLuma for .pdf.', mbInformation, MB_OK);
end;

procedure InitializeWizard;
var
  Title: TNewStaticText;
  X, Y, W: Integer;
begin
  X := WizardForm.WelcomeLabel2.Left;
  W := WizardForm.WelcomeLabel2.Width;
  Y := WizardForm.WelcomeLabel2.Top + ScaleY(92);
  WizardForm.WelcomeLabel2.Height := ScaleY(86);
  Title := TNewStaticText.Create(WizardForm);
  Title.Parent := WizardForm.WelcomePage;
  Title.Left := X;
  Title.Top := Y;
  Title.Font.Style := [fsBold];
  Title.Caption := 'Install folder';
  Folder := TNewEdit.Create(WizardForm);
  Folder.Parent := WizardForm.WelcomePage;
  Folder.ReadOnly := True;
  Folder.TabStop := False;
  Folder.AutoSelect := False;
  Folder.Text := WizardForm.DirEdit.Text;
  Folder.SetBounds(X, Y + ScaleY(23), W - ScaleX(91), ScaleY(26));
  PickFolder := TNewButton.Create(WizardForm);
  PickFolder.Parent := WizardForm.WelcomePage;
  PickFolder.SetBounds(X + W - ScaleX(84), Folder.Top - ScaleY(2), ScaleX(84), ScaleY(27));
  PickFolder.Caption := 'Change...';
  PickFolder.OnClick := @ChangeFolder;
  Shortcut := TNewCheckBox.Create(WizardForm);
  Shortcut.Parent := WizardForm.WelcomePage;
  Shortcut.SetBounds(X, Folder.Top + ScaleY(42), W, ScaleY(24));
  Shortcut.Caption := 'Add a desktop shortcut';
  #ifndef SmokeTest
  if FileExists(ExpandConstant('{#Desktop}\ReadLuma.lnk')) then
  begin
    Shortcut.Caption := 'Keep existing desktop shortcut';
    Shortcut.Checked := True;
    Shortcut.Enabled := False;
  end;
  #endif
  PdfButton := TNewButton.Create(WizardForm);
  PdfButton.Parent := WizardForm.FinishedPage;
  PdfButton.SetBounds(X, WizardForm.FinishedLabel.Top + ScaleY(111), ScaleX(148), ScaleY(32));
  PdfButton.Caption := 'Set up PDFs';
  PdfButton.OnClick := @PDFSettings;
  LaunchReader := TNewCheckBox.Create(WizardForm);
  LaunchReader.Parent := WizardForm.FinishedPage;
  LaunchReader.SetBounds(X, PdfButton.Top + ScaleY(58), W, ScaleY(24));
  LaunchReader.Caption := 'Open ReadLuma when I click Done';
  LaunchReader.Checked := True;
end;

function AddDesktop: Boolean;
begin
  Result := Shortcut.Enabled and Shortcut.Checked;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpWelcome then
    WizardForm.NextButton.Caption := SetupMessage(msgButtonInstall);
  if CurPageID = wpFinished then
  begin
    PdfButton.Visible := not WizardForm.YesRadio.Visible;
    LaunchReader.Visible := PdfButton.Visible;
    if PdfButton.Visible and (GetWindowsVersion < $0A0055F0) then
      WizardForm.FinishedLabel.Caption := 'In Windows Settings, choose default apps by file type. Find .pdf and choose ReadLuma. You can also do this later from the reader menu.';
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Root: String;
begin
  Result := '';
  Root := AddBackslash(ExpandConstant('{app}'));
  if (FileExists(Root + 'ReadLuma.exe') or DirExists(Root + 'app')) and
      not FileExists(Root + 'unins000.dat') then
    Result := 'This looks like a portable copy or another application. Choose a different folder to keep it separate.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if (CurStep <> ssDone) or WizardSilent or not LaunchReader.Visible
      or not LaunchReader.Checked then Exit;
  if not Exec(ExpandConstant('{app}\ReadLuma.exe'), '', ExpandConstant('{app}'),
      SW_SHOWNORMAL, ewNoWait, ErrorCode) then
    MsgBox('Open ReadLuma from the Start menu.', mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Current, Expected: String;
begin
  if CurUninstallStep <> usUninstall then Exit;
  Expected := ExpandConstant('"{app}\ReadLuma.exe" "%1"');
  { A portable copy may have registered itself since installation. }
  if RegQueryStringValue(HKCU, '{#PDF}\shell\open\command', '', Current) and
     (CompareText(Current, Expected) = 0) then
  begin
    RegDeleteKeyIncludingSubkeys(HKCU, '{#PDF}');
    RegDeleteValue(HKCU, '{#Classes}.pdf\OpenWithProgids', 'ReadLuma.Document.PDF');
    RegDeleteKeyIncludingSubkeys(HKCU, '{#Cap}');
    RegDeleteKeyIfEmpty(HKCU, '{#Hive}ReadLuma');
    RegDeleteValue(HKCU, '{#Hive}RegisteredApplications', 'ReadLuma');
  end;
  if RegQueryStringValue(HKCU, '{#Apps}\shell\open\command', '', Current) and
     (CompareText(Current, Expected) = 0) then
    RegDeleteKeyIncludingSubkeys(HKCU, '{#Apps}');
end;

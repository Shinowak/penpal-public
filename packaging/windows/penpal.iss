; Windows setup for PenPal (Inno Setup 6). Built by .github/workflows/build.yml:
;   iscc /DVersion=0.1.0 /DSource=..\..\dist\PenPal packaging\windows\penpal.iss
; Installs for the current user only – no administrator rights needed (school laptops).
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Source
  #define Source "..\..\dist\PenPal"
#endif
; optional parts, passed by build.yml when they were built: /DTurbo=…\turbo  /DParty=…\party

[Setup]
AppId={{6E3A3B1C-5C2E-4E7B-9D51-0C9A4F7B2E10}
AppName=PenPal
AppVersion={#Version}
AppPublisher=Maik Nowak
AppCopyright=EUPL-1.2 – built by Maik Nowak together with Claude (Anthropic)
DefaultDirName={localappdata}\Programs\PenPal
; the teacher chooses where PenPal goes (data, models and the AI engine are chosen in PenPal's own setup)
DisableDirPage=no
UsePreviousAppDir=yes
DefaultGroupName=PenPal
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=PenPal-Setup-{#Version}
SetupIconFile=..\icons\penpal.ico
UninstallDisplayIcon={app}\PenPal.exe
LicenseFile=..\..\LICENSE
InfoBeforeFile=info-de.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"; InfoBeforeFile: "info-de.txt"
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "info-en.txt"

[Types]
Name: "full"; Description: "{cm:TypeFull}"
Name: "custom"; Description: "{cm:TypeCustom}"; Flags: iscustom

[Components]
Name: "main"; Description: "PenPal"; Types: full custom; Flags: fixed
#ifdef Turbo
Name: "turbo"; Description: "{cm:CompTurbo}"; Types: full
#ifdef Party
Name: "turbo\party"; Description: "{cm:CompParty}"; Flags: dontinheritcheck
#endif
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Components: main; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef Turbo
Source: "{#Turbo}\*"; DestDir: "{app}\turbo"; Components: turbo; Check: not UseGpuPack; Flags: ignoreversion recursesubdirs createallsubdirs
; Grafikkarten-Lernpaket (NVIDIA, several GB): not inside the setup – taken from the folder next to it (USB stick)
Source: "{src}\Grafikkarten-Lernpaket-nvidia\turbo\*"; DestDir: "{app}\turbo"; Components: turbo; Check: UseGpuPack; Flags: external ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
#ifdef Party
Source: "{#Party}\*"; DestDir: "{app}\turbo\models\party"; Components: turbo\party; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[InstallDelete]
; a part left out on an update is removed – PenPal then simply does not offer it
Type: filesandordirs; Name: "{app}\turbo"; Components: not turbo
; switching between the processor build and the Lernpaket: the program part is replaced whole (party's model stays)
Type: filesandordirs; Name: "{app}\turbo\_internal"; Components: turbo
#ifdef Party
Type: filesandordirs; Name: "{app}\turbo\models\party"; Components: not turbo\party
#endif
#endif

[Icons]
Name: "{autoprograms}\PenPal"; Filename: "{app}\PenPal.exe"
Name: "{autodesktop}\PenPal"; Filename: "{app}\PenPal.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PenPal.exe"; Description: "{cm:LaunchProgram,PenPal}"; Flags: nowait postinstall skipifsilent

[Code]
// PenPal's window needs Microsoft Edge WebView2 (part of Windows 10/11 updates). Warn if it is missing.
function HasWebView2(): Boolean;
var v: String;
begin
  Result := RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', v)
         or RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', v);
end;

#ifdef Turbo
// Grafikkarten-Lernpaket: offered only if its folder lies next to the setup; ticked if an NVIDIA card is there
var GpuPage: TInputOptionWizardPage;

function GpuPackThere(): Boolean;
begin
  Result := DirExists(ExpandConstant('{src}\Grafikkarten-Lernpaket-nvidia\turbo'));
end;

procedure InitializeWizard();
begin
  if GpuPackThere() then begin
    GpuPage := CreateInputOptionPage(wpSelectComponents, ExpandConstant('{cm:GpuTitle}'), ExpandConstant('{cm:GpuSub}'),
      ExpandConstant('{cm:GpuText}'), False, False);
    GpuPage.Add(ExpandConstant('{cm:GpuOption}'));
    GpuPage.Values[0] := FileExists(ExpandConstant('{sys}\nvidia-smi.exe'));
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (GpuPage <> nil) and (PageID = GpuPage.ID) and not WizardIsComponentSelected('turbo');
end;

function UseGpuPack(): Boolean;
begin
  Result := (GpuPage <> nil) and GpuPage.Values[0] and WizardIsComponentSelected('turbo');
end;

#endif

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not HasWebView2() then
    SuppressibleMsgBox(ExpandConstant('{cm:WebView2Missing}'), mbInformation, MB_OK, IDOK);
end;

[CustomMessages]
de.TypeFull=Empfohlen (PenPal mit Handschrift-Turbo)
en.TypeFull=Recommended (PenPal with Handschrift-Turbo)
de.TypeCustom=Selbst auswählen
en.TypeCustom=Choose yourself
de.CompTurbo=Handschrift-Turbo (ca. 1,2 GB) – liest Handschrift in Sekunden auf dem Prozessor, für Rechner ohne starke Grafikkarte; lernt aus jeder bestätigten Arbeit dazu
en.CompTurbo=Handschrift-Turbo (about 1.2 GB) – reads handwriting in seconds on the processor, for computers without a strong graphics card; learns from every confirmed piece of work
de.CompParty=party-Modell (ca. 1 GB) – zweite Lesart: kennt moderne Handschrift von Anfang an besser, braucht auf dem Prozessor aber Minuten pro Seite; lernt nur mit dem Grafikkarten-Lernpaket dazu (dafür nötig)
en.CompParty=party model (about 1 GB) – a second way of reading: knows modern handwriting better from the start, but needs minutes per page on the processor; learns only with the Grafikkarten-Lernpaket (needed for it)
de.GpuTitle=Grafikkarten-Lernpaket
en.GpuTitle=Grafikkarten-Lernpaket
de.GpuSub=Für Rechner mit NVIDIA-Grafikkarte
en.GpuSub=For computers with an NVIDIA graphics card
de.GpuText=Der Handschrift-Turbo für die Grafikkarte (mehrere GB). Damit liest party als zweiter Leser mit („Vielleicht übersehen?“) und lernt aus deinen bestätigten Seiten – etwa 15 Minuten, nur wenn die KI gerade nicht gebraucht wird. Braucht das party-Modell (vorige Seite). Ohne NVIDIA-Grafikkarte bitte nicht auswählen: dann nimm den normalen Turbo.
en.GpuText=The Handschrift-Turbo for the graphics card (several GB). With it, party reads along as a second reader ("Maybe overlooked?") and learns from your confirmed pages – about 15 minutes, only while the AI is not needed. Needs the party model (previous page). Without an NVIDIA graphics card, leave it off and take the normal Turbo.
de.GpuOption=Grafikkarten-Lernpaket statt des normalen Turbos installieren
en.GpuOption=Install the Grafikkarten-Lernpaket instead of the normal Turbo
de.WebView2Missing=Für das PenPal-Fenster fehlt die Komponente „Microsoft Edge WebView2“. Sie ist auf aktuellen Windows-Rechnern normalerweise vorhanden. Falls PenPal nicht startet: bei Microsoft „WebView2 Runtime“ herunterladen (kostenlos) oder die IT der Schule fragen.
en.WebView2Missing=PenPal's window needs "Microsoft Edge WebView2", which is normally part of current Windows. If PenPal does not start: download the free "WebView2 Runtime" from Microsoft or ask your school's IT.

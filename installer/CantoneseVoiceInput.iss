; Inno Setup Script for CantoFlow
; Updated for v1.0.0

[Setup]
AppId={{C6B5E87C-D3F2-4F1E-9A5C-B2D98D654321}}
AppName=CantoFlow - 粵語流輸入
AppVersion=1.0.0
AppPublisher=Kanaoda
DefaultDirName={autopf}\Kanaoda\CantoFlow
DefaultGroupName=CantoFlow
AllowNoIcons=yes
OutputDir=..\dist
OutputBaseFilename=CantoFlow_Setup_v1.0.0
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\CantoFlow.exe
Compression=lzma
SolidCompression=yes
WizardStyle=modern dark includetitlebar hidebevels
WizardImageFile=wizard_banner.png
WizardSmallImageFile=wizard_mark.png
WizardImageBackColor=#111318
WizardSmallImageBackColor=#111318

[Languages]
Name: "chinesetraditional"; MessagesFile: "ChineseTraditional.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\CantoFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\CantoFlow"; Filename: "{app}\CantoFlow.exe"
Name: "{group}\{cm:UninstallProgram,CantoFlow}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CantoFlow"; Filename: "{app}\CantoFlow.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CantoFlow.exe"; Description: "{cm:LaunchProgram,CantoFlow}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 確保解除安裝時，若用戶不選擇刪除模型，這些資料夾會被保留
Type: filesandordirs; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('您是否要連同已下載的語言模型（約 1-5GB）一併刪除？' + #13#10 + '如果不刪除，下次安裝時可直接使用。', mbConfirmation, MB_YESNO) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\CantoFlow\models'), True, True, True);
      DelTree(ExpandConstant('{userappdata}\CantoFlow'), True, True, True);
    end;
  end;
end;

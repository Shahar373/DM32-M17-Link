; SPDX-License-Identifier: MIT
; Per-user installer (no administrator rights). Build the folder first: tools/windows/studio/build.py
; Then:  ISCC.exe windows\studio\M17LinkStudio.iss
[Setup]
AppId={{6F1C9C7E-3B4B-4C55-9C1E-6A1E0B7D3F21}
AppName=M17Link Studio
AppVersion=0.3.0
DefaultDirName={localappdata}\Programs\M17LinkStudio
DefaultGroupName=M17Link Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\..\build\studio-dist
OutputBaseFilename=M17LinkStudio-Setup
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
; refuse to install over, or remove, a running Studio
AppMutex=M17LinkStudio
; the user's data (%LOCALAPPDATA%\M17Link) is not part of the program and is never removed

[Languages]
Name: "he"; MessagesFile: "compiler:Languages\Hebrew.isl"

[InstallDelete]
; an upgrade leaves no library of the older version behind
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\build\studio-dist\M17LinkStudio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Icons]
Name: "{group}\M17Link Studio"; Filename: "{app}\M17LinkStudio.exe"
Name: "{group}\M17Link Studio (הדגמה)"; Filename: "{app}\M17LinkStudio.exe"; Parameters: "--demo"
Name: "{userdesktop}\M17Link Studio"; Filename: "{app}\M17LinkStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\M17LinkStudio.exe"; Description: "{cm:LaunchProgram,M17Link Studio}"; Flags: nowait postinstall skipifsilent

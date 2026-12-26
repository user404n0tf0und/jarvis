; JARVIS installer. Build: installer/build.sh (or: makensis -DVERSION=1.0.0 installer/jarvis.nsi)
Unicode true
!include MUI2.nsh
!include LogicLib.nsh
!include nsDialogs.nsh
!include x64.nsh
!include FileFunc.nsh
!include Sections.nsh
!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\JARVIS"
Name "JARVIS"
OutFile "..\dist\JARVIS-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\JARVIS"
InstallDirRegKey HKCU "Software\JARVIS" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "JARVIS ${VERSION}"
ShowInstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "JARVIS"
VIAddVersionKey "FileDescription" "JARVIS Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "page404notfound"

Var City
Var CityBox
Var SetupFailed
Var Update        ; 1 = started by the app to update itself: no questions, only the progress window

!define MUI_ICON "..\jarvis\ui\app\jarvis.ico"
!define MUI_UNICON "..\jarvis\ui\app\jarvis.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Hello. I am JARVIS."
!define MUI_WELCOMEPAGE_TEXT "This installs the JARVIS voice assistant and app, and if you like the NOTFOUND desktop widgets.$\r$\n$\r$\nYou need internet and about 2 GB of free space. It takes 5 to 15 minutes, most of it downloading.$\r$\n$\r$\nWindows may ask for permission once or twice, for Microsoft's Visual C++ and for Rainmeter."
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!insertmacro MUI_PAGE_COMPONENTS
Page custom CityPage CityLeave
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE DirLeave
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE FinishPre
!define MUI_FINISHPAGE_TITLE "JARVIS is installed"
!define MUI_FINISHPAGE_TEXT "Next you need one free key from Groq, so Jarvis can understand you. The app asks for it in its first steps.$\r$\n$\r$\nAfter that, say: hey Jarvis."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start JARVIS"
!define MUI_FINISHPAGE_RUN_FUNCTION StartApp
!define MUI_FINISHPAGE_LINK "Get your free Groq key (console.groq.com/keys)"
!define MUI_FINISHPAGE_LINK_LOCATION "https://console.groq.com/keys"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!macro POWERSHELL
  ; this installer is 32-bit; the setup script has to see the real 64-bit Windows
  StrCpy $R9 "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
  ${If} ${RunningX64}
    StrCpy $R9 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
!macroend

!macro STOPJARVIS
  DetailPrint "Stopping JARVIS if it is running"
  System::Call 'kernel32::SetEnvironmentVariable(t "JDIR", t "$INSTDIR")'
  nsExec::Exec `"$R9" -NoProfile -ExecutionPolicy Bypass -Command "Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like ($$env:JDIR + '\venv\*') -or $$_.Path -like ($$env:JDIR + '\python\*') } | Stop-Process -Force; Start-Sleep 1"`
  Pop $0
!macroend

Section "JARVIS (voice assistant and app)" SecJarvis
  SectionIn RO
  !insertmacro POWERSHELL
  !insertmacro STOPJARVIS
  SetOverwrite on
  SetOutPath "$INSTDIR\jarvis"
  File /r /x __pycache__ "..\jarvis\*.*"
  SetOutPath "$INSTDIR\installer"
  File "setup.ps1"
  SetOutPath "$INSTDIR\docs"
  File "..\docs\*.md"
  SetOutPath "$INSTDIR"
  File "..\*.bat" "..\requirements.txt" "..\README.md" "..\THIRD-PARTY.md" "..\LICENSE"
  ; yours: never overwritten by an update
  SetOverwrite off
  File "..\config.json" "..\cues.json"
  SetOutPath "$INSTDIR\sounds"
  File "..\sounds\*.wav"
  SetOverwrite on
  SetOutPath "$INSTDIR"
  FileOpen $0 "$INSTDIR\.jarvis-install" w
  FileWrite $0 "${VERSION}"
  FileClose $0
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\JARVIS" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "JARVIS"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "page404notfound"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\jarvis\ui\app\jarvis.ico"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Section "NOTFOUND desktop (Rainmeter widgets, dock, island)" SecSkins
  SetOutPath "$INSTDIR\rainmeter"
  File /r "..\rainmeter\*.*"
SectionEnd

Section "-Setup"
  !insertmacro POWERSHELL
  StrCpy $1 ""
  ${If} ${SectionIsSelected} ${SecSkins}
    StrCpy $1 "-Skins"
  ${EndIf}
  DetailPrint "Downloading and setting up. This is the long part, get a coffee."
  nsExec::ExecToLog '"$R9" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\installer\setup.ps1" -Dir "$INSTDIR" -City "$City" $1'
  Pop $0
  ${If} $0 != 0
    StrCpy $SetupFailed "1"
    SetErrorLevel 2
    MessageBox MB_ICONEXCLAMATION "Setup did not finish. The reason is in the last lines of the list behind this message.$\r$\n$\r$\nRun Repair.bat in $INSTDIR to try again, nothing is lost." /SD IDOK
  ${EndIf}
  ${If} $Update != "1"
    CreateShortcut "$DESKTOP\JARVIS.lnk" "$INSTDIR\venv\Scripts\pythonw.exe" '"$INSTDIR\jarvis\app.py"' "$INSTDIR\jarvis\ui\app\jarvis.ico"
  ${EndIf}
  CreateDirectory "$SMPROGRAMS\JARVIS"
  CreateShortcut "$SMPROGRAMS\JARVIS\JARVIS.lnk" "$INSTDIR\venv\Scripts\pythonw.exe" '"$INSTDIR\jarvis\app.py"' "$INSTDIR\jarvis\ui\app\jarvis.ico"
  CreateShortcut "$SMPROGRAMS\JARVIS\Change keys.lnk" "$INSTDIR\Keys.bat"
  CreateShortcut "$SMPROGRAMS\JARVIS\Repair.lnk" "$INSTDIR\Repair.bat"
  ${If} $Update == "1"
    Call StartApp
  ${EndIf}
SectionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "JARVIS needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
  ${GetParameters} $0
  ${GetOptions} $0 "/CITY=" $City
  StrCpy $SetupFailed "0"
  StrCpy $Update "0"
  ClearErrors
  ${GetOptions} $0 "/UPDATE" $1
  ${IfNot} ${Errors}
    StrCpy $Update "1"
    SetAutoClose true
  ${EndIf}
  ; somebody who chose no widgets the first time doesn't want them now either
  ${If} ${FileExists} "$INSTDIR\.jarvis-install"
  ${AndIfNot} ${FileExists} "$INSTDIR\rainmeter\*.*"
    !insertmacro UnselectSection ${SecSkins}
  ${EndIf}
FunctionEnd

Function SkipOnUpdate
  ${If} $Update == "1"
    Abort
  ${EndIf}
FunctionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecJarvis} "The assistant, the app with globe, cameras, lights and media, and a British voice."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecSkins} "Installs Rainmeter if you don't have it, plus the NOTFOUND widgets. If you already have them, your settings and dock stay."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function CityPage
  Call SkipOnUpdate
  !insertmacro MUI_HEADER_TEXT "Where do you live?" "For the weather, the rain radar and space station alerts."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 12u "City:"
  Pop $0
  ${NSD_CreateText} 0 14u 60% 13u "$City"
  Pop $CityBox
  ${NSD_CreateLabel} 0 36u 100% 30u "You can leave this empty and fill it in later. The weather widget on the desktop uses Buienradar, so that one only works well in the Netherlands."
  Pop $0
  ${NSD_SetFocus} $CityBox
  nsDialogs::Show
FunctionEnd

Function CityLeave
  ${NSD_GetText} $CityBox $City
  ; the name goes on a command line, so characters that mean something there are left out
  StrCpy $1 ""
  StrCpy $2 0
  ${Do}
    StrCpy $3 $City 1 $2
    ${If} $3 == ""
      ${ExitDo}
    ${EndIf}
    StrCmp $3 '"' skip
    StrCmp $3 "`" skip
    StrCmp $3 "$$" skip
    StrCmp $3 "\" skip
    StrCmp $3 ";" skip
    StrCmp $3 "&" skip
    StrCmp $3 "|" skip
      StrCpy $1 "$1$3"
    skip:
    IntOp $2 $2 + 1
  ${Loop}
  StrCpy $City $1
FunctionEnd

Function DirLeave
  ; never mix with other files: a folder that is in use and isn't ours gets its own JARVIS folder inside
  ${IfNot} ${FileExists} "$INSTDIR\.jarvis-install"
  ${AndIfNot} ${FileExists} "$INSTDIR\jarvis\main.py"
    ${DirState} "$INSTDIR" $0
    ${If} $0 == 1
      StrCpy $INSTDIR "$INSTDIR\JARVIS"
    ${EndIf}
  ${EndIf}
FunctionEnd

Function FinishPre
  ${If} $SetupFailed == "1"
  ${OrIf} $Update == "1"
    Abort
  ${EndIf}
FunctionEnd

Function StartApp
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\venv\Scripts\pythonw.exe" "$INSTDIR\jarvis\app.py"'
FunctionEnd

Section "Uninstall"
  !insertmacro POWERSHELL
  !insertmacro STOPJARVIS
  ; only what the installer made, never the whole folder blindly
  RMDir /r "$INSTDIR\jarvis"
  RMDir /r "$INSTDIR\venv"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\models"
  RMDir /r "$INSTDIR\cache"
  RMDir /r "$INSTDIR\installer"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\rainmeter"
  Delete "$INSTDIR\Keys.bat"
  Delete "$INSTDIR\Repair.bat"
  Delete "$INSTDIR\Start-Jarvis.bat"
  Delete "$INSTDIR\Stop-Jarvis.bat"
  Delete "$INSTDIR\Debug-Jarvis.bat"
  Delete "$INSTDIR\Link-Lamps.bat"
  Delete "$INSTDIR\Discord-Bot.bat"
  Delete "$INSTDIR\Remote-Access.bat"
  Delete "$INSTDIR\Claude-Code.bat"
  Delete "$INSTDIR\requirements.txt"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\THIRD-PARTY.md"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\.jarvis-install"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete your own things: keys, lamps, protocols, songs, settings and conversation history?" /SD IDNO IDNO keep
    Delete "$INSTDIR\keys.json"
    Delete "$INSTDIR\.spotify_token"
    Delete "$INSTDIR\discord.json"
    Delete "$INSTDIR\phone.json"
    Delete "$INSTDIR\remote.json"
    Delete "$INSTDIR\Phone-link.txt"
    Delete "$INSTDIR\devices.json"
    Delete "$INSTDIR\tinytuya.json"
    Delete "$INSTDIR\tuya-raw.json"
    Delete "$INSTDIR\snapshot.json"
    Delete "$INSTDIR\claude_path.txt"
    Delete "$INSTDIR\modes.json"
    Delete "$INSTDIR\memory.json"
    Delete "$INSTDIR\zones.json"
    Delete "$INSTDIR\layouts.json"
    Delete "$INSTDIR\app.json"
    Delete "$INSTDIR\songs.json"
    RMDir /r "$INSTDIR\songs"
    Delete "$INSTDIR\config.json"
    Delete "$INSTDIR\config.bak.json"
    Delete "$INSTDIR\cues.json"
    RMDir /r "$INSTDIR\sounds"
    RMDir /r "$INSTDIR\logs"
  keep:
  Delete "$INSTDIR\Uninstall.exe"
  SetOutPath "$TEMP"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\JARVIS.lnk"
  RMDir /r "$SMPROGRAMS\JARVIS"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "JARVIS"
  DeleteRegKey HKCU "${UNKEY}"
  DeleteRegKey HKCU "Software\JARVIS"
  MessageBox MB_OK "JARVIS is gone. Rainmeter and the widgets are still there. You can remove those in Windows Settings, Apps." /SD IDOK
SectionEnd

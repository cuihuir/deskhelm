; Per-user installer. tools/build-windows-installer.py supplies the defines.
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"

!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\DeskHelm"

Name "DeskHelm"
OutFile "${OUTPUT}"
; Fixed, so removing the folder can never remove anything else.
InstallDir "$LOCALAPPDATA\Programs\DeskHelm"
BrandingText "DeskHelm ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "DeskHelm"
VIAddVersionKey "FileDescription" "DeskHelm Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "MIT License"

!define MUI_ICON "${STAGE}\deskhelm.ico"
!define MUI_UNICON "${STAGE}\deskhelm.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\deskhelm-desktop.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
; NSIS follows the Windows display language, and falls back to the first one.
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

LangString NeedWindows ${LANG_SIMPCHINESE} "DeskHelm 需要 64 位 Windows 10 或更高版本。"
LangString NeedWindows ${LANG_ENGLISH} "DeskHelm needs 64-bit Windows 10 or later."
LangString Busy ${LANG_SIMPCHINESE} "无法替换正在使用的文件。请退出 DeskHelm 后重试。"
LangString Busy ${LANG_ENGLISH} "Files are in use. Quit DeskHelm and try again."

; Stop our own processes, found by their folder. The proxy inside a running
; Codex app is left alone: ending it would end the user's work.
!macro StopOwn
  DetailPrint "DeskHelm ..."
  ; This installer is 32-bit, and there Get-Process hides 64-bit paths.
  nsExec::Exec `powershell.exe -NoProfile -NonInteractive -Command "$$d = '$INSTDIR\'; Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith($$d, 'OrdinalIgnoreCase') -and $$_.Name -notlike 'deskhelm-codex*' -and $$_.Name -ne 'uninstall.exe' } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force }; Start-Sleep -Milliseconds 700"`
  Pop $0
!macroend

; Windows lets a running program be renamed, though not replaced.
!macro SetAsideProxy
  Delete "$INSTDIR\deskhelm-codex.*.old"
  ${If} ${FileExists} "$INSTDIR\deskhelm-codex.exe"
    Delete "$INSTDIR\deskhelm-codex.exe"
    ${If} ${FileExists} "$INSTDIR\deskhelm-codex.exe"
      System::Call 'kernel32::GetTickCount() i .r1'
      ClearErrors
      Rename "$INSTDIR\deskhelm-codex.exe" "$INSTDIR\deskhelm-codex.$1.old"
    ${EndIf}
  ${EndIf}
!macroend

; An update started from the manager opens it again, whatever the outcome.
!macro Reopen
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $R1
  ${IfNot} ${Errors}
    StrCpy $R2 "--background"
    ClearErrors
    ${GetOptions} $R0 "/SERVICE" $R1
    ${IfNot} ${Errors}
      StrCpy $R2 "$R2 --start-service"
    ${EndIf}
    Exec '"$INSTDIR\deskhelm-desktop.exe" $R2'
  ${EndIf}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "$(NeedWindows)" /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\DeskHelm"
FunctionEnd

Section
  !insertmacro StopOwn
  ; A runtime in use cannot be renamed. Find out before anything is changed.
  RMDir /r "$INSTDIR\python.old"
  ${If} ${FileExists} "$INSTDIR\python\python.exe"
    ClearErrors
    Rename "$INSTDIR\python" "$INSTDIR\python.old"
    ${If} ${Errors}
      MessageBox MB_ICONSTOP "$(Busy)" /SD IDOK
      !insertmacro Reopen
      SetErrorLevel 3
      Abort
    ${EndIf}
  ${EndIf}
  !insertmacro SetAsideProxy
  ; An upgrade must not leave modules of the earlier version behind.
  RMDir /r "$INSTDIR\python.old"
  RMDir /r "$INSTDIR\app"
  ClearErrors
  SetOutPath "$INSTDIR"
  File /r "${STAGE}\files\*.*"
  File "${STAGE}\deskhelm.ico"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "$(Busy)" /SD IDOK
    SetErrorLevel 3
    Abort
  ${EndIf}
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortcut "$SMPROGRAMS\DeskHelm.lnk" "$INSTDIR\deskhelm-desktop.exe" "" "$INSTDIR\deskhelm.ico"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "DeskHelm"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL}" "Publisher" "cuihuir"
  WriteRegStr HKCU "${UNINSTALL}" "URLInfoAbout" "https://github.com/cuihuir/deskhelm"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\deskhelm.ico"
  WriteRegStr HKCU "${UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTALL}" "EstimatedSize" ${SIZE_KB}
  !insertmacro Reopen
SectionEnd

Section "Uninstall"
  ; Only values that still point at this copy are ours.
  ReadRegStr $0 HKCU "Environment" "CODEX_CLI_PATH"
  ${If} $0 == "$INSTDIR\deskhelm-codex.exe"
    DeleteRegValue HKCU "Environment" "CODEX_CLI_PATH"
    SendMessage ${HWND_BROADCAST} ${WM_SETTINGCHANGE} 0 "STR:Environment" /TIMEOUT=2000
  ${EndIf}
  ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "DeskHelm"
  StrLen $1 "$\"$INSTDIR\"
  StrCpy $2 $0 $1
  ${If} $2 == "$\"$INSTDIR\"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "DeskHelm"
  ${EndIf}
  !insertmacro StopOwn
  !insertmacro SetAsideProxy
  Delete /REBOOTOK "$INSTDIR\deskhelm-codex.*.old"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\python.old"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\deskhelm-desktop.exe"
  Delete "$INSTDIR\deskhelm-cert.exe"
  Delete "$INSTDIR\deskhelm-tunnel.exe"
  Delete "$INSTDIR\deskhelm.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\DeskHelm.lnk"
  DeleteRegKey HKCU "${UNINSTALL}"
  ; Pairings and settings stay in %LOCALAPPDATA%\DeskHelm for a reinstall.
SectionEnd

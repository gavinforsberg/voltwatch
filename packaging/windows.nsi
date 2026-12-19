Unicode true
RequestExecutionLevel user
ManifestSupportedOS all
SetCompressor /SOLID lzma
Name "Voltwatch"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Voltwatch"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Voltwatch"
VIAddVersionKey "FileDescription" "Voltwatch UPS monitor setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Voltwatch contributors"

!include "MUI2.nsh"
!include "x64.nsh"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Voltwatch"
!define RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define MUI_ICON "${APPDIR}\_internal\voltwatch.ico"
!define MUI_UNICON "${APPDIR}\_internal\voltwatch.ico"
!define MUI_WELCOMEPAGE_TEXT "This installs Voltwatch for your Windows account. Python is included.$\r$\n$\r$\nYour connection settings and history are kept separately in $LOCALAPPDATA\Voltwatch."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Voltwatch.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!macro CheckRunning
    FindWindow $0 "VoltwatchTrayWindow"
    ${If} $0 == 0
        IfFileExists "$INSTDIR\Voltwatch.exe" 0 ready
        ClearErrors
        FileOpen $0 "$INSTDIR\Voltwatch.exe" a
        IfErrors busy
        FileClose $0
        Goto ready
    ${EndIf}
    busy:
        MessageBox MB_OK|MB_ICONEXCLAMATION "Exit Voltwatch from the system tray before continuing." /SD IDOK
        Abort
    ready:
!macroend

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "Voltwatch requires 64-bit Windows." /SD IDOK
        Abort
    ${EndIf}
    SetRegView 64
    !insertmacro CheckRunning
FunctionEnd

Function un.onInit
    SetRegView 64
    !insertmacro CheckRunning
FunctionEnd

Section "Voltwatch"
    SetOutPath "$INSTDIR"
    File /r "${APPDIR}\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\Voltwatch.lnk" "$INSTDIR\Voltwatch.exe"
    CreateShortcut "$DESKTOP\Voltwatch.lnk" "$INSTDIR\Voltwatch.exe"

    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Voltwatch"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\Voltwatch.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
    ReadRegStr $0 HKCU "${RUN_KEY}" "Voltwatch"
    ${If} $0 == '"$INSTDIR\Voltwatch.exe" --tray'
    ${OrIf} $0 == '$INSTDIR\Voltwatch.exe --tray'
        DeleteRegValue HKCU "${RUN_KEY}" "Voltwatch"
    ${EndIf}
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    Delete "$SMPROGRAMS\Voltwatch.lnk"
    Delete "$DESKTOP\Voltwatch.lnk"
    !include "${MANIFEST}"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd

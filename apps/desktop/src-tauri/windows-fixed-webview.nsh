!macro NSIS_HOOK_POSTINSTALL
  ; WebView2 places its renderer in an AppContainer. Grant only the runtime
  ; directory the read/execute access required by Microsoft's deployment rules.
  ExecWait '"$SYSDIR\icacls.exe" "$INSTDIR\WebView2Fixed" /grant "*S-1-15-2-1:(OI)(CI)(RX)" "*S-1-15-2-2:(OI)(CI)(RX)"' $0
  ${If} $0 != 0
    Abort "Could not grant renderer access to the bundled WebView2 runtime."
  ${EndIf}
!macroend

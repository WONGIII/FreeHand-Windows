; NSIS installer hooks. The installed copy gets resources/package-type = nsis so the app knows it may install
; updates in place (an unpacked or zipped copy has no such marker and updates by official download instead).
!macro customInstall
  FileOpen $0 "$INSTDIR\resources\package-type" w
  FileWrite $0 "nsis"
  FileClose $0
!macroend

!macro customUnInstall
  Delete "$INSTDIR\resources\package-type"
!macroend

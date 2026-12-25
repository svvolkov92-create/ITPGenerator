; До 0.23 модуль схемы был одним файлом рядом с программой; теперь — папка engine.
; Прежние файлы модуля убираются перед копированием новых, чтобы версии не смешались.
!macro NSIS_HOOK_PREINSTALL
  Delete "$INSTDIR\itp-engine.exe"
  RMDir /r "$INSTDIR\engine"
!macroend

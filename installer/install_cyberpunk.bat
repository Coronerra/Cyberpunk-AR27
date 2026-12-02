@echo off
rem Cyberpunk AR27 installer (add-on to AR27). Put the unpacked zip's contents into your AR27 folder, then
rem double-click this file. Options: -CheckOnly (change nothing), -NoPrompt.
set "PS1=%~dp0cyberpunk\installer\install_cyberpunk.ps1"
if not exist "%PS1%" set "PS1=%~dp0install_cyberpunk.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
pause

@echo off
rem Copies the BossSequenceAlerts addon into ..\..\_retail_\Interface\AddOns\BossSequenceAlerts.
rem Then /reload in game. Pass another AddOns folder as the first argument to override.
cd /d "%~dp0"
set "ADDONS=%~1"
if "%ADDONS%"=="" set "ADDONS=..\..\_retail_\Interface\AddOns"
if not exist "%ADDONS%" (
  echo WoW AddOns folder not found: %ADDONS%
  exit /b 1
)
set "DEST=%ADDONS%\BossSequenceAlerts"
if not exist "%DEST%" mkdir "%DEST%"
copy /y "BossSequenceAlerts\*.toc" "%DEST%\" >nul || exit /b 1
copy /y "BossSequenceAlerts\*.lua" "%DEST%\" >nul || exit /b 1
echo Installed BossSequenceAlerts into %DEST%

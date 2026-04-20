@echo off
REM --------------------------------------------------------------
REM  Claude Voice Alarm - Windows Task Scheduler installer
REM  Must be run as Administrator.
REM --------------------------------------------------------------

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo This script must be run as Administrator.
    echo Right-click setup_task.bat and choose "Run as administrator".
    pause
    exit /b 1
)

REM --- Edit these to change the alarm time ----------------------
set ALARM_TIME=07:00
set WAKE_TIME=06:59
REM --------------------------------------------------------------

set SCRIPT_DIR=%~dp0
REM Strip trailing backslash for quoting cleanliness.
if "%SCRIPT_DIR:~-1%"=="\" set SCRIPT_DIR=%SCRIPT_DIR:~0,-1%

REM Use pythonw.exe to avoid a console window at boot. Swap to
REM python.exe if you want to see output during debugging.
set PYTHON_EXE=pythonw.exe

set ALARM_TASK=ClaudeVoiceAlarm
set WAKE_TASK=ClaudeVoiceAlarmWake

echo.
echo Creating scheduled task "%ALARM_TASK%" at %ALARM_TIME% daily...
schtasks /Create /F /SC DAILY /ST %ALARM_TIME% ^
    /TN "%ALARM_TASK%" ^
    /TR "\"%PYTHON_EXE%\" \"%SCRIPT_DIR%\claude_voice_alarm.py\""
if %errorlevel% neq 0 (
    echo Failed to create alarm task.
    pause
    exit /b 1
)

echo.
echo Creating wake task "%WAKE_TASK%" at %WAKE_TIME% daily...
schtasks /Create /F /SC DAILY /ST %WAKE_TIME% ^
    /TN "%WAKE_TASK%" ^
    /TR "cmd /c exit"
if %errorlevel% neq 0 (
    echo Failed to create wake task.
    pause
    exit /b 1
)

echo.
echo ==============================================================
echo  Tasks created successfully.
echo.
echo  IMPORTANT: Windows does not let schtasks.exe set the
echo  "Wake the computer to run this task" flag. You must enable
echo  it manually for BOTH tasks:
echo.
echo    1. Open Task Scheduler (taskschd.msc)
echo    2. Find "%WAKE_TASK%" and "%ALARM_TASK%"
echo    3. For each task: Properties -> Conditions tab
echo    4. Check "Wake the computer to run this task"
echo    5. Click OK
echo.
echo  To uninstall later, run:
echo    schtasks /Delete /TN "%ALARM_TASK%" /F
echo    schtasks /Delete /TN "%WAKE_TASK%" /F
echo ==============================================================
echo.
pause

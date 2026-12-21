@echo off
rem Toggle pause: if optimizer\PAUSE exists the loop waits; double-click again to resume.
cd /d "%~dp0"
if exist PAUSE (
  del PAUSE
  echo Resumed. The loop continues on its next check.
) else (
  echo pause> PAUSE
  echo Paused. The current round finishes first, then the loop waits.
)
timeout /t 5

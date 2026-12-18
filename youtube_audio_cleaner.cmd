@echo off
rem Starts youtube_audio_cleaner.py with uv and passes on all arguments.
rem Without arguments (for example on double-click) the script asks for video IDs.
setlocal
where uv >nul 2>nul
if errorlevel 1 (
    echo uv was not found. Install it from https://docs.astral.sh/uv/
    set "code=1"
) else (
    uv run "%~dp0youtube_audio_cleaner.py" %*
    call set "code=%%errorlevel%%"
)
rem Keep the window open after a double-click.
if "%~1"=="" pause
exit /b %code%

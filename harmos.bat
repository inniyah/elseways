@ECHO OFF

set HARMOS_BIN=w32

IF EXIST bin\w64\harmos.exe (
    IF /I "%PROCESSOR_ARCHITECTURE%" == "amd64" (
        set HARMOS_BIN=w64
    )
    IF /I "%PROCESSOR_ARCHITEW6432%" == "amd64" (
        set HARMOS_BIN=w64
    )
)

start bin\%HARMOS_BIN%\harmos.exe "-u$HOME\My Games\Harmos" -gstdout.txt %*

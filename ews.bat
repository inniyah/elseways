@ECHO OFF

set EWS_BIN=w32

IF EXIST bin\w64\ews.exe (
    IF /I "%PROCESSOR_ARCHITECTURE%" == "amd64" (
        set EWS_BIN=w64
    )
    IF /I "%PROCESSOR_ARCHITEW6432%" == "amd64" (
        set EWS_BIN=w64
    )
)

start bin\%EWS_BIN%\ews.exe "-u$HOME\My Games\Elseways" -gstdout.txt %*

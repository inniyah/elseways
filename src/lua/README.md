Lua 5.4.7, the library only (no `lua.c` interpreter, no tests), from
https://github.com/lua/lua at the tag v5.4.7, unchanged. CMake builds it
into the engine unless `-DHARMOS_SYSTEM_LUA=ON` (see the README at the
top). The os library uses POSIX on Unix (`LUA_USE_POSIX`); no C modules
are loaded at run time.

Copyright (C) 1994-2024 Lua.org, PUC-Rio, under the MIT license: see the
end of `lua.h`.

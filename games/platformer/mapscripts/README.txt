Map scripts: NAME.lua returns mapscript { on = { load = function(ev) ... end } },
the answers to the signals of the maps that r_preparemap gives this script
(load, enter, leave, and those of the game rules: counter_NAME_max,
clock_NAME_done, win, lose...). They run in the main state, at once, and may
change the game with the engine and game tables. See docs/actors.md.

-- Levels along a path, seen from the side, in the manner of Klonoa or Golden
-- Axe: left and right go along the path, up and down across it, within its
-- width. The map's -art.cfg gives the path as mappath ("x1 y1 x2 y2 ...",
-- points on the ground) and its width as mappathwidth; see
-- tools/examples/path_level.py, which writes both.

local e = engine

local function onpath()
	e.profile_side()
	-- variables are set by assigning them, commands are called
	e.moveprofile = 3
	-- aliases come to Lua as functions: getalias gives their text
	e.movepathwidth = tonumber(e.getalias("mappathwidth")) or 32
	e.movepath(e.getalias("mappath"))
	e.campitch = -12
	e.camdist = 150
	e.camheight = 12
	e.airjumps = 1
end

e.r_mapscript_signal("enter", handler(onpath))
e.r_mapscript_signal("load", handler(onpath))

-- Levels along a path, seen from the side, in the manner of Klonoa or Golden
-- Axe: left and right go along the path, up and down across it, within its
-- width. The map's -art.cfg gives the path as mappath ("x1 y1 x2 y2 ...",
-- points on the ground) and its width as mappathwidth; or, for paths that
-- meet in squares where the player chooses where to go next, mapgraph, a
-- script of movenode and moveedge commands. tools/examples/path_level.py
-- and path_graph.py write them.

local e = engine

local function onpath()
	e.profile_side()
	-- variables are set by assigning them, commands are called
	e.moveprofile = 3
	-- aliases come to Lua as functions: getalias gives their text
	e.movepathwidth = tonumber(e.getalias("mappathwidth")) or 32
	if e.getalias("mapgraph") ~= "" then
		e.mapgraph() -- squares and the paths between them: movenode, moveedge
	else
		e.movepath(e.getalias("mappath"))
	end
	-- a long lens: narrow and from far away, the view is nearly flat, as a
	-- drawing, and walls cut open by camcut show square sections
	e.camfov = 35
	e.campitch = -5
	e.camdist = 520
	e.movenodedist = 380
	e.camheight = 12
	e.airjumps = 1
	e.camcollide = 1
	e.camcut = 1 -- walls between the camera and the path don't hide the player: indoors only
end

e.r_mapscript_signal("enter", handler(onpath))
e.r_mapscript_signal("load", handler(onpath))

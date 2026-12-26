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
	-- maphour in the -art.cfg: day and night go by, from that hour; street
	-- lamps (light group 1) and windows (group 2) are lit at night, and so
	-- are the lit windows and lamps of config/materials.cfg
	local hour = tonumber(e.getalias("maphour"))
	if hour then
		daynight_lights(1, 160, 0xFFDCAA, 18.5, 6.5)
		daynight_lights(2, 64, 0xFFC882, 18.5, 6.5)
		daynight_glow("ventana_luz", 1.6, 1.15, 0.6, 18.5, 6.5)
		daynight_glow("lampara", 1.5, 1.5, 1.4, 18.5, 6.5)
		-- the window and lamp models of tools/tiled_side.py, lit at night
		for model in string.gmatch((e.getalias("mapglows") or "") .. " " .. (e.getalias("mapwindows") or ""), "%S+") do
			daynight_modelglow(model, 450, 18.5, 6.5)
		end
		daynight_start(600000, hour)
		daynight_set(hour)
	end
end

e.r_mapscript_signal("enter", handler(onpath))
e.r_mapscript_signal("load", handler(onpath))

-- Levels along a path, seen from the side, in the manner of Klonoa or Golden
-- Axe: left and right go along the path, up and down across it, within its
-- width. The map's -art.cfg gives the path as mappath ("x1 y1 x2 y2 ...",
-- points on the ground) and its width as mappathwidth; or, for paths that
-- meet in squares where the player chooses where to go next, mapgraph, a
-- script of movenode and moveedge commands; and mapfloor, the floors
-- ("x1 y1 z1 ...", see movefloor). tools/examples/path_level.py and
-- path_graph.py, and tools/tiled_*.py, write them.

local e = engine

local function onpath()
	e.profile_side()
	-- variables are set by assigning them, commands are called
	e.moveprofile = 3
	-- the camera's inertia: following the player, turning on the bends, up
	-- in the squares, in and out of the buildings (profile_side's 120 is quick
	-- for the paths' long lens)
	e.camsmooth = 300
	-- aliases come to Lua as functions: getalias gives their text
	e.movepathwidth = tonumber(e.getalias("mappathwidth")) or 32
	e.movecamleft = 0 -- mapgraph may say otherwise
	if e.getalias("mapgraph") ~= "" then
		e.mapgraph() -- squares and the paths between them: movenode, moveedge
	else
		e.movepath(e.getalias("mappath"))
	end
	-- the floors of the level (tools/tiled_*.py), for the view cut: what is
	-- lower than the floor under the player isn't cut. Kept by the engine
	-- until another map: the alias emptied, as aliases outlive the level
	local floors = e.getalias("mapfloor") or ""
	if floors ~= "" then
		e.movefloor(floors)
		e.mapfloor = ""
	end
	-- how the level is seen off its paths (mapview): "storey", a building
	-- by storeys, from above, cut at the top of the player's storey; or as
	-- the chase camera sees it. Kept by level, as the floors
	view_by_map = view_by_map or {}
	local view = e.getalias("mapview") or ""
	if view ~= "" then
		view_by_map[e.r_mapname()] = view
		e.mapview = ""
	end
	-- (the interior view, with no paths: the map is all one building; its
	-- buildings in a map with paths, movezone, say their own storeys)
	-- mapview may also name the view where the player is on no site of
	-- the map (viewdefault): "interior" or "area"; its yards, buildings,
	-- squares and paths say their own (movezone, movenode, moveedge)
	local mview = view_by_map[e.r_mapname()] or ""
	if mview == "storey" or mview == "interior" then
		e.interiorstorey = tonumber(e.getalias("mapstorey")) or 44
	else
		e.interiorstorey = 0
	end
	e.viewdefault = (mview == "storey" and "interior") or (mview == "area" and "area") or ""
	-- each of the view's modes has its own camera (side*, path*, area*,
	-- yard*, interior*: src/rpggame/rpgview.cpp). Their defaults are a long
	-- lens on the paths: narrow and from far away, the view is nearly flat,
	-- as a drawing, and walls cut open (sidecut) show square sections
	e.airjumps = 1
	e.camcollide = 1
	-- maphour in the -art.cfg: day and night go by, from that hour; street
	-- lamps (light group 1) and windows (group 2) are lit at night, and so
	-- are the lit windows and lamps of config/materials.cfg
	local hour = tonumber(e.getalias("maphour"))
	if hour then
		daynight_lights(1, 160, 0xFFDCAA, 18.5, 6.5)
		daynight_lights(2, 64, 0xFFC882, 18.5, 6.5)
		daynight_glow("lit_window", 1.6, 1.15, 0.6, 18.5, 6.5)
		daynight_glow("lamp", 1.5, 1.5, 1.4, 18.5, 6.5)
		-- the window and lamp models of tools/tiled_side.py, lit at night
		for model in string.gmatch((e.getalias("mapglows") or "") .. " " .. (e.getalias("mapwindows") or ""), "%S+") do
			daynight_modelglow(model, 450, 18.5, 6.5)
		end
		daynight_start(600000, hour)
		-- the level's hour, unless the player came in through a door: the
		-- day goes on from one level to the next
		if not doors_arrived then daynight_set(hour) end
	end
	doors_arrived = false
	-- the doors to other levels (tools/tiled_side.py: door): mapdoors is
	-- "x1 y1 x2 y2 map dest; ..." for each, where the player is against it.
	-- Kept by level, and the alias emptied, as aliases outlive the level and
	-- another may have none
	-- (this runs as the level is loaded and as it is entered: read once)
	doors_by_map = doors_by_map or {}
	local text = e.getalias("mapdoors") or ""
	if text ~= "" then
		local list = {}
		for x1, y1, x2, y2, map, dest in string.gmatch(text, "(%S+) (%S+) (%S+) (%S+) (%S+) (%S+);?") do
			list[#list + 1] = { x1 = tonumber(x1), y1 = tonumber(y1), x2 = tonumber(x2), y2 = tonumber(y2),
				map = map, dest = tonumber(dest) }
		end
		doors_by_map[e.r_mapname()] = list
		e.mapdoors = ""
	end
	local list = doors_by_map[e.r_mapname()]
	if list and #list > 0 then e.r_timer("doors", 100, "luacall doors_check", "") end
end

-- Through a door: against it, at the edge of the path, for a moment (as
-- pushing it), and the next level is loaded, the player at the door there
-- whose number dest is.
-- Not again until the player has been away from the doors' edge of the path
-- half a second: one who comes in still pushing would go straight back out.
local door_held, door_away = 0, 500
function doors_check()
	if e.r_gamestate() ~= 0 then return false end
	local list = doors_by_map and doors_by_map[e.r_mapname()]
	if not list or #list == 0 then return true end
	local pos = e.r_get_pos("player")
	local x, y = tonumber(e.at(pos, 0)), tonumber(e.at(pos, 1))
	if not x or not y then return true end -- dead: nowhere
	for _, d in ipairs(list) do
		if x >= d.x1 and x <= d.x2 and y >= d.y1 and y <= d.y2 then
			if door_away < 500 then door_away = 0; return true end
			door_held = door_held + 100
			if door_held >= 300 then
				door_held, door_away = 0, 0
				doors_arrived = true
				e.r_teleport("player", d.dest, d.map)
			end
			return true
		end
	end
	door_held, door_away = 0, door_away + 100
	return true
end

return mapscript { on = { enter = onpath, load = onpath } }

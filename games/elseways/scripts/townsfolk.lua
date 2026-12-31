-- People with a day of their own: where each is at each hour, walking there
-- along the map's ways (its waypoints, tools/tiled_ways.py: the paths, the
-- squares, in and out of the buildings' doors and up their stairs), and
-- what they say in passing when the player is near.
--
-- A type built on it gives, besides its dialogue:
--   routine = { { 6, "inn" }, { 9, "village", 48 }, { 17, "inn" } }
--       from each hour (of the day of config/rpg/utilities/daynight.lua;
--       noon if the map has none), the place it goes to: a name of the
--       map's places (world.place: a square, a building, "NAME door", a
--       location); with a radius, it walks about there
--   chatter = { "a line", ... }   said now and then, when the player is near
--   greeting = "a line"           said when the player comes near
-- Where it is going is in its memory, so saved games keep it.

local function placeat(routine, hour)
	local got = routine[#routine]      -- before the first hour: the last of the day before
	for _, r in ipairs(routine) do
		if hour >= r[1] then got = r end
	end
	return got
end

local function near(self, dist)
	local p, me = world.player(), self:pos()
	if not p or not me then return false end
	local pp = world.pos(p)
	return pp and math.abs(pp.z - me.z) < 48 and math.sqrt((pp.x - me.x) ^ 2 + (pp.y - me.y) ^ 2) < dist
end

return actor {
	base = "default critter",

	think = function(self)
		local def = self.def
		local mem = self.mem
		mem.saidat = mem.saidat or 0
		while true do
			-- where it should be now
			local hour = daynight_hour and daynight_hour() or 12
			local r = def.routine and placeat(def.routine, hour)
			if r and (r[2] ~= mem.going or (not mem.there and world.time() - (mem.since or 0) > 30000)) then
				-- (on its way for long: asked again, from where it is)
				mem.going, mem.there, mem.since = r[2], false, world.time()
				self:go(r[2])
			elseif r and mem.there and r[3] and self:intent() == "" then
				self:wander(r[2], r[3])
			end

			-- talk in passing
			if near(self, 160) then
				if not mem.greeted and def.greeting then
					mem.greeted = true
					self:say(def.greeting)
					mem.saidat = world.time()
				elseif def.chatter and world.time() - mem.saidat > self:rand(15000, 30000) then
					self:say(def.chatter[self:rand(1, #def.chatter)])
					mem.saidat = world.time()
				end
			elseif not near(self, 320) then
				mem.greeted = false
			end
			wait(1)
		end
	end,

	on = {
		arrived = function(self, ev) self.mem.there = true end,
	},
}

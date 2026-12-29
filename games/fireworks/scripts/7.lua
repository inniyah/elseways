-- The player: carries fireworks from the start. Levels are tools/experience.lua's
-- (none in this game: it has no tools).
return actor {
	on = {
		spawn = function(self) self:give("0", 1, self.id, true) end,
	},
}

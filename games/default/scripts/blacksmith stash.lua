-- The blacksmith's chest: what he sells (scripts/blacksmith.lua finds it by its type).
return actor {
	base = "default container",
	on = {
		spawn = function(self)
			self:give("dagger", 50)
			self:give("shortsword", 5)
			self:give("money", 400)
		end,
	},
}

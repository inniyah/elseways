-- The keg: five units of juice and some yeast make a drink in a minute.
-- mem.brewing: 0 (empty), 1 (brewing), 2 (ready); mem.brew: what's in it.

local combos = {
	{ "grape juice", "wine" },
	{ "apple juice", "apple cider" },
	{ "strawberry juice", "strawberry cider" },
}
local nodes = { [0] = "main", "brewing", "brewed" }

return actor {
	talk = function(self) return nodes[self.mem.brewing or 0] or "main" end,

	on = {
		timer = function(self, ev)
			if ev.name == "brewed" then self.mem.brewing = 2 end
		end,
	},

	dialogue = {
		main = {
			text = "[The keg stands before you, empty and ready to be used.\nFrom memory you recall that the fermenting process requires some yeast and 5 units of juice]",
			replies = function(self, player)
				local list = {}
				if world.amount(player, "yeast") > 0 then
					for _, c in ipairs(combos) do
						local src, dst = c[1], c[2]
						if world.amount(player, src) >= 5 then
							list[#list + 1] = { "[Prepare a brew of " .. dst .. "]", "commenced", action = function(keg, player)
								game.take(player, src, 5)
								game.take(player, "yeast", 1)
								keg.mem.brewing, keg.mem.brew = 1, dst
								keg:after(60000, "brewed")
							end }
						end
					end
				end
				list[#list + 1] = { "[Leave it alone]" }
				return list
			end,
		},
		commenced = { text = "[The process has begun and must be left undisturbed for some time]" },
		brewing = { text = function(self) return "[The " .. tostring(self.mem.brew) .. " inside is still brewing]" end },
		brewed = {
			text = "[The drink has fermented]",
			replies = function(self, player)
				return {
					{ "[Collect the " .. tostring(self.mem.brew) .. "]", action = function(keg, player)
						game.give(player, keg.mem.brew, keg:rand(2, 6))
						keg.mem.brewing = 0
					end },
					{ "[Leave it alone]" },
				}
			end,
		},
	},
}

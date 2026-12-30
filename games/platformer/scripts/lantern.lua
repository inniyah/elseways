-- The lantern: used, it is lit, or put out (as held, items/lantern.lua:
-- hold.lit, its model and its light), whatever it is used on.

return actor {
	base = "default item",

	on = {
		-- self is the item in the inventory, ev.by who uses it, ev.target
		-- what on (nil: nothing); true: it did something
		use_on = function(it, ev)
			local lit = not world.lit(ev.by, it.base)
			game.setvar(ev.by, "lit " .. it.base, lit and 1 or 0)
			game.say(ev.by, lit and "You light the lantern." or "You put the lantern out.", 1800)
			return true
		end,
	},
}

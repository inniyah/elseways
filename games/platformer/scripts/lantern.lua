-- The lantern: used on anything, it has nothing to light yet.

return actor {
	base = "default item",

	on = {
		-- self is the item in the inventory, ev.by who uses it, ev.target
		-- what on (nil: nothing); true: it did something
		use_on = function(it, ev)
			game.say(ev.by, "It isn't dark enough to need it.", 2200)
			return true
		end,
	},
}

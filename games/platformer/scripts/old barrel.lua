-- The old barrel: its lid is padlocked until the rusty key is used on it
-- (the guide gives it); then it gives the lantern and stays open. How a
-- thing answers an item used on it: on.use_item, with ev.by and ev.item
-- (its base).

return actor {
	base = "default obstacle",

	on = {
		interact = function(self, ev)
			if self.mem.open then self:say("Empty.")
			else self:say("The lid is padlocked. Rusty, but locked.") end
		end,

		use_item = function(self, ev)
			if self.mem.open then self:say("It's open already.") return end
			if ev.item ~= "rusty key" then self:say("That doesn't fit the padlock.") return end
			self.mem.open = true
			self:take("rusty key", 1, ev.by)
			self:give("lantern", 1, ev.by)
			self:say("Click! Inside there's an old lantern.")
		end,
	},
}

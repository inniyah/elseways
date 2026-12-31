-- Items: in the world, whoever interacts with one picks it up (and the
-- rules hear item_pickup); in an inventory, a consumable is used up when
-- its data says so (data = { consume = true, replacement = "empty bottle" }
-- in items/NAME.lua) and it has no charges left.

return actor {
	on = {
		interact = function(self, ev)
			if ev.by and world.alive(ev.by) then self:pickup(ev.by) end
		end,

		-- self is the item in the inventory here, and ev.by who uses it
		use = function(it, ev)
			if it.data.consume and it.charges == 0 then
				game.take(ev.by, it.base, 1)
				if it.data.replacement then game.give(ev.by, it.data.replacement, 1) end
			end
		end,
	},
}

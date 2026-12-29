-- Triggers: interacting with one sets it off.
return actor {
	on = {
		interact = function(self, ev) self:fire() end,
	},
}

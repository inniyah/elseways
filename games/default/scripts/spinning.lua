-- Something that turns round on its own (a waterwheel, a gear, a fan): so
-- many degrees a second, its memory's speed (its definition's locals), 45
-- if none.
return actor {
	think = function(self)
		self:spin(tonumber(self.mem.speed) or 45)
	end,
}

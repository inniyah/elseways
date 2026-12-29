-- The player's script. Levels and experience are the rules' and
-- tools/experience.lua's; a permanent death could start here:
--   on = { death = function(self, ev) self:emit("permanent_death") end }
-- with a rule that runs engine.cs_start("permanent death").
return actor {}

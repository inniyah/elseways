-- Surfaces, floors that behave (config/surfaces.cfg): what the game does
-- with the properties of a class of surface that the engine doesn't know.
-- The engine calls surface_event(event, class) as the player goes onto a
-- class with any ("enter"), every quarter of a second on it ("stay"), and
-- as it leaves it ("leave").
--
-- For a property of your own, a function by its name in surface_props: it
-- is called with the event, the class, the property's value and how long
-- the player has been on it (milliseconds):
--
--     surface_props.freeze = function(event, class, value, ms) ... end

local e = engine

surface_props = surface_props or {}

local on = {} -- quarters of a second on each class

function surface_event(event, class)
	if event == "enter" then on[class] = 0
	elseif event == "stay" then on[class] = (on[class] or 0) + 1 end
	local ms = (on[class] or 0) * 250
	for prop, f in pairs(surface_props) do
		local value = tonumber(e.surfacevalue(class, prop)) or 0
		if value ~= 0 then f(event, class, value, ms) end
	end
	if event == "leave" then on[class] = nil end
end

-- burn: who stays on it value seconds burns; warned as one steps on it
surface_props.burn = function(event, class, value, ms)
	if event == "enter" then
		e.echo("It burns!")
	elseif event == "stay" and ms >= value * 1000 then
		e.r_kill("player", "")
	end
end

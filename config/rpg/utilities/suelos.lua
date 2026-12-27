-- Floors that behave (config/suelos.cfg): what the game does with the
-- properties of a class of floor that the engine doesn't know. The engine
-- calls suelo_evento(event, class) as the player goes onto a class with
-- any ("entra"), every quarter of a second on it ("esta"), and as it
-- leaves it ("sale").
--
-- For a property of your own, a function by its name in suelos_props: it
-- is called with the event, the class, the property's value and how long
-- the player has been on it (milliseconds):
--
--     suelos_props.congela = function(event, class, value, ms) ... end

local e = engine

suelos_props = suelos_props or {}

local on = {} -- quarters of a second on each class

function suelo_evento(event, class)
	if event == "entra" then on[class] = 0
	elseif event == "esta" then on[class] = (on[class] or 0) + 1 end
	local ms = (on[class] or 0) * 250
	for prop, f in pairs(suelos_props) do
		local value = tonumber(e.suelovalor(class, prop)) or 0
		if value ~= 0 then f(event, class, value, ms) end
	end
	if event == "sale" then on[class] = nil end
end

-- quema: who stays on it value seconds burns; warned as one steps on it
suelos_props.quema = function(event, class, value, ms)
	if event == "entra" then
		e.echo("Quema!")
	elseif event == "esta" and ms >= value * 1000 then
		e.r_kill("player", "")
	end
end

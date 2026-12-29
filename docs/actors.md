# Actors in Lua

An actor is an entity whose script is a Lua file, `scripts/NAME.lua` in the
game's folder (`games/<game>/scripts/`). A character with `r_char_script
villager` is a Lua actor if there's a `scripts/villager.lua`, and a CubeScript
one if there's a `scripts/villager.cfg` (not both). Both kinds live together
while the content moves to Lua.

The host is `config/rpg/actors.lua`; the engine's side is
`src/rpggame/rpgactors.cpp`. The design behind it, and why it is shaped this
way, is in `docs/architecture.md`: Lua proposes, C++ decides.

## A type

```lua
-- games/platformer/scripts/villager.lua
return actor {
	base = "default critter",            -- takes think, on, dialogue and xp from it

	think = function(self)               -- its life, a coroutine
		self.mem.home = self.mem.home or world.nearest_location(self:pos())
		while true do
			self:patrol({ self.mem.home, 1 }, { wait = self:rand(3000, 7000) })
			wait(5)                      -- seconds; wait() is the next turn
		end
	end,

	on = {                               -- answers to events: short, no waiting
		hit = function(self, ev) ... end,
	},

	dialogue = {
		main = { text = "Lovely day, isn't it?", replies = { { "It is." } } },
	},
}
```

Other fields: `xp` (for the game's rules), `rhythm` (think every N ticks,
instead of by distance), `talk = false` (don't open the dialogue on
interact).

## The tick

The simulation runs at a fixed rate, `simrate` (20 a second). On each tick,
for each actor on the map, in id order: its events are delivered to `on`,
then `think` is resumed if it's its turn. It's its turn every 2 ticks (10 a
second) near the player, every 4 beyond 512 units, every 10 beyond 1024; and
not while it waits or is dead. Then what all of them asked for is applied, in
id order.

Each `think` turn and each `on` answer may run `actorbudget` instructions
(200000). Past that it stops with an error in the console; a `think` that
fails stops for good (until the types are loaded again).

## What an actor reads

- `self.id`, `self.type`, `self.mem` (its memory: data only, and saved)
- `self:pos()` → `{x, y, z}`, `self:name()`, `self:health()`, `self:state()`
  ("alive", "dead"), `self:alive()`, `self:intent()` (the goal it follows now:
  "go", "patrol", "attack"...), `self:relation(id)` ("hostile", "wary",
  "friendly", "like")
- `self:rand()` (0 to 1), `self:rand(n)` (1 to n), `self:rand(a, b)`: its own
  chance, the same on every run
- `self:sees()` → a list of `{ id, kind, pos, dist, relation, alive }`
- `self:events()`: the events delivered since it last asked
- `world.pos(id)`, `world.kind(id)` ("char", "item", "obstacle", "container",
  "platform", "trigger"), `world.name(id)`, `world.alive(id)`,
  `world.relation(a, b)` (score 0-100 and its name), `world.faction(id)`,
  `world.location(tag)` (pos and radius), `world.nearest_location(pos)`,
  `world.player()`, `world.time()` (simulation milliseconds)

## What it asks for

Goals last until another replaces them; asking again for the goal it already
has keeps it as it is. A place is a location tag (0 is where it stands), a
point `{x, y, z}`, or anything with an `id` (an entity, such as an entry of
`sees()`).

- `self:go(place)`, which ends with an `arrived` event
- `self:patrol({place, ...}, { wait = ms })`
- `self:follow(id, dist)`, `self:wander(place, radius)`, `self:watch(id)`
- `self:attack(id)`, which ends with `lost` when the target is gone or dead
- `self:stop()`; `self:animate(anim, ms)`, alongside the goal
- `self:say(text)`, `self:tell(id, data)` (a `message` for another actor),
  `self:emit(name, data)` (for the game's rules), `self:after(ms, name)` (a
  `timer` event later), `world.change_relation(a, b, delta)`

A request the engine refuses comes back as a `failed` event with the intent
and the reason.

## Events

`spawn`, `hit {from, amount, friendly}`, `collide {with}`, `interact {by}`,
`death {by}`, `arrived`, `lost {id}`, `failed {intent, reason}`,
`message {from, data}`, `timer` (its `ev.name` is the timer's name).

When the player interacts with a living actor that has `dialogue.main` and
isn't hostile, its dialogue opens.

## Dialogue

A node is `{ text = "..." or function(self, player), replies = { ... } }`; a
reply is `{ "what the player says", "next node" }` (no next node ends the
talk), with optional `when = function(self, player)` (show it?) and
`action = function(self, player)`.

## The game's rules

`games/<game>/rules.lua` runs in the main state, with the types. A rule hears
the actors' `emit` and the engine's own events:

```lua
rule("actor_death", function(ev)          -- ev: id, by, type, def, mem
	if ev.by == world.player() then
		run_as(ev.by, ev.id, "r_givexp self " .. (ev.def.xp or 25))
	end
end)
```

`run_as(self, actor, code)` runs CubeScript with `self` and `actor` set, as
the signals have them.

## Saving

Before a game is saved, each actor's memory, its chance and its pending
timers are written as data-only text into its locals (`__actor`); loading
reads them back without running code. The coroutine isn't saved: `think`
starts again, so write it to pick up from `mem`.

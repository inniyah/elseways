// Surfaces: floors that behave, how one goes on them, apart from how they
// look. A class of surface has properties by name, any:
//
//     surface NAME                  a class (or the one there is by that name)
//     surfaceset NAME KEY VALUE     a property of it
//     surfacevalue NAME KEY         a property's value (0 if it has none)
//
// The engine knows those of going on it (physics.cpp):
//   speed      how fast one goes on it (1: as on any floor)
//   grip       how much one's feet grip: how quickly one starts, turns and
//              stops (1: as on any floor; ice, 0.05)
//   jump       how high one jumps from it (1)
//   bounce     what one keeps of one's fall, bounced back up (0 to 1)
//   sink       how deep one sinks into it, standing still (units; the more,
//              the slower one goes); sinkspeed, how fast (units a second)
//   swallow    1: one goes on sinking into it, and dies all under
// The rest (burn, freeze, stun...) are the game's: it hears of the player's
// going onto a class with any of them, being on it and leaving it (Lua:
// surface_event(event, class), events enter, stay, leave).
//
// What: a texture's tops can be of a class (texsurface NAME, after its
// texture: config/materials.cfg), wherever they are: ice slides.
//
// Where else: zones, boxes, of the map (its -art.cfg), cleared as a map
// starts, that win over the texture under them:
//
//     surfacezone NAME X1 Y1 Z1 X2 Y2 Z2
//
// One is on a zone when one's feet are in it, or on its top.

#include "engine.h"

static vector<surfaceclass *> classes;

struct surfacezone
{
    vec lo, hi;
    int cls;
};
static vector<surfacezone> surfacezones;

static const char *KNOWN[] = { "speed", "grip", "jump", "bounce", "sink", "sinkspeed", "swallow" };

float surfaceclass::get(const char *key, float def) const
{
    loopv(props) if(!strcmp(props[i].key, key)) return props[i].value;
    return def;
}

static void setprop(surfaceclass &c, const char *key, float value)
{
    if(!strcmp(key, "speed")) c.speed = value;
    else if(!strcmp(key, "grip")) c.grip = value;
    else if(!strcmp(key, "jump")) c.jump = value;
    else if(!strcmp(key, "bounce")) c.bounce = value;
    else if(!strcmp(key, "sink")) c.sink = value;
    else if(!strcmp(key, "sinkspeed")) c.sinkspeed = value;
    else if(!strcmp(key, "swallow")) c.swallow = value != 0;
    bool known = false;
    loopi(sizeof(KNOWN)/sizeof(KNOWN[0])) if(!strcmp(key, KNOWN[i])) known = true;
    if(!known) c.notify = true;
    loopv(c.props) if(!strcmp(c.props[i].key, key)) { c.props[i].value = value; return; }
    surfaceclass::prop &p = c.props.add();
    copystring(p.key, key);
    p.value = value;
}

int findsurfaceclass(const char *name)
{
    loopv(classes) if(!strcmp(classes[i]->name, name)) return i;
    return -1;
}

surfaceclass *getsurfaceclass(int i) { return classes.inrange(i) ? classes[i] : NULL; }

static int newsurface(const char *name)
{
    int i = findsurfaceclass(name);
    if(i >= 0) return i;
    surfaceclass *c = new surfaceclass;
    copystring(c->name, name);
    classes.add(c);
    return classes.length() - 1;
}

ICOMMAND(surface, "s", (char *name),
{
    if(!*name) { conoutf(CON_ERROR, "surface NAME"); return; }
    intret(newsurface(name));
});

ICOMMAND(surfaceset, "ssf", (char *name, char *key, float *value),
{
    int i = findsurfaceclass(name);
    if(i < 0) { conoutf(CON_ERROR, "no surface %s (surface %s first)", name, name); return; }
    setprop(*classes[i], key, *value);
});

ICOMMAND(surfacevalue, "ss", (char *name, char *key),
{
    int i = findsurfaceclass(name);
    floatret(i >= 0 ? classes[i]->get(key) : 0.0f);
});

// the names of the classes, for menus and tools
ICOMMAND(surfaces, "", (),
{
    vector<char> buf;
    loopv(classes) { if(i) buf.add(' '); buf.put(classes[i]->name, strlen(classes[i]->name)); }
    buf.add('\0');
    result(buf.getbuf());
});

ICOMMAND(surfacezone, "sffffff", (char *name, float *x1, float *y1, float *z1, float *x2, float *y2, float *z2),
{
    int i = findsurfaceclass(name);
    if(i < 0) { conoutf(CON_ERROR, "no surface %s", name); return; }
    surfacezone &z = surfacezones.add();
    z.lo = vec(min(*x1, *x2), min(*y1, *y2), min(*z1, *z2));
    z.hi = vec(max(*x1, *x2), max(*y1, *y2), max(*z1, *z2));
    z.cls = i;
});

void clearsurfacezones() { surfacezones.setsize(0); }
ICOMMAND(surfacezoneclear, "", (), clearsurfacezones());

// the class one's feet are on (feet: where they are), or -1: a zone's (the
// last given wins where they overlap), or else the class of the texture of
// the top of the floor under them (texsurface)
int surfaceunder(const vec &feet)
{
    for(int i = surfacezones.length()-1; i >= 0; i--)
    {
        const surfacezone &z = surfacezones[i];
        if(feet.x >= z.lo.x && feet.x <= z.hi.x && feet.y >= z.lo.y && feet.y <= z.hi.y &&
           feet.z >= z.lo.z - 1 && feet.z <= z.hi.z + 1)
            return z.cls;
    }
    loopi(2)
    {
        ivec at(int(floorf(feet.x)), int(floorf(feet.y)), int(floorf(feet.z)) - 1 - i);
        if(at.x < 0 || at.y < 0 || at.z < 0 || at.x >= worldsize || at.y >= worldsize || at.z >= worldsize) return -1;
        cube &c = lookupcube(at);
        if(isempty(c)) continue;
        return lookupvslot(c.texture[O_TOP], false).slot->surface;
    }
    return -1;
}

// the class of floor the player is on, by name ("" if none): to check a
// map's floors from the console, /echo (surfacehere)
ICOMMAND(surfacehere, "", (),
{
    surfaceclass *c = player ? getsurfaceclass(player->surface) : NULL;
    result(c ? c->name : "");
});

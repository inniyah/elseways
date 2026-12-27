// Floors that behave (suelos): how one goes on them, apart from how they
// look. A class of floor has properties by name, any:
//
//     suelo NAME                  a class (or the one there is by that name)
//     sueloset NAME KEY VALUE     a property of it
//     suelovalor NAME KEY         a property's value (0 if it has none)
//
// The engine knows those of going on it (physics.cpp):
//   velocidad  how fast one goes on it (1: as on any floor)
//   agarre     how much one's feet grip: how quickly one starts, turns and
//              stops (1: as on any floor; ice, 0.05)
//   salto      how high one jumps from it (1)
//   rebote     what one keeps of one's fall, bounced back up (0 to 1)
//   hunde      how deep one sinks into it, standing still (units; the more,
//              the slower one goes); hundevel, how fast (units a second)
//   traga      1: one goes on sinking into it, and dies all under
// The rest (quema, congela, paraliza...) are the game's: it hears of the
// player's going onto a class with any of them, being on it and leaving it
// (Lua: suelo_evento(event, class), events entra, esta, sale).
//
// What: a texture's tops can be of a class (texsuelo NAME, after its
// texture: config/materials.cfg), wherever they are: ice slides.
//
// Where else: zones, boxes, of the map (its -art.cfg), cleared as a map
// starts, that win over the texture under them:
//
//     suelozona NAME X1 Y1 Z1 X2 Y2 Z2
//
// One is on a zone when one's feet are in it, or on its top.

#include "engine.h"

static vector<sueloclase *> suelos;

struct suelozona
{
    vec lo, hi;
    int clase;
};
static vector<suelozona> suelozonas;

static const char *KNOWN[] = { "velocidad", "agarre", "salto", "rebote", "hunde", "hundevel", "traga" };

float sueloclase::get(const char *key, float def) const
{
    loopv(props) if(!strcmp(props[i].key, key)) return props[i].value;
    return def;
}

static void setprop(sueloclase &c, const char *key, float value)
{
    if(!strcmp(key, "velocidad")) c.velocidad = value;
    else if(!strcmp(key, "agarre")) c.agarre = value;
    else if(!strcmp(key, "salto")) c.salto = value;
    else if(!strcmp(key, "rebote")) c.rebote = value;
    else if(!strcmp(key, "hunde")) c.hunde = value;
    else if(!strcmp(key, "hundevel")) c.hundevel = value;
    else if(!strcmp(key, "traga")) c.traga = value != 0;
    bool known = false;
    loopi(sizeof(KNOWN)/sizeof(KNOWN[0])) if(!strcmp(key, KNOWN[i])) known = true;
    if(!known) c.avisa = true;
    loopv(c.props) if(!strcmp(c.props[i].key, key)) { c.props[i].value = value; return; }
    sueloclase::prop &p = c.props.add();
    copystring(p.key, key);
    p.value = value;
}

int findsueloclase(const char *name)
{
    loopv(suelos) if(!strcmp(suelos[i]->name, name)) return i;
    return -1;
}

sueloclase *getsueloclase(int i) { return suelos.inrange(i) ? suelos[i] : NULL; }

static int newsuelo(const char *name)
{
    int i = findsueloclase(name);
    if(i >= 0) return i;
    sueloclase *c = new sueloclase;
    copystring(c->name, name);
    suelos.add(c);
    return suelos.length() - 1;
}

ICOMMAND(suelo, "s", (char *name),
{
    if(!*name) { conoutf(CON_ERROR, "suelo NAME"); return; }
    intret(newsuelo(name));
});

ICOMMAND(sueloset, "ssf", (char *name, char *key, float *value),
{
    int i = findsueloclase(name);
    if(i < 0) { conoutf(CON_ERROR, "no class of floor %s (suelo %s first)", name, name); return; }
    setprop(*suelos[i], key, *value);
});

ICOMMAND(suelovalor, "ss", (char *name, char *key),
{
    int i = findsueloclase(name);
    floatret(i >= 0 ? suelos[i]->get(key) : 0.0f);
});

// the names of the classes, for menus and tools
ICOMMAND(suelos, "", (),
{
    vector<char> buf;
    loopv(suelos) { if(i) buf.add(' '); buf.put(suelos[i]->name, strlen(suelos[i]->name)); }
    buf.add('\0');
    result(buf.getbuf());
});

ICOMMAND(suelozona, "sffffff", (char *name, float *x1, float *y1, float *z1, float *x2, float *y2, float *z2),
{
    int i = findsueloclase(name);
    if(i < 0) { conoutf(CON_ERROR, "no class of floor %s", name); return; }
    suelozona &z = suelozonas.add();
    z.lo = vec(min(*x1, *x2), min(*y1, *y2), min(*z1, *z2));
    z.hi = vec(max(*x1, *x2), max(*y1, *y2), max(*z1, *z2));
    z.clase = i;
});

void clearsuelozonas() { suelozonas.setsize(0); }
ICOMMAND(suelozonaclear, "", (), clearsuelozonas());

// the class one's feet are on (feet: where they are), or -1: a zone's (the
// last given wins where they overlap), or else the class of the texture of
// the top of the floor under them (texsuelo)
int suelobajo(const vec &feet)
{
    for(int i = suelozonas.length()-1; i >= 0; i--)
    {
        const suelozona &z = suelozonas[i];
        if(feet.x >= z.lo.x && feet.x <= z.hi.x && feet.y >= z.lo.y && feet.y <= z.hi.y &&
           feet.z >= z.lo.z - 1 && feet.z <= z.hi.z + 1)
            return z.clase;
    }
    loopi(2)
    {
        ivec at(int(floorf(feet.x)), int(floorf(feet.y)), int(floorf(feet.z)) - 1 - i);
        if(at.x < 0 || at.y < 0 || at.z < 0 || at.x >= worldsize || at.y >= worldsize || at.z >= worldsize) return -1;
        cube &c = lookupcube(at);
        if(isempty(c)) continue;
        return lookupvslot(c.texture[O_TOP], false).slot->suelo;
    }
    return -1;
}

// the class of floor the player is on, by name ("" if none): to check a
// map's floors from the console, /echo (sueloaqui)
ICOMMAND(sueloaqui, "", (),
{
    sueloclase *c = player ? getsueloclase(player->suelo) : NULL;
    result(c ? c->name : "");
});

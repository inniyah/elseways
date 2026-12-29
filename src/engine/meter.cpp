// meter: how long each phase of a frame takes, to know where the time goes
// before moving work to other threads (docs/architecture.md).
//
// A phase is named by its path: "world/actors/think" is part of "world/actors",
// which is part of "world". The engine times its own (meterbegin/meterend);
// the game's Lua host adds what it measures itself (meteradd). Every half
// second each phase's average per frame and its worst frame are worked out:
//
//   meter 1        shows them on the screen
//   the control channel sends them to who subscribes to "meter"
//
// When nobody looks, timing costs a test of a variable.

#include "engine.h"
#include <chrono>

VARP(meter, 0, 0, 1);
int meterlisteners = 0; // control.cpp: tools subscribed to "meter"

static double nowus()
{
    using namespace std::chrono;
    return duration<double, std::micro>(steady_clock::now().time_since_epoch()).count();
}

static vector<meterline> lines;
int meterwindow = 0; // goes up each time the averages are worked out

static int framecount = 0;
int meterphase(const char *path);
static double windowstart = 0, lastframe = 0;

// the main loop's phases, in the order they run, so the list reads in it
static const char *const mainphases[] = { "frame", "wait", "input", "world", "ui", "other", "effects", "render", "swap" };

bool metering()
{
    bool now = meter || meterlisteners > 0;
    if(now && !lines.length()) loopi(sizeof(mainphases)/sizeof(mainphases[0])) meterphase(mainphases[i]);
    return now;
}

const vector<meterline> &meterlines() { return lines; }

// the phase named by path, made where it belongs: after its parent and the
// parent's other parts, so that the list reads as a tree
static int findphase(const char *path)
{
    loopv(lines) if(!strcmp(lines[i].path, path)) return i;

    meterline l;
    l.path = newstring(path);
    const char *slash = strrchr(l.path, '/');
    l.name = slash ? slash + 1 : l.path;
    l.depth = 0;
    for(const char *p = path; *p; p++) if(*p == '/') l.depth++;
    l.start = l.frameus = l.sumus = l.worstus = l.avgus = l.maxus = 0;
    l.framecalls = l.sumcalls = 0;
    l.calls = 0;

    int at = lines.length();
    if(slash)
    {
        string parent;
        copystring(parent, l.path, slash - l.path + 1);
        int p = findphase(parent);
        size_t plen = strlen(parent);
        at = p + 1;
        while(at < lines.length() && !strncmp(lines[at].path, parent, plen) && lines[at].path[plen] == '/') at++;
    }
    lines.insert(at, l);
    return at;
}

int meterphase(const char *path)
{
    return findphase(path);
}

// ids may move as phases are added: begin and end find them by path
void meterbegin(const char *path)
{
    if(!metering()) return;
    lines[findphase(path)].start = nowus();
}

void meterend(const char *path)
{
    if(!metering()) return;
    meterline &l = lines[findphase(path)];
    if(l.start <= 0) return;
    l.frameus += nowus() - l.start;
    l.framecalls++;
    l.start = 0;
}

void meteradd(const char *path, double us, int calls)
{
    if(!metering()) return;
    meterline &l = lines[findphase(path)];
    l.frameus += us;
    l.framecalls += calls;
}

// the end of a frame: its phases go to the window's sums
void meterframe()
{
    double now = nowus();
    if(!metering()) { lastframe = windowstart = now; framecount = 0; return; }
    if(lastframe > 0) meteradd("frame", now - lastframe, 1);
    lastframe = now;
    framecount++;
    loopv(lines)
    {
        meterline &l = lines[i];
        l.sumus += l.frameus;
        l.worstus = max(l.worstus, l.frameus);
        l.sumcalls += l.framecalls;
        l.frameus = 0;
        l.framecalls = 0;
    }
    if(now - windowstart < 500000) return;
    loopv(lines)
    {
        meterline &l = lines[i];
        l.avgus = framecount ? l.sumus / framecount : 0;
        l.maxus = l.worstus;
        l.calls = framecount ? float(l.sumcalls) / framecount : 0;
        l.sumus = l.worstus = 0;
        l.sumcalls = 0;
    }
    framecount = 0;
    windowstart = now;
    meterwindow++;
}

ICOMMAND(meterreset, "", (), { loopv(lines) delete[] lines[i].path; lines.setsize(0); });

// on the screen, top right: each phase, its average and worst frame in ms
void rendermeter(int conw, int conh)
{
    if(!meter) return;
    int x = conw - 34*FONTH, y = 6*FONTH;
    draw_text("phase", x, y, 0xA0, 0xC0, 0xFF);
    draw_text("avg ms", x + 18*FONTH, y, 0xA0, 0xC0, 0xFF);
    draw_text("max", x + 26*FONTH, y, 0xA0, 0xC0, 0xFF);
    y += FONTH;
    loopv(lines)
    {
        const meterline &l = lines[i];
        if(l.avgus <= 0 && l.maxus <= 0) continue;
        int shade = l.depth ? 0xFF - min(l.depth, 3)*0x20 : 0xFF;
        draw_text(l.name, x + l.depth*FONTH, y, shade, shade, shade);
        draw_textf("%6.2f", x + 18*FONTH, y, l.avgus / 1000);
        draw_textf("%6.2f", x + 26*FONTH, y, l.maxus / 1000);
        y += FONTH;
        if(y > conh - 4*FONTH) break;
    }
}

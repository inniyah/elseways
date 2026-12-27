#include "engine.h"

VARP(grass, 0, 1, 1);
VAR(dbggrass, 0, 0, 1);
VARP(grassdist, 0, 256, 10000);
FVARR(grasstaper, 0, 0.2, 1);
FVARP(grassstep, 0.5, 3, 8);
VARR(grassheight, 1, 4, 64);
VARP(grassmargin, 0, 8, 32);
FVAR(grassmarginfade, 0, 1, 1);

#define NUMGRASSWEDGES 8

static struct grasswedge
{
    vec dir, across, edge1, edge2;
    plane bound1, bound2;
    bvec4 vertbounds;

    grasswedge(int i) :
      dir(2*M_PI*(i+0.5f)/float(NUMGRASSWEDGES), 0),
      across(2*M_PI*((i+0.5f)/float(NUMGRASSWEDGES) + 0.25f), 0),
      edge1(vec(2*M_PI*i/float(NUMGRASSWEDGES), 0).div(cos(M_PI/NUMGRASSWEDGES))),
      edge2(vec(2*M_PI*(i+1)/float(NUMGRASSWEDGES), 0).div(cos(M_PI/NUMGRASSWEDGES))),
      bound1(vec(2*M_PI*(i/float(NUMGRASSWEDGES) - 0.25f), 0), 0),
      bound2(vec(2*M_PI*((i+1)/float(NUMGRASSWEDGES) + 0.25f), 0), 0)
    {
        across.div(-across.dot(bound1));

        bvec vertbound1(bound1), vertbound2(bound2);
        vertbounds = bvec4(vertbound1.x, vertbound1.y, vertbound2.x, vertbound2.y);
        vertbounds.flip();
    }
} grasswedges[NUMGRASSWEDGES] = { 0, 1, 2, 3, 4, 5, 6, 7 };

struct grassvert
{
    vec pos;
    bvec4 color;
    vec2 tc;
    bvec4 bounds;
};

static vector<grassvert> grassverts;
static GLuint grassvbo = 0;
static int grassvbosize = 0;

VAR(maxgrass, 10, 200000, 1000000); // pieces at most (rendergrass draws past the 16384 quads of gle::drawquads)
FVARP(grasssegment, 0, 10, 64);   // grass strips cut in pieces this long (0: whole)
FVARP(grassjitter, 0, 0.7f, 2);  // each piece moved to or fro by up to this much of grassstep
FVARP(grassvary, 0, 0.25f, 0.9f); // and as much higher or lower than grassheight

static inline uint grasshash(int k, int sg)
{
    uint h = uint(k)*0x9E3779B1U ^ uint(sg)*0x85EBCA77U;
    h ^= h >> 15; h *= 0x2C1B3C6DU; h ^= h >> 12; h *= 0x297A2D39U; h ^= h >> 15;
    return h;
}

static inline float grassrand(uint h, int n)
{
    h ^= uint(n+1)*0x68E31DA4U;
    h ^= h >> 16; h *= 0x7FEB352DU; h ^= h >> 15;
    return (h & 0xFFFFFF)/float(0x1000000);
}

struct grassgroup
{
    const grasstri *tri;
    int tex, offset, numquads;
};

static vector<grassgroup> grassgroups;

#define NUMGRASSOFFSETS 32

static float grassoffsets[NUMGRASSOFFSETS] = { -1 }, grassanimoffsets[NUMGRASSOFFSETS];
static int lastgrassanim = -1;

VARR(grassanimmillis, 0, 3000, 60000);
FVARR(grassanimscale, 0, 0.03f, 1);

// the grass sways with the wind (windspeed, renderlights.cpp): as much as
// grassanimscale and as fast as grassanimmillis in a wind of 24, more and
// faster in more wind, still with none
extern float windspeed;
static float grassphase = 0;

static void animategrass()
{
    float wind = clamp(windspeed/24.0f, 0.0f, 4.0f);
    int elapsed = lastgrassanim >= 0 && lastmillis > lastgrassanim ? min(lastmillis - lastgrassanim, 1000) : 0;
    if(grassanimmillis) grassphase = fmodf(grassphase + elapsed*(0.5f + 0.5f*wind)/float(grassanimmillis), 1.0f);
    float scale = grassanimscale*sqrtf(wind);
    loopi(NUMGRASSOFFSETS) grassanimoffsets[i] = scale*sinf(2*M_PI*(grassoffsets[i] + grassphase));
    lastgrassanim = lastmillis;
}

VARR(grassscale, 1, 2, 64);
CVAR0R(grasscolour, 0xFFFFFF);
FVARR(grasstest, 0, 0.6f, 1);

static void gengrassquads(grassgroup *&group, const grasswedge &w, const grasstri &g, Texture *tex)
{
    float t = camera1->o.dot(w.dir);
    int tstep = int(ceil(t/grassstep));
    float tstart = tstep*grassstep,
          t0 = w.dir.dot(g.v[0]), t1 = w.dir.dot(g.v[1]), t2 = w.dir.dot(g.v[2]), t3 = w.dir.dot(g.v[3]),
          tmin = min(min(t0, t1), min(t2, t3)),
          tmax = max(max(t0, t1), max(t2, t3));

    if(tmax < tstart || tmin > t + grassdist) return;

    int minstep = max(int(ceil(tmin/grassstep)) - tstep, 1),
        maxstep = int(floor(min(tmax, t + grassdist)/grassstep)) - tstep,
        numsteps = maxstep - minstep + 1;

    float texscale = (grassscale*tex->ys)/float(grassheight*tex->xs), animscale = grassheight*texscale;
    vec tc;
    tc.cross(g.surface, w.dir).mul(texscale);

    int offset = tstep + maxstep;
    if(offset < 0) offset = NUMGRASSOFFSETS - (-offset)%NUMGRASSOFFSETS;
    offset += numsteps + NUMGRASSOFFSETS - numsteps%NUMGRASSOFFSETS;

    float leftdist = t0;
    const vec *leftv = &g.v[0];
    if(t1 > leftdist) { leftv = &g.v[1]; leftdist = t1; }
    if(t2 > leftdist) { leftv = &g.v[2]; leftdist = t2; }
    if(t3 > leftdist) { leftv = &g.v[3]; leftdist = t3; }
    float rightdist = leftdist;
    const vec *rightv = leftv;

    vec across(w.across.x, w.across.y, g.surface.zdelta(w.across)), leftdir(0, 0, 0), rightdir(0, 0, 0), leftp = *leftv, rightp = *rightv;
    float taperdist = grassdist*grasstaper,
          taperscale = 1.0f / (grassdist - taperdist),
          dist = maxstep*grassstep + tstart,
          leftb = 0, rightb = 0, leftdb = 0, rightdb = 0;
    for(int i = maxstep; i >= minstep; i--, offset--, leftp.add(leftdir), rightp.add(rightdir), leftb += leftdb, rightb += rightdb, dist -= grassstep)
    {
        if(dist <= leftdist)
        {
            const vec *prev = leftv;
            float prevdist = leftdist;
            if(--leftv < g.v) leftv += g.numv;
            leftdist = leftv->dot(w.dir);
            if(dist <= leftdist)
            {
                prev = leftv;
                prevdist = leftdist;
                if(--leftv < g.v) leftv += g.numv;
                leftdist = leftv->dot(w.dir);
            }
            leftdir = vec(*leftv).sub(*prev);
            leftdir.mul(grassstep/-w.dir.dot(leftdir));
            leftp = vec(leftdir).mul((prevdist - dist)/grassstep).add(*prev);
            leftb = w.bound1.dist(leftp);
            leftdb = w.bound1.dot(leftdir);
        }
        if(dist <= rightdist)
        {
            const vec *prev = rightv;
            float prevdist = rightdist;
            if(++rightv >= &g.v[g.numv]) rightv = g.v;
            rightdist = rightv->dot(w.dir);
            if(dist <= rightdist)
            {
                prev = rightv;
                prevdist = rightdist;
                if(++rightv >= &g.v[g.numv]) rightv = g.v;
                rightdist = rightv->dot(w.dir);
            }
            rightdir = vec(*rightv).sub(*prev);
            rightdir.mul(grassstep/-w.dir.dot(rightdir));
            rightp = vec(rightdir).mul((prevdist - dist)/grassstep).add(*prev);
            rightb = w.bound2.dist(rightp);
            rightdb = w.bound2.dot(rightdir);
        }
        vec p1 = leftp, p2 = rightp;
        if(leftb > grassmargin)
        {
            if(w.bound1.dist(p2) >= grassmargin) continue;
            p1.add(vec(across).mul(leftb - grassmargin));
        }
        if(rightb > grassmargin)
        {
            if(w.bound2.dist(p1) >= grassmargin) continue;
            p2.sub(vec(across).mul(rightb - grassmargin));
        }

        // The strip is cut in pieces of grasssegment, each moved a little
        // to or fro (grassjitter of the step between strips, at each end on
        // its own) and of its own height (grassvary): rows of grass all
        // alike, in rings round the camera, show as a pattern from above.
        // Where the pieces fall goes by the world, not the camera, so they
        // stay put as it moves.
        vec u(-w.dir.y, w.dir.x, 0), d = vec(p2).sub(p1),
            jdir(w.dir.x, w.dir.y, g.surface.zdelta(w.dir));
        float s1 = u.dot(p1), s2 = u.dot(p2), lo = min(s1, s2), hi = max(s1, s2);
        if(hi - lo < 0.25f) continue;
        bool cut = grasssegment > 0;
        int k = tstep + i, sa = cut ? int(floor(lo/grasssegment)) : 0, sb = cut ? int(floor(hi/grasssegment)) : 0;
        for(int sg = sa; sg <= sb; sg++)
        {
            float a = cut ? max(lo, sg*grasssegment) : lo, b = cut ? min(hi, (sg+1)*grasssegment) : hi;
            if(b - a < 0.25f) continue;

            if(grassverts.length() >= 4*maxgrass) return;

            if(!group)
            {
                group = &grassgroups.add();
                group->tri = &g;
                group->tex = tex->id;
                group->offset = grassverts.length()/4;
                group->numquads = 0;
                if(lastgrassanim!=lastmillis) animategrass();
            }

            group->numquads++;

            uint h = grasshash(k, sg);
            float ja = (grassrand(h, 0) - 0.5f)*grassstep*grassjitter,
                  jb = (grassrand(h, 1) - 0.5f)*grassstep*grassjitter;
            vec pa = vec(d).mul((a - s1)/(s2 - s1)).add(p1).add(vec(jdir).mul(ja)),
                pb = vec(d).mul((b - s1)/(s2 - s1)).add(p1).add(vec(jdir).mul(jb));
            int toff = (offset + int(h>>8))%NUMGRASSOFFSETS;
            float tcoffset = grassoffsets[toff],
                  animoffset = animscale*grassanimoffsets[toff],
                  tca = tc.dot(pa) + tcoffset, tcb = tc.dot(pb) + tcoffset,
                  fade = dist - t > taperdist ? (grassdist - (dist - t))*taperscale : 1,
                  height = grassheight * fade * (1 + (grassrand(h, 2) - 0.5f)*2*grassvary);
            bvec4 color(grasscolour, 255);

            #define GRASSVERT(pos_, tc_, tcv, modify) { \
                grassvert &gv = grassverts.add(); \
                gv.pos = pos_; \
                gv.color = color; \
                gv.tc = vec2(tc_, tcv); \
                gv.bounds = w.vertbounds; \
                modify; \
            }

            GRASSVERT(pb, tcb, 0, { gv.pos.z += height; gv.tc.x += animoffset; });
            GRASSVERT(pa, tca, 0, { gv.pos.z += height; gv.tc.x += animoffset; });
            GRASSVERT(pa, tca, 1, );
            GRASSVERT(pb, tcb, 1, );
            #undef GRASSVERT
        }
    }
}

static void gengrassquads(vtxarray *va)
{
    loopv(va->grasstris)
    {
        grasstri &g = va->grasstris[i];
        if(isfoggedsphere(g.radius, g.center)) continue;
        float dist = g.center.dist(camera1->o);
        if(dist - g.radius > grassdist) continue;

        Slot &s = *lookupvslot(g.texture, false).slot;
        if(!s.grasstex)
        {
            if(!s.grass) continue;
            s.grasstex = textureload(s.grass, 2);
        }

        grassgroup *group = NULL;
        loopi(NUMGRASSWEDGES)
        {
            grasswedge &w = grasswedges[i];
            if(w.bound1.dist(g.center) > g.radius + grassmargin || w.bound2.dist(g.center) > g.radius + grassmargin) continue;
            gengrassquads(group, w, g, s.grasstex);
        }
    }
}

void generategrass()
{
    if(!grass || !grassdist) return;

    grassgroups.setsize(0);
    grassverts.setsize(0);

    if(grassoffsets[0] < 0) loopi(NUMGRASSOFFSETS) grassoffsets[i] = rnd(0x1000000)/float(0x1000000);

    loopi(NUMGRASSWEDGES)
    {
        grasswedge &w = grasswedges[i];
        w.bound1.offset = -camera1->o.dot(w.bound1);
        w.bound2.offset = -camera1->o.dot(w.bound2);
    }

    for(vtxarray *va = visibleva; va; va = va->next)
    {
        if(va->grasstris.empty() || va->occluded >= OCCLUDE_GEOM) continue;
        if(va->distance > grassdist) continue;
        gengrassquads(va);
    }

    if(grassgroups.empty()) return;

    if(!grassvbo) glGenBuffers_(1, &grassvbo);
    gle::bindvbo(grassvbo);
    int size = grassverts.length()*sizeof(grassvert);
    grassvbosize = max(grassvbosize, size);
    glBufferData_(GL_ARRAY_BUFFER, grassvbosize, size == grassvbosize ? grassverts.getbuf() : NULL, GL_STREAM_DRAW);
    if(size != grassvbosize) glBufferSubData_(GL_ARRAY_BUFFER, 0, size, grassverts.getbuf());
    gle::clearvbo();
}

static Shader *grassshader = NULL;

Shader *loadgrassshader()
{
    string opts;
    int optslen = 0;

    opts[optslen] = '\0';

    defformatstring(name, "grass%s", opts);
    return generateshader(name, "grassshader \"%s\"", opts);

}

void loadgrassshaders()
{
    grassshader = loadgrassshader();
}

void cleargrassshaders()
{
    grassshader = NULL;
}

void rendergrass()
{
    if(!grass || !grassdist || grassgroups.empty() || dbggrass || !grassshader) return;

    glDisable(GL_CULL_FACE);

    gle::bindvbo(grassvbo);

    // gle::drawquads draws no further than its 16384th quad: further on,
    // the vertices are pointed at from a later start (base, in quads), and
    // what was past that limit (whole patches of grass) is drawn too
    int base = -1;
    #define GRASSPOINTERS(b) { \
        size_t skip = size_t(b)*4*sizeof(grassvert); \
        gle::vertexpointer(sizeof(grassvert), (const uchar *)vertexoffset(&grassvert::pos) + skip); \
        gle::colorpointer(sizeof(grassvert), (const uchar *)vertexoffset(&grassvert::color) + skip); \
        gle::texcoord0pointer(sizeof(grassvert), (const uchar *)vertexoffset(&grassvert::tc) + skip); \
        gle::tangentpointer(sizeof(grassvert), (const uchar *)vertexoffset(&grassvert::bounds) + skip, GL_BYTE); \
        base = b; \
    }
    GRASSPOINTERS(0);
    gle::enablevertex();
    gle::enablecolor();
    gle::enabletexcoord0();
    gle::enabletangent();
    gle::enablequads();

    GLOBALPARAMF(grasstest, grasstest);
    GLOBALPARAMF(grassmargin, grassmargin, grassmargin ? grassmarginfade / grassmargin : 0.0f, grassmargin ? grassmarginfade : 1.0f);

    int texid = -1, blend = -1;
    loopv(grassgroups)
    {
        grassgroup &g = grassgroups[i];

        if(texid != g.tex)
        {
            glBindTexture(GL_TEXTURE_2D, g.tex);
            texid = g.tex;
        }

        if(blend != g.tri->blend)
        {
            if(g.tri->blend)
            {
                glActiveTexture_(GL_TEXTURE1);
                bindblendtexture(ivec(g.tri->center));
                glActiveTexture_(GL_TEXTURE0);
                grassshader->setvariant(0, 0);
            }
            else grassshader->set();
            blend = g.tri->blend;
        }

        if(g.offset - base + g.numquads > 0x10000/4) GRASSPOINTERS(g.offset);
        gle::drawquads(g.offset - base, g.numquads);
        xtravertsva += 4*g.numquads;
    }

    #undef GRASSPOINTERS
    gle::disablequads();
    gle::disablevertex();
    gle::disablecolor();
    gle::disabletexcoord0();
    gle::disabletangent();

    gle::clearvbo();

    glEnable(GL_CULL_FACE);
}

void cleanupgrass()
{
    if(grassvbo) { glDeleteBuffers_(1, &grassvbo); grassvbo = 0; }
    grassvbosize = 0;

    cleargrassshaders();
}


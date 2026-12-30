// The tops of what the view cut by storeys opens (viewcutsection): where it
// goes through something solid, a flat black lid on the plane of the cut, as
// the section of a plan.
//
// The shaders alone can't: they draw what is seen of the inside of a solid
// by its back faces (gnormpackdef), but a world of cubes has faces only
// where the solid meets the air. A wall standing on the floor has none at
// its foot, so through its cut top the view goes down past it, to whatever
// is below, as holes in the black (most where the wall is thin and the cut
// is seen from the side, as a well's ring of walls). Here the cubes the
// plane goes through give its section: a square for a whole cube, and for a
// shaped one the slice of its corners' hull. They are made again only when
// the cut moves, the box it keeps to changes, or the world does.

#include "engine.h"

VARP(cutlids, 0, 1, 1); // the lids of the cut by storeys (0: only the back faces, as before)
VAR(cutlidtris, 1, 0, 0); // how many triangles the lids have now (to see what they cost)

extern float viewcut, viewcutfloor;
extern int viewcutsection;
extern vec4 viewcutbox;

static vector<vec> lidverts;
static GLuint lidvbo = 0;
static int lidvbolen = 0;
static bool lidvbodirty = true;
static float lidheight = -1e9f;
static vec4 lidbox(0, 0, 0, 0);
static int lidchanges = -1;
static cube *lidroot = NULL;

// the convex hull of the points (seen from above), counterclockwise
static int hull2d(vec2 *p, int n, vec2 *out)
{
    if(n < 3) return 0;
    // by x, then y
    for(int i = 1; i < n; i++)
    {
        vec2 t = p[i];
        int j = i - 1;
        while(j >= 0 && (p[j].x > t.x || (p[j].x == t.x && p[j].y > t.y))) { p[j+1] = p[j]; j--; }
        p[j+1] = t;
    }
    int k = 0;
    loopi(n)
    {
        while(k >= 2 && vec2(out[k-1]).sub(out[k-2]).cross(vec2(p[i]).sub(out[k-2])) <= 1e-4f) k--;
        out[k++] = p[i];
    }
    for(int i = n - 2, t = k + 1; i >= 0; i--)
    {
        while(k >= t && vec2(out[k-1]).sub(out[k-2]).cross(vec2(p[i]).sub(out[k-2])) <= 1e-4f) k--;
        out[k++] = p[i];
    }
    return max(k - 1, 0);
}

// the polygon cut down to one side of a line: where dot(n, p) <= d
static int clipside(const vec2 *in, int n, vec2 *out, const vec2 &dir, float d)
{
    int k = 0;
    loopi(n)
    {
        const vec2 &a = in[i], &b = in[(i+1)%n];
        float da = dir.dot(a) - d, db = dir.dot(b) - d;
        if(da <= 0) out[k++] = a;
        if((da < 0 && db > 0) || (da > 0 && db < 0)) out[k++] = vec2(a).lerp(b, da / (da - db));
    }
    return k;
}

static void addlid(const vec2 *p, int n, float z)
{
    // into the box the cut keeps to
    vec2 a[24], b[24];
    memcpy(a, p, n*sizeof(vec2));
    if(lidbox.x > -1e8f)
    {
        n = clipside(a, n, b, vec2(-1, 0), -lidbox.x); if(n < 3) return;
        n = clipside(b, n, a, vec2(1, 0), lidbox.z);   if(n < 3) return;
        n = clipside(a, n, b, vec2(0, -1), -lidbox.y); if(n < 3) return;
        n = clipside(b, n, a, vec2(0, 1), lidbox.w);   if(n < 3) return;
    }
    for(int i = 1; i + 1 < n; i++)
    {
        lidverts.add(vec(a[0].x, a[0].y, z));
        lidverts.add(vec(a[i].x, a[i].y, z));
        lidverts.add(vec(a[i+1].x, a[i+1].y, z));
    }
}

static void lidcubes(cube *c, const ivec &o, int size, float h)
{
    loopi(8)
    {
        ivec co(i, o, size);
        if(co.z > h || co.z + size <= h) continue;
        if(lidbox.x > -1e8f && (co.x > lidbox.z || co.x + size < lidbox.x || co.y > lidbox.w || co.y + size < lidbox.y)) continue;
        if(c[i].children) { lidcubes(c[i].children, co, size>>1, h); continue; }
        if(isempty(c[i])) continue;
        vec2 poly[16];
        int n = 0;
        if(isentirelysolid(c[i]))
        {
            poly[0] = vec2(co.x, co.y);
            poly[1] = vec2(co.x + size, co.y);
            poly[2] = vec2(co.x + size, co.y + size);
            poly[3] = vec2(co.x, co.y + size);
            n = 4;
        }
        else
        {
            // a shaped cube is the hull of its corners: its slice is the
            // hull of where the lines between them go through the plane
            // (a little above it: a top lying on it is no section)
            ivec v[8];
            gencubecorners(c[i], v);
            vec p[8];
            float k = size / 8.0f, z = h + 0.01f;
            loopj(8) p[j] = vec(v[j]).mul(k).add(vec(co));
            vec2 pts[32];
            int m = 0;
            loopj(8) for(int l = j + 1; l < 8; l++)
            {
                float dj = p[j].z - z, dl = p[l].z - z;
                if((dj < 0) == (dl < 0)) continue;
                float t = dj / (dj - dl);
                if(m < 32) pts[m++] = vec2(p[j].x + (p[l].x - p[j].x)*t, p[j].y + (p[l].y - p[j].y)*t);
            }
            n = hull2d(pts, m, poly);
            if(n > 16) n = 16;
        }
        if(n >= 3) addlid(poly, n, h);
    }
}

static void makelids(float h)
{
    lidverts.setsize(0);
    lidcubes(worldroot, ivec(0, 0, 0), worldsize>>1, h);
    lidvbodirty = true;
    cutlidtris = lidverts.length() / 3;
}

void cleanupcutlids()
{
    if(lidvbo) { glDeleteBuffers_(1, &lidvbo); lidvbo = 0; }
    lidvbolen = 0;
    lidvbodirty = true;
}

// Draws the lids into the g-buffer, black and facing up, where the shaders
// would cut it away anyway (outside the cut they are left out); the camera
// must be above the cut
// Whether the lids cover all the cut opens: a cut by storeys, the camera
// above it. Then the back faces of what it cut (gnormpackdef) are hidden
// under the lids, and needn't be drawn at all (rendergbuffer: cutbackfaces)
bool cutlidscover()
{
    return cutlids && viewcut > 0 && viewcutsection && viewcutfloor >= -1e5f && worldroot && camera1->o.z > viewcutfloor + 1;
}

void rendercutlids()
{
    if(!cutlids || viewcut <= 0 || !viewcutsection || viewcutfloor < -1e5f || !worldroot) return;
    // the shaders cut what is higher than a unit above the floor kept
    float h = viewcutfloor + 1;
    if(camera1->o.z <= h) return;
    if(h != lidheight || viewcutbox != lidbox || worldchanges != lidchanges || worldroot != lidroot)
    {
        lidheight = h;
        lidbox = viewcutbox;
        lidchanges = worldchanges;
        lidroot = worldroot;
        makelids(h);
    }
    if(lidverts.empty()) return;
    // (made when first needed: lazyshader, config/glsl/deferred.cfg)
    static Shader *lidshader = NULL;
    if(!lidshader || !lidshader->loaded()) lidshader = useshaderbyname("cutlid");
    if(!lidshader) return;
    if(!lidvbo) glGenBuffers_(1, &lidvbo);
    gle::bindvbo(lidvbo);
    if(lidvbodirty)
    {
        if(lidverts.length() > lidvbolen)
        {
            lidvbolen = lidverts.length();
            glBufferData_(GL_ARRAY_BUFFER, lidvbolen*sizeof(vec), lidverts.getbuf(), GL_DYNAMIC_DRAW);
        }
        else glBufferSubData_(GL_ARRAY_BUFFER, 0, lidverts.length()*sizeof(vec), lidverts.getbuf());
        lidvbodirty = false;
    }
    lidshader->set();
    gle::vertexpointer(sizeof(vec), (const vec *)0);
    gle::enablevertex();
    glDrawArrays(GL_TRIANGLES, 0, lidverts.length());
    xtraverts += lidverts.length();
    glde++;
    gle::disablevertex();
    gle::clearvbo();
}

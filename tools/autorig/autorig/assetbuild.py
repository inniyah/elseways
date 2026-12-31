# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Asset build step for games: character manifests -> GLB (mesh, skeleton,
weights and animations), with incremental-build support (depfiles, stamps).

Each character is described by a manifest, `character.yaml`, next to its files:

    name: hgame
    mesh: hgame.obj
    rig: hgame_weights.npz            # saved rig; or {template: horse_alex_tail} / {family: dog_paws}
    height: 2.2                       # metres (bounding box at rest); omitted = OBJ units
    ground: true                      # feet on y = 0, centred in x and z (default)
    fps: 30                           # sampling of the animations
    license: CC-BY-4.0
    attribution: '"Horse Rigged / Game Ready" by abhayexe, CC-BY 4.0, sketchfab.com/...'
    redistributable: true             # false: left out of release builds
    animations:
      - files: clips_3d/*.yaml        # YAML clips or BVH, globs relative to the manifest
        strip_prefix: hgame_          # animation name = file name without this prefix
        prefix: ""                    # ... and with this one (e.g. "profile/")
        redistributable: false        # (optional) these animations stay out of release builds
        loop: auto                    # auto (clip's flag; BVH: "_Loop" in the name), true, false

Commands (python -m autorig.assetbuild ...):

    rig   MANIFEST -o PREFIX [--depfile D]        compute the rig when the manifest asks for
                                                  a template/family (cached by content hash)
    pack  MANIFEST -o OUT.glb [--rig NPZ] [--release] [--depfile D]
                                                  write the GLB and OUT.json (index entry)
    index OUT.json ENTRY.json...                  characters.json + ATTRIBUTIONS.txt for the game
    build ASSETS_DIR -o OUT_DIR [--release] [-j N]   everything, without CMake
    list  ASSETS_DIR                              manifests found (for CMake)
"""
import argparse
import glob
import hashlib
import json
import os
import sys
import time

import numpy as np

MANIFEST = "character.yaml"
FORMAT_VERSION = 1


# --------------------------------------------------------------------------- manifest

def load_yaml(path):
    from .keyframes import _load_yaml_text
    with open(path, "r", encoding="utf-8") as fh:
        return _load_yaml_text(fh.read())


class Manifest:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.dir = os.path.dirname(self.path)
        d = load_yaml(path) or {}
        unknown = set(d) - {"name", "mesh", "rig", "height", "scale", "ground", "fps", "license", "attribution",
                            "redistributable", "animations", "notes", "engine"}
        if unknown:
            raise ValueError(f"{path}: unknown keys {sorted(unknown)}")
        self.name = str(d.get("name") or os.path.basename(self.dir))
        if "mesh" not in d:
            raise ValueError(f"{path}: 'mesh' is missing")
        self.mesh = self.file(d["mesh"])
        rig = d.get("rig")
        if rig is None:
            raise ValueError(f"{path}: 'rig' is missing (a saved .npz, or {{template: ...}} / {{family: ...}})")
        if isinstance(rig, str):
            self.rig_file, self.rig_spec = self.file(rig), None
        else:
            if not (set(rig) & {"template", "family"}):
                raise ValueError(f"{path}: rig needs 'template' or 'family'")
            self.rig_file, self.rig_spec = None, dict(rig)
        self.height = d.get("height")
        self.scale = d.get("scale")
        self.ground = d.get("ground", True) not in (False, "false")
        self.fps = int(d.get("fps", 30))
        self.license = d.get("license", "")
        self.attribution = d.get("attribution", "")
        self.redistributable = d.get("redistributable", False) not in (False, "false")
        self.animation_groups = list(d.get("animations") or [])
        # (for the game that loads it: Elseways's tools/make_character.py)
        self.engine = dict(d.get("engine") or {})

    def file(self, rel):
        p = os.path.normpath(os.path.join(self.dir, str(rel)))
        if not os.path.exists(p):
            raise FileNotFoundError(f"{self.path}: {rel} does not exist ({p})")
        return p

    def animations(self, release=False):
        """[(name, path, loop or None, extras)] in a stable order; names must be unique."""
        out, seen = [], {}
        for grp in self.animation_groups:
            if isinstance(grp, str):
                grp = {"files": grp}
            ok = grp.get("redistributable", True) not in (False, "false")
            if release and not ok:
                continue
            pats = grp["files"] if isinstance(grp["files"], list) else [grp["files"]]
            files = []
            for pat in pats:
                found = sorted(glob.glob(os.path.join(self.dir, pat)))
                if not found:
                    raise FileNotFoundError(f"{self.path}: no animation matches {pat!r}")
                files += found
            for f in files:
                stem = os.path.splitext(os.path.basename(f))[0]
                sp = grp.get("strip_prefix", "")
                if sp and stem.startswith(sp):
                    stem = stem[len(sp):]
                name = grp.get("prefix", "") + stem
                if name in seen:
                    raise ValueError(f"{self.path}: two animations named {name!r} ({seen[name]} and {f})")
                seen[name] = f
                loop = grp.get("loop", "auto")
                loop = None if loop == "auto" else loop not in (False, "false")
                extras = {"source": os.path.relpath(f, self.dir).replace(os.sep, "/")}
                if not ok:
                    extras["redistributable"] = False
                out.append((name, os.path.normpath(f), loop, extras))
        return out


# --------------------------------------------------------------------------- helpers

def autorig_sources():
    """Files of the autorig modules loaded so far (dependencies of the outputs)."""
    out = []
    for name, mod in list(sys.modules.items()):
        if (name == "autorig" or name.startswith("autorig.")) and getattr(mod, "__file__", None):
            out.append(os.path.abspath(mod.__file__))
    return sorted(set(out))


def write_depfile(path, target, deps):
    def esc(p):
        return p.replace("\\", "/").replace(" ", "\\ ").replace("#", "\\#").replace("$", "$$")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(esc(target) + ":")
        for d in sorted(set(deps)):
            fh.write(" \\\n  " + esc(d))
        fh.write("\n")


def write_text(path, text):
    """Atomic write (outputs of a build step are always rewritten, so that
    Ninja/Make see them newer than their inputs)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _hash_files(paths, extra=""):
    h = hashlib.sha256(extra.encode())
    for p in sorted(paths):
        h.update(os.path.basename(p).encode())
        with open(p, "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


def model_transform(vertices, triangles, m):
    """(scale, offset) from the manifest: height in metres (or a plain scale),
    and the offset that puts the feet on y = 0 centred in x, z."""
    used = np.asarray(vertices)[np.unique(np.asarray(triangles))]
    lo, hi = used.min(0), used.max(0)
    scale = 1.0
    if m.height is not None:
        scale = float(m.height) / float(hi[1] - lo[1])
    elif m.scale is not None:
        scale = float(m.scale)
    offset = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]) if m.ground else np.zeros(3)
    return scale, offset


# --------------------------------------------------------------------------- rig

def rig_inputs(m):
    from .skeleton import find_template
    from .classify import GROUPS
    spec = m.rig_spec
    names = [spec["template"]] if "template" in spec else GROUPS.get(spec["family"], [spec["family"]])
    return [m.mesh, m.path] + [find_template(n) for n in names], names


def cmd_rig(m, prefix, depfile=None, verbose=False):
    """Computes the rig the manifest asks for. Cached: if the mesh, the rig
    settings, the templates and autorig's code are the same as last time, it
    only refreshes the output's time stamp."""
    if m.rig_spec is None:
        raise SystemExit(f"{m.path}: the rig is a saved file ({m.rig_file}); nothing to compute")
    from . import pipeline                                              # noqa: F401 (loads the modules)
    from .mesh import load_obj, weld
    from .pipeline import rig_mesh_best
    from .skeleton import load_template
    inputs, names = rig_inputs(m)
    code = autorig_sources()
    key = _hash_files([m.mesh] + inputs[2:] + code, json.dumps(m.rig_spec, sort_keys=True))
    npz, stamp = prefix + "_weights.npz", prefix + ".hash"
    if os.path.exists(npz) and os.path.exists(stamp) and open(stamp).read().strip() == key:
        os.utime(npz)
        print(f"{m.name}: rig up to date")
    else:
        t0 = time.perf_counter()
        v, t = load_obj(m.mesh)
        kw = {k: v_ for k, v_ in m.rig_spec.items() if k in ("resolution",)}
        rig = rig_mesh_best(weld(v, t), [load_template(p) for p in inputs[2:]], verbose=verbose, **kw)
        if not rig.success:
            raise SystemExit(f"{m.name}: the rig failed: {'; '.join(rig.warnings)}")
        rig.save(prefix)
        with open(stamp, "w") as fh:
            fh.write(key + "\n")
        print(f"{m.name}: rigged with {rig.template} (residual {rig.residual:.4f}) in {time.perf_counter() - t0:.1f} s")
        for w in rig.warnings:
            print(f"  warning: {w}")
    if depfile:
        write_depfile(depfile, npz, inputs + autorig_sources())
    return npz


# --------------------------------------------------------------------------- pack

def load_animation(path, character, fps, loop):
    """bvh.Motion on the character's rig, and whether it loops."""
    if path.lower().endswith(".bvh"):
        from .bvh import load_bvh
        motion = character.retarget(load_bvh(path))
        return motion, ("_loop" in os.path.basename(path).lower()) if loop is None else loop
    from .keyframes import clip_motion_for_rig, load_clip
    clip = load_clip(path)
    motion = clip_motion_for_rig(clip, character.joints, character.parents, character.names, fps=fps)
    return motion, bool(clip.loop) if loop is None else loop


def clip_dependencies(path):
    """Templates a YAML clip is sampled on (its 'skeleton' key)."""
    if not path.lower().endswith((".yaml", ".yml")):
        return []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("skeleton:"):
                from .skeleton import find_template
                return [find_template(line.split(":", 1)[1].split("#")[0].strip().strip("'\""))]
            if line.startswith("joints:"):
                break
    return []


def cmd_pack(m, out, rig_path=None, release=False, depfile=None):
    from .gltf_export import export_glb
    from .mesh import load_obj
    from .pipeline import load_rig_npz
    from .runtime import Character
    t0 = time.perf_counter()
    if release and not m.redistributable:
        raise SystemExit(f"{m.name}: not redistributable; it must not be packed in a release build")
    rig_path = rig_path or m.rig_file
    if rig_path is None:
        raise SystemExit(f"{m.name}: the rig is computed in the build: give --rig (output of 'rig')")
    v, t = load_obj(m.mesh)
    rig = load_rig_npz(rig_path)
    character = Character(rig, v)
    scale, offset = model_transform(v, t, m)
    anims, deps, index_anims = [], [m.path, m.mesh, os.path.abspath(rig_path)], []
    for name, path, loop, extras in m.animations(release):
        motion, looping = load_animation(path, character, m.fps, loop)
        anims.append((name, motion, looping, extras))
        deps += [path] + clip_dependencies(path)
    extras = {"autorig": {"format": FORMAT_VERSION, "template": _rig_template(rig_path),
                          "scale": scale, "offset": [float(x) for x in offset]},
              "license": m.license, "redistributable": m.redistributable}
    if m.attribution:
        extras["attribution"] = m.attribution
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    tmp = out + ".tmp"
    g = export_glb(tmp, v, t, rig, anims, name=m.name, transform=(scale, offset),
                   copyright=m.attribution or None, extras=extras)
    os.replace(tmp, out)
    for a in g.get("animations", []):
        ex = a["extras"]
        index_anims.append({"name": a["name"], "duration": round(ex["duration"], 4), "loop": ex["loop"],
                            "root_motion": ex["root_motion"], "advance": ex["advance"],
                            "redistributable": ex.get("redistributable", True)})
    entry = {"name": m.name, "file": os.path.basename(out), "joints": len(rig["names"]),
             "vertices": g["accessors"][g["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]["count"],
             "height_m": round(float(g["accessors"][0]["max"][1] - g["accessors"][0]["min"][1]), 4),
             "license": m.license, "attribution": m.attribution, "redistributable": m.redistributable,
             "release": bool(release), "animations": index_anims}
    write_text(os.path.splitext(out)[0] + ".json", json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    if depfile:
        write_depfile(depfile, out, deps + autorig_sources())
    print(f"{m.name}: {os.path.basename(out)}, {len(anims)} animations, "
          f"{os.path.getsize(out) / 1e6:.1f} MB, {time.perf_counter() - t0:.1f} s")
    return entry


def _rig_template(npz):
    y = npz[:-len("_weights.npz")] + ".yaml" if npz.endswith("_weights.npz") else None
    if y and os.path.exists(y):
        with open(y, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("template:"):
                    return line.split(":", 1)[1].strip()
    return ""


# --------------------------------------------------------------------------- index

def cmd_index(out, entries, prune=True):
    """characters.json and ATRIBUCIONES.txt next to the GLBs. prune: removes the
    GLBs (and their .json) of the output folder that are not in `entries`, so
    that a character left out (a release build, a deleted manifest) cannot be
    shipped by mistake from an old build."""
    keep = {os.path.abspath(p) for p in entries}
    keep |= {os.path.splitext(p)[0] + ".glb" for p in keep}
    if prune:
        folder = os.path.dirname(os.path.abspath(out))
        for p in glob.glob(os.path.join(folder, "*.glb")) + glob.glob(os.path.join(folder, "*.json")):
            if os.path.abspath(p) not in keep and os.path.abspath(p) != os.path.abspath(out):
                os.remove(p)
                print(f"removed (no longer built): {os.path.basename(p)}")
    chars = []
    for p in sorted(entries):
        with open(p, encoding="utf-8") as fh:
            chars.append(json.load(fh))
    chars.sort(key=lambda c: c["name"])
    write_text(out, json.dumps({"format": FORMAT_VERSION, "characters": chars}, indent=2,
                                     ensure_ascii=False) + "\n")
    lines = ["Assets de personajes: autoría y licencias", "=" * 42, ""]
    for c in chars:
        lines.append(f"{c['file']}  [{c['license'] or 'licencia sin indicar'}]"
                     + ("" if c["redistributable"] else "  ** NO REDISTRIBUIBLE **"))
        if c["attribution"]:
            lines.append(f"    {c['attribution']}")
        bad = [a["name"] for a in c["animations"] if not a["redistributable"]]
        if bad:
            lines.append(f"    animaciones no redistribuibles: {', '.join(bad)}")
        lines.append("")
    write_text(os.path.join(os.path.dirname(os.path.abspath(out)), "ATRIBUCIONES.txt"), "\n".join(lines))
    print(f"{out}: {len(chars)} characters")


# --------------------------------------------------------------------------- build (no CMake)

def find_manifests(root):
    return sorted(glob.glob(os.path.join(root, "**", MANIFEST), recursive=True))


def _build_one(args):
    path, out_dir, release = args
    m = Manifest(path)
    if release and not m.redistributable:
        return None
    rig = None
    if m.rig_spec is not None:
        rig = cmd_rig(m, os.path.join(out_dir, "_rigs", m.name))
    glb = os.path.join(out_dir, m.name + ".glb")
    cmd_pack(m, glb, rig, release)
    return os.path.splitext(glb)[0] + ".json"


def cmd_build(root, out_dir, release=False, jobs=1):
    jobs_in = [(p, out_dir, release) for p in find_manifests(root)]
    names = [Manifest(p).name for p, _, _ in jobs_in]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise SystemExit(f"repeated character names: {sorted(dup)}")
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(jobs) as ex:
            entries = list(ex.map(_build_one, jobs_in))
    else:
        entries = [_build_one(j) for j in jobs_in]
    cmd_index(os.path.join(out_dir, "characters.json"), [e for e in entries if e])


# --------------------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m autorig.assetbuild", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rig")
    r.add_argument("manifest"); r.add_argument("-o", "--output", required=True, help="prefix of the rig files")
    r.add_argument("--depfile"); r.add_argument("-v", "--verbose", action="store_true")
    p = sub.add_parser("pack")
    p.add_argument("manifest"); p.add_argument("-o", "--output", required=True)
    p.add_argument("--rig"); p.add_argument("--release", action="store_true"); p.add_argument("--depfile")
    i = sub.add_parser("index")
    i.add_argument("output"); i.add_argument("entries", nargs="*")
    b = sub.add_parser("build")
    b.add_argument("assets"); b.add_argument("-o", "--output", required=True)
    b.add_argument("--release", action="store_true"); b.add_argument("-j", "--jobs", type=int, default=1)
    ls = sub.add_parser("list")
    ls.add_argument("assets"); ls.add_argument("--release", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "rig":
        cmd_rig(Manifest(a.manifest), a.output, a.depfile, a.verbose)
    elif a.cmd == "pack":
        cmd_pack(Manifest(a.manifest), a.output, a.rig, a.release, a.depfile)
    elif a.cmd == "index":
        cmd_index(a.output, a.entries)
    elif a.cmd == "build":
        cmd_build(a.assets, a.output, a.release, a.jobs)
    elif a.cmd == "list":
        # one line per character: name|manifest|rig mode (file or compute)|redistributable
        for path in find_manifests(a.assets):
            m = Manifest(path)
            if a.release and not m.redistributable:
                continue
            print(f"{m.name}|{m.path}|{'compute' if m.rig_spec else 'file'}|{int(m.redistributable)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

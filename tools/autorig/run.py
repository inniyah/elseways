# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Try autorig without installing it and without a virtual environment.

    python run.py                     # checks dependencies and opens the viewer with models/male.obj
    python run.py viewer [model] [-p template]
    python run.py tests               # quick tests (under a minute)
    python run.py rig model.obj [template]    # rigs without the viewer and saves the rig next to the model

Interface language: --lang en|es (or the AUTORIG_LANG variable; by default,
the system's).

autorig is used directly from this folder. If a dependency is missing, this
program says how to install it in the _deps/ subfolder of this same folder
(it does not touch the system's Python; to remove it, delete _deps/).
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEPS = os.path.join(HERE, "_deps")
for p in (DEPS, HERE):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

# The translation module is loaded from its file, without importing the
# autorig package (which needs NumPy): this launcher must work without it.
_spec = importlib.util.spec_from_file_location("autorig_i18n", os.path.join(HERE, "autorig", "i18n.py"))
i18n = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(i18n)
tr = i18n.tr

USAGE = """Usage:
    python run.py                     checks dependencies and opens the viewer
    python run.py viewer [model] [-p template]
    python run.py tests               quick tests (under a minute)
    python run.py rig model.obj [template]    rigs without the viewer, saves the rig next to the model
                                         (template: a family — human, dog, horse, theropod, reptile —
                                          or a template name; by default chosen from the shape)
    Option: --lang en|es"""

COMMANDS = ("viewer", "tests", "rig")

NEEDED = {"numpy": ("numpy", "required"),
          "yaml": ("pyyaml", "optional: YAML animation clips; templates are read without it"),
          "PySide6": ("PySide6-Essentials", "only for the viewer (the reduced version is enough, ~300 MB less)"),
          "OpenGL": ("PyOpenGL", "only for the viewer")}


def check(verbose=True):
    missing = {}
    for mod, (pkg, why) in NEEDED.items():
        try:
            __import__(mod)
            ok = True
        except Exception:
            ok, missing[mod] = False, pkg
        if verbose:
            print(f"  {'✓' if ok else '✗'} {pkg:9s} {tr(why)}")
    return missing


APT = {"numpy": "python3-numpy", "pyyaml": "python3-yaml", "PyOpenGL": "python3-opengl",
       "PySide6-Essentials": "python3-pyside6.qtopenglwidgets python3-pyside6.qtopengl"}


def os_release(path="/etc/os-release"):
    try:
        with open(path, encoding="utf-8") as fh:
            return dict(l.strip().split("=", 1) for l in fh if "=" in l)
    except OSError:
        return {}


def has_pip():
    import importlib.util
    return importlib.util.find_spec("pip") is not None


def linux_hints(pkgs, osr=None):
    """Instructions for Debian (and derivatives): system packages or pip into _deps."""
    osr = os_release() if osr is None else osr
    ids = (osr.get("ID", "") + " " + osr.get("ID_LIKE", "")).replace('"', "")
    if "debian" not in ids:
        return None
    ver = osr.get("VERSION_ID", "").strip('"')
    major = int(ver.split(".")[0]) if ver.split(".")[0].isdigit() else None
    lines = []
    is_debian = osr.get("ID", "").strip('"') == "debian"
    # PySide6 is in Debian's repositories since Debian 13; derivatives
    # (Ubuntu 24.04, for example) do not have it: there, PySide6 through pip.
    pyside_apt = is_debian and (major or 0) >= 13
    apt_ok = [p for p in pkgs if p != "PySide6-Essentials" or pyside_apt]
    if "PySide6-Essentials" in pkgs and not pyside_apt:
        why = (tr("Debian {version}: its repositories do not have PySide6 (it arrived in Debian 13)", version=ver)
               if is_debian else
               tr("{distro}: no PySide6 in its repositories", distro=osr.get("NAME", tr("This distribution")).strip(chr(34))))
        lines.append(why + tr("; PySide6 has to be installed with pip."))
    if apt_ok:
        distro = osr.get("NAME", "Debian").strip('"')
        lines.append(tr("Option A, {distro} packages (system-wide, with sudo):", distro=distro)
                     + "\n  sudo apt install " + " ".join(APT[p] for p in apt_ok))
    pip_cmd = install_hint(pkgs)
    if has_pip():
        lines.append(tr("Option B, in autorig's _deps folder (without touching the system; remove it by deleting _deps):")
                     + "\n  " + pip_cmd)
    else:
        lines.append(tr("Option B, in the _deps folder (without touching the system): Debian does not include pip; install it with")
                     + "\n  sudo apt install python3-pip\n" + tr("and then:") + "\n  " + pip_cmd)
    return "\n".join(lines)


def xcb_cursor_warning():
    """Qt from pip (≥ 6.5) needs libxcb-cursor0 to open windows on X11."""
    import ctypes.util
    if not sys.platform.startswith("linux") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return None
    try:
        import PySide6
    except Exception:
        return None
    if not os.path.abspath(PySide6.__file__).startswith(DEPS) and "site-packages" not in PySide6.__file__:
        return None                                   # Debian's PySide6: its dependencies are already there
    if ctypes.util.find_library("xcb-cursor") is None:
        return (tr("Note: PySide6 from pip needs the system library libxcb-cursor0 to open windows on X11.") + "\n"
                + tr("If the viewer does not start (“could not load the Qt platform plugin xcb”):")
                + "  sudo apt install libxcb-cursor0")
    return None


def install_hint(pkgs):
    exe = f'"{sys.executable}"' if " " in sys.executable else sys.executable
    deps = f'"{DEPS}"' if " " in DEPS else DEPS
    return f"{exe} -m pip install --target {deps} {' '.join(pkgs)}"


def env_with_deps():
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (DEPS, HERE, env.get("PYTHONPATH", "")) if p)
    return env


def main(argv):
    argv = list(argv)
    # --lang en|es: interface language (also passed on to the viewer and tests).
    for i, x in enumerate(argv):
        if x == "--lang" and i + 1 < len(argv):
            os.environ["AUTORIG_LANG"] = argv[i + 1]
            del argv[i:i + 2]
            break
        if x.startswith("--lang="):
            os.environ["AUTORIG_LANG"] = x.split("=", 1)[1]
            del argv[i]
            break
    i18n.set_language()
    print(f"Python {sys.version.split()[0]} ({sys.executable})")
    print(tr("Dependencies:"))
    missing = check()
    if "numpy" in missing:
        pkgs = sorted(set(missing.values()))
        print("\n" + tr("NumPy is missing, and it is required."))
        print(linux_hints(pkgs) or tr("Install it in this folder (without touching your Python) with:") + "\n  " + install_hint(pkgs))
        return 1
    cmd = argv[0] if argv else "viewer"
    cmd = cmd if cmd in COMMANDS else None

    if cmd == "tests":
        failed = 0
        for t in ("test_skinning", "test_animation", "test_keyframes", "test_landmarks", "test_symmetry", "test_tails", "test_classify", "test_clip_editor", "test_runtime", "test_i18n"):
            print(f"\n== {t}")
            flags = ["-S"] if sys.flags.no_site else []
            r = subprocess.run([sys.executable, *flags, os.path.join(HERE, "tests", t + ".py")], env=env_with_deps())
            failed += r.returncode != 0
        print("\n" + (tr("All good.") if not failed else tr("{count} test files with errors.", count=failed)))
        print(tr("Long tests (1-5 minutes each):") +  " python tests/test_rig.py, test_reweight.py, test_wolf_tail.py, test_embed.py, test_sdf.py, test_discretize.py")
        return 1 if failed else 0

    if cmd == "rig":
        if len(argv) < 2:
            print(tr("usage: python run.py rig model.obj [template]"))
            return 1
        from autorig import load_obj, weld
        from autorig.pipeline import rig_mesh_best
        from autorig.skeleton import find_template, load_template
        from autorig.classify import GROUPS, guess_family
        from autorig.classify import AUTO_CANDIDATES
        from autorig.pipeline import rig_mesh_any
        name = argv[2] if len(argv) > 2 else "auto"
        v, t = load_obj(argv[1])
        auto = name == "auto"
        if auto:
            name, shape = guess_family(v, t)
            print(tr("Template family chosen from the shape: {family} ({shape})", family=name, shape=shape))
        if auto and name in AUTO_CANDIDATES:
            rig = rig_mesh_any(weld(v, t), [GROUPS[c] for c in AUTO_CANDIDATES[name]], verbose=True)
        else:
            rig = rig_mesh_best(weld(v, t), [load_template(find_template(n)) for n in GROUPS.get(name, [name])],
                                verbose=True)
        if not rig.success:
            print(tr("The rig failed:"), rig.warnings)
            return 1
        for n in rig.warnings + rig.notes:
            print("  ·", n)
        files = rig.save(os.path.splitext(argv[1])[0])
        print(tr("Saved:"), *files)
        return 0

    if cmd == "viewer":
        need = [missing[m] for m in ("PySide6", "OpenGL") if m in missing]
        if need:
            print("\n" + tr("The viewer needs {packages}.", packages=tr(" and ").join(need)))
            print(linux_hints(need) or tr("Install them in this folder (without touching your Python; to remove them, delete _deps) with:")
                  + "\n  " + install_hint(need))
            print("\n" + tr("Meanwhile you can try without the viewer:")
                  + "  python run.py tests   " + tr("or") + "   python run.py rig models/male.obj")
            return 1
        w = xcb_cursor_warning()
        if w:
            print("\n" + w)
        rest = argv[1:] or [os.path.join(HERE, "models", "male.obj")]
        from autorig.viewer import main as viewer_main
        return viewer_main(rest)

    print(tr(USAGE))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

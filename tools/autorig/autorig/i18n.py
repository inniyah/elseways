# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Interface translation (viewer and launcher).

Texts are written in English in the code and passed through tr(). A catalog
per language (autorig/locales/<code>.json) maps each English text to its
translation; missing entries fall back to English. Texts with variables use
named placeholders, formatted after translation:

    tr("Rigging {name} with “{template}”…", name=path.name, template=choice)

Language, in order of priority: set_language() (e.g. from --lang), the
AUTORIG_LANG environment variable, and the system locale. To add a language,
copy locales/es.json to locales/<code>.json and translate the values.
"""
import json
import locale
import os

LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")
DEFAULT = "en"

_lang = None
_catalog = {}


def available_languages():
    """Codes of the available languages ("en" plus one per catalog)."""
    codes = {DEFAULT}
    if os.path.isdir(LOCALE_DIR):
        codes |= {f[:-5] for f in os.listdir(LOCALE_DIR) if f.endswith(".json")}
    return sorted(codes)


def system_language():
    """Language of the system locale, if a catalog exists for it."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(var, "")
        if value and value not in ("C", "POSIX"):
            code = value.split(":")[0].split("_")[0].split(".")[0].lower()
            if code in available_languages():
                return code
    try:
        code = (locale.getlocale()[0] or "").split("_")[0].lower()
    except ValueError:
        code = ""
    return code if code in available_languages() else DEFAULT


def set_language(code=None):
    """Selects the interface language; None = AUTORIG_LANG or the system's."""
    global _lang, _catalog
    code = (code or os.environ.get("AUTORIG_LANG") or system_language()).lower()
    if code not in available_languages():
        code = DEFAULT
    _catalog = {}
    if code != DEFAULT:
        with open(os.path.join(LOCALE_DIR, code + ".json"), encoding="utf-8") as fh:
            _catalog = json.load(fh)
    _lang = code
    return code


def get_language():
    if _lang is None:
        set_language()
    return _lang


def tr(message, /, **values):
    """Translation of `message` in the current language, formatted with values.
    `message` is positional-only, so any placeholder name can be used
    (including {message} or {text})."""
    if _lang is None:
        set_language()
    out = _catalog.get(message) or message
    return out.format(**values) if values else out

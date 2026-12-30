# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The autorig authors
"""Minimal reader for the subset of YAML used by autorig's templates, to
avoid depending on PyYAML (only used when PyYAML is not installed).

Supports: comments (#), top-level keys with a scalar value, quoted strings,
inline lists [a, b, c], and lists whose items are inline maps
(- {key: value, ...}) or block maps (- key: value, with the following keys
indented). Scalars: numbers, true/false, null or ~ and strings. loads_nested
also supports block maps and lists at any depth (animation clips). For
anything else, install PyYAML."""


def _strip_comment(line):
    out, q = [], None
    for ch in line:
        if q:
            out.append(ch)
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _split_top(s, sep=","):
    """Splits on sep outside brackets, braces and quotes."""
    parts, depth, q, cur = [], 0, None, []
    for ch in s:
        if q:
            cur.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return [p.strip() for p in parts]


def _scalar(s):
    s = s.strip()
    if s == "":
        return None
    if s[0] in "\"'" and s[-1] == s[0]:
        body = s[1:-1]
        return body.replace('\\"', '"') if s[0] == '"' else body.replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        return [_scalar(x) for x in _split_top(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        return _flow_map(s)
    low = s.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "~"):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def _key_value(item):
    k, _, v = item.partition(":")
    return k.strip().strip("\"'"), _scalar(v)


def _flow_map(s):
    return dict(_key_value(it) for it in _split_top(s.strip()[1:-1]))


def _block(lines, i, ind):
    """Indented block starting at lines[i] (indentation ind): a list ("- ...")
    or a map ("key: ..."). Returns (value, next index)."""
    if lines[i][1].startswith("-"):
        out = []
        while i < len(lines) and lines[i][0] == ind and lines[i][1].startswith("-"):
            body = lines[i][1][1:].strip()
            if body.startswith("{") or body.startswith("[") or ":" not in body:
                out.append(_scalar(body))
                i += 1
            else:                                   # block map inside the list
                item = {}
                k, v = _key_value(body)
                item[k] = v
                i += 1
                while i < len(lines) and lines[i][0] > ind and not lines[i][1].startswith("-"):
                    k, v = _key_value(lines[i][1])
                    item[k] = v
                    i += 1
                out.append(item)
        return out, i
    out = {}
    while i < len(lines) and lines[i][0] == ind and not lines[i][1].startswith("-"):
        key, _, v = lines[i][1].partition(":")
        key = key.strip().strip("\"'")
        i += 1
        if v.strip():
            out[key] = _scalar(v)
        elif i < len(lines) and lines[i][0] > ind:
            out[key], i = _block(lines, i, lines[i][0])
        else:
            out[key] = None
    return out, i


def loads_nested(text):
    """Variant for documents nested by indentation (animation clips): block
    maps and lists at any depth, with inline values."""
    lines = [(len(l) - len(l.lstrip(" ")), _strip_comment(l).strip()) for l in text.splitlines()]
    lines = [(ind, l) for ind, l in lines if l]
    data, i = _block(lines, 0, lines[0][0]) if lines else ({}, 0)
    if i != len(lines):
        raise ValueError(f"miniyaml: unsupported line (install PyYAML): {lines[i][1]!r}")
    return data


def loads(text):
    data, key, items = {}, None, None
    lines = [(len(l) - len(l.lstrip(" ")), _strip_comment(l).strip())
             for l in text.splitlines()]
    lines = [(ind, l) for ind, l in lines if l]
    i = 0
    while i < len(lines):
        ind, l = lines[i]
        if ind == 0 and not l.startswith("-"):
            key, _, v = l.partition(":")
            key = key.strip()
            if v.strip():
                data[key] = _scalar(v)
                items = None
            else:
                items = data[key] = []
            i += 1
            continue
        if l.startswith("-") and items is not None:
            body = l[1:].strip()
            if body.startswith("{"):
                items.append(_flow_map(body))
                i += 1
                continue
            item = {}
            if body:
                k, v = _key_value(body)
                item[k] = v
            i += 1
            while i < len(lines) and lines[i][0] > ind and not lines[i][1].startswith("-"):
                k, v = _key_value(lines[i][1])
                item[k] = v
                i += 1
            items.append(item if item else _scalar(body))
            continue
        raise ValueError(f"miniyaml: unsupported line (install PyYAML): {l!r}")
    return data

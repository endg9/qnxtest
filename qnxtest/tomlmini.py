"""Minimal TOML reader for ``qnxtest.toml``.

``qnxtest.toml`` only uses simple tables, strings, integers and
string lists, so a small hand-rolled parser keeps qnxtest working on
Python 3.8+ (``tomllib`` only exists from 3.11). On 3.11+ the stdlib
parser is tried first and this is the fallback.
"""

import re

_SECTION_RE = re.compile(r"^\s*\[\s*([A-Za-z0-9_.-]+)\s*\]\s*(?:#.*)?$")
_KV_RE = re.compile(r"^\s*([A-Za-z0-9_-]+)\s*=\s*(.+?)\s*$")
_STR_RE = re.compile(r'^"(.*)"$|^\'(.*)\'$')
_INT_RE = re.compile(r"^-?\d+$")
_LIST_RE = re.compile(r"^\[(.*)\]$")


def _parse_value(raw):
    raw = raw.strip()
    # Strip trailing comment outside quotes (good enough for our files).
    m = _STR_RE.match(raw)
    if m:
        return m.group(1) if m.group(1) is not None else m.group(2)
    if _INT_RE.match(raw):
        return int(raw)
    if raw in ("true", "false"):
        return raw == "true"
    m = _LIST_RE.match(raw)
    if m:
        inner = m.group(1).strip()
        if not inner:
            return []
        items = []
        for part in re.split(r",\s*", inner):
            items.append(_parse_value(part))
        return items
    return raw


def parse_toml_text(text):
    data = {}
    section = data
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = _SECTION_RE.match(line)
        if m:
            section = data
            for part in m.group(1).split("."):
                section = section.setdefault(part, {})
            continue
        m = _KV_RE.match(line)
        if m:
            section[m.group(1)] = _parse_value(m.group(2))
            continue
        raise ValueError("qnxtest.toml:%d: cannot parse line: %r" % (lineno, line))
    return data


def load_toml(path):
    """Load a TOML file, preferring stdlib ``tomllib`` when available."""
    try:
        import tomllib
    except ImportError:
        tomllib = None
    if tomllib is not None:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    with open(path, "r", encoding="utf-8") as fh:
        return parse_toml_text(fh.read())

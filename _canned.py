"""Loads fixtures/canned.json for the stubs. Delete once every engine is real."""
import json
from pathlib import Path

CANNED = json.loads((Path(__file__).parent / "fixtures" / "canned.json").read_text(encoding="utf-8"))


def canned(section, key):
    try:
        return CANNED[section][key]
    except KeyError:
        raise KeyError("stub has no canned %s for %r; only the 10 fixtures are supported" % (section, key))

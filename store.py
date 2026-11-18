"""Shared state for the engines. STUB: an in-memory dict.

Lane B replaces the inside with a database. Keep these functions.
"""
_data = {}


def put(kind, id_, obj):
    _data.setdefault(kind, {})[id_] = obj
    return obj


def get(kind, id_):
    return _data.get(kind, {}).get(id_)


def all(kind):  # noqa: A001
    return list(_data.get(kind, {}).values())


def reset():
    _data.clear()

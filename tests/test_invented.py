# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
"""Run: python tests/test_invented.py. Needs no game and no save: everything in it is made up."""
import os, tempfile
import world
from world import core, items


def bits(*missing):
    b = bytearray(b"\xff" * (world.TOTAL // 8 + 1))
    for i in missing: b[i >> 3] &= ~(1 << (i & 7))
    return b


with tempfile.TemporaryDirectory() as t:
    nav = world.write_game(t)
    assert os.path.samefile(core.find_nav(t), nav)
    net = core.Network(nav)
    assert [(r.name, r.type, r.tunnel, r.overpass, len(r.nodes)) for r in net.roads[:3]] == [
        ("main_street", "street", False, False, 10), ("river_ramp", "street", False, True, 3), ("long_tunnel", "highway", True, False, 9)]

    # one ramp above another road and the end of a tunnel are missing; the secret road does not count
    everything = dict(smashed=["DISCOUNT_BOARD_XP_A_001", "DISCOUNT_BOARD_XP_C_003", "MASCOTS_REGION_1_001"], barns={247: 1, 3929: 3},
                      cars={"001": "Collected", "002": "Spotted", "010": "Hidden", "012": "Hidden"}, landmarks=["old_mill"])
    body = world.content(bits(10, 11, 12, 20, 21, 31), world.TOTAL, 2, **everything)
    save = world.write_save(os.path.join(t, "C_ProfileData"), body)
    assert core.decode(save)[:len(body)] == body
    total, b, stat = core.read_save(save)
    done, count, missing, regions = core.find_missing(net, total, b)
    assert (total, stat, done, count, regions) == (34, 2, 2, 4, {"Tokyo City": [1, 2], "Ohtani": [1, 2]})
    assert {(m.name, m.region, m.type, m.hint, m.metres) for m in missing} == {("river_ramp", "Tokyo City", "ramp", "bridge", 100), ("long_tunnel", "Ohtani", "highway", "tunnel", 200)}

    # the hidden things, each checked against the save's own counters
    places = items.read_places(os.path.join(t, "media"))
    kinds = {k.key: k for k in items.find_items(places, core.decode(save))}
    assert {k: (v.done, v.total, [m[0] for m in v.missed]) for k, v in kinds.items()} == {
        "board": (2, 3, ["DISCOUNT_BOARD_XP_B_002"]), "mascot": (1, 2, ["MASCOTS_REGION_1_002"]), "barn": (1, 2, ["247"]),
        "treasure": (1, 2, ["002"]), "land": (1, 2, ["stone_gate"])}                # cars 010 and 012 have no clue yet: not shown
    wrong = body.replace(b"MediumValueBoardsSmashed\x11\0\0\0\0", b"MediumValueBoardsSmashed\x11\0\0\0\1")
    board = next(k for k in items.find_items(places, wrong) if k.key == "board")
    assert (board.done, board.missed) == (3, None)                                  # numbers that do not fit: only a count, no place
    later = world.content(bits(), world.TOTAL, 4, cars={"012": "Spotted"})
    assert ("012", "Number 12", 1700.0, 0.0, 780.0) in next(k for k in items.find_items(places, later) if k.key == "treasure").missed

    # everything driven, nothing driven, and the kind of save that is not packed
    assert core.find_missing(net, total, bits())[:3] == (4, 4, [])
    assert core.find_missing(net, total, bytes(5))[0] == 0
    assert core.read_save(world.write_save(os.path.join(t, "plain"), body, packed=False))[2] == 2

    # a damaged save, another file, a save from another game version or without roads: a clear message, never "missing roads"
    good = open(save, "rb").read()
    for bad in (good[:-16] + bytes(16), good[:100] + bytes(50) + good[150:], good[:-528], b"", b"x" * 5000):
        open(save, "wb").write(bad)
        try: core.read_save(save); raise SystemExit("a damaged save was accepted")
        except core.Problem: pass
    for act in (lambda: core.find_missing(net, total + 1, b), lambda: core.read_save(world.write_save(save, b"nothing here"))):
        try: act(); raise SystemExit("no message")
        except core.Problem: pass

    # what the page gets
    import zeroleft
    d = zeroleft.Api(world.write_save(save, body), nav).load()
    assert "error" not in d and (d["done"], d["total"], len(d["missing"]), len(d["items"]), len(d["map"]["roads"])) == (2, 4, 2, 5, 4), d.get("error")
print("all good: made-up map, made-up save")

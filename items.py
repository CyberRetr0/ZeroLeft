# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
"""Reads which hidden things a Forza Horizon 6 save still misses, and where they are. Never writes anything.
Only what the game itself does not show on its map: no speed traps, zones, trailblazers or danger signs."""
import os, re, sqlite3, struct
from collections import namedtuple

BRIO = os.path.join("Tracks", "Brio")
# car id in the save: (name in the game's place list, name to show)
BARNS = {247: ("TOY_2000GT_69", "1969 Toyota 2000GT"), 265: ("POR_911Turbo_82", "1982 Porsche 911 Turbo"),
         325: ("LAM_DiabloSV_97", "1997 Lamborghini Diablo SV"), 567: ("NIS_R390_98", "1998 Nissan R390"),
         569: ("HON_NSXRGT_05", "2005 Honda NSX-R GT"), 1042: ("NIS_Skyline2000GTR_71", "1971 Nissan Skyline 2000GT-R"),
         1293: ("FOR_RS500_87", "1987 Ford Sierra RS500"), 1335: ("MAZ_55_787B_91", "1991 Mazda #55 787B"),
         1586: ("LIN_Continental_62", "1962 Lincoln Continental"), 1591: ("PEU_205T16_84", "1984 Peugeot 205 T16"),
         2652: ("MIT_PajeroEvo_97", "1997 Mitsubishi Pajero Evolution"), 2801: ("NIS_11_Skyline_84", "1984 Nissan #11 Skyline"),
         3363: ("NIS_23_Skyline_98", "1998 Nissan #23 Skyline"), 3554: ("MIT_1_EvoTA_05", "2005 Mitsubishi #1 Lancer Evolution"),
         3929: ("NIS_Pao_89", "1989 Nissan Pao")}
# treasure car number: name to show. Later ones are shown by number, so nothing the game has not announced stands here.
CARS = {"001": "1974 Lancia Stratos HF Stradale", "002": "1981 BMW M1", "003": "1995 Mitsubishi Lancer Evolution III",
        "004": "1991 Nissan Figaro", "005": "1987 Porsche 959", "006": "1969 Dodge Charger R/T", "007": "1985 Mazda RX-7",
        "008": "2005 Ford GT", "009": "1985 Nissan Safari Turbo", "010": "1970 Citroën 2CV"}
# five landmarks have another name in the save than in the place file (two of them with the game's own typing mistakes)
SPELLED = {"cedar_lane": "cedar_avenue", "golf_course": "naruo_golf_course", "meoto_iwa": "meoto_iwa_rock",
           "irabuohashi_bridge": "irobuohashi_bridge", "kinkaku_ji_temple": "kinakuji_temple"}
SMASHED = bytes.fromhex("c3af5a4419975407")  # the table of smashed things inside the Stats record
Kind = namedtuple("Kind", "key total done missed")  # missed: [(id, detail, x, y, z)], or None when only the count is certain


def name_hash(name):  # FNV-1a, 64 bit: how the save writes a name
    h = 0xcbf29ce484222325
    for c in name.encode():
        h = (h ^ c) * 0x100000001b3 & 0xffffffffffffffff
    return h.to_bytes(8, "little")


# ---------- places, from the player's own game ----------
def read_places(media):
    """{kind: {id: (detail, x, y, z)}} from the installed game. A kind whose file is missing or changed is left out."""
    def text(*p):
        try:
            with open(os.path.join(media, BRIO, *p), encoding="utf-8-sig", errors="replace") as f:
                return f.read()
        except OSError:
            return ""
    num, out = r'(-?[\d.]+(?:[eE]-?\d+)?)', {}
    spots = {n: (float(x), float(y), float(z)) for n, x, y, z in
             re.findall(rf'GameplayID="([^"]+)">\s*<Pos value="{num},{num},{num}"', text("Ribbon_00", "GameObjs.xml"))}
    size = {"A": "Small", "B": "Medium", "C": "Large"}
    out["board"] = {n: (size[n[18]], *p) for n, p in spots.items() if re.match(r"DISCOUNT_BOARD_XP_[ABC]_", n)}
    out["mascot"] = {n: ("", *p) for n, p in spots.items() if n.startswith("MASCOTS_REGION_")}
    out["barn"] = {c: (show, *spots["BARN_FIND_" + n]) for c, (n, show) in BARNS.items() if "BARN_FIND_" + n in spots}
    out["treasure"] = {n: (CARS.get(n, f"Number {int(n)}"), float(x), float(y), float(z)) for n, x, y, z in
                       re.findall(rf'<Name value="sidi_treasurecar_(\d+)_spawn"/>\s*<GUID [^>]*>\s*<SceneTransform [^>]*_41="{num}" value._42="{num}" value._43="{num}"',
                                  text("trackroutes", "route0.nt"))}
    zones = re.findall(rf'<triggerzone [^>]*name="([^"]+)"[^>]*>\s*<position x="{num}" y="{num}" z="{num}"',
                       text("triggerzones", "tz_world_constraints", "landmark_triggers.tz"))
    out["land"] = {SPELLED.get(n, n): (n.replace("_", " ").title(), float(x), float(y), float(z))
                   for n, x, y, z in zones if n != "festival_site_parking_lot"}
    return {k: v for k, v in out.items() if v}


# ---------- the save ----------
def _record(plain, name):
    """The bytes of a named record, or b"" if the save does not have it yet."""
    key, at = struct.pack("<I", len(name)) + name, -1
    while (at := plain.find(key, at + 1)) >= 0:
        o = at + len(key)
        n, = struct.unpack_from("<I", plain, o)
        if n < 100 and o + 12 + n <= len(plain):  # the name can also turn up in other places
            size, version = struct.unpack_from("<2I", plain, o + 8 + n)
            if version in (1, 2) and 8 <= size <= len(plain) - o - 12 - n:
                return plain[o + 12 + n:o + 12 + n + size]
    return b""


def _table(b, o, deep=0):
    """A nested table: count, then name hash and value (or a further table). Returns (table, end)."""
    n, = struct.unpack_from("<I", b, o)
    if n > 20000 or deep > 6:
        raise ValueError("not a table")
    t, o = {}, o + 4
    for _ in range(n):
        key, o = b[o:o + 8], o + 8
        first, second = struct.unpack_from("<2I", b, o)
        if not second or first > 20000:  # a number of 8 bytes; a table goes on with a name hash, which is never 0
            t[key], o = first | second << 32, o + 8
        else:
            t[key], o = _table(b, o, deep + 1)
    return t, o


def _stat(stats, key):
    at = stats.find(key)
    return _table(stats, at + 8)[0] if at >= 0 else {}


def _counter(plain, name):
    """One of the game's own counters. Not there yet means 0."""
    key = struct.pack("<I", len(name)) + name.encode() + b"\x11\0\0\0"
    at = plain.find(key)
    return struct.unpack_from("<I", plain, at + len(key))[0] if at >= 0 else 0


def _barns(plain):
    """{car id: state} from the small database at the end of the save."""
    at = plain.find(b"SQLite format 3\0")
    if at < 0:
        raise ValueError("no database")
    page, = struct.unpack_from(">H", plain, at + 16)
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(plain[at:at + (len(plain) - at) // page * page])
        return dict(db.execute("select CarOrdinal, State from BarnFinds"))
    finally:
        db.close()


def _treasure(plain):
    """{car number: "Hidden", "Spotted" or "Collected"} from the tree of named states inside the save (the game's binary XML)."""
    at = plain.rfind(b"BXML", 0, max(0, plain.find(b"TreasureCarComponent")))
    if at < 0:
        raise ValueError("no treasure cars")
    count, size = struct.unpack_from("<2I", plain, at + 5)
    words, o = [], at + 13
    for _ in range(count):
        n, = struct.unpack_from("<H", plain, o)
        words.append(plain[o + 2:o + 2 + n].decode("utf-8", "replace")); o += 2 + n
    o, wide, out = at + 14 + size, 4 if count > 0xffff else 2 if count > 0xff else 1, {}

    def number(n):
        nonlocal o
        o += n
        return int.from_bytes(plain[o - n:o], "little")

    def node():
        """Returns (attributes, children) of one element."""
        flags = number(1); number(wide)
        have = {words[number(wide)]: words[number(wide)] for _ in range(number(1))} if flags & 2 else {}
        kids = [node() for _ in range(number(2))] if flags & 4 else []
        if len(kids) == 2 and (m := re.fullmatch(r"sidi_treasurecar_(\d+)_save_state", kids[0][0].get("value", ""))):
            out[m[1]] = next(a["value"] for a, _ in kids[1][1] if a.get("id") == "State")
        return have, kids
    node()
    if not out:
        raise ValueError("no treasure cars")
    return out


def find_items(places, plain):
    """[Kind]. Each number is checked against the game's own counter; if it does not fit, only the count is given."""
    out = []

    def add(key, missed_ids, counter):
        """missed_ids: function that names the missed ones. counter: the game's number, or None if it has none."""
        all_ = places.get(key)
        if not all_:
            return
        try:
            gone = missed_ids(all_)
        except (ValueError, KeyError, IndexError, StopIteration, struct.error, sqlite3.Error, MemoryError):
            gone = None
        if gone is None or counter not in (None, len(all_) - len(gone)):
            if counter is not None and counter <= len(all_):
                out.append(Kind(key, len(all_), counter, None))
            return
        out.append(Kind(key, len(all_), len(all_) - len(gone), _route([(str(i), *all_[i]) for i in gone])))

    stats = _record(plain, b"Stats")

    def smashed(ids):
        got = _stat(stats, SMASHED)
        got = next(iter(got.values())) if got else {}
        return [i for i in ids if name_hash(i) not in got]

    boards = _counter(plain, "SmallValueBoardsSmashed") + _counter(plain, "MediumValueBoardsSmashed") + _counter(plain, "HighValueBoardsSmashed")
    add("board", smashed, boards)
    add("mascot", lambda ids: smashed(ids) if stats else None, None)
    add("barn", lambda ids: (lambda s: [i for i in ids if s[i] == 1])(_barns(plain)), None)

    try:
        cars = _treasure(plain)
    except (ValueError, KeyError, IndexError, StopIteration, struct.error, RecursionError):
        cars = {}
    if cars:  # nine cars were there from the start; a later one without a clue so far may not be announced yet: no spoilers
        places = {**places, "treasure": {n: p for n, p in places.get("treasure", {}).items() if n <= "009" or cars.get(n, "Hidden") != "Hidden"}}
        add("treasure", lambda ids: [i for i in ids if cars.get(i) != "Collected"], None)

    def landmarks(ids):
        b = _record(plain, b"LandmarkSaveStateBrio")
        got = {b[8 + 8 * i:16 + 8 * i] for i in range(struct.unpack_from("<I", b, 4)[0])} if b else set()
        return [i for i in ids if name_hash(i) not in got]

    add("land", landmarks, _counter(plain, "LocationsDiscovered"))
    return out


def _route(todo):
    """Each item is followed by the closest one still to do."""
    route = []
    while todo:
        x, _, z = route[-1][2:] if route else todo[0][2:]
        i = min(todo, key=lambda i: (i[2] - x) ** 2 + (i[4] - z) ** 2)
        todo.remove(i); route.append(i)
    return route

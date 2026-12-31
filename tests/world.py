# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
"""An invented little game world and saves for it, so the tests need neither the game nor anyone's save."""
import os, sqlite3, struct, sys, zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import core, items
from Crypto.Cipher import AES

line = lambda x0, x1, z, y=0: [(x, y, z) for x in range(x0, x1 + 1, 100)]
ROADS = [("main_street", "street", {}, line(0, 900, 500)),                                             # points 0 to 9
         ("river_ramp", "street", {"spline_profile": "overpass_a"}, [(450, 10, z) for z in (450, 500, 550)]),  # 10 to 12
         ("long_tunnel", "highway", {"is_tunnel": "1"}, line(1100, 1900, 200)),                        # 13 to 21
         ("field_road", "dirt", {}, line(1100, 1900, 800)),                                            # 22 to 30
         ("secret_road", "hidden", {}, line(1100, 1300, 900))]                                         # 31 to 33, not counted
TOTAL = sum(len(r[3]) for r in ROADS)
REGIONS = {"city": (0, 1000), "festival": (1000, 2000)}                                                 # from x to x
OBJECTS = {"DISCOUNT_BOARD_XP_A_001": (100, 5, 500), "DISCOUNT_BOARD_XP_B_002": (200, 0, 510), "DISCOUNT_BOARD_XP_C_003": (300, 0, 530),
           "MASCOTS_REGION_1_001": (400, 0, 500), "MASCOTS_REGION_1_002": (800, 0, 540), "BARN_FIND_TOY_2000GT_69": (1200, 0, 700),
           "BARN_FIND_NIS_Pao_89": (1500, 0, 700)}
CARS = {"001": (600, 0, 480), "002": (700, 0, 480), "010": (1800, 0, 780), "012": (1700, 0, 780)}
LANDMARKS = {"old_mill": (500, 0, 600), "stone_gate": (1600, 0, 300)}


def write_game(folder):
    """The few game files Zero Left reads. Returns the path of the road file."""
    def put(path, data):
        p = os.path.join(folder, "media", path); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data if isinstance(data, bytes) else data.encode())
        return p
    keys, vals, tags, nodes, roads, order = ["ai_disabled"], [], [], b"", b"", []
    index = lambda words, w: words.index(w) if w in words else words.append(w) or len(words) - 1
    for rid, (name, kind, more, points) in enumerate(ROADS):
        mine = [(index(keys, k), index(vals, v)) for k, v in {"display_name": name, "road_type": kind, **more}.items()]
        roads += struct.pack("<QQIHH", len(order), len(tags), len(points), len(mine), rid)
        tags += mine
        for p in points:
            nodes += struct.pack("<16x3f12xH6x", *p, len(order)); order.append(len(order))

    def table(words):
        offs, text = [], b""
        for w in words: offs.append(len(text)); text += w.encode() + b"\0"
        return struct.pack(f"<{len(offs) + len(offs) % 2}Q", *offs, *[0] * (len(offs) % 2)), text
    (ko, kt), (vo, vt) = table(keys), table(vals)
    head = b"WVAN".ljust(0x58, b"\0") + struct.pack("<10I", len(order), len(ROADS), len(order), 0, len(tags), len(keys), len(vals), len(kt), 0, TOTAL)
    nav = put("OpenWorld/Brio/Freeroam/Brio_00.nav", head + nodes + roads + bytes(8) + struct.pack(f"<{len(order)}Q", *order)
              + b"".join(struct.pack("<QQ", *t) for t in tags) + ko + vo + kt + bytes(-len(kt) % 8) + vt)
    for name, (a, b) in REGIONS.items():
        put(f"Tracks/Brio/trackroutes/map_region_{name}.nt", "\n".join(f'<p _41="{x}" _43="{z}"/>' for x, z in ((a, 0), (b, 0), (b, 1000), (a, 1000))))
    put("Tracks/Brio/Ribbon_00/GameObjs.xml", "\n".join(f'<Obj GameplayID="{n}">\n<Pos value="{x},{y},{z}"/></Obj>' for n, (x, y, z) in OBJECTS.items()))
    put("Tracks/Brio/trackroutes/route0.nt", "\n".join(f'<Name value="sidi_treasurecar_{n}_spawn"/><GUID value="0"/><SceneTransform value._41="{x}" value._42="{y}" value._43="{z}"/>'
                                                      for n, (x, y, z) in CARS.items()))
    put("Tracks/Brio/triggerzones/tz_world_constraints/landmark_triggers.tz", "\n".join(f'<triggerzone name="{n}">\n<position x="{x}" y="{y}" z="{z}"/></triggerzone>'
                                                                                     for n, (x, y, z) in LANDMARKS.items()))
    return nav


def content(bits, total, roads_done, smashed=(), barns=None, cars=None, landmarks=()):
    """The readable inside of a save. barns: {car id: 1 missed or 3 found}, cars: {number: "Hidden", "Spotted" or "Collected"}."""
    word = lambda s: struct.pack("<I", len(s)) + s.encode()
    record = lambda name, body: word(name) + struct.pack("<I4sI", 4, b"test", 0) + struct.pack("<2I", len(body) + 4, 1) + body
    counter = lambda name, n: word(name) + b"\x11\0\0\0" + struct.pack("<I", n)
    size = {"Small": "_A_", "Medium": "_B_", "High": "_C_"}
    out = record("RoadDiscoveryBrio", struct.pack("<I", total) + bytes(bits)) + counter("RoadsDiscovered", roads_done)
    for name, mark in size.items():
        out += counter(name + "ValueBoardsSmashed", sum(n.startswith("DISCOUNT") and mark in n for n in smashed))
    if smashed:
        out += record("Stats", items.SMASHED + struct.pack("<I", 1) + items.name_hash("invented") + struct.pack("<I", len(smashed))
                      + b"".join(items.name_hash(n) + struct.pack("<Q", 1) for n in smashed))
    out += counter("LocationsDiscovered", len(landmarks)) + record("LandmarkSaveStateBrio", struct.pack("<I", len(landmarks)) + b"".join(map(items.name_hash, landmarks)))
    if cars:
        words = ["TreasureCarComponent", "id", "State", "value"]
        at = lambda w: struct.pack("<H", words.index(w) if w in words else words.append(w) or len(words) - 1)

        def node(kids=(), **have):
            return bytes([2 * bool(have) | 4 * bool(kids)]) + at("TreasureCarComponent") + (bytes([len(have)]) + b"".join(at(k) + at(v) for k, v in have.items()) if have else b"") \
                + (struct.pack("<H", len(kids)) + b"".join(kids) if kids else b"")
        tree = node([node([node(value=f"sidi_treasurecar_{n}_save_state"), node([node(id="State", value=s)])]) for n, s in cars.items()])
        words += [f"filler{i}" for i in range(300)]                       # more than 255 words, as in a real save: two bytes for each number
        text = b"".join(struct.pack("<H", len(w)) + w.encode() for w in words)
        out += b"BXML\1" + struct.pack("<2I", len(words), len(text)) + text + b"\0" + tree
    if barns:
        db = sqlite3.connect(":memory:"); db.execute("create table BarnFinds(CarOrdinal int, State int)")
        db.executemany("insert into BarnFinds values(?, ?)", barns.items()); db.commit(); out += db.serialize()
    return out


def write_save(path, body, packed=True):
    """Signs and locks the content the way the game does. For tests only: never put such a file into a game folder."""
    if packed:
        z = zlib.compress(body); body = struct.pack("<II", len(z), len(body)) + z
    pad = -len(body) % core.PAGE; body += bytes(pad)
    iv = os.urandom(16); head = iv + struct.pack("<I", pad); out = head + core._cmac(struct.pack("<I", len(body)) + head)
    for i in range(0, len(body), core.PAGE):
        page, mac_iv = body[i:i + core.PAGE], core._next_iv(iv)
        out += AES.new(core.DATA_KEY, AES.MODE_CBC, iv).encrypt(page) + AES.new(core.DATA_KEY, AES.MODE_ECB).encrypt(core.strxor(core._cmac(page), mac_iv))
        iv = core._next_iv(mac_iv)
    with open(path, "wb") as f: f.write(out)
    return path

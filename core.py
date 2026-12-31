# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
# How a save is opened (the part "save file") follows Forza Crypto Tool, Copyright (C) 2026 DVS-code, GPL-3.0,
# https://github.com/DVS-code/Forza-Crypto-Tool. Rewritten in Python and changed for Zero Left, December 2026.
"""Reads a Forza Horizon 6 save and the game's road network. Never writes to either."""
import ctypes, glob, hashlib, hmac, math, os, re, struct, zlib
from collections import namedtuple
from Crypto.Cipher import AES
from Crypto.Hash import CMAC
from Crypto.Util.strxor import strxor

# Key used by the game for player profiles, as published by the Forza Crypto Tool project (DVS-code, GPL-3.0):
# https://github.com/DVS-code/Forza-Crypto-Tool
SALT = bytes.fromhex("743430786a716d78697a316968323472623833737877766f7a356e3533386738")
INFO = bytes.fromhex("756f627172777a77327879337a3563616f7a6c6e3075306c327678386371736f")
DATA_KEY = bytes.fromhex("2067b0137f154bf2a18a79e2965f84b552ba125d5fc2d1329fd3606f5b07eea3")
MAC_KEY = bytes.fromhex("1288469a1c5b293742ddd179404c4db7")
PAGE, MAC, HEAD = 0x200, 0x10, 0x24
NAV = os.path.join("media", "OpenWorld", "Brio", "Freeroam", "Brio_00.nav")
REGIONS = {"city": "Tokyo City", "east_coast": "Ito", "festival": "Ohtani", "south_plains": "Minamino",
           "highlands": "Takashiro", "north_plains": "Hokubu", "canyon": "Shimanoyama", "south_coast": "Nangan",
           "snowy_mountains": "Sotoyama", "legend_island": "Legend Island"}
# road types the game leaves out of its road counter (checked: the rest add up to the game's 671)
NOT_COUNTED = {"hidden", "evolving_world"}


class Problem(Exception):
    """An error with a message the player can act on."""


# ---------- save file ----------
def _cmac(data):
    return CMAC.new(MAC_KEY, data, ciphermod=AES).digest()


def _next_iv(iv):  # HKDF-SHA256, one block
    return hmac.new(hmac.new(SALT, iv, hashlib.sha256).digest(), INFO + b"\1", hashlib.sha256).digest()[:16]


def is_profile(data):
    """True if the bytes are an FH6 player profile (the header is signed)."""
    if len(data) <= HEAD or (len(data) - HEAD) % (PAGE + MAC):
        return False
    total = (len(data) - HEAD) // (PAGE + MAC) * PAGE
    return _cmac(struct.pack("<I", total) + data[:20]) == data[20:36]


ROADS = b"\x11\0\0\0RoadDiscoveryBrio"
DAMAGED = ("This save could not be read. The game may be writing it right now: wait a moment, then use Files > Reload "
           "save.\n\nIf it stays like this, the file is damaged or a game update changed it.")


def decode(path):
    """The readable content of a player profile file."""
    with open(path, "rb") as f:
        data = f.read()
    if not is_profile(data):
        raise Problem("That file is not a Forza Horizon 6 save.\n\nPick the file named C_ProfileData.")
    iv, out, sign = data[:16], bytearray(), AES.new(DATA_KEY, AES.MODE_ECB)
    for o in range(HEAD, len(data), PAGE + MAC):
        page, mac_iv = AES.new(DATA_KEY, AES.MODE_CBC, iv).decrypt(data[o:o + PAGE]), _next_iv(iv)
        # every page is signed: a half-written save must not show up as "missing roads"
        if sign.encrypt(strxor(_cmac(page), mac_iv)) != data[o + PAGE:o + PAGE + MAC]:
            raise Problem(DAMAGED)
        out += page
        iv = _next_iv(mac_iv)
    try:
        key, plain = ROADS, bytes(out)
        if key not in plain:  # C_ProfileData is compressed, the copy in AppData is not
            plain = zlib.decompressobj().decompress(plain[8:8 + struct.unpack_from("<I", plain)[0]])
        if key not in plain:
            raise Problem("This save has no roads in it yet.\n\nDrive for a few minutes, let the game save, then try "
                          "again.")
        return plain
    except (zlib.error, ValueError, struct.error):
        raise Problem(DAMAGED)


def read_save(path):
    return roads_in(decode(path))


def roads_in(plain):
    """Returns (total ids, discovered bitset, the game's own number of discovered roads or None)."""
    try:
        key = ROADS
        o = plain.index(key) + len(key)
        o += 4 + struct.unpack_from("<I", plain, o)[0] + 4
        size, _, total = struct.unpack_from("<3I", plain, o)
        bits, stat = plain[o + 12:o + 4 + size], b"\x0f\0\0\0RoadsDiscovered\x11\0\0\0"
        if len(bits) <= total // 8:
            raise Problem(DAMAGED)
        at = plain.find(stat)
        return total, bits, struct.unpack_from("<I", plain, at + len(stat))[0] if at >= 0 else None
    except (ValueError, struct.error):
        raise Problem(DAMAGED)


# ---------- game road network ----------
Road = namedtuple("Road", "name type tunnel overpass nodes")  # nodes run in the driving direction


class Network:
    def __init__(self, nav_path):
        with open(nav_path, "rb") as f:
            b = f.read()
        try:
            self._parse(b)
        except (struct.error, ValueError, IndexError, KeyError):
            raise Problem("The game's road file could not be read. A game update may have changed the format.")
        self.grid = {}  # road pieces by 40 m square, to look up what passes above or below a point
        for r in self.roads:
            for a, b in zip(r.nodes, r.nodes[1:]):
                pa, pb = self.pos[a], self.pos[b]
                for s in {(p[0] // 40, p[2] // 40) for p in (pa, pb)}:
                    self.grid.setdefault(s, []).append((pa, pb))
        self.links = {}  # point: [(next point, road, True if that is against the driving direction)]
        for r in self.roads:
            if r.type not in NOT_COUNTED:
                for a, b in zip(r.nodes, r.nodes[1:]):
                    self.links.setdefault(b, []).append((a, r, False))
                    self.links.setdefault(a, []).append((b, r, True))
        self.regions, self._homes = {}, {}
        media = os.path.abspath(os.path.join(os.path.dirname(nav_path), "..", "..", ".."))
        for p in glob.glob(os.path.join(glob.escape(media), "Tracks", "Brio", "trackroutes", "map_region_*.nt")):
            with open(p, encoding="utf-8", errors="replace") as f:
                pts = re.findall(r'_41="([-\d.]+)".*?_43="([-\d.]+)"', f.read())
            key = os.path.basename(p)[11:-3]
            self.regions[REGIONS.get(key, key.replace("_", " ").title())] = [(float(x), float(z)) for x, z in pts]

    def _parse(self, b):
        if b[:4] != b"WVAN":
            raise Problem("That is not the road file.\n\nPick the Forza Horizon 6 game folder.")
        nn, nr, nl, _, ntag, nkey, nval, keylen, _, self.total = struct.unpack_from("<10I", b, 0x58)
        self.pos, self.ids = [], []
        for i in range(nn):
            n = struct.unpack_from("<16x3f12xH", b, 0x80 + 48 * i)
            self.pos.append(n[:3])
            self.ids.append(n[3])
        roads_at = 0x80 + 48 * nn
        order = struct.unpack_from(f"<{nl}Q", b, roads_at + 24 * nr + 8)
        # tags: (key, value) index pairs, then string offsets, then the two string tables
        up = lambda n: (n + 7) // 8 * 8
        keys_at = b.index(b"ai_disabled\0")
        even = lambda n: n + n % 2  # both offset tables are padded to 16 bytes
        offs_at = keys_at - 8 * (even(nkey) + even(nval))
        tags_at = offs_at - 16 * ntag
        keys = [self._text(b, keys_at, offs_at, k) for k in range(nkey)]
        vals = [self._text(b, keys_at + up(keylen), offs_at, even(nkey) + v) for v in range(nval)]
        self.roads = []
        for i in range(nr):
            first, tag, count, ntags, rid = struct.unpack_from("<QQIHH", b, roads_at + 24 * i)
            t = {}
            for j in range(tag, tag + ntags):
                k, v = struct.unpack_from("<QQ", b, tags_at + 16 * j)
                t[keys[k]] = vals[v]
            self.roads.append(Road(t.get("display_name", f"road_{rid}"), t.get("road_type", ""), "is_tunnel" in t,
                                   "overpass" in t.get("spline_profile", ""), order[first:first + count]))

    @staticmethod
    def _text(b, base, offs_at, k):
        s = base + struct.unpack_from("<Q", b, offs_at + 8 * k)[0]
        return b[s:b.index(b"\0", s)].decode()

    def crossings(self, n):
        """Which of "above" / "below" have another road within 8 m sideways and 4 to 40 m in height."""
        x, y, z = self.pos[n]
        out = set()
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for (ax, ay, az), (bx, by, bz) in self.grid.get((x // 40 + i, z // 40 + j), ()):
                    dx, dz = bx - ax, bz - az
                    f = max(0, min(1, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz or 1)))
                    up = ay + f * (by - ay) - y
                    if 4 < abs(up) < 40 and math.hypot(ax + f * dx - x, az + f * dz - z) < 8:
                        out.add("above" if up > 0 else "below")
        return out

    def beside(self, x, y, z):
        """(metres sideways, metres up) from the closest road within 400 m, or None."""
        best = None
        for ring in range(11):
            for i in range(-ring, ring + 1):
                for j in range(-ring, ring + 1) if abs(i) == ring else (-ring, ring):
                    for piece in self.grid.get((x // 40 + i, z // 40 + j), ()):
                        for p in piece:
                            d = math.hypot(p[0] - x, p[2] - z)
                            if best is None or d < best[0]:
                                best = d, y - p[1]
            if best and best[0] <= ring * 40:
                break
        return best

    def way_in(self, first, second, metres=500):
        """The points that lead into the piece first > second, traced back along the straightest road."""
        path, here, ahead = [first], first, second
        flat = lambda a, b: math.atan2(self.pos[b][2] - self.pos[a][2], self.pos[b][0] - self.pos[a][0])
        while metres > 0:
            best = None
            for n, _, wrong_way in self.links.get(here, ()):
                turn = abs((flat(n, here) - flat(here, ahead) + math.pi) % (2 * math.pi) - math.pi)
                if n != ahead and n not in path and turn < 1.7 and (best is None or turn + wrong_way < best[0]):
                    best = turn + wrong_way, n
            if not best:
                break
            ahead, here = here, best[1]
            metres -= math.dist(self.pos[ahead], self.pos[here])
            path.append(here)
        return path[::-1]

    def region_of(self, n):
        if n not in self._homes:  # points never move, so each is looked up once
            self._homes[n] = self._find_region(n)
        return self._homes[n]

    def _find_region(self, n):
        x, _, z = self.pos[n]
        for name, poly in self.regions.items():
            c = False
            for (x1, z1), (x2, z2) in zip(poly, poly[1:] + poly[:1]):
                if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / (z2 - z1) + x1:
                    c = not c
            if c:
                return name
        return "Other"


Missing = namedtuple("Missing", "name region type metres lines centre hint way_in")


def find_missing(net, total, bits):
    """Returns (roads done, roads counted, [Missing], {region: [done, counted]}) using the same roads as the game's counter."""
    if total != net.total:
        raise Problem("The save and the game files are from different game versions.\n\n"
                      "Update the game, start it once, then try again.")
    found = lambda n: bits[net.ids[n] >> 3] >> (net.ids[n] & 7) & 1
    dist = lambda a, b: math.dist(net.pos[a], net.pos[b])
    counted = {}
    for r in net.roads:
        if r.type not in NOT_COUNTED:
            counted.setdefault(r.name, []).append(r)
    missing, regions = [], {name: [0, 0] for name in net.regions}
    for name, parts in counted.items():
        lines, gone, tunnel = [], [], 0
        for r in parts:
            cur = []
            for i, n in enumerate(r.nodes):
                if not found(n):
                    gone.append(n)
                    tunnel += r.tunnel
                    cur = cur or list(r.nodes[max(i - 1, 0):i])  # start at the last driven point
                    cur.append(n)
                elif cur:
                    lines.append(cur + [n]); cur = []
            if cur:
                lines.append(cur)
        # a road that crosses a border belongs to where its missing part is, or else where most of it is
        homes = [r for r in map(net.region_of, gone or [n for r in parts for n in r.nodes[::4]]) if r != "Other"]
        region = max(set(homes), key=homes.count) if homes else "Other"
        tally = regions.setdefault(region, [0, 0])
        tally[0] += not gone
        tally[1] += 1
        if gone:
            metres = sum(dist(a, b) for l in lines for a, b in zip(l, l[1:]))
            mid = max(lines, key=len)
            some = gone[::max(1, len(gone) // 12)]  # a dozen points are enough, and all of them takes seconds
            near = [side for n in some for side in net.crossings(n)]
            # only when it fits a good part of the missing piece, not one crossing on a long road
            hint = next((h for h, c, of in (("tunnel", tunnel, gone), ("under a road", near.count("above"), some),
                                            ("bridge", near.count("below"), some)) if c * 3 >= len(of)), "")
            # a short piece of overpass with other roads at both ends is what players call a ramp
            ramp = metres < 600 and all(r.overpass for r in parts if any(n in gone for n in r.nodes))
            missing.append(Missing(name, region, "ramp" if ramp else parts[0].type, metres, lines, mid[len(mid) // 2], hint,
                                   net.way_in(*mid[:2]) if len(mid) > 1 else []))
    left = lambda r: regions[r][1] - regions[r][0]
    # nearly finished regions first; inside a region each road is followed by the closest one still to do
    route, here = [], None
    for name in sorted({m.region for m in missing}, key=lambda r: (left(r), r)):
        todo = [m for m in missing if m.region == name]
        while todo:
            m = min(todo, key=lambda m: dist(m.centre, here) if here is not None else -m.metres)
            todo.remove(m); route.append(m); here = m.centre
    missing = route
    return len(counted) - len(missing), len(counted), missing, regions


# ---------- finding the files ----------
def _drives():
    """Fixed and removable drives. Network drives are left out: one that is offline can freeze the search."""
    k = ctypes.windll.kernel32
    return [d for i in range(26) if k.GetLogicalDrives() >> i & 1
            for d in [chr(65 + i) + ":\\"] if k.GetDriveTypeW(d) in (2, 3)]


def _xbox_folders():
    """Where the Xbox app installs on each drive. The name is the player's choice and is noted in .GamingRoot."""
    found = []
    for d in _drives():
        names = {"XboxGames"}
        try:
            with open(d + ".GamingRoot", "rb") as f:
                b = f.read()
            if b[:4] == b"RGBX":
                names.update(n for n in b[8:].decode("utf-16le", "ignore").split("\0") if n)
        except OSError:
            pass
        found += [os.path.join(d, n) for n in names]
    return found


def _rank(p):
    """Sort key: real saves before the game's own older copies, then newest first."""
    name = os.path.basename(p)
    try:
        return "Backup" in name or "SCopy" in name, -os.path.getmtime(p)
    except OSError:  # the game just replaced it
        return True, 0


def profiles(folder):
    """The best save of every player below a folder, best first."""
    best = {}
    for p in sorted(glob.glob(os.path.join(glob.escape(folder), "**", "*Profile*"), recursive=True), key=_rank):
        player = os.path.normcase(os.path.dirname(p)).removesuffix("_backup")
        try:
            if player not in best and os.path.isfile(p) and os.path.getsize(p) > 20_000:
                with open(p, "rb") as f:
                    if is_profile(f.read()):
                        best[player] = p
        except OSError:  # in use by the game
            pass
    return sorted(best.values(), key=_rank)


def newest_profile(folder):
    """Newest real save below a folder, or None."""
    return next(iter(profiles(folder)), None)


def save_folders():
    """Existing save folders on this PC as (kind, folder): "last" is the one the game itself noted down."""
    local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ForzaHorizon6")
    folders = []
    for p in glob.glob(os.path.join(glob.escape(local), "SaveFolderMetadata_*", "LastSaveFolderLocation")):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:  # the game notes its save folder here
                folders.append(("last", f.read().strip("\0 \r\n")))
        except OSError:
            pass
    folders += [("xbox", g) for x in _xbox_folders() for g in glob.glob(os.path.join(glob.escape(x), "GameSave*", "pgs", "*", "current"))]
    folders.append(("steam", os.path.join(local, "LocalStorage_Shared")))
    return [(kind, f) for kind, f in folders if os.path.isdir(f)]


def find_saves():
    """The save of every player on this PC, best first."""
    folders = {os.path.normcase(os.path.realpath(f)): f for _, f in save_folders()}
    return sorted({os.path.normcase(os.path.realpath(p)): p for f in folders.values() for p in profiles(f)}.values(), key=_rank)


def find_save():
    return next(iter(find_saves()), None)


def find_nav(folder=None):
    """The road file inside a chosen folder, or in the usual Steam / Xbox app places."""
    if folder:
        tries = [os.path.join(folder, NAV), os.path.join(folder, "Content", NAV), os.path.join(folder, NAV[6:]),
                 os.path.join(folder, "Forza Horizon 6", "Content", NAV)]
        return next((p for p in tries if os.path.isfile(p)), None)
    libs = set()
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = winreg.QueryValueEx(k, "SteamPath")[0]
        libs.add(steam)
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            libs.update(p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read()))
    except OSError:
        pass
    places = [os.path.join(glob.escape(l), "steamapps", "common", "*") for l in libs]
    places += [os.path.join(glob.escape(x), "*", "Content") for x in _xbox_folders()]
    places += [d + p for d in _drives() for p in (r"Games\*", r"SteamLibrary\steamapps\common\*")]
    return next((h for p in places for h in glob.glob(os.path.join(p, NAV))), None)

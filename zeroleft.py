# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
"""Zero Left: shows the roads and hidden things you still miss in Forza Horizon 6."""
import base64, ctypes, json, os, sys, time
from ctypes import wintypes
import webview
from webview.platforms import winforms
import core, items

HERE = os.path.dirname(os.path.abspath(__file__))


class Api:
    """Called by app.html. Names starting with _ stay hidden from the page."""

    def __init__(self, save=None, nav=None):
        self._save, self._nav, self._net, self._sent, self._window = save, nav, None, False, None
        self._frame = None  # our own top row, if Windows let us have it
        self._folders, self._saves, self._places = {}, [], None
        self._open, self._time, self._looks = None, 0, 0  # the save on screen, when it was written, checks so far

    def load(self):
        out = {}
        try:
            self._nav = self._nav or core.find_nav()
            if not self._nav:
                raise core.Problem("Forza Horizon 6 was not found.\n\nUse \"Choose game folder\" and pick the folder "
                                   "the game is installed in.")
            self._net = self._net or core.Network(self._nav)
            if not self._sent:
                out["map"] = self._map()
                self._sent = True
            save = self._save or core.find_save()
            if not save:
                raise core.Problem("Your save was not found.\n\nUse \"Choose save file\" and pick the file named "
                                   "C_ProfileData.")
            out.update(self._read(save))
        except (core.Problem, OSError) as e:
            # Windows' own wording can hold the user name, and the text can end up in a shared picture
            out["error"] = str(e) if isinstance(e, core.Problem) else core.DAMAGED
            out["need"] = "game" if not self._net else "save"
        except Exception as e:  # never leave the page waiting
            out["error"] = f"Something unexpected went wrong ({type(e).__name__}).\n\nTry Files, then Reload save."
            out["need"] = "other"
        return out

    def _read(self, save):
        """What the page shows for one save. The save only counts as "on screen" once it was read well."""
        when = os.path.getmtime(save)
        plain = core.decode(save)
        ids, bits, stat = core.roads_in(plain)
        done, total, missing, regions = core.find_missing(self._net, ids, bits)
        if self._places is None:
            self._places = items.read_places(os.path.abspath(os.path.join(os.path.dirname(self._nav), "..", "..", "..")))
        self._open, self._time = save, when
        return dict(items=self._items(plain), done=done, total=total, stat=stat, regions=regions, missing=[
            dict(name=m.name, region=m.region, type=m.type, metres=m.metres, hint=m.hint, mid=self._flat([m.centre]),
                 way=self._flat(m.way_in), lines=[self._flat(l) for l in m.lines if len(l) > 1]) for m in missing])

    def _items(self, plain):
        """The hidden things as the page wants them. A problem here must never cost the player the road map."""
        try:
            return [dict(key=k.key, total=k.total, done=k.done, missed=k.missed and [
                dict(id=i, detail=detail, x=x, z=z, near=k.key != "land" and self._net.beside(x, y, z)) for i, detail, x, y, z in k.missed])
                for k in items.find_items(self._places, plain)]
        except Exception:
            return []

    def changed(self):
        """New data if the game has saved since the last look, else None."""
        if not self._net:  # without the game files there is nothing to update
            return None
        try:
            self._looks += 1
            save = self._save or self._open
            if not self._save and (not save or self._looks % 15 == 0):  # looking on every drive each time is slow
                save = core.find_save()
            if save and (save != self._open or os.path.getmtime(save) != self._time):
                return self._read(save)  # the game may still be writing: then try again next time
        except (core.Problem, OSError):
            pass

    def save_picture(self, data):
        p = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="Zero Left.png",
                                            file_types=("Picture (*.png)",))
        if p:
            try:
                with open(p if isinstance(p, str) else p[0], "wb") as f:
                    f.write(base64.b64decode(data.split(",", 1)[1]))
                return "Picture saved"
            except OSError:
                return "Windows did not allow saving there. Try another folder."

    def guide(self):
        """What the "Where are my files?" window shows. Folders are kept here; the page only sends back a name."""
        local = os.environ.get("LOCALAPPDATA", "?")
        short = lambda p: p and p.replace(local, "%LOCALAPPDATA%")
        self._saves, nav = core.find_saves()[:5], self._nav or core.find_nav()
        save = self._saves[0] if self._saves else None
        game = nav and os.path.abspath(os.path.join(os.path.dirname(nav), *[".."] * 4))
        at = lambda f: os.path.dirname(core.newest_profile(f) or os.path.join(f, "x"))  # right where the file is
        kinds = {k: at(f) for k, f in reversed(core.save_folders())}
        self._folders = {"save": save and os.path.dirname(save), "game": game,
                         "xbox": kinds.get("xbox"), "steam": kinds.get("steam")}
        saves = [{"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p))), "on": p == self._open} for p in self._saves]
        return {"saves": saves, "save": short(save), "game": short(game), "have": [k for k, f in self._folders.items() if f]}

    def open_folder(self, name):
        folder = self._folders.get(name)
        if folder and os.path.isdir(folder):
            os.startfile(folder)

    def use_save(self, i):
        """One of the saves the guide listed. The first one is found again by itself, so a new game save keeps working."""
        self._save = self._saves[i] if i else None
        return self.load()

    def pick_save(self):
        near = self._open or next((os.path.join(f, "x") for _, f in core.save_folders()), "")
        p = self._window.create_file_dialog(webview.FileDialog.OPEN, directory=os.path.dirname(near))
        if p:
            try:
                core.read_save(p[0])
            except (core.Problem, OSError) as e:  # keep what is on screen
                return {"need": "save", "picked": True, "error": str(e) if isinstance(e, core.Problem) else core.DAMAGED}
            self._save = p[0]
            return self.load()

    def pick_game(self):
        p = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if p:
            nav = core.find_nav(p[0])
            try:
                if not nav:
                    raise core.Problem("That folder does not have Forza Horizon 6 in it.\n\nPick the folder that contains "
                                       "the \"media\" folder.")
                net = core.Network(nav)
            except (core.Problem, OSError) as e:
                return {"need": "game", "picked": True, "error": str(e) if isinstance(e, core.Problem) else
                        "The game's road file could not be opened."}
            self._nav, self._net, self._sent, self._places = nav, net, False, None
            return self.load()

    def top_row(self, row, caps, holes):
        """The page tells where the buttons in its top row are. Answers False if the window has a normal title bar."""
        if self._frame:
            self._frame.report(row, caps, holes)
        return bool(self._frame)

    def window_button(self, name):
        """Minimise, maximise or close with the keyboard or a screen reader; the mouse goes through frame.py."""
        if self._frame and name in ("min", "max", "close"):
            self._frame.do(name)

    def _flat(self, nodes):
        return [round(c, 1) for n in nodes for c in (self._net.pos[n][0], self._net.pos[n][2])]

    def _map(self):
        return {"roads": [(r.type, self._flat(r.nodes)) for r in self._net.roads
                          if r.type not in core.NOT_COUNTED and len(r.nodes) > 1],
                "regions": list(self._net.regions.items()),
                "heights": [round(c) for p in self._net.pos[::2] for c in p]}


def page():
    """app.html with its fonts and logo put inside, so the window needs no other files."""
    def read(name):
        with open(os.path.join(HERE, name), "rb") as f:
            return f.read()
    html = read("app.html").decode()
    for font in ("gabarito", "figtree"):
        html = html.replace(f"@@{font}@@", "data:font/woff2;base64," + base64.b64encode(read(font + ".woff2")).decode())
    return html.replace("@@logo@@", read("logo.svg").decode())


def own_top_row(api):
    """Gives the title bar's place to the page. Runs just before the window shows; if it fails, the normal title bar stays."""
    try:
        import frame
        form = api._window.native

        def tell(state):
            if form.webview.CoreWebView2:
                form.webview.CoreWebView2.ExecuteScriptAsync(f"window.topRow&&topRow({json.dumps(state)})")
        api._frame = frame.Frame(form, tell)
    except Exception:
        api._frame = None


def dress_window(window, own_row):
    """Sharp taskbar icon, a thin edge in the app's own colour and, if Windows' own title bar is there, that one too."""
    u = ctypes.windll.user32
    u.LoadImageW.restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(window.native.Handle.ToInt64())
    dpi = u.GetDpiForWindow(hwnd) or 96
    px = round(24 * dpi / 96)  # the exact size of a taskbar icon, so Windows does not stretch one
    icon = u.LoadImageW(None, os.path.join(HERE, "icon.ico"), 1, px, px, 0x10)
    u.SendMessageW(hwnd, 0x80, 1, ctypes.c_void_p(icon))
    ink, edge = 0x0F0C0D, 0x2E262A  # colours as 0xBBGGRR; Windows 10 ignores these and keeps its normal bar
    colour = lambda what, c: ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, what, ctypes.byref(ctypes.c_uint(c)), 4)
    colour(20, 1)
    colour(33, 2)  # softly rounded corners
    if colour(35, ink) == 0:
        colour(36, ink)
        colour(34, edge)
    if not own_row:
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 1)  # no icon in the title bar
        u.SendMessageW(hwnd, 0x80, 0, None)
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)


def window_size():
    """(width, height) that fits the main screen, whatever its size and scaling."""
    r, u = wintypes.RECT(), ctypes.windll.user32
    u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # the screen without the taskbar
    scale = u.GetDpiForSystem() / 96
    return min(1440, int((r.right - r.left) / scale * .96)), min(900, int((r.bottom - r.top) / scale * .96))


if __name__ == "__main__":
    if not winforms.is_chromium:
        ctypes.windll.user32.MessageBoxW(None, "Zero Left needs Microsoft Edge WebView2.\n\nIt is a free part of "
                                         "Windows. Search for \"WebView2 Runtime\" on microsoft.com, install it, then "
                                         "open Zero Left again.", "Zero Left", 0x30)
        sys.exit(1)
    api = Api(*sys.argv[1:3])
    width, height = window_size()
    api._window = webview.create_window("Zero Left", html=page(), js_api=api, width=width, height=height,
                                        min_size=(min(860, width), min(500, height)), background_color="#0d0c0f")
    api._window.events.before_show += lambda: own_top_row(api)
    api._window.events.shown += lambda: dress_window(api._window, bool(api._frame))
    webview.start()

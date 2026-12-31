# Copyright (C) 2026 CyberRetr0
# SPDX-License-Identifier: GPL-3.0-only
"""Puts the app's own top row where Windows' title bar was, while it stays a normal Windows window.

The same way Windows Terminal does it: the window keeps its real frame (snapping, resizing, shadow, animations), only the
title bar height is given to the page. The page draws the buttons, and a see-through strip on top of it tells Windows which
part of the row is the title bar, minimise, maximise or close. That is what makes the snap choices appear."""
import ctypes
from ctypes import wintypes as w
from System import Action

u, shell = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
gdi, com, kernel = ctypes.WinDLL("gdi32"), ctypes.WinDLL("comctl32"), ctypes.WinDLL("kernel32")
P, L = ctypes.c_void_p, ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(L, P, w.UINT, P, P)
SUBPROC = ctypes.WINFUNCTYPE(L, P, w.UINT, P, P, P, P)
for f, res, args in ((u.DefWindowProcW, L, (P, w.UINT, P, P)), (u.SendMessageW, L, (P, w.UINT, P, P)), (u.PostMessageW, w.BOOL, (P, w.UINT, P, P)),
                     (com.DefSubclassProc, L, (P, w.UINT, P, P)), (com.SetWindowSubclass, w.BOOL, (P, SUBPROC, P, P)),
                     (u.CreateWindowExW, P, (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, P, P, P, P)),
                     (u.SetWindowPos, w.BOOL, (P, P, *[ctypes.c_int] * 4, w.UINT)), (u.SetWindowRgn, ctypes.c_int, (P, P, w.BOOL)),
                     (gdi.CreateRectRgn, P, [ctypes.c_int] * 4), (gdi.CombineRgn, ctypes.c_int, (P, P, P, ctypes.c_int)), (gdi.DeleteObject, w.BOOL, (P,)),
                     (u.GetClientRect, w.BOOL, (P, P)), (u.GetWindowRect, w.BOOL, (P, P)), (u.ScreenToClient, w.BOOL, (P, P)), (u.IsZoomed, w.BOOL, (P,)),
                     (u.GetDpiForWindow, w.UINT, (P,)), (u.MonitorFromRect, P, (P, w.DWORD)), (u.GetMonitorInfoW, w.BOOL, (P, P)),
                     (u.GetSystemMenu, P, (P, w.BOOL)), (u.EnableMenuItem, w.BOOL, (P, w.UINT, w.UINT)), (u.TrackPopupMenu, ctypes.c_int, (P, w.UINT, *[ctypes.c_int] * 3, P, P)),
                     (u.SetLayeredWindowAttributes, w.BOOL, (P, w.DWORD, w.BYTE, w.DWORD)), (kernel.GetModuleHandleW, P, (w.LPCWSTR,)), (shell.SHAppBarMessage, P, (w.DWORD, P))):
    f.restype, f.argtypes = res, args

CAPTION, MIN, MAX, TOP, TOPLEFT, TOPRIGHT, CLOSE = 2, 8, 9, 12, 13, 14, 20
NAME = {MIN: "min", MAX: "max", CLOSE: "close"}


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", P), ("icon", P),
                ("cursor", P), ("brush", P), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class APPBAR(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", P), ("message", w.UINT), ("edge", w.UINT), ("rect", w.RECT), ("param", P)]


class TRACK(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("hwnd", P), ("time", w.DWORD)]


def _xy(l):  # the point in an lParam; negative on a screen left of or above the main one
    l = l or 0
    return ctypes.c_short(l & 0xffff).value, ctypes.c_short(l >> 16 & 0xffff).value


class Frame:
    def __init__(self, form, tell):
        """form: the WinForms window, not shown yet. tell(dict): gives the page the state of its buttons. Call on the window's own thread."""
        self.form, self.tell, self.hwnd = form, tell, form.Handle.ToInt64()
        self.over = self.down = self.told = None
        # what the page last said, in screen pixels: height of the row, left edge of each button and the page's own buttons, both from the right
        self.row, self.caps, self.holes = 0, (), ()
        self._sub, self._proc = SUBPROC(self._window), WNDPROC(self._strip)  # kept here, or Python would free them
        here = kernel.GetModuleHandleW(None)
        if not u.RegisterClassW(ctypes.byref(WNDCLASS(proc=self._proc, instance=here, name="ZeroLeftTop", style=8))):
            raise ctypes.WinError()
        self.strip = u.CreateWindowExW(0x80000 | 0x200000, "ZeroLeftTop", "", 0x40000000 | 0x04000000, 0, 0, 1, 1, self.hwnd, None, here, None)
        if not self.strip:
            raise OSError("no strip")
        u.SetLayeredWindowAttributes(self.strip, 0, 255, 2)
        if not com.SetWindowSubclass(self.hwnd, self._sub, 1, None):
            raise OSError("no frame")
        u.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, 0x37)  # ask Windows to work the frame out again

    def _edge(self):
        """How thick the part of the frame is that resizes the window."""
        dpi = u.GetDpiForWindow(self.hwnd)
        return u.GetSystemMetricsForDpi(33, dpi) + u.GetSystemMetricsForDpi(92, dpi)

    # ---------- the window itself ----------
    inside = False  # while Windows reports a new size

    def _window(self, h, msg, wp, lp, _id, _data):
        try:
            if msg in (0x05, 0x47, 0x2E0):                               # size, moved, scaling
                was, self.inside = self.inside, msg != 0x2E0
                try:
                    out = com.DefSubclassProc(h, msg, wp, lp)
                finally:
                    self.inside = was
                self.place(); self.push()
                return out
            if msg == 0x46 and self.inside:                              # WinForms wants to "correct" the size here: it still counts a
                ctypes.cast(lp + 32, ctypes.POINTER(w.UINT))[0] |= 3     # title bar and would make the window taller at every restore
            if msg == 0x83 and wp:                                       # NCCALCSIZE: which part belongs to the page
                r = ctypes.cast(lp, ctypes.POINTER(w.RECT))[0]
                full, top = w.RECT(r.left, r.top, r.right, r.bottom), r.top
                out = com.DefSubclassProc(h, msg, wp, lp)
                if out:
                    return out
                r.top = top
                if u.IsZoomed(h):                                        # a maximised window is a little larger than the screen
                    r.top += self._edge()
                    self._leave_room(full, r)
                return 0
            if msg == 0x84:                                              # NCHITTEST: the sides reach up to the top corners
                out = com.DefSubclassProc(h, msg, wp, lp)
                if out in (10, 11):
                    r = w.RECT(); u.GetWindowRect(h, ctypes.byref(r))
                    if _xy(lp)[1] < r.top + self._edge():
                        return TOPLEFT if out == 10 else TOPRIGHT
                return out
            out = com.DefSubclassProc(h, msg, wp, lp)
            if msg == 0x86:                                              # active or not
                self.active = bool(wp); self.push()
            return out
        except Exception:                                                # never let a mistake here lock the window
            return com.DefSubclassProc(h, msg, wp, lp)

    def _leave_room(self, full, r):
        """A taskbar that hides itself only comes back if the window leaves a sliver of that screen edge free."""
        m = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        u.GetMonitorInfoW(u.MonitorFromRect(ctypes.byref(full), 2), ctypes.byref(m))
        for edge, side, by in ((0, "left", 2), (1, "top", 2), (2, "right", -2), (3, "bottom", -2)):
            if shell.SHAppBarMessage(11, ctypes.byref(APPBAR(size=ctypes.sizeof(APPBAR), edge=edge, rect=m.all))):
                at = getattr(m.all, side) + by
                setattr(r, side, max(getattr(r, side), at) if by > 0 else min(getattr(r, side), at))

    # ---------- the see-through strip over the top row ----------
    def report(self, row, caps, holes):
        """From the page, on another thread: where its buttons are, in screen pixels counted from the right edge."""
        def take():
            self.row, self.caps, self.holes = int(row), [int(c) for c in caps], [tuple(map(int, b)) for b in holes]
            self.place(); self.told = None; self.push()
        self.form.Invoke(Action(take))

    def place(self):
        r = w.RECT(); u.GetClientRect(self.hwnd, ctypes.byref(r))
        wide, big = r.right, u.IsZoomed(self.hwnd)
        if not wide or not self.row:
            return
        area = gdi.CreateRectRgn(0, 0, wide, self.row)
        for a, top, b, bottom in self.holes:                             # the page's own buttons stay clickable, also at the very top
            hole = gdi.CreateRectRgn(wide - a, top, wide - b, bottom)
            gdi.CombineRgn(area, area, hole, 4); gdi.DeleteObject(hole)
        u.SetWindowPos(self.strip, None, 0, 0, wide, self.row, 0x10 | 0x40)   # above the page
        u.SetWindowRgn(self.strip, area, False)                          # Windows owns the area from here on

    def _hit(self, x, y):
        r = w.RECT(); u.GetClientRect(self.hwnd, ctypes.byref(r))
        if not u.IsZoomed(self.hwnd) and y < self._edge() * 2 // 3:
            return TOPLEFT if x < self._edge() * 2 else TOPRIGHT if x >= r.right - self._edge() else TOP
        back = r.right - x
        return next((hit for edge, hit in reversed(list(zip(self.caps, (MIN, MAX, CLOSE)))) if back <= edge), CAPTION)

    def _strip(self, h, msg, wp, lp):
        try:
            if msg == 0x84:
                p = w.POINT(*_xy(lp)); u.ScreenToClient(h, ctypes.byref(p))
                return self._hit(p.x, p.y)
            if msg == 0xA0:                                              # the mouse moves over the row
                u.TrackMouseEvent(ctypes.byref(TRACK(ctypes.sizeof(TRACK), 0x12, h, 0)))
                self.over = NAME.get(wp); self.push()
                return 0
            if msg == 0x2A2:                                             # and leaves it
                self.over = self.down = None; self.push()
                return 0
            if msg in (0xA1, 0xA3) and wp in NAME:                       # pressed
                self.down = NAME[wp]; self.push()
                return 0
            if msg == 0xA2:                                              # let go
                was, self.down = self.down, None; self.push()
                if was and NAME.get(wp) == was:
                    self.do(was)
                return 0
            if msg in (0xA1, 0xA3):                                      # drag, resize, double click: Windows does it all
                self.tell({"press": True})
                return u.SendMessageW(self.hwnd, msg, wp, lp)
            if msg in (0xA4, 0xA5):                                      # right click: the window menu, once the button is let go
                if msg == 0xA5:
                    self.menu(*_xy(lp))
                return 0
        except Exception:
            pass
        return u.DefWindowProcW(h, msg, wp, lp)

    def do(self, what):
        u.PostMessageW(self.hwnd, 0x112, {"min": 0xF020, "max": 0xF120 if u.IsZoomed(self.hwnd) else 0xF030, "close": 0xF060}[what], None)

    def menu(self, x, y):
        big, m = u.IsZoomed(self.hwnd), u.GetSystemMenu(self.hwnd, False)
        for item, on in ((0xF120, big), (0xF010, not big), (0xF000, not big), (0xF030, not big)):   # restore, move, size, maximise
            u.EnableMenuItem(m, item, 0 if on else 1)
        self.tell({"press": True})
        if what := u.TrackPopupMenu(m, 0x100 | 0x2, x, y, 0, self.hwnd, None):
            u.PostMessageW(self.hwnd, 0x112, what, None)

    active = True

    def push(self):
        now = {"max": bool(u.IsZoomed(self.hwnd)), "over": self.over, "down": self.down, "active": self.active}
        if now != self.told and self.row:
            self.told = now; self.tell(now)

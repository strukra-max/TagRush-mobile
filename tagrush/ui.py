"""Menus and application shell (Kivy)."""
import math
import os
import random
import re
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, RoundedRectangle, Line, Ellipse
from kivy.metrics import dp
from kivy.properties import ListProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import ScreenManager, Screen, FadeTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from . import gfx
from .client import Profile, NetClient, NetSession, LocalSession, scan_lan, parse_addr, DEFAULT_SERVER
from .gameview import GameView
from .mapgen import build_map, W, H
from .server import ServerThread, DEFAULT_PORT, local_ip
from .sfx import Audio
from .sim import CHARACTERS, CHAR_ORDER

NAVY = (0.05, 0.07, 0.15)
GREEN, BLUE, ORANGE, RED, GRAY, PURPLE = (0.2, 0.72, 0.38), (0.25, 0.5, 0.95), (0.96, 0.6, 0.15), (0.9, 0.3, 0.3), (0.35, 0.4, 0.5), (0.6, 0.38, 0.9)


def U():
    return max(0.6, Window.height / 720.0)


def S(v):
    return v * U()


# ----------------------------------------------------------------- widgets
class Btn(ButtonBehavior, Label):
    col = ListProperty(list(BLUE))

    def __init__(self, text="", col=None, size=None, fs=22, **kw):
        super().__init__(text=text, bold=True, font_size=S(fs), **kw)
        if col:
            self.col = list(col)
        self.size_hint_y = None
        self.height = S(size or 56)
        with self.canvas.before:
            Color(0, 0, 0, 0.4)
            self._sh = RoundedRectangle(radius=[S(14)])
            self._c = Color(*self.col, 1)
            self._r = RoundedRectangle(radius=[S(14)])
            Color(1, 1, 1, 0.16)
            self._hl = RoundedRectangle(radius=[S(14)])
        self.bind(pos=self._upd, size=self._upd, state=self._upd, col=self._upd)

    def _upd(self, *a):
        down = self.state == "down"
        k = 0.8 if down else 1.0
        self._c.rgba = (self.col[0] * k, self.col[1] * k, self.col[2] * k, 1)
        lift = S(2) if down else S(5)
        bh = max(1, self.height - S(5))
        self._sh.pos, self._sh.size = (self.x, self.y), (self.width, bh)
        self._r.pos, self._r.size = (self.x, self.y + lift), (self.width, bh)
        self._hl.pos, self._hl.size = (self.x + S(4), self.y + lift + bh * 0.55), (self.width - S(8), bh * 0.35)

    def on_press(self):
        App.get_running_app().audio.play("click")


class Title(Label):
    def __init__(self, text, fs=40, **kw):
        super().__init__(text=text, bold=True, font_size=S(fs), **kw)
        self.size_hint_y = None
        self.height = S(fs * 1.5)


class Panel(BoxLayout):
    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            Color(0.06, 0.09, 0.18, 0.82)
            self._r = RoundedRectangle(radius=[S(18)])
            Color(1, 1, 1, 0.12)
            self._l = Line(rounded_rectangle=(0, 0, 10, 10, S(18)), width=1.2)
        self.bind(pos=self._u, size=self._u)

    def _u(self, *a):
        self._r.pos, self._r.size = self.pos, self.size
        self._l.rounded_rectangle = (self.x, self.y, self.width, self.height, S(18))


def field(text="", hint="", maxlen=None, **kw):
    t = TextInput(text=text, hint_text=hint, multiline=False, font_size=S(24), size_hint_y=None, height=S(54),
                  background_color=(0.1, 0.14, 0.26, 1), foreground_color=(1, 1, 1, 1),
                  hint_text_color=(1, 1, 1, 0.35), cursor_color=(1, 1, 1, 1), padding=[S(14), S(12)],
                  write_tab=False, **kw)
    if maxlen:
        t.bind(text=lambda i, v: setattr(i, "text", v[:maxlen]) if len(v) > maxlen else None)
    return t


def lbl(text, fs=20, col=(1, 1, 1, 1), h=None, halign="left", **kw):
    kw.setdefault("valign", "middle")
    l = Label(text=text, font_size=S(fs), color=col, halign=halign, **kw)
    l.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None if h is None else v[1])))
    if h:
        l.size_hint_y = None
        l.height = S(h)
    return l


def scroll_list():
    sv = ScrollView(do_scroll_x=False, bar_width=S(5))
    g = GridLayout(cols=1, spacing=S(8), size_hint_y=None, padding=[0, 0, S(6), 0])
    g.bind(minimum_height=g.setter("height"))
    sv.add_widget(g)
    return sv, g


class SpritePreview(Widget):
    char = StringProperty("flash")

    def __init__(self, **kw):
        super().__init__(**kw)
        self.t = 0
        Clock.schedule_interval(self.tick, 1 / 15)

    def tick(self, dt):
        if not self.get_root_window():
            return
        app = App.get_running_app()
        if not app.atlas:
            return
        self.t += dt
        self.canvas.clear()
        with self.canvas:
            Color(1, 1, 1, 1)
            h = min(self.height, self.width * 1.25)
            w = h / 1.25
            d = ["down", "right", "up", "left"][int(self.t / 1.6) % 4]
            fr = [1, 0, 2, 0][int(self.t * 8) % 4]
            Color(0, 0, 0, 0.35)
            Ellipse(pos=(self.center_x - w * 0.4, self.y + h * 0.01), size=(w * 0.8, h * 0.12))
            Color(1, 1, 1, 1)
            Rectangle(texture=app.atlas.sprite(self.char, d, fr), pos=(self.center_x - w / 2, self.y + h * 0.06),
                      size=(w, h))


class Background(Widget):
    """Dim map with little characters running around."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.runners = [[random.random(), random.random(), random.choice(CHAR_ORDER), random.choice((-1, 1)),
                         random.uniform(0.05, 0.12)] for _ in range(7)]
        self.t = 0
        Clock.schedule_interval(self.tick, 1 / 30)

    def tick(self, dt):
        app = App.get_running_app()
        if not app.atlas or app.in_game():
            return
        self.t += dt
        self.canvas.clear()
        with self.canvas:
            Color(1, 1, 1, 1)
            sc = max(self.width / (W * 16), self.height / (H * 16))
            Rectangle(texture=app.atlas.map, pos=(0, 0), size=(W * 16 * sc, H * 16 * sc))
            Color(0.03, 0.05, 0.13, 0.82)
            Rectangle(pos=self.pos, size=self.size)
            for r in self.runners:
                r[0] = (r[0] + r[3] * r[4] * dt) % 1.0
                sz = self.height * 0.13
                d = "right" if r[3] > 0 else "left"
                fr = [1, 0, 2, 0][int(self.t * 9 + r[1] * 5) % 4]
                Color(1, 1, 1, 0.55)
                Rectangle(texture=app.atlas.sprite(r[2], d, fr), pos=(r[0] * (self.width + sz) - sz, r[1] * (self.height - sz)),
                          size=(sz * 0.8, sz))


class Toast(Label):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.size_hint = (None, None)
        self.opacity = 0
        with self.canvas.before:
            self._c = Color(0.08, 0.12, 0.25, 0.95)
            self._r = RoundedRectangle(radius=[S(14)])
        self.bind(pos=lambda *a: setattr(self._r, "pos", self.pos), size=lambda *a: setattr(self._r, "size", self.size))

    def show(self, text, col=(1, 1, 1, 1), secs=2.6):
        self.text = text
        self.color = col
        self.font_size = S(22)
        self.texture_update()
        self.size = (self.texture_size[0] + S(50), self.texture_size[1] + S(24))
        self.center_x = Window.width / 2
        self.top = Window.height - S(18)
        self.opacity = 1
        Clock.unschedule(self._hide)
        Clock.schedule_once(self._hide, secs)

    def _hide(self, *a):
        self.opacity = 0


# ------------------------------------------------------------------ screens
class Base(Screen):
    def on_msg(self, m):
        pass

    def back(self):
        App.get_running_app().goto("menu")

    @property
    def app(self):
        return App.get_running_app()


class MenuScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="menu", **kw)
        root = FloatLayout()
        self.add_widget(root)
        self.title = Label(text="TAG RUSH", bold=True, font_size=S(104), color=(1, 0.9, 0.3, 1),
                           pos_hint={"x": 0, "top": 1.02}, size_hint=(0.6, 0.3), outline_width=int(S(6)),
                           outline_color=(0.5, 0.15, 0.05, 1))
        root.add_widget(self.title)
        root.add_widget(Label(text="CHASE  -  DODGE  -  SURVIVE", font_size=S(20), color=(0.8, 0.9, 1, 0.9),
                              pos_hint={"x": 0, "top": 0.82}, size_hint=(0.6, 0.06)))
        col = BoxLayout(orientation="vertical", spacing=S(16), size_hint=(0.34, 0.56), pos_hint={"x": 0.13, "y": 0.14})
        col.add_widget(Btn("PLAY", GREEN, size=74, fs=34, on_release=lambda *a: self.app.goto("play")))
        col.add_widget(Btn("FRIENDS", BLUE, size=64, fs=26, on_release=lambda *a: self.app.open_friends()))
        col.add_widget(Btn("CHARACTER", ORANGE, size=64, fs=26, on_release=lambda *a: self.app.goto("profile")))
        col.add_widget(Btn("SETTINGS", GRAY, size=64, fs=26, on_release=lambda *a: self.app.goto("settings")))
        root.add_widget(col)
        card = Panel(orientation="vertical", size_hint=(0.3, 0.62), pos_hint={"right": 0.94, "y": 0.14}, padding=S(18), spacing=S(6))
        self.prev = SpritePreview()
        card.add_widget(self.prev)
        self.nick = lbl("", 28, halign="center", h=40)
        self.cname = lbl("", 20, (0.7, 0.85, 1, 1), halign="center", h=30)
        card.add_widget(self.nick)
        card.add_widget(self.cname)
        root.add_widget(card)
        self.status = lbl("", 16, (1, 1, 1, 0.7), pos_hint={"x": 0.02, "y": 0.01}, size_hint=(0.6, 0.06))
        root.add_widget(self.status)

    def on_pre_enter(self, *a):
        p = self.app.profile
        self.nick.text = p["nick"]
        self.prev.char = p["char"]
        self.cname.text = CHARACTERS[p["char"]]["name"] + "  -  " + CHARACTERS[p["char"]]["special"]
        self.status.text = "v1.0   |   Server: " + p["server"]


class ProfileScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="profile", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(40), S(20)], spacing=S(10))
        self.add_widget(root)
        root.add_widget(Title("CHOOSE YOUR CHARACTER", 38))
        row = BoxLayout(spacing=S(20))
        left = Panel(orientation="vertical", padding=S(18), spacing=S(10), size_hint_x=0.46)
        nav = BoxLayout(size_hint_y=None, height=S(64), spacing=S(10))
        nav.add_widget(Btn("<", BLUE, size=60, fs=30, size_hint_x=None, width=S(70), on_release=lambda *a: self.cycle(-1)))
        self.prev = SpritePreview()
        left.add_widget(self.prev)
        self.cname = lbl("", 32, (1, 0.9, 0.4, 1), halign="center", h=44)
        left.add_widget(self.cname)
        nav.add_widget(Widget())
        nav.add_widget(Btn(">", BLUE, size=60, fs=30, size_hint_x=None, width=S(70), on_release=lambda *a: self.cycle(1)))
        left.add_widget(nav)
        right = Panel(orientation="vertical", padding=S(22), spacing=S(10))
        right.add_widget(lbl("NICKNAME", 18, (0.7, 0.85, 1, 1), h=26))
        self.nick = field(maxlen=14)
        right.add_widget(self.nick)
        right.add_widget(lbl("(3-14 letters, digits or _)", 15, (1, 1, 1, 0.5), h=22))
        self.desc = lbl("", 21, valign="top")
        right.add_widget(self.desc)
        self.speed = lbl("", 20, (0.6, 1, 0.7, 1), h=30)
        right.add_widget(self.speed)
        row.add_widget(left)
        row.add_widget(right)
        root.add_widget(row)
        bt = BoxLayout(size_hint_y=None, height=S(70), spacing=S(20))
        bt.add_widget(Btn("BACK", GRAY, size=64, on_release=lambda *a: self.app.goto("menu")))
        bt.add_widget(Btn("SAVE", GREEN, size=64, on_release=lambda *a: self.save()))
        root.add_widget(bt)
        self.idx = 0

    def on_pre_enter(self, *a):
        p = self.app.profile
        self.idx = CHAR_ORDER.index(p["char"])
        self.nick.text = p["nick"]
        self.show()

    def cycle(self, d):
        self.idx = (self.idx + d) % len(CHAR_ORDER)
        self.app.audio.play("click")
        self.show()

    def show(self):
        ch = CHAR_ORDER[self.idx]
        info = CHARACTERS[ch]
        self.prev.char = ch
        self.cname.text = info["name"].upper()
        self.desc.text = info["desc"]
        bars = int(round((info["speed"] - 0.8) / 0.4 * 8)) + 1
        self.speed.text = "SPEED  " + "|" * bars + "." * (10 - bars)

    def save(self):
        n = self.nick.text.strip()
        if not re.match(r"^[A-Za-z0-9_]{3,14}$", n):
            return self.app.toast("Nick: 3-14 letters, digits or _", (1, 0.5, 0.4, 1))
        changed = n != self.app.profile["nick"]
        self.app.profile["nick"] = n
        self.app.profile["char"] = CHAR_ORDER[self.idx]
        if changed:
            self.app.net.close()
        self.app.toast("Saved!", (0.5, 1, 0.6, 1))
        self.app.goto("menu")


class SettingsScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="settings", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(60), S(20)], spacing=S(12))
        self.add_widget(root)
        root.add_widget(Title("SETTINGS", 38))
        pan = Panel(orientation="vertical", padding=S(24), spacing=S(12))
        pan.add_widget(lbl("ONLINE SERVER  (host:port)", 18, (0.7, 0.85, 1, 1), h=26))
        self.server = field()
        pan.add_widget(self.server)
        self.snd = Btn("", BLUE, size=56)
        self.mus = Btn("", BLUE, size=56)
        self.snd.bind(on_release=lambda *a: self.toggle("sound"))
        self.mus.bind(on_release=lambda *a: self.toggle("music"))
        pan.add_widget(self.snd)
        pan.add_widget(self.mus)
        pan.add_widget(Widget())
        root.add_widget(pan)
        bt = BoxLayout(size_hint_y=None, height=S(70), spacing=S(20))
        bt.add_widget(Btn("BACK", GRAY, size=64, on_release=lambda *a: self.app.goto("menu")))
        bt.add_widget(Btn("SAVE", GREEN, size=64, on_release=lambda *a: self.save()))
        root.add_widget(bt)

    def on_pre_enter(self, *a):
        self.server.text = self.app.profile["server"]
        self.refresh()

    def refresh(self):
        p = self.app.profile
        self.snd.text = "SOUND EFFECTS: " + ("ON" if p["sound"] else "OFF")
        self.mus.text = "MUSIC: " + ("ON" if p["music"] else "OFF")

    def toggle(self, what):
        p = self.app.profile
        p[what] = not p[what]
        a = self.app.audio
        a.enabled, a.music_on = p["sound"], p["music"]
        a.apply_music()
        self.refresh()

    def save(self):
        s = self.server.text.strip() or DEFAULT_SERVER
        if s != self.app.profile["server"]:
            self.app.profile["server"] = s
            self.app.net.close()
        self.app.toast("Saved!", (0.5, 1, 0.6, 1))
        self.app.goto("menu")


class PlayScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="play", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(30), S(20)], spacing=S(14))
        self.add_widget(root)
        root.add_widget(Title("CHOOSE GAME MODE", 38))
        row = BoxLayout(spacing=S(16))
        # bots card
        c1 = Panel(orientation="vertical", padding=S(16), spacing=S(8))
        c1.add_widget(lbl("VS BOTS", 28, (1, 0.9, 0.4, 1), h=40, halign="center"))
        c1.add_widget(lbl("Play offline against computer players. No internet needed.", 17, (1, 1, 1, 0.8), valign="top", halign="center"))
        st = BoxLayout(size_hint_y=None, height=S(56), spacing=S(8))
        st.add_widget(Btn("-", GRAY, size=50, fs=28, on_release=lambda *a: self.step(-1)))
        self.nb = lbl("", 24, halign="center")
        st.add_widget(self.nb)
        st.add_widget(Btn("+", GRAY, size=50, fs=28, on_release=lambda *a: self.step(1)))
        c1.add_widget(st)
        c1.add_widget(Btn("START", GREEN, size=60, on_release=lambda *a: self.start_bots()))
        row.add_widget(c1)
        for title, desc, col, fn in (
                ("LAN GAME", "Play with friends on the same Wi-Fi network.", BLUE, lambda: self.app.goto("lan")),
                ("ONLINE", "Join public rooms or create your own on the online server.", PURPLE, lambda: self.app.open_online()),
                ("HOST SERVER", "Turn this device into a server. Others join via LAN or your IP address.", ORANGE, lambda: self.app.host_server())):
            c = Panel(orientation="vertical", padding=S(16), spacing=S(8))
            c.add_widget(lbl(title, 28, (1, 0.9, 0.4, 1), h=40, halign="center"))
            c.add_widget(lbl(desc, 17, (1, 1, 1, 0.8), valign="top", halign="center"))
            c.add_widget(Btn("OPEN", col, size=60, on_release=lambda *a, f=fn: f()))
            row.add_widget(c)
        root.add_widget(row)
        root.add_widget(Btn("BACK", GRAY, size=60, on_release=lambda *a: self.app.goto("menu")))

    def on_pre_enter(self, *a):
        self.n = self.app.profile["bots"]
        self.step(0)

    def step(self, d):
        self.n = max(1, min(7, self.n + d))
        self.app.profile["bots"] = self.n
        self.nb.text = "Bots: %d" % self.n

    def start_bots(self):
        p = self.app.profile
        self.app.start_session(LocalSession(p["nick"], p["char"], self.n))


class LanScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="lan", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(40), S(20)], spacing=S(10))
        self.add_widget(root)
        root.add_widget(Title("LAN GAMES", 38))
        self.info = lbl("", 18, (0.7, 0.85, 1, 1), h=28)
        root.add_widget(self.info)
        pan = Panel(padding=S(12))
        sv, self.grid = scroll_list()
        pan.add_widget(sv)
        root.add_widget(pan)
        row = BoxLayout(size_hint_y=None, height=S(56), spacing=S(10))
        self.ip = field(hint="or type IP address, e.g. 192.168.1.20")
        row.add_widget(self.ip)
        row.add_widget(Btn("CONNECT", GREEN, size=54, size_hint_x=None, width=S(180), on_release=lambda *a: self.manual()))
        root.add_widget(row)
        bt = BoxLayout(size_hint_y=None, height=S(70), spacing=S(20))
        bt.add_widget(Btn("BACK", GRAY, size=64, on_release=lambda *a: self.app.goto("play")))
        bt.add_widget(Btn("RESCAN", BLUE, size=64, on_release=lambda *a: self.scan()))
        root.add_widget(bt)

    def on_pre_enter(self, *a):
        self.scan()

    def scan(self):
        self.info.text = "Scanning the network..."
        self.grid.clear_widgets()
        threading.Thread(target=self._scan, daemon=True).start()

    def _scan(self):
        found = scan_lan(3.0)
        Clock.schedule_once(lambda dt: self.show(found))

    def show(self, found):
        self.grid.clear_widgets()
        self.info.text = "%d game(s) found" % len(found) if found else "No games found. Ask a friend to press HOST SERVER."
        for ip, inf in found:
            b = Btn("%s    %s    (%d players)" % (inf.get("n", "Server"), ip, inf.get("pl", 0)), BLUE, size=60, fs=20,
                    on_release=lambda *a, ip=ip, port=inf.get("port", DEFAULT_PORT): self.app.join_server(ip, port))
            self.grid.add_widget(b)

    def manual(self):
        host, port = parse_addr(self.ip.text)
        if host:
            self.app.join_server(host, port)


class RoomsScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="rooms", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(40), S(20)], spacing=S(10))
        self.add_widget(root)
        root.add_widget(Title("ONLINE ROOMS", 38))
        self.info = lbl("", 18, (0.7, 0.85, 1, 1), h=28)
        root.add_widget(self.info)
        pan = Panel(padding=S(12))
        sv, self.grid = scroll_list()
        pan.add_widget(sv)
        root.add_widget(pan)
        row = BoxLayout(size_hint_y=None, height=S(56), spacing=S(10))
        self.code = field(hint="room code", maxlen=4)
        row.add_widget(self.code)
        row.add_widget(Btn("JOIN CODE", BLUE, size=54, size_hint_x=None, width=S(200), on_release=lambda *a: self.join_code()))
        root.add_widget(row)
        bt = BoxLayout(size_hint_y=None, height=S(70), spacing=S(14))
        bt.add_widget(Btn("BACK", GRAY, size=64, on_release=lambda *a: self.app.goto("play")))
        bt.add_widget(Btn("REFRESH", BLUE, size=64, on_release=lambda *a: self.refresh()))
        bt.add_widget(Btn("CREATE PUBLIC", GREEN, size=64, fs=20, on_release=lambda *a: self.create(True)))
        bt.add_widget(Btn("CREATE PRIVATE", ORANGE, size=64, fs=20, on_release=lambda *a: self.create(False)))
        root.add_widget(bt)

    def on_pre_enter(self, *a):
        self.grid.clear_widgets()
        self.info.text = "Connected to " + self.app.profile["server"] if self.app.net.status == "online" else "Connecting..."
        self.refresh()

    def refresh(self):
        self.app.net.send(c="rooms")

    def create(self, public):
        p = self.app.profile
        self.app.net.send(c="create", name=p["nick"] + "'s room", public=public, char=p["char"], max=8)

    def join_code(self):
        if len(self.code.text) == 4:
            self.app.net.send(c="join", code=self.code.text.upper(), char=self.app.profile["char"])

    def on_msg(self, m):
        if m["t"] == "welcome":
            self.info.text = "Connected to %s   |   %d online" % (m.get("server", ""), m.get("players", 0))
            self.refresh()
        elif m["t"] == "rooms":
            self.grid.clear_widgets()
            if not m["rooms"]:
                self.grid.add_widget(lbl("No public rooms yet. Create one!", 20, (1, 1, 1, 0.6), h=50, halign="center"))
            for r in m["rooms"]:
                self.grid.add_widget(Btn("%s    [%s]    %d/%d players" % (r["name"], r["code"], r["n"], r["max"]), BLUE, size=60,
                                         fs=20, on_release=lambda *a, c=r["code"]: self.app.net.send(c="join", code=c, char=self.app.profile["char"])))


class LobbyScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="lobby", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(40), S(16)], spacing=S(10))
        self.add_widget(root)
        self.head = Title("LOBBY", 36)
        root.add_widget(self.head)
        self.sub = lbl("", 18, (0.7, 0.85, 1, 1), h=28)
        root.add_widget(self.sub)
        row = BoxLayout(spacing=S(14))
        left = Panel(padding=S(12), orientation="vertical")
        left.add_widget(lbl("PLAYERS", 18, (1, 0.9, 0.4, 1), h=28))
        sv, self.grid = scroll_list()
        left.add_widget(sv)
        right = Panel(padding=S(12), orientation="vertical", size_hint_x=0.42)
        right.add_widget(lbl("INVITE FRIENDS", 18, (1, 0.9, 0.4, 1), h=28))
        sv2, self.fgrid = scroll_list()
        right.add_widget(sv2)
        row.add_widget(left)
        row.add_widget(right)
        root.add_widget(row)
        ctl = BoxLayout(size_hint_y=None, height=S(70), spacing=S(12))
        ctl.add_widget(Btn("LEAVE", RED, size=64, on_release=lambda *a: self.app.leave_room()))
        ctl.add_widget(Btn("< CHARACTER >", ORANGE, size=64, fs=18, on_release=lambda *a: self.next_char()))
        self.bots = Btn("BOTS: 0", GRAY, size=64, fs=20, on_release=lambda *a: self.bot_step())
        ctl.add_widget(self.bots)
        self.start = Btn("START", GREEN, size=64, on_release=lambda *a: self.app.net.send(c="start"))
        ctl.add_widget(self.start)
        root.add_widget(ctl)
        self.room = None

    def on_pre_enter(self, *a):
        self.fill_friends()
        if self.app.room:
            self.show(self.app.room)

    def next_char(self):
        p = self.app.profile
        p["char"] = CHAR_ORDER[(CHAR_ORDER.index(p["char"]) + 1) % len(CHAR_ORDER)]
        self.app.net.send(c="char", char=p["char"])

    def bot_step(self):
        r = self.room
        if r and r["host"] == self.app.profile["uid"]:
            n = (r["bots"] + 1) % (r["max"] - r["n"] + 1)
            self.app.net.send(c="bots", n=n)

    def show(self, r):
        self.room = r
        is_host = r["host"] == self.app.profile["uid"]
        self.head.text = r["name"].upper()
        extra = ""
        if self.app.hosting:
            extra = "     Your address: %s:%d" % (local_ip(), DEFAULT_PORT)
        self.sub.text = "Room code: %s%s" % (r["code"], extra)
        self.grid.clear_widgets()
        for pl in r["players"]:
            row = BoxLayout(size_hint_y=None, height=S(52), spacing=S(10))
            row.add_widget(lbl(pl["nick"] + ("   (HOST)" if pl["host"] else ""), 22, (1, 0.9, 0.4, 1) if pl["host"] else (1, 1, 1, 1)))
            row.add_widget(lbl(CHARACTERS[pl["char"]]["name"], 20, (0.7, 0.85, 1, 1), halign="right", size_hint_x=0.4))
            self.grid.add_widget(row)
        for i in range(r["bots"]):
            self.grid.add_widget(lbl("Bot %d" % (i + 1), 20, (1, 1, 1, 0.5), h=44))
        self.bots.text = "BOTS: %d" % r["bots"]
        self.bots.opacity = 1 if is_host else 0.4
        self.start.opacity = 1 if is_host else 0.4
        self.start.text = "START" if is_host else "WAITING..."

    def fill_friends(self):
        self.fgrid.clear_widgets()
        for f in self.app.friends:
            if f["online"]:
                self.fgrid.add_widget(Btn("Invite " + f["nick"], BLUE, size=48, fs=18,
                                          on_release=lambda *a, n=f["nick"]: self.app.net.send(c="invite", nick=n)))
        if not self.fgrid.children:
            self.fgrid.add_widget(lbl("No friends online.", 18, (1, 1, 1, 0.5), h=40))

    def on_msg(self, m):
        if m["t"] == "room":
            self.show(m)
        elif m["t"] == "friends":
            self.fill_friends()


class FriendsScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="friends", **kw)
        root = BoxLayout(orientation="vertical", padding=[S(40), S(16)], spacing=S(10))
        self.add_widget(root)
        root.add_widget(Title("FRIENDS", 38))
        self.info = lbl("", 18, (0.7, 0.85, 1, 1), h=28)
        root.add_widget(self.info)
        row = BoxLayout(spacing=S(14))
        left = Panel(padding=S(12), orientation="vertical")
        sv, self.grid = scroll_list()
        left.add_widget(sv)
        right = Panel(padding=S(14), orientation="vertical", size_hint_x=0.4, spacing=S(8))
        right.add_widget(lbl("ADD FRIEND BY NICK", 18, (1, 0.9, 0.4, 1), h=28))
        self.nick = field(hint="nickname", maxlen=14)
        right.add_widget(self.nick)
        right.add_widget(Btn("SEND REQUEST", GREEN, size=52, fs=20, on_release=lambda *a: self.add()))
        right.add_widget(lbl("REQUESTS", 18, (1, 0.9, 0.4, 1), h=28))
        sv2, self.rgrid = scroll_list()
        right.add_widget(sv2)
        row.add_widget(left)
        row.add_widget(right)
        root.add_widget(row)
        root.add_widget(Btn("BACK", GRAY, size=64, on_release=lambda *a: self.app.goto("menu")))

    def on_pre_enter(self, *a):
        self.render()

    def add(self):
        if self.nick.text.strip():
            self.app.net.send(c="fadd", nick=self.nick.text.strip())
            self.nick.text = ""

    def render(self):
        app = self.app
        self.info.text = ("Server: " + app.profile["server"]) if app.net.status == "online" else "Connecting..."
        self.grid.clear_widgets()
        if not app.friends:
            self.grid.add_widget(lbl("No friends yet. Add someone by nickname!", 20, (1, 1, 1, 0.6), h=50, halign="center"))
        for f in app.friends:
            row = BoxLayout(size_hint_y=None, height=S(56), spacing=S(8))
            Color_on = (0.5, 1, 0.55, 1) if f["online"] else (1, 1, 1, 0.45)
            row.add_widget(lbl(("[ON]  " if f["online"] else "[off]  ") + f["nick"], 22, Color_on))
            if f["room"]:
                row.add_widget(Btn("JOIN", GREEN, size=48, fs=18, size_hint_x=None, width=S(100),
                                   on_release=lambda *a, c=f["room"]: app.net.send(c="join", code=c, char=app.profile["char"])))
            row.add_widget(Btn("X", RED, size=48, fs=18, size_hint_x=None, width=S(60),
                               on_release=lambda *a, n=f["nick"]: app.net.send(c="fremove", nick=n)))
            self.grid.add_widget(row)
        self.rgrid.clear_widgets()
        for n in app.requests:
            row = BoxLayout(size_hint_y=None, height=S(52), spacing=S(6))
            row.add_widget(lbl(n, 20))
            row.add_widget(Btn("OK", GREEN, size=46, fs=18, size_hint_x=None, width=S(70),
                               on_release=lambda *a, n=n: app.net.send(c="faccept", nick=n)))
            row.add_widget(Btn("NO", RED, size=46, fs=18, size_hint_x=None, width=S(70),
                               on_release=lambda *a, n=n: app.net.send(c="fdecline", nick=n)))
            self.rgrid.add_widget(row)

    def on_msg(self, m):
        if m["t"] in ("friends", "welcome"):
            self.render()


class GameScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="game", **kw)
        self.root_fl = FloatLayout()
        self.add_widget(self.root_fl)
        self.view = None
        self.overlay = None

    def begin(self, session):
        app = self.app
        self.root_fl.clear_widgets()
        self.view = GameView(app.atlas, app.audio)
        self.view.on_over = self.show_results
        self.view.on_pause = self.show_pause
        self.root_fl.add_widget(self.view)
        self.overlay = None
        self.view.start(session)
        Clock.unschedule(self.tick)
        Clock.schedule_interval(self.tick, 1 / 60)

    def tick(self, dt):
        if self.view:
            self.view.update(dt)

    def end(self):
        Clock.unschedule(self.tick)
        if self.view:
            self.view.stop()

    def clear_overlay(self):
        if self.overlay:
            self.root_fl.remove_widget(self.overlay)
            self.overlay = None
        if self.view:
            self.view.paused = False

    def show_pause(self):
        if self.overlay:
            return self.clear_overlay()
        self.view.paused = True
        box = Panel(orientation="vertical", size_hint=(0.4, 0.5), pos_hint={"center_x": 0.5, "center_y": 0.5}, padding=S(24), spacing=S(12))
        box.add_widget(Title("PAUSED" if not self.view.session.is_net else "MENU", 36))
        box.add_widget(Btn("RESUME", GREEN, size=64, on_release=lambda *a: self.clear_overlay()))
        box.add_widget(Btn("LEAVE GAME", RED, size=64, on_release=lambda *a: self.app.leave_game()))
        self.overlay = box
        self.root_fl.add_widget(box)

    def show_results(self, res):
        if self.overlay:
            self.clear_overlay()
        s = self.view.session
        box = Panel(orientation="vertical", size_hint=(0.5, 0.78), pos_hint={"center_x": 0.5, "center_y": 0.5}, padding=S(22), spacing=S(8))
        win = res and res[0][0] == s.me
        box.add_widget(Title("YOU WIN!" if win else "ROUND OVER", 44))
        for i, (pid, nick, score, tags) in enumerate(res[:8]):
            col = (1, 0.9, 0.3, 1) if i == 0 else (0.6, 1, 0.7, 1) if pid == s.me else (1, 1, 1, 1)
            r = BoxLayout(size_hint_y=None, height=S(38))
            r.add_widget(lbl("%d.  %s" % (i + 1, nick), 22, col))
            r.add_widget(lbl("%.0f pts   %d tags" % (score, tags), 20, col, halign="right", size_hint_x=0.6))
            box.add_widget(r)
        box.add_widget(Widget())
        row = BoxLayout(size_hint_y=None, height=S(66), spacing=S(12))
        if s.is_net:
            row.add_widget(Btn("BACK TO LOBBY", GREEN, size=62, fs=20, on_release=lambda *a: self.app.back_to_lobby()))
        else:
            row.add_widget(Btn("PLAY AGAIN", GREEN, size=62, fs=20, on_release=lambda *a: self.app.again()))
            row.add_widget(Btn("MENU", GRAY, size=62, fs=20, on_release=lambda *a: self.app.leave_game()))
        box.add_widget(row)
        self.overlay = box
        self.root_fl.add_widget(box)

    def back(self):
        self.show_pause()


class LoadingScreen(Base):
    def __init__(self, **kw):
        super().__init__(name="loading", **kw)
        fl = FloatLayout()
        self.add_widget(fl)
        fl.add_widget(Label(text="TAG RUSH", bold=True, font_size=S(90), color=(1, 0.9, 0.3, 1), pos_hint={"center_x": .5, "center_y": .6}))
        self.msg = Label(text="Painting the playground...", font_size=S(24), pos_hint={"center_x": .5, "center_y": .4})
        fl.add_widget(self.msg)


# ---------------------------------------------------------------------- app
class TagRushApp(App):
    title = "Tag Rush"

    def build(self):
        Window.clearcolor = (*NAVY, 1)
        try:
            Window.softinput_mode = "below_target"
        except Exception:
            pass
        d = self.user_data_dir
        self.profile = Profile(os.path.join(d, "profile.json"))
        self.audio = Audio(os.path.join(d, "snd"))
        self.audio.enabled, self.audio.music_on = self.profile["sound"], self.profile["music"]
        self.net = NetClient()
        self.atlas = None
        self.session = None
        self.friends, self.requests, self.room, self.invite = [], [], None, None
        self.server_thread = None
        self.hosting = False
        self.pending = None
        self.grid = build_map(7)
        self.root_fl = FloatLayout()
        self.bg = Background()
        self.root_fl.add_widget(self.bg)
        self.sm = ScreenManager(transition=FadeTransition(duration=0.12))
        self.sm.add_widget(LoadingScreen())
        self.root_fl.add_widget(self.sm)
        self.toast_w = Toast()
        self.root_fl.add_widget(self.toast_w)
        threading.Thread(target=self._prepare, daemon=True).start()
        Window.bind(on_keyboard=self._on_key)
        Clock.schedule_interval(self.poll_net, 1 / 30)
        return self.root_fl

    # --- startup
    def _prepare(self):
        cache = os.path.join(self.user_data_dir, "cache")
        os.makedirs(cache, exist_ok=True)
        self.map_png = os.path.join(cache, "map_v2.png")
        if not os.path.exists(self.map_png):
            gfx.save_png(gfx.build_map_image(self.grid), self.map_png)
        self.audio.prepare()
        Clock.schedule_once(self._ready)

    def _ready(self, dt):
        tex = CoreImage(self.map_png).texture
        tex.min_filter = tex.mag_filter = "nearest"
        self.atlas = gfx.Atlas(self.grid, map_tex=tex)
        self.audio.load()
        for sc in (MenuScreen(), PlayScreen(), ProfileScreen(), SettingsScreen(), LanScreen(), RoomsScreen(),
                   LobbyScreen(), FriendsScreen(), GameScreen()):
            self.sm.add_widget(sc)
        self.goto("menu")

    # --- helpers
    def goto(self, name, *a):
        if self.sm.has_screen(name):
            self.sm.current = name

    def in_game(self):
        return self.sm.current == "game"

    def toast(self, text, col=(1, 1, 1, 1)):
        self.toast_w.show(text, col)

    def _on_key(self, win, key, *a):
        if key == 27:  # Android back / Esc
            sc = self.sm.current_screen
            if sc.name in ("menu", "loading"):
                return False
            if sc.name == "lobby":
                self.leave_room()
            elif sc.name == "play" or sc.name in ("profile", "settings", "friends"):
                self.goto("menu")
            elif sc.name in ("lan", "rooms"):
                self.goto("play")
            else:
                sc.back()
            return True
        return False

    # --- networking glue
    def hello(self):
        p = self.profile
        return dict(c="hello", uid=p["uid"], nick=p["nick"], char=p["char"])

    def connect(self, host, port):
        self.net.connect(host, port, self.hello())

    def ensure_connected(self):
        if self.net.status == "offline" or (self.net.addr and self.net.addr != parse_addr(self.profile["server"]) and not self.hosting):
            host, port = parse_addr(self.profile["server"])
            self.connect(host, port)

    def open_online(self):
        self.hosting = False
        self.net.close()
        self.ensure_connected()
        self.goto("rooms")

    def open_friends(self):
        if self.net.status != "online":
            self.hosting = False
            self.ensure_connected()
        self.goto("friends")

    def join_server(self, host, port):
        self.hosting = False
        self.pending = "rooms"
        self.connect(host, port)
        self.goto("rooms")

    def host_server(self):
        if self.server_thread is None:
            self.server_thread = ServerThread(DEFAULT_PORT, self.profile["nick"] + "'s game", data_dir=os.path.join(self.user_data_dir, "srv"))
            if not self.server_thread.start():
                err = self.server_thread.error
                self.server_thread = None
                return self.toast("Can't start server: %s" % err, (1, 0.5, 0.4, 1))
        self.hosting = True
        self.pending = "create"
        self.connect("127.0.0.1", DEFAULT_PORT)
        self.toast("Starting server...")

    def stop_host(self):
        if self.server_thread:
            self.server_thread.stop()
            self.server_thread = None
        self.hosting = False

    def leave_room(self):
        self.net.send(c="leave")
        self.room = None
        if self.hosting:
            self.net.close()
            self.stop_host()
            self.goto("play")
        else:
            self.goto("rooms" if self.net.status == "online" else "play")

    def poll_net(self, dt):
        for m in self.net.poll():
            self.on_net(m)

    def on_net(self, m):
        t = m["t"]
        if t == "welcome":
            if self.pending == "create":
                self.pending = None
                p = self.profile
                self.net.send(c="create", name=p["nick"] + "'s game", public=True, char=p["char"], max=8)
            elif self.pending == "rooms":
                self.pending = None
        elif t == "error":
            self.toast(m.get("msg", "Error"), (1, 0.5, 0.4, 1))
            if m.get("fatal"):
                self.net.close()
                self.goto("menu")
        elif t == "info":
            self.toast(m["msg"], (0.6, 0.9, 1, 1))
        elif t == "disconnected":
            if self.session and self.session.is_net:
                self.toast("Disconnected from server", (1, 0.5, 0.4, 1))
                self.leave_game()
            elif self.sm.current in ("rooms", "lobby", "friends"):
                self.toast(self.net.error or "Disconnected", (1, 0.5, 0.4, 1))
                self.goto("menu" if self.sm.current != "lobby" else "play")
            self.friends, self.requests, self.room = [], [], None
        elif t == "friends":
            self.friends, self.requests = m["friends"], m["req"]
        elif t == "invite":
            self.audio.play("invite")
            self.invite = m
            self.show_invite(m)
        elif t == "room":
            self.room = m
            if self.sm.current in ("rooms", "friends", "play", "menu", "lan"):
                self.goto("lobby")
        elif t == "left":
            self.room = None
        elif t == "roster":
            old = self.session
            stale = old is not None and old.is_net and old.state is not None and old.state.get("ph") == "over"
            if old is None or not old.is_net or stale:
                if stale:
                    self.end_session()
                self.start_session(NetSession(self.net, self.profile["uid"]))
            self.session.handle(m)
        elif t in ("snap", "lobby") and self.session and self.session.is_net:
            self.session.handle(m)
        sc = self.sm.current_screen
        if hasattr(sc, "on_msg"):
            sc.on_msg(m)

    def show_invite(self, m):
        box = Panel(orientation="vertical", size_hint=(None, None), size=(S(560), S(170)), padding=S(14), spacing=S(8))
        box.center_x = Window.width / 2
        box.top = Window.height - S(16)
        box.add_widget(lbl("%s invites you to \"%s\"" % (m["frm"], m["name"]), 22, halign="center", h=40))
        row = BoxLayout(spacing=S(12))
        row.add_widget(Btn("JOIN", GREEN, size=56, on_release=lambda *a: (self.root_fl.remove_widget(box), self.net.send(c="join", code=m["code"], char=self.profile["char"]))))
        row.add_widget(Btn("LATER", GRAY, size=56, on_release=lambda *a: self.root_fl.remove_widget(box)))
        box.add_widget(row)
        self.root_fl.add_widget(box)
        Clock.schedule_once(lambda dt: box.parent and self.root_fl.remove_widget(box), 15)

    # --- game flow
    def start_session(self, session):
        self.session = session
        gs = self.sm.get_screen("game")
        gs.begin(session)
        self.goto("game")

    def again(self):
        s = self.session
        if s and not s.is_net:
            n = len(s.roster) - 1
            self.start_session(LocalSession(self.profile["nick"], self.profile["char"], n))

    def back_to_lobby(self):
        self.end_session()
        self.goto("lobby" if self.room else "menu")

    def end_session(self):
        gs = self.sm.get_screen("game")
        gs.end()
        self.session = None

    def leave_game(self):
        was_net = self.session and self.session.is_net
        if was_net:
            self.session.leave()
            self.room = None
        self.end_session()
        if was_net and self.hosting:
            self.net.close()
            self.stop_host()
        self.goto("play" if not was_net else ("rooms" if self.net.status == "online" and not self.hosting else "play"))

    def on_stop(self):
        self.net.close()
        self.stop_host()

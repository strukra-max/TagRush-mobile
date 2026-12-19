"""The in-game widget (Kivy canvas rendering)."""
import math
import random
import time

from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, RoundedRectangle, Ellipse, Line, Triangle
from kivy.uix.widget import Widget

from .mapgen import W, H
from .sim import CHARACTERS

KEYS_UP = {273, 119}      # up, w
KEYS_DOWN = {274, 115}    # down, s
KEYS_LEFT = {276, 97}     # left, a
KEYS_RIGHT = {275, 100}   # right, d
KEY_SPRINT = {304, 303}   # shift
KEY_JUMP = {32}           # space
KEY_AB = {101, 113, 102}  # e, q, f

PLAYER_COL = (0.55, 1.0, 0.45)
IT_COL = (1.0, 0.28, 0.25)


class GameView(Widget):
    def __init__(self, atlas, audio, **kw):
        super().__init__(**kw)
        self.atlas, self.audio = atlas, audio
        self.session = None
        self.on_over = None
        self.on_pause = None
        self.disp = {}
        self.hoptot = {}
        self.parts = []
        self.keys = set()
        self.joy = None            # (uid, ox, oy, cx, cy)
        self.btn_touch = {}        # uid -> name
        self.latch = {"jump": 0.0, "ab": 0.0}
        self.tc = {}
        self.t = 0.0
        self.shake = 0.0
        self.banner = None
        self.last_cd = 99
        self.me_it = False
        self.over_fired = False
        self.paused = False
        self.rost = {}
        self._active = False
        self.bind(size=lambda *a: None)

    # ----------------------------------------------------------- lifecycle
    def start(self, session):
        self.session = session
        self.disp, self.hoptot, self.parts = {}, {}, []
        self.banner, self.last_cd, self.over_fired, self.paused = None, 99, False, False
        self.me_it = False
        self.shake = 0.0
        self._active = True
        self.rost = {r["id"]: r for r in session.roster}
        Window.bind(on_key_down=self._kd, on_key_up=self._ku)

    def stop(self):
        self._active = False
        self.session = None
        Window.unbind(on_key_down=self._kd, on_key_up=self._ku)

    def _kd(self, win, key, *a):
        self.keys.add(key)
        return False

    def _ku(self, win, key, *a):
        self.keys.discard(key)
        return False

    # --------------------------------------------------------------- layout
    @property
    def u(self):
        return max(0.5, self.height / 720.0)

    def buttons(self):
        u, w = self.u, self.width
        return {
            "ab": (w - 150 * u, 170 * u, 78 * u),
            "jump": (w - 335 * u, 105 * u, 56 * u),
            "sprint": (w - 120 * u, 345 * u, 56 * u),
        }

    def pause_rect(self):
        u = self.u
        return (self.width / 2 - 28 * u, self.height - 150 * u, 56 * u, 40 * u)

    # ---------------------------------------------------------------- input
    def on_touch_down(self, touch):
        if not self._active:
            return False
        px, py, pw, ph = self.pause_rect()
        if px <= touch.x <= px + pw and py <= touch.y <= py + ph:
            if self.on_pause:
                self.on_pause()
            return True
        for name, (cx, cy, r) in self.buttons().items():
            if (touch.x - cx) ** 2 + (touch.y - cy) ** 2 <= (r * 1.25) ** 2:
                self.btn_touch[touch.uid] = name
                if name in self.latch:
                    self.latch[name] = time.time() + 0.14
                return True
        if touch.x < self.width * 0.55 and self.joy is None:
            self.joy = [touch.uid, touch.x, touch.y, touch.x, touch.y]
            return True
        return False

    def on_touch_move(self, touch):
        if self.joy and self.joy[0] == touch.uid:
            self.joy[3], self.joy[4] = touch.x, touch.y
            return True
        return touch.uid in self.btn_touch

    def on_touch_up(self, touch):
        if self.joy and self.joy[0] == touch.uid:
            self.joy = None
            return True
        return self.btn_touch.pop(touch.uid, None) is not None

    def read_input(self):
        mx = my = 0.0
        if self.joy:
            u = self.u
            dx, dy = self.joy[3] - self.joy[1], self.joy[4] - self.joy[2]
            r = 70 * u
            d = math.hypot(dx, dy)
            if d > 12 * u:
                k = min(1.0, d / r)
                mx, my = dx / d * k, -dy / d * k
        k = self.keys
        kx = (1 if k & KEYS_RIGHT else 0) - (1 if k & KEYS_LEFT else 0)
        ky = (1 if k & KEYS_DOWN else 0) - (1 if k & KEYS_UP else 0)
        if kx or ky:
            d = math.hypot(kx, ky)
            mx, my = kx / d, ky / d
        held = set(self.btn_touch.values())
        now = time.time()
        sp = "sprint" in held or bool(k & KEY_SPRINT)
        jp = "jump" in held or bool(k & KEY_JUMP) or now < self.latch["jump"]
        ab = "ab" in held or bool(k & KEY_AB) or now < self.latch["ab"]
        return mx, my, sp, jp, ab

    # --------------------------------------------------------------- update
    def update(self, dt):
        s = self.session
        if not s or not self._active:
            return
        self.t += dt
        if not self.paused or s.is_net:
            s.set_input(*self.read_input())
            events = s.update(dt)
            for e in events:
                self.handle_event(e)
        if s.is_net and getattr(s, "roster", None) and len(s.roster) != len(self.rost):
            self.rost = {r["id"]: r for r in s.roster}
        elif s.is_net:
            self.rost = {r["id"]: r for r in s.roster}
        st = s.state
        if st:
            k = 1.0 if not s.is_net else 1 - math.exp(-dt * 20)
            ids = set()
            for p in st["p"]:
                ids.add(p["id"])
                d = self.disp.get(p["id"])
                if d is None or abs(d[0] - p["x"]) + abs(d[1] - p["y"]) > 3:
                    self.disp[p["id"]] = [p["x"], p["y"]]
                else:
                    d[0] += (p["x"] - d[0]) * k
                    d[1] += (p["y"] - d[1]) * k
                h = p["hop"]
                if h > self.hoptot.get(p["id"], 0):
                    self.hoptot[p["id"]] = h
                elif h == 0:
                    self.hoptot[p["id"]] = 0
                if p["mv"] and (p["tb"] > 0 or p["bo"] > 0) and random.random() < 0.5:
                    self.spawn(self.disp[p["id"]][0], self.disp[p["id"]][1] + 0.3, 1, (1, 0.9, 0.5), 0.3)
                me = p["id"] == s.me
                if me:
                    if p["it"] and not self.me_it:
                        self.banner = ("YOU ARE IT!", IT_COL, 0.0)
                    self.me_it = bool(p["it"])
            for i in list(self.disp):
                if i not in ids:
                    del self.disp[i]
            cd = int(math.ceil(st["cd"])) if st["ph"] == "countdown" else 0
            if cd != self.last_cd:
                if cd > 0:
                    self.audio.play("beep")
                self.last_cd = cd
            if st["ph"] == "over" and not self.over_fired:
                self.over_fired = True
                res = st.get("res") or []
                if res:
                    self.audio.play("win" if res[0][0] == s.me else "lose")
                if self.on_over:
                    self.on_over(res)
        # particles
        for p in self.parts:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 3.0 * dt
            p[4] -= dt
        self.parts = [p for p in self.parts if p[4] > 0]
        self.shake = max(0.0, self.shake - dt)
        if self.banner:
            b = self.banner
            self.banner = (b[0], b[1], b[2] + dt) if b[2] < 1.6 else None
        self.draw()

    # --------------------------------------------------------------- events
    def spawn(self, x, y, n, col, speed=2.0, life=0.6, size=1.0):
        for _ in range(n):
            a = random.random() * math.tau
            v = speed * (0.3 + random.random())
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v - 0.5, life * (0.5 + random.random()),
                               col, size * (0.6 + random.random() * 0.8)])

    def nick(self, pid):
        r = self.rost.get(pid)
        return r["nick"] if r else "?"

    def handle_event(self, e):
        me = self.session.me
        k = e[0]
        if k == "tag":
            _, a, b, x, y = e
            self.spawn(x, y, 22, (1, 0.35, 0.3), 4.0, 0.7, 1.4)
            self.spawn(x, y, 10, (1, 0.9, 0.4), 3.0, 0.5, 1.0)
            if b == me:
                self.audio.play("tagged")
                self.shake = 0.3
            elif a == me:
                self.audio.play("tag")
                self.banner = ("TAGGED %s!" % self.nick(b).upper(), (1, 0.85, 0.3), 0.0)
            else:
                self.audio.play("tag", 0.5)
        elif k == "jump":
            self.spawn(e[2], e[3] + 0.3, 6, (0.85, 0.85, 0.9), 1.5, 0.4)
            if e[1] == me:
                self.audio.play("jump")
        elif k == "stun":
            st = self.disp.get(e[1])
            if st:
                self.spawn(st[0], st[1] - 0.4, 12, (1, 0.9, 0.2), 2.2, 0.8)
            if e[1] == me:
                self.shake = 0.2
        elif k == "ab":
            _, pid, kind, x, y = e
            col = {"turbo": (1, 0.8, 0.3), "wall": (0.8, 0.6, 0.35), "stun": (0.5, 0.8, 1),
                   "leap": (0.5, 1, 0.6), "shield": (0.4, 0.8, 1), "blink": (0.8, 0.5, 1)}.get(kind, (1, 1, 1))
            self.spawn(x, y, 16, col, 3.0, 0.7, 1.2)
            if pid == me or kind == "stun":
                self.audio.play(kind)
        elif k == "blink":
            self.spawn(e[2], e[3], 14, (0.8, 0.5, 1), 2.0, 0.6)
        elif k == "build":
            self.spawn(e[1], e[2], 10, (0.8, 0.6, 0.35), 2.0, 0.5)
        elif k == "go":
            self.banner = ("GO!", (0.5, 1, 0.5), 0.0)
            self.audio.play("go")

    # ------------------------------------------------------------- drawing
    def tex(self, text, size, bold=True):
        size = int(size)
        key = (text, size, bold)
        t = self.tc.get(key)
        if t is None:
            lab = CoreLabel(text=text, font_size=size, bold=bold)
            lab.refresh()
            t = lab.texture
            if len(self.tc) > 400:
                self.tc.clear()
            self.tc[key] = t
        return t

    def text(self, s, x, y, size, col=(1, 1, 1, 1), anchor="c", shadow=True):
        t = self.tex(s, size)
        w, h = t.size
        px = x - w / 2 if anchor == "c" else (x if anchor == "l" else x - w)
        py = y - h / 2
        if shadow:
            Color(0, 0, 0, 0.65 * col[3])
            Rectangle(texture=t, pos=(px + 2, py - 2), size=(w, h))
        Color(*col)
        Rectangle(texture=t, pos=(px, py), size=(w, h))
        return w

    def panel(self, x, y, w, h, col=(0.06, 0.08, 0.16, 0.78), border=(1, 1, 1, 0.18), r=14):
        Color(*col)
        RoundedRectangle(pos=(x, y), size=(w, h), radius=[r])
        if border:
            Color(*border)
            Line(rounded_rectangle=(x, y, w, h, r), width=1.2)

    def draw(self):
        s = self.session
        st = s.state
        self.canvas.clear()
        if not st:
            with self.canvas:
                Color(0.05, 0.06, 0.12, 1)
                Rectangle(pos=self.pos, size=self.size)
                self.text("Waiting for the game...", self.center_x, self.center_y, 34 * self.u)
            return
        vw, vh = self.width, self.height
        u = self.u
        S = max(40.0, round(vw / 21.0))
        me = self.disp.get(s.me, [W / 2, H / 2])
        ox = vw / 2 - me[0] * S
        oy = vh / 2 - (H - me[1]) * S
        ox = vw / 2 - W * S / 2 if W * S <= vw else min(0, max(vw - W * S, ox))
        oy = vh / 2 - H * S / 2 if H * S <= vh else min(0, max(vh - H * S, oy))
        if self.shake > 0:
            ox += random.uniform(-1, 1) * self.shake * 24 * u
            oy += random.uniform(-1, 1) * self.shake * 24 * u
        X = lambda x: ox + x * S
        Y = lambda y: oy + (H - y) * S
        players = {p["id"]: p for p in st["p"]}
        with self.canvas:
            Color(0.04, 0.05, 0.1, 1)
            Rectangle(pos=self.pos, size=self.size)
            Color(1, 1, 1, 1)
            Rectangle(texture=self.atlas.map, pos=(ox, oy), size=(W * S, H * S))
            # blocks built by Mason
            for tx, ty, ttl in st["b"]:
                if ttl < 1.5 and int(self.t * 10) % 2:
                    continue
                bx, by = X(tx), Y(ty + 1)
                Color(0.35, 0.22, 0.1, 1)
                Rectangle(pos=(bx, by - S * 0.08), size=(S, S))
                Color(0.78, 0.55, 0.28, 1)
                Rectangle(pos=(bx + 2, by + 2), size=(S - 4, S - 4))
                Color(0.55, 0.36, 0.17, 1)
                Line(points=[bx + 4, by + 4, bx + S - 4, by + S - 4], width=2)
                Line(points=[bx + 4, by + S - 4, bx + S - 4, by + 4], width=2)
            # entities, back to front
            order = sorted(st["p"], key=lambda p: self.disp.get(p["id"], [0, p["y"]])[1])
            for p in order:
                self.draw_player(p, X, Y, S, s.me)
            # particles
            for x, y, vx, vy, life, col, size in self.parts:
                Color(col[0], col[1], col[2], min(1, life * 2))
                q = max(3, S * 0.07 * size)
                Rectangle(pos=(X(x) - q / 2, Y(y) - q / 2), size=(q, q))
            self.draw_hud(st, players, s, u)
        return

    def draw_player(self, p, X, Y, S, me_id):
        d = self.disp.get(p["id"])
        if not d:
            return
        r = self.rost.get(p["id"], {"nick": "?", "char": "flash"})
        x, y = d
        hop = p["hop"]
        tot = self.hoptot.get(p["id"], 0) or 0.55
        lift = math.sin(math.pi * (1 - hop / tot)) * 0.75 * S if hop > 0 else 0
        sx, fy = X(x), Y(y + 0.34)
        t = self.t
        # shadow
        Color(1, 1, 1, 0.9 if lift == 0 else 0.6)
        Rectangle(texture=self.atlas.shadow, pos=(sx - S * 0.42, fy - S * 0.14), size=(S * 0.84, S * 0.32))
        # "it" ring
        if p["it"]:
            pulse = 0.5 + 0.5 * math.sin(t * 8)
            Color(1, 0.2, 0.2, 0.35 + 0.25 * pulse)
            Ellipse(pos=(sx - S * 0.62, fy - S * 0.3), size=(S * 1.24, S * 0.6))
            Color(1, 0.35, 0.3, 0.9)
            Line(ellipse=(sx - S * 0.62, fy - S * 0.3, S * 1.24, S * 0.6), width=2)
        # direction + frame
        fx_, fy_ = p["fx"], p["fy"]
        if abs(fx_) > abs(fy_):
            dr = "right" if fx_ > 0 else "left"
        else:
            dr = "down" if fy_ >= 0 else "up"
        fr = [1, 0, 2, 0][int(t * 9) % 4] if p["mv"] and p["st"] <= 0 else 0
        tex = self.atlas.sprite(r["char"], dr, fr)
        bob = math.sin(t * 3 + hash(p["id"]) % 7) * S * 0.015 if not p["mv"] else 0
        alpha = 0.45 if (p["im"] > 0 and int(t * 12) % 2) else 1.0
        # turbo ghosts
        if p["tb"] > 0 and p["mv"]:
            for i in (1, 2):
                Color(1, 0.85, 0.4, 0.22 / i)
                Rectangle(texture=tex, pos=(sx - S / 2 - p["fx"] * S * 0.35 * i, fy + lift + bob - p["fy"] * S * 0.2 * i),
                          size=(S, S * 1.25))
        Color(1, 1, 1, alpha)
        if p["st"] > 0:
            Color(0.8, 0.8, 1.0, alpha)
        Rectangle(texture=tex, pos=(sx - S / 2, fy + lift + bob), size=(S, S * 1.25))
        top = fy + lift + S * 1.28
        # shield
        if p["sh"] > 0:
            Color(0.35, 0.8, 1, 0.28 + 0.1 * math.sin(t * 10))
            Ellipse(pos=(sx - S * 0.7, fy + lift - S * 0.05), size=(S * 1.4, S * 1.5))
            Color(0.6, 0.95, 1, 0.9)
            Line(ellipse=(sx - S * 0.7, fy + lift - S * 0.05, S * 1.4, S * 1.5), width=2)
        # stun stars
        if p["st"] > 0.05:
            for i in range(3):
                a = t * 6 + i * math.tau / 3
                Color(1, 0.9, 0.2, 1)
                q = S * 0.14
                Rectangle(pos=(sx + math.cos(a) * S * 0.35 - q / 2, top - S * 0.05 + math.sin(a) * S * 0.1 - q / 2), size=(q, q))
        # nick plate
        is_me = p["id"] == me_id
        col = IT_COL if p["it"] else (PLAYER_COL if is_me else (1, 1, 1))
        fs = max(14, S * 0.26)
        tx_ = self.tex(r["nick"], fs)
        pw, ph = tx_.width + S * 0.3, tx_.height + S * 0.06
        ny = top + S * 0.08
        Color(0, 0, 0, 0.5)
        RoundedRectangle(pos=(sx - pw / 2, ny), size=(pw, ph), radius=[ph / 2])
        Color(*col, 1)
        Rectangle(texture=tx_, pos=(sx - tx_.width / 2, ny + S * 0.03), size=tx_.size)
        if p["it"]:  # bouncing arrow
            b = math.sin(t * 9) * S * 0.06
            ay = ny + ph + S * 0.12 + b
            Color(1, 0.25, 0.2, 1)
            Triangle(points=[sx - S * 0.16, ay + S * 0.2, sx + S * 0.16, ay + S * 0.2, sx, ay])
            Color(1, 1, 1, 1)
            Line(points=[sx - S * 0.16, ay + S * 0.2, sx, ay, sx + S * 0.16, ay + S * 0.2], width=1.2)

    # ----------------------------------------------------------------- HUD
    def draw_hud(self, st, players, s, u):
        w, h = self.size
        me = players.get(s.me)
        # --- top-left profile
        r = self.rost.get(s.me, {"nick": "You", "char": "flash"})
        px, py, pw, ph = 16 * u, h - 100 * u, 330 * u, 84 * u
        self.panel(px, py, pw, ph)
        Color(0.12, 0.2, 0.35, 1)
        RoundedRectangle(pos=(px + 8 * u, py + 8 * u), size=(68 * u, 68 * u), radius=[10])
        Color(1, 1, 1, 1)
        Rectangle(texture=self.atlas.sprite(r["char"], "down", 0), pos=(px + 14 * u, py + 8 * u), size=(56 * u, 70 * u))
        self.text(r["nick"], px + 90 * u, py + 62 * u, 24 * u, (1, 1, 1, 1), "l")
        en = me["en"] if me else 1
        for i in range(10):
            on = en >= (i + 1) / 10 - 0.001
            Color(*( (0.25, 0.9, 0.35, 1) if on else (0.1, 0.16, 0.2, 1)))
            Rectangle(pos=(px + 90 * u + i * 22 * u, py + 18 * u), size=(18 * u, 14 * u))
        self.text("STAMINA", px + 90 * u, py + 42 * u, 13 * u, (0.7, 0.85, 1, 0.9), "l", False)
        # --- top-centre bar
        cw = 560 * u
        cx = w / 2 - cw / 2
        cy = h - 84 * u
        self.panel(cx, cy, cw, 66 * u, (0.05, 0.07, 0.14, 0.85))
        itp = next((p for p in st["p"] if p["it"]), None)
        itn = self.rost.get(itp["id"], {}).get("nick", "?") if itp else "-"
        Color(1, 0.25, 0.25, 1)
        Ellipse(pos=(cx + 18 * u, cy + 24 * u), size=(18 * u, 18 * u))
        self.text("IT: " + itn, cx + 46 * u, cy + 33 * u, 22 * u, (1, 0.8, 0.78, 1), "l")
        tl = max(0, int(math.ceil(st["t"])))
        warn = tl <= 10 and st["ph"] == "play"
        tcol = (1, 0.35, 0.3, 1) if warn and int(self.t * 3) % 2 else (1, 1, 1, 1)
        self.text("%d:%02d" % (tl // 60, tl % 60), w / 2, cy + 36 * u, 38 * u, tcol)
        run = sum(1 for p in st["p"] if not p["it"])
        self.text("RUNNERS: %d/%d" % (run, len(st["p"])), cx + cw - 20 * u, cy + 33 * u, 22 * u, (0.7, 0.9, 1, 1), "r")
        self.text("MODE: TAG    SCORE: %d" % (me["sc"] if me else 0), w / 2, cy - 14 * u, 15 * u, (1, 1, 1, 0.85))
        # --- minimap
        mw, mh = 220 * u, 121 * u
        mx_, my_ = w - mw - 16 * u, h - mh - 16 * u
        self.panel(mx_ - 6 * u, my_ - 6 * u, mw + 12 * u, mh + 12 * u, (0.04, 0.06, 0.12, 0.9))
        Color(1, 1, 1, 0.85)
        Rectangle(texture=self.atlas.map, pos=(mx_, my_), size=(mw, mh))
        for p in st["p"]:
            d = self.disp.get(p["id"])
            if not d:
                continue
            Color(*(IT_COL if p["it"] else ((0.3, 0.7, 1) if p["id"] == s.me else (1, 1, 1))))
            q = (9 if p["id"] == s.me or p["it"] else 6) * u
            Ellipse(pos=(mx_ + d[0] / W * mw - q / 2, my_ + (1 - d[1] / H) * mh - q / 2), size=(q, q))
        # --- pause button
        pxr, pyr, pwr, phr = self.pause_rect()
        self.panel(pxr, pyr, pwr, phr, (0.05, 0.07, 0.14, 0.8), r=10)
        Color(1, 1, 1, 0.9)
        Rectangle(pos=(pxr + 19 * u, pyr + 10 * u), size=(6 * u, 20 * u))
        Rectangle(pos=(pxr + 31 * u, pyr + 10 * u), size=(6 * u, 20 * u))
        # --- controls
        self.draw_controls(me, u)
        # --- centre overlays
        if st["ph"] == "countdown":
            n = int(math.ceil(st["cd"]))
            frac = st["cd"] - math.floor(st["cd"])
            self.text(str(n), w / 2, h / 2 + 40 * u, (110 + 60 * frac) * u, (1, 0.95, 0.5, 0.4 + 0.6 * frac))
            self.text("GET READY!", w / 2, h / 2 - 50 * u, 34 * u, (1, 1, 1, 1))
        if self.banner:
            text, col, bt = self.banner
            a = 1.0 if bt < 1.1 else max(0, 1 - (bt - 1.1) / 0.5)
            size = (58 + 22 * max(0, 1 - bt * 5)) * u
            self.text(text, w / 2, h * 0.68, size, (col[0], col[1], col[2], a))

    def draw_controls(self, me, u):
        # joystick
        if self.joy:
            bx, by = self.joy[1], self.joy[2]
            dx, dy = self.joy[3] - bx, self.joy[4] - by
            d = math.hypot(dx, dy)
            r = 70 * u
            if d > r:
                dx, dy = dx / d * r, dy / d * r
        else:
            bx, by, dx, dy, r = 170 * u, 170 * u, 0, 0, 70 * u
        Color(1, 1, 1, 0.10 if not self.joy else 0.16)
        Ellipse(pos=(bx - r * 1.25, by - r * 1.25), size=(r * 2.5, r * 2.5))
        Color(1, 1, 1, 0.35)
        Line(circle=(bx, by, r * 1.25), width=2)
        Color(1, 1, 1, 0.55 if self.joy else 0.3)
        Ellipse(pos=(bx + dx - 34 * u, by + dy - 34 * u), size=(68 * u, 68 * u))
        held = set(self.btn_touch.values())
        cds = me["cd"] if me else 0
        ch = self.rost.get(self.session.me, {}).get("char", "flash")
        info = CHARACTERS[ch]
        spec = {"ab": info["special"].upper(), "jump": "JUMP", "sprint": "DASH"}
        keys = {"ab": "E", "jump": "SPACE", "sprint": "SHIFT"}
        cols = {"ab": (0.95, 0.35, 0.3), "jump": (0.3, 0.7, 1.0), "sprint": (1.0, 0.75, 0.2)}
        for name, (cx, cy, r) in self.buttons().items():
            down = name in held or (name in self.latch and time.time() < self.latch[name])
            c = cols[name]
            Color(0, 0, 0, 0.35)
            Ellipse(pos=(cx - r, cy - r - 5 * u), size=(2 * r, 2 * r))
            k = 0.75 if down else 1.0
            Color(c[0] * k, c[1] * k, c[2] * k, 0.92)
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            Color(1, 1, 1, 0.45)
            Line(circle=(cx, cy, r - 2), width=2)
            if name == "ab" and cds > 0:
                frac = min(1.0, cds / info["cd"])
                Color(0, 0, 0, 0.6)
                Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r), angle_start=0, angle_end=360 * frac)
                self.text("%d" % math.ceil(cds), cx, cy, 34 * u)
            else:
                self.text(spec[name], cx, cy + 4 * u, (22 if name == "ab" else 18) * u)
                self.text(keys[name], cx, cy - r * 0.45, 11 * u, (1, 1, 1, 0.7), shadow=False)
        sp = self.buttons()["sprint"]
        en = me["en"] if me else 1
        Color(0, 0, 0, 0.5)
        Rectangle(pos=(sp[0] - 40 * u, sp[1] - sp[2] - 22 * u), size=(80 * u, 8 * u))
        Color(0.3, 0.9, 0.4, 1)
        Rectangle(pos=(sp[0] - 40 * u, sp[1] - sp[2] - 22 * u), size=(80 * u * en, 8 * u))

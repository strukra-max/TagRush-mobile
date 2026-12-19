"""Tag game simulation. Pure Python, used by the offline mode and by the server."""
import math
import random

from .mapgen import W, H, SOLID, HOP, BOOST, PUDDLE, build_map, spawn_points

DT = 1.0 / 60.0
RADIUS = 0.32
BASE_SPEED = 4.3
MAX_PLAYERS = 8

CHARACTERS = {
    "flash": dict(name="Flash", speed=1.12, special="Turbo", cd=10.0,
                  desc="Fastest runner. Special: 3 second turbo boost."),
    "mason": dict(name="Mason", speed=0.88, special="Wall", cd=8.0,
                  desc="Slow but smart. Special: builds a wall of blocks."),
    "zap": dict(name="Zap", speed=1.0, special="Stun", cd=11.0,
                desc="Special: shock wave stuns everyone nearby."),
    "hopper": dict(name="Hopper", speed=1.05, special="Leap", cd=8.0,
                   desc="Special: a huge leap over walls and players."),
    "guard": dict(name="Guard", speed=0.95, special="Shield", cd=12.0,
                  desc="Special: 2.5 second shield, can't be tagged."),
    "shade": dict(name="Shade", speed=1.0, special="Blink", cd=7.0,
                  desc="Special: teleports 4 tiles ahead."),
}
CHAR_ORDER = list(CHARACTERS)
BOT_NAMES = ["Alex", "Maks", "Olya", "Dima", "Sasha", "Lena", "Taras", "Mia", "Nick", "Zoe"]


class Player:
    def __init__(self, pid, nick, char, bot=False):
        self.id = pid
        self.nick = nick
        self.char = char if char in CHARACTERS else "flash"
        self.bot = bot
        self.inp = dict(mx=0.0, my=0.0, sp=False, jp=False, ab=False)
        self.reset(1.5, 1.5)

    def reset(self, x, y):
        self.x, self.y = x, y
        self.fx, self.fy = 0.0, 1.0
        self.it = False
        self.stun = self.immune = self.tagcd = 0.0
        self.hop = self.shield = self.turbo = self.boost = 0.0
        self.score = 0.0
        self.tags = 0
        self.energy = 1.0
        self.tired = False
        self.cd = 0.0
        self.hopcd = 0.0
        self.moving = False
        self.prev_jp = self.prev_ab = False
        self.ai_t = 0.0
        self.ai_dir = (0.0, 0.0)
        self.inp.update(mx=0.0, my=0.0, sp=False, jp=False, ab=False)


class Sim:
    def __init__(self, duration=120.0, seed=7):
        self.grid = build_map(seed)
        self.spawns = spawn_points(self.grid)
        self.duration = duration
        self.players = {}
        self.blocks = []  # [tx, ty, ttl]
        self.blockset = set()
        self.phase = "lobby"
        self.time_left = duration
        self.countdown = 0.0
        self.events = []
        self.results = []
        self.rnd = random.Random()

    # ---------------------------------------------------------------- players
    def add_player(self, pid, nick, char, bot=False):
        p = Player(pid, nick, char, bot)
        if self.phase in ("play", "countdown"):
            sp = self.rnd.choice(self.spawns)
            p.reset(*sp)
        else:
            p.reset(*self.spawns[len(self.players) % len(self.spawns)])
        self.players[pid] = p
        if self.phase in ("play", "countdown") and not any(q.it for q in self.players.values()):
            p.it = True
        return p

    def remove_player(self, pid):
        p = self.players.pop(pid, None)
        if p and p.it and self.players and self.phase in ("play", "countdown"):
            self.rnd.choice(list(self.players.values())).it = True
        return p

    def start_round(self, duration=None):
        pls = list(self.players.values())
        if not pls:
            return
        sp = self.spawns[:]
        self.rnd.shuffle(sp)
        for i, p in enumerate(pls):
            p.reset(*sp[i % len(sp)])
        self.rnd.choice(pls).it = True
        self.blocks = []
        self.blockset = set()
        self.time_left = duration or self.duration
        self.countdown = 3.0
        self.phase = "countdown"
        self.results = []
        self.events.append(["start"])

    # ------------------------------------------------------------- collisions
    def _solid(self, tx, ty, hopping):
        if tx < 0 or ty < 0 or tx >= W or ty >= H:
            return True
        t = self.grid[ty][tx]
        if t in SOLID:
            return not (hopping and t in HOP)
        return (tx, ty) in self.blockset

    def _hit(self, p, x=None, y=None):
        x = p.x if x is None else x
        y = p.y if y is None else y
        r = RADIUS
        hopping = p.hop > 0
        for ty in range(int(math.floor(y - r)), int(math.floor(y + r)) + 1):
            for tx in range(int(math.floor(x - r)), int(math.floor(x + r)) + 1):
                if self._solid(tx, ty, hopping):
                    return True
        return False

    def _unstick(self, p):
        if not self._hit(p):
            return
        best, bd = None, 1e9
        cx, cy = int(p.x), int(p.y)
        for r in range(1, 5):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    x, y = cx + dx + 0.5, cy + dy + 0.5
                    d = (x - p.x) ** 2 + (y - p.y) ** 2
                    if d < bd and not self._hit(p, x, y):
                        best, bd = (x, y), d
            if best:
                break
        if best:
            p.x, p.y = best

    def _move(self, p, dx, dy):
        if dx:
            p.x += dx
            if self._hit(p):
                p.x -= dx
        if dy:
            p.y += dy
            if self._hit(p):
                p.y -= dy

    # -------------------------------------------------------------- abilities
    def _jump(self, p, long=False):
        if p.stun > 0 or p.hopcd > 0 or p.hop > 0:
            return
        p.hop = 0.55
        p.hopcd = 2.0
        self.events.append(["jump", p.id, round(p.x, 2), round(p.y, 2)])

    def _place_wall(self, p, fx, fy, dist):
        cx, cy = p.x + fx * dist, p.y + fy * dist
        px, py = -fy, fx
        for k in (-1, 0, 1):
            tx, ty = int(math.floor(cx + px * k)), int(math.floor(cy + py * k))
            if self._solid(tx, ty, False):
                continue
            if any((q.x - tx - 0.5) ** 2 + (q.y - ty - 0.5) ** 2 < 0.8 for q in self.players.values()):
                continue
            self.blocks.append([tx, ty, 8.0])
            self.blockset.add((tx, ty))
        while len(self.blocks) > 14:
            old = self.blocks.pop(0)
            self.blockset.discard((old[0], old[1]))
        self.events.append(["build", round(cx, 2), round(cy, 2)])

    def _ability(self, p):
        if p.stun > 0 or p.cd > 0:
            return
        sp = CHARACTERS[p.char]["special"]
        if sp == "Turbo":
            p.turbo = 3.0
        elif sp == "Wall":
            fx, fy, dist = p.fx, p.fy, 1.6
            if not p.it:
                it = next((q for q in self.players.values() if q.it), None)
                if it:
                    d = math.hypot(it.x - p.x, it.y - p.y)
                    if 0.1 < d < 8:
                        fx, fy, dist = (it.x - p.x) / d, (it.y - p.y) / d, 1.5
            else:
                dist = 2.5
            self._place_wall(p, fx, fy, dist)
        elif sp == "Stun":
            for q in self.players.values():
                if q is not p and q.shield <= 0 and (q.x - p.x) ** 2 + (q.y - p.y) ** 2 < 2.8 ** 2:
                    q.stun = max(q.stun, 1.6)
                    self.events.append(["stun", q.id])
        elif sp == "Leap":
            p.hop = 1.2
        elif sp == "Shield":
            p.shield = 2.5
        elif sp == "Blink":
            for d in (4.0, 3.0, 2.0, 1.0):
                x, y = p.x + p.fx * d, p.y + p.fy * d
                if not self._hit(p, x, y):
                    self.events.append(["blink", p.id, round(p.x, 2), round(p.y, 2)])
                    p.x, p.y = x, y
                    break
        p.cd = CHARACTERS[p.char]["cd"]
        self.events.append(["ab", p.id, sp.lower(), round(p.x, 2), round(p.y, 2)])

    # ------------------------------------------------------------------- bots
    def _blocked(self, x, y):
        return self._solid(int(math.floor(x)), int(math.floor(y)), False)

    def _path_dir(self, p, tx, ty):
        """Direction (angle) of the first step of the shortest path from p to tile (tx, ty)."""
        from collections import deque
        sx, sy = int(p.x), int(p.y)
        goal = (int(tx), int(ty))
        if (sx, sy) == goal:
            return None
        prev = {goal: None}
        dq = deque([goal])
        while dq:
            c = dq.popleft()
            if c == (sx, sy):
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in prev and not self._solid(n[0], n[1], False):
                    prev[n] = c
                    dq.append(n)
        nxt = prev.get((sx, sy))
        if nxt is None:
            return None
        return math.atan2(nxt[1] + 0.5 - p.y, nxt[0] + 0.5 - p.x)

    def _think(self, p, dt):
        inp = p.inp
        inp["jp"] = inp["ab"] = False
        p.ai_t -= dt
        if p.ai_t > 0 or p.stun > 0:
            return
        rnd = self.rnd
        p.ai_t = 0.10 + rnd.random() * 0.12
        # stuck detection: if we barely moved while trying to, wander randomly for a moment
        last = getattr(p, "ai_last", (p.x, p.y))
        if p.inp["mx"] or p.inp["my"]:
            if (p.x - last[0]) ** 2 + (p.y - last[1]) ** 2 < 0.02:
                p.ai_stuck = getattr(p, "ai_stuck", 0) + 1
            else:
                p.ai_stuck = 0
        p.ai_last = (p.x, p.y)
        if getattr(p, "ai_stuck", 0) >= 3:
            a = rnd.random() * math.tau
            p.ai_dir = (math.cos(a), math.sin(a))
            inp.update(mx=p.ai_dir[0], my=p.ai_dir[1], sp=False)
            p.ai_t = 0.45
            p.ai_stuck = 0
            return
        others = [q for q in self.players.values() if q is not p]
        if not others:
            inp.update(mx=0.0, my=0.0, sp=False)
            return
        want = None
        dist = 99.0
        tgt = None
        if p.it:
            c = [q for q in others if not q.it and q.immune <= 0 and q.shield <= 0]
            if c:
                tgt = min(c, key=lambda q: (q.x - p.x) ** 2 + (q.y - p.y) ** 2)
                dist = math.hypot(tgt.x - p.x, tgt.y - p.y)
                want = math.atan2(tgt.y - p.y + tgt.fy * 0.3 * dist / 4, tgt.x - p.x + tgt.fx * 0.3 * dist / 4)
                if dist > 1.2:
                    pd = self._path_dir(p, tgt.x, tgt.y)
                    if pd is not None:
                        want = pd
        else:
            tgt = next((q for q in others if q.it), None)
            if tgt:
                dist = math.hypot(tgt.x - p.x, tgt.y - p.y)
                if dist < 9 and rnd.random() < 0.68:
                    want = math.atan2(p.y - tgt.y, p.x - tgt.x)
        if want is None:
            if rnd.random() < 0.25 or p.ai_dir == (0.0, 0.0):
                a = rnd.random() * math.tau
                p.ai_dir = (math.cos(a), math.sin(a))
            want = math.atan2(p.ai_dir[1], p.ai_dir[0])
        best, bs = want, -99
        for i in range(16):
            a = i * math.tau / 16
            s = math.cos(a - want) + rnd.random() * 0.2
            for look, pen in ((0.8, 2.5), (1.6, 1.2), (2.6, 0.5 if not p.it else 0.2)):
                if self._blocked(p.x + math.cos(a) * look, p.y + math.sin(a) * look):
                    s -= pen
            if s > bs:
                best, bs = a, s
        if not p.it and tgt is not None and dist < 9 and rnd.random() < 0.12:
            best = want + rnd.uniform(-1.6, 1.6)  # panic: sometimes runs the wrong way
        inp["mx"], inp["my"] = math.cos(best), math.sin(best)
        p.ai_dir = (inp["mx"], inp["my"])
        inp["sp"] = p.energy > 0.35 and not p.tired and (dist < 5.5 if p.it else dist < 3.5)
        if tgt is None:
            return
        sp = CHARACTERS[p.char]["special"]
        if p.it:
            if sp == "Stun" and dist < 2.3:
                inp["ab"] = True
            elif sp == "Turbo" and 3 < dist < 7:
                inp["ab"] = True
            elif sp == "Leap" and 2 < dist < 4.5:
                inp["ab"] = True
            elif sp == "Blink" and 3 < dist < 5:
                p.fx, p.fy = math.cos(want), math.sin(want)
                inp["ab"] = True
            elif sp == "Wall" and 3 < dist < 6 and rnd.random() < 0.3:
                inp["ab"] = True
        else:
            if sp in ("Turbo", "Leap", "Shield", "Blink") and dist < 2.5 and rnd.random() < 0.7:
                p.fx, p.fy = math.cos(best), math.sin(best)
                inp["ab"] = True
            elif sp == "Wall" and 2 < dist < 5:
                inp["ab"] = True
            elif sp == "Stun" and dist < 2.4:
                inp["ab"] = True
            if dist < 1.5 and rnd.random() < 0.6:
                inp["jp"] = True

    # ------------------------------------------------------------------- step
    def _update_player(self, p, dt):
        for a in ("stun", "immune", "tagcd", "shield", "turbo", "boost", "cd", "hopcd"):
            v = getattr(p, a)
            if v > 0:
                setattr(p, a, max(0.0, v - dt))
        was_hop = p.hop > 0
        if p.hop > 0:
            p.hop = max(0.0, p.hop - dt)
        inp = p.inp
        if inp["jp"] and not p.prev_jp:
            self._jump(p)
        if inp["ab"] and not p.prev_ab:
            self._ability(p)
        p.prev_jp, p.prev_ab = inp["jp"], inp["ab"]

        mx, my = float(inp["mx"]), float(inp["my"])
        m = math.hypot(mx, my)
        p.moving = False
        sprinting = False
        if p.stun <= 0 and m > 0.08:
            if m > 1.0:
                mx, my, m = mx / m, my / m, 1.0
            p.fx, p.fy = mx / m, my / m
            s = BASE_SPEED * CHARACTERS[p.char]["speed"] * (1.0 if m > 0.85 else max(0.45, m))
            if p.it:
                s *= 1.2
            if inp["sp"] and p.energy > 0 and not p.tired:
                s *= 1.45
                p.energy = max(0.0, p.energy - 0.5 * dt)
                sprinting = True
                if p.energy <= 0:
                    p.tired = True
            if p.turbo > 0:
                s *= 1.6
            if p.boost > 0:
                s *= 1.5
            if p.hop > 0:
                s *= 1.3
            else:
                t = self.grid[min(H - 1, max(0, int(p.y)))][min(W - 1, max(0, int(p.x)))]
                if t == PUDDLE:
                    s *= 0.72
                elif t == BOOST:
                    p.boost = 1.2
            p.moving = True
            self._move(p, p.fx * s * dt, p.fy * s * dt)
        if not sprinting:
            p.energy = min(1.0, p.energy + 0.18 * dt)
            if p.tired and p.energy > 0.3:
                p.tired = False
        if was_hop and p.hop <= 0:
            self._unstick(p)
        if not p.it and self.phase == "play":
            p.score += dt

    def _tags(self):
        pls = list(self.players.values())
        for it in pls:
            if not it.it or it.stun > 0 or it.tagcd > 0 or it.hop > 0:
                continue
            for q in pls:
                if q is it or q.it or q.immune > 0 or q.shield > 0 or q.hop > 0:
                    continue
                if (it.x - q.x) ** 2 + (it.y - q.y) ** 2 < 0.8 ** 2:
                    it.it = False
                    it.immune = 1.5
                    it.tags += 1
                    q.it = True
                    q.tagcd = 1.2
                    q.stun = max(q.stun, 0.35)
                    self.events.append(["tag", it.id, q.id, round(q.x, 2), round(q.y, 2)])
                    break

    def _finish(self):
        self.phase = "over"
        self.time_left = 0.0
        self.results = sorted(
            [[p.id, p.nick, round(p.score, 1), p.tags] for p in self.players.values()],
            key=lambda r: -r[2],
        )
        self.events.append(["over"])

    def step(self, dt=DT):
        if self.phase == "countdown":
            self.countdown -= dt
            if self.countdown <= 0:
                self.countdown = 0.0
                self.phase = "play"
                self.events.append(["go"])
            return
        if self.phase != "play":
            return
        self.time_left -= dt
        if self.blocks:
            for b in self.blocks:
                b[2] -= dt
            self.blocks = [b for b in self.blocks if b[2] > 0]
            self.blockset = {(b[0], b[1]) for b in self.blocks}
        for p in list(self.players.values()):
            if p.bot:
                self._think(p, dt)
            self._update_player(p, dt)
        self._tags()
        if not any(p.it for p in self.players.values()) and self.players:
            self.rnd.choice(list(self.players.values())).it = True
        if self.time_left <= 0:
            self._finish()

    # --------------------------------------------------------------- snapshots
    def set_input(self, pid, mx, my, sp, jp, ab):
        p = self.players.get(pid)
        if p and not p.bot:
            p.inp.update(mx=max(-1.0, min(1.0, float(mx))), my=max(-1.0, min(1.0, float(my))),
                         sp=bool(sp), jp=bool(jp), ab=bool(ab))

    def roster(self):
        return [dict(id=p.id, nick=p.nick, char=p.char, bot=p.bot) for p in self.players.values()]

    def snapshot(self, clear=True):
        snap = {
            "ph": self.phase,
            "t": round(self.time_left, 2),
            "cd": round(self.countdown, 2),
            "p": [
                dict(id=p.id, x=round(p.x, 2), y=round(p.y, 2), fx=round(p.fx, 2), fy=round(p.fy, 2),
                     it=int(p.it), st=round(p.stun, 2), im=round(p.immune, 2), hop=round(p.hop, 2),
                     sh=round(p.shield, 2), tb=round(p.turbo, 2), bo=round(p.boost, 2),
                     sc=round(p.score, 1), en=round(p.energy, 2), cd=round(p.cd, 1), mv=int(p.moving))
                for p in self.players.values()
            ],
            "b": [[b[0], b[1], round(b[2], 1)] for b in self.blocks],
            "ev": self.events,
            "res": self.results,
        }
        if clear:
            self.events = []
        return snap

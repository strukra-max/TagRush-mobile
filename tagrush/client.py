"""Client networking and game sessions (no Kivy imports, fully testable headless)."""
import json
import os
import queue
import random
import socket
import threading
import time
import uuid

from .sim import Sim, DT, CHAR_ORDER, BOT_NAMES
from .server import DEFAULT_PORT, BEACON_PORT

DEFAULT_SERVER = "tagrush.example.com:%d" % DEFAULT_PORT  # change in Settings or in this file


# ------------------------------------------------------------------ profile
class Profile:
    def __init__(self, path):
        self.path = path
        self.data = dict(uid=uuid.uuid4().hex, nick="Player" + str(random.randint(100, 999)), char="flash",
                         server=DEFAULT_SERVER, sound=True, music=True, bots=3)
        try:
            with open(path) as f:
                self.data.update(json.load(f))
        except Exception:
            pass
        self.save()

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w") as f:
                json.dump(self.data, f)
        except Exception:
            pass


def parse_addr(text):
    text = (text or "").strip()
    if ":" in text:
        host, port = text.rsplit(":", 1)
        try:
            return host, int(port)
        except ValueError:
            return host, DEFAULT_PORT
    return text, DEFAULT_PORT


# --------------------------------------------------------------------- net
class NetClient:
    """TCP client. A reader thread pushes parsed messages to `inbox`; call poll() from the UI thread."""

    def __init__(self):
        self.sock = None
        self.inbox = queue.Queue()
        self.status = "offline"  # offline | connecting | online
        self.error = ""
        self.lock = threading.Lock()
        self.nick = ""
        self.ping = 0
        self._gen = 0
        self.addr = None
        self.hello = None

    def connect(self, host, port, hello):
        self.close()
        self._gen += 1
        gen = self._gen
        self.status = "connecting"
        self.error = ""
        self.addr = (host, port)
        self.hello = hello
        threading.Thread(target=self._run, args=(host, port, hello, gen), daemon=True).start()

    def _run(self, host, port, hello, gen):
        try:
            s = socket.create_connection((host, port), timeout=6)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(None)
        except Exception as e:
            if gen == self._gen:
                self.status, self.error = "offline", "Can't connect: %s" % (getattr(e, "strerror", None) or e)
                self.inbox.put({"t": "disconnected"})
            return
        if gen != self._gen:
            s.close()
            return
        self.sock = s
        self.status = "online"
        self.send(**hello)
        threading.Thread(target=self._ping_loop, args=(gen,), daemon=True).start()
        buf = b""
        try:
            while gen == self._gen:
                data = s.recv(65536)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        m = json.loads(line)
                    except ValueError:
                        continue
                    if m.get("t") == "pong":
                        self.ping = int((time.time() - m.get("ts", time.time())) * 1000)
                        continue
                    self.inbox.put(m)
        except OSError:
            pass
        if gen == self._gen:
            self.status = "offline"
            self.inbox.put({"t": "disconnected"})

    def _ping_loop(self, gen):
        while gen == self._gen and self.status == "online":
            self.send(c="ping", ts=time.time())
            time.sleep(4)

    def send(self, **msg):
        s = self.sock
        if not s:
            return False
        try:
            with self.lock:
                s.sendall((json.dumps(msg, separators=(",", ":")) + "\n").encode())
            return True
        except OSError:
            return False

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.inbox.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        self._gen += 1
        s, self.sock = self.sock, None
        self.status = "offline"
        if s:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


def scan_lan(seconds=3.0):
    """Listen for server beacons on the local network. Returns [(ip, info)]."""
    found = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(("", BEACON_PORT))
        s.settimeout(0.4)
        end = time.time() + seconds
        while time.time() < end:
            try:
                data, (ip, _) = s.recvfrom(1024)
                info = json.loads(data)
                if info.get("g") == "tagrush":
                    found[ip] = info
            except socket.timeout:
                pass
            except ValueError:
                pass
    except OSError:
        pass
    finally:
        s.close()
    return sorted(found.items())


# ----------------------------------------------------------------- sessions
class LocalSession:
    """Offline game against bots. Same interface as NetSession."""

    is_net = False

    def __init__(self, nick, char, bots=3, duration=120.0):
        self.sim = Sim(duration=duration)
        self.me = "me"
        self.sim.add_player(self.me, nick, char)
        names = random.sample(BOT_NAMES, min(bots, len(BOT_NAMES)))
        for i in range(bots):
            self.sim.add_player("bot%d" % i, "Bot_" + names[i % len(names)], random.choice(CHAR_ORDER), bot=True)
        self.roster = self.sim.roster()
        self.sim.start_round()
        self.state = self.sim.snapshot()
        self.events = []
        self.acc = 0.0
        self.finished = False

    def set_input(self, mx, my, sp, jp, ab):
        self.sim.set_input(self.me, mx, my, sp, jp, ab)

    def update(self, dt):
        self.acc += min(dt, 0.1)
        while self.acc >= DT:
            self.sim.step(DT)
            self.acc -= DT
        self.state = self.sim.snapshot()
        self.events = self.state["ev"]
        return self.events

    def leave(self):
        pass


class NetSession:
    """Online/LAN game: consumes snapshots coming from the server through the shared NetClient."""

    is_net = True

    def __init__(self, net, me):
        self.net, self.me = net, me
        self.roster = []
        self.state = None
        self.events = []
        self.finished = False
        self._last_in = None
        self._sent = 0.0
        self.lobby_back = False

    def handle(self, m):
        t = m.get("t")
        if t == "roster":
            self.roster = m["p"]
        elif t == "snap":
            m["t"] = m.pop("tl")
            self.state = m
            self.events.extend(m.get("ev", []))
        elif t == "lobby":
            self.lobby_back = True

    def set_input(self, mx, my, sp, jp, ab):
        inp = (round(mx, 2), round(my, 2), bool(sp), bool(jp), bool(ab))
        now = time.time()
        if inp != self._last_in or now - self._sent > 0.25:
            self._last_in = inp
            self._sent = now
            self.net.send(c="in", x=inp[0], y=inp[1], s=inp[2], j=inp[3], a=inp[4])

    def update(self, dt):
        ev, self.events = self.events, []
        return ev

    def leave(self):
        self.net.send(c="leave")

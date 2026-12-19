"""TagRush server. Run standalone (run_server.py) or embedded inside the app (host mode).

Protocol: newline-delimited JSON over TCP.
  client -> server: {"c": "<command>", ...}
  server -> client: {"t": "<type>", ...}
"""
import asyncio
import json
import os
import random
import re
import socket
import string
import threading
import time

from .sim import Sim, DT, CHAR_ORDER, BOT_NAMES, MAX_PLAYERS

DEFAULT_PORT = 47776
BEACON_PORT = 47777
NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,14}$")


class Conn:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.uid = None
        self.nick = None
        self.room = None
        self.char = "flash"
        self.closed = False

    def send(self, **msg):
        if self.closed:
            return
        try:
            self.writer.write((json.dumps(msg, separators=(",", ":")) + "\n").encode())
        except Exception:
            self.closed = True


class Room:
    def __init__(self, code, name, public, host, maxp):
        self.code, self.name, self.public, self.host, self.max = code, name, public, host, maxp
        self.sim = Sim()
        self.members = {}  # uid -> Conn
        self.chars = {}
        self.bots = 0
        self.state = "lobby"
        self.task = None

    def info(self):
        return dict(code=self.code, name=self.name, host=self.host, max=self.max, state=self.state,
                    bots=self.bots, n=len(self.members),
                    players=[dict(nick=c.nick, char=self.chars.get(u, "flash"), host=(u == self.host))
                             for u, c in self.members.items()])


class Server:
    def __init__(self, port=DEFAULT_PORT, data_dir=None, name="TagRush server", beacon=True):
        self.port, self.name, self.beacon = port, name, beacon
        self.data_file = os.path.join(data_dir, "accounts.json") if data_dir else None
        self.accounts = {}  # uid -> {nick, friends:[uid], req:[uid]}
        self.conns = {}  # uid -> Conn
        self.rooms = {}
        self._server = None
        if self.data_file and os.path.exists(self.data_file):
            try:
                with open(self.data_file) as f:
                    self.accounts = json.load(f)
            except Exception:
                self.accounts = {}

    # ------------------------------------------------------------ persistence
    def save(self):
        if not self.data_file:
            return
        try:
            os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
            tmp = self.data_file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.accounts, f)
            os.replace(tmp, self.data_file)
        except Exception:
            pass

    def uid_by_nick(self, nick):
        n = (nick or "").lower()
        for u, a in self.accounts.items():
            if a["nick"].lower() == n:
                return u
        return None

    # --------------------------------------------------------------- friends
    def friends_payload(self, uid):
        acc = self.accounts[uid]
        fl = []
        for fu in acc["friends"]:
            fa = self.accounts.get(fu)
            if not fa:
                continue
            c = self.conns.get(fu)
            fl.append(dict(nick=fa["nick"], online=bool(c), room=(c.room if c and c.room else "")))
        fl.sort(key=lambda f: (not f["online"], f["nick"].lower()))
        req = [self.accounts[r]["nick"] for r in acc["req"] if r in self.accounts]
        return dict(t="friends", friends=fl, req=req)

    def push_friends(self, uid):
        c = self.conns.get(uid)
        if c and uid in self.accounts:
            c.send(**self.friends_payload(uid))

    def push_friends_of(self, uid):
        for fu in self.accounts.get(uid, {}).get("friends", []):
            self.push_friends(fu)

    # ------------------------------------------------------------------ rooms
    def new_code(self):
        while True:
            code = "".join(random.choice(string.ascii_uppercase + string.digits) for _ in range(4))
            if code not in self.rooms and "0" not in code and "O" not in code:
                return code

    def room_update(self, room):
        info = room.info()
        for c in room.members.values():
            c.send(t="room", **info)

    def join_room(self, conn, room):
        if len(room.members) >= room.max:
            return conn.send(t="error", msg="Room is full")
        self.leave_room(conn, quiet=True)
        room.members[conn.uid] = conn
        room.chars.setdefault(conn.uid, conn.char)
        conn.room = room.code
        if conn.uid not in room.sim.players:
            room.sim.add_player(conn.uid, conn.nick, room.chars[conn.uid])
        self.room_update(room)
        if room.state == "playing":
            conn.send(t="roster", p=room.sim.roster())
            for c in room.members.values():
                c.send(t="roster", p=room.sim.roster())
        self.push_friends_of(conn.uid)

    def leave_room(self, conn, quiet=False):
        room = self.rooms.get(conn.room)
        conn.room = None
        if not room:
            return
        room.members.pop(conn.uid, None)
        room.sim.remove_player(conn.uid)
        if not room.members:
            if room.task:
                room.task.cancel()
            self.rooms.pop(room.code, None)
        else:
            if room.host == conn.uid:
                room.host = next(iter(room.members))
            self.room_update(room)
            if room.state == "playing":
                for c in room.members.values():
                    c.send(t="roster", p=room.sim.roster())
        if not quiet:
            conn.send(t="left")
        self.push_friends_of(conn.uid)

    async def run_room(self, room):
        sim = room.sim
        for i in range(room.bots):
            sim.add_player(f"bot{i}", "Bot_" + BOT_NAMES[i % len(BOT_NAMES)], random.choice(CHAR_ORDER), bot=True)
        room.state = "playing"
        sim.start_round()
        self.room_update(room)
        for c in room.members.values():
            c.send(t="roster", p=sim.roster())
        last = time.monotonic()
        acc, n, over_at = 0.0, 0, None
        try:
            while True:
                now = time.monotonic()
                acc += min(now - last, 0.1)
                last = now
                while acc >= DT:
                    sim.step(DT)
                    acc -= DT
                    n += 1
                    if n % 3 == 0:
                        snap = sim.snapshot()
                        snap["tl"] = snap.pop("t")
                        snap["t"] = "snap"
                        for c in room.members.values():
                            c.send(**snap)
                if sim.phase == "over":
                    over_at = over_at or now
                    if now - over_at > 9.0:
                        break
                await asyncio.sleep(0.008)
        except asyncio.CancelledError:
            return
        for pid in [p for p in sim.players if sim.players[p].bot]:
            sim.remove_player(pid)
        sim.phase = "lobby"
        room.state = "lobby"
        room.task = None
        for uid in list(room.members):
            sim.players[uid].reset(*sim.spawns[0])
        self.room_update(room)
        for c in room.members.values():
            c.send(t="roster", p=sim.roster())
            c.send(t="lobby")

    # --------------------------------------------------------------- commands
    def handle(self, conn, m):
        c = m.get("c")
        if c == "hello":
            return self.cmd_hello(conn, m)
        if not conn.uid:
            return conn.send(t="error", msg="Say hello first")
        fn = getattr(self, "cmd_" + str(c), None)
        if fn:
            fn(conn, m)

    def cmd_hello(self, conn, m):
        uid = str(m.get("uid", ""))[:40]
        nick = str(m.get("nick", ""))
        if len(uid) < 8:
            return conn.send(t="error", msg="Bad id")
        if not NICK_RE.match(nick):
            return conn.send(t="error", msg="Nick: 3-14 letters, digits or _", fatal=True)
        other = self.uid_by_nick(nick)
        if other and other != uid:
            return conn.send(t="error", msg="Nick already taken", fatal=True)
        old = self.conns.get(uid)
        if old and old is not conn:
            old.send(t="error", msg="Logged in from another device", fatal=True)
            self.drop(old)
        acc = self.accounts.setdefault(uid, dict(nick=nick, friends=[], req=[]))
        acc["nick"] = nick
        self.save()
        conn.uid, conn.nick = uid, nick
        conn.char = m.get("char", "flash") if m.get("char") in CHAR_ORDER else "flash"
        self.conns[uid] = conn
        conn.send(t="welcome", nick=nick, uid=uid, server=self.name, players=len(self.conns))
        self.push_friends(uid)
        self.push_friends_of(uid)

    def cmd_rooms(self, conn, m):
        conn.send(t="rooms", rooms=[r.info() for r in self.rooms.values() if r.public and r.state == "lobby"])

    def cmd_create(self, conn, m):
        name = re.sub(r"[^\w \-]", "", str(m.get("name") or conn.nick + "'s room"))[:20] or "Room"
        room = Room(self.new_code(), name, bool(m.get("public", True)), conn.uid,
                    max(2, min(MAX_PLAYERS, int(m.get("max", 8)))))
        room.bots = max(0, min(room.max - 1, int(m.get("bots", 0))))
        self.rooms[room.code] = room
        room.chars[conn.uid] = m.get("char") if m.get("char") in CHAR_ORDER else "flash"
        self.join_room(conn, room)

    def cmd_join(self, conn, m):
        room = self.rooms.get(str(m.get("code", "")).upper().strip())
        if not room:
            return conn.send(t="error", msg="Room not found")
        if m.get("char") in CHAR_ORDER:
            room.chars[conn.uid] = m["char"]
        self.join_room(conn, room)

    def cmd_leave(self, conn, m):
        self.leave_room(conn)

    def cmd_char(self, conn, m):
        room = self.rooms.get(conn.room)
        ch = m.get("char")
        if room and ch in CHAR_ORDER and room.state == "lobby":
            room.chars[conn.uid] = ch
            p = room.sim.players.get(conn.uid)
            if p:
                p.char = ch
            self.room_update(room)

    def cmd_bots(self, conn, m):
        room = self.rooms.get(conn.room)
        if room and room.host == conn.uid and room.state == "lobby":
            room.bots = max(0, min(room.max - len(room.members), int(m.get("n", 0))))
            self.room_update(room)

    def cmd_start(self, conn, m):
        room = self.rooms.get(conn.room)
        if not room or room.host != conn.uid or room.state != "lobby":
            return
        room.bots = max(0, min(MAX_PLAYERS - len(room.members), room.bots))
        if len(room.members) + room.bots < 2:
            return conn.send(t="error", msg="Need at least 2 players (add bots)")
        room.task = asyncio.ensure_future(self.run_room(room))

    def cmd_in(self, conn, m):
        room = self.rooms.get(conn.room)
        if room and room.state == "playing":
            room.sim.set_input(conn.uid, m.get("x", 0), m.get("y", 0), m.get("s"), m.get("j"), m.get("a"))

    def cmd_ping(self, conn, m):
        conn.send(t="pong", ts=m.get("ts"))

    # friends
    def cmd_fadd(self, conn, m):
        me = self.accounts[conn.uid]
        tu = self.uid_by_nick(str(m.get("nick", "")))
        if not tu or tu == conn.uid:
            return conn.send(t="error", msg="Player not found")
        if tu in me["friends"]:
            return conn.send(t="error", msg="Already friends")
        if tu in me["req"]:  # they already asked us -> accept
            return self.cmd_faccept(conn, m)
        ta = self.accounts[tu]
        if conn.uid not in ta["req"]:
            ta["req"].append(conn.uid)
            self.save()
        conn.send(t="info", msg="Friend request sent to " + ta["nick"])
        self.push_friends(tu)
        tc = self.conns.get(tu)
        if tc:
            tc.send(t="info", msg=conn.nick + " sent you a friend request")

    def cmd_faccept(self, conn, m):
        me = self.accounts[conn.uid]
        tu = self.uid_by_nick(str(m.get("nick", "")))
        if not tu or tu not in me["req"]:
            return
        me["req"].remove(tu)
        for a, b in ((conn.uid, tu), (tu, conn.uid)):
            if b not in self.accounts[a]["friends"]:
                self.accounts[a]["friends"].append(b)
        self.save()
        self.push_friends(conn.uid)
        self.push_friends(tu)
        tc = self.conns.get(tu)
        if tc:
            tc.send(t="info", msg=conn.nick + " accepted your friend request")

    def cmd_fdecline(self, conn, m):
        me = self.accounts[conn.uid]
        tu = self.uid_by_nick(str(m.get("nick", "")))
        if tu in me["req"]:
            me["req"].remove(tu)
            self.save()
        self.push_friends(conn.uid)

    def cmd_fremove(self, conn, m):
        me = self.accounts[conn.uid]
        tu = self.uid_by_nick(str(m.get("nick", "")))
        if tu in me["friends"]:
            me["friends"].remove(tu)
            if conn.uid in self.accounts[tu]["friends"]:
                self.accounts[tu]["friends"].remove(conn.uid)
            self.save()
            self.push_friends(conn.uid)
            self.push_friends(tu)

    def cmd_invite(self, conn, m):
        room = self.rooms.get(conn.room)
        me = self.accounts[conn.uid]
        tu = self.uid_by_nick(str(m.get("nick", "")))
        if not room or tu not in me["friends"]:
            return
        tc = self.conns.get(tu)
        if tc:
            tc.send(t="invite", frm=conn.nick, code=room.code, name=room.name)
            conn.send(t="info", msg="Invite sent to " + tc.nick)
        else:
            conn.send(t="error", msg="Friend is offline")

    # ------------------------------------------------------------- connection
    def drop(self, conn):
        if conn.closed and conn.uid is None:
            return
        conn.closed = True
        try:
            conn.writer.close()
        except Exception:
            pass
        if conn.uid and self.conns.get(conn.uid) is conn:
            self.leave_room(conn, quiet=True)
            del self.conns[conn.uid]
            self.push_friends_of(conn.uid)

    async def on_client(self, reader, writer):
        conn = Conn(reader, writer)
        try:
            sock = writer.get_extra_info("socket")
            if sock:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=45)
                if not line:
                    break
                if len(line) > 4096:
                    break
                try:
                    self.handle(conn, json.loads(line))
                except (ValueError, TypeError, KeyError):
                    continue
        except (asyncio.TimeoutError, ConnectionError, asyncio.IncompleteReadError):
            pass
        except Exception:
            pass
        finally:
            self.drop(conn)

    async def beacon_loop(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.setblocking(False)
        while True:
            msg = json.dumps(dict(g="tagrush", n=self.name, port=self.port, pl=len(self.conns),
                                  rooms=len(self.rooms))).encode()
            for addr in ("255.255.255.255", "<broadcast>"):
                try:
                    s.sendto(msg, (addr, BEACON_PORT))
                except Exception:
                    pass
            await asyncio.sleep(1.5)

    async def start(self):
        self._server = await asyncio.start_server(self.on_client, "0.0.0.0", self.port)
        if self.beacon:
            asyncio.ensure_future(self.beacon_loop())

    async def serve_forever(self):
        await self.start()
        async with self._server:
            await self._server.serve_forever()


class ServerThread:
    """Runs a Server in a background thread (used by the 'Host server' button in the app)."""

    def __init__(self, port=DEFAULT_PORT, name="Phone server", data_dir=None):
        self.server = Server(port=port, name=name, data_dir=data_dir)
        self.loop = None
        self.error = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.server.start())
        except Exception as e:  # port busy etc.
            self.error = str(e)
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()

    def start(self):
        self.thread.start()
        self.ready.wait(5)
        return self.error is None

    def stop(self):
        if self.loop and self.server._server:
            self.loop.call_soon_threadsafe(self.server._server.close)
            self.loop.call_soon_threadsafe(self.loop.stop)


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

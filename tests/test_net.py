import os, sys, time, tempfile, socket
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tagrush.server import ServerThread
from tagrush.client import NetClient, NetSession


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait(cl, pred, timeout=5):
    end = time.time() + timeout; seen = []
    buf = cl.__dict__.setdefault("_buf", [])
    while time.time() < end:
        buf.extend(cl.poll())
        while buf:
            m = buf.pop(0)
            seen.append(m)
            if pred(m):
                return m
        time.sleep(0.01)
    raise AssertionError("timeout waiting; saw types: %s" % [m.get("t") for m in seen][-8:])


def mk(port, uid, nick, char="flash"):
    c = NetClient()
    c.connect("127.0.0.1", port, dict(c="hello", uid=uid * 8, nick=nick, char=char))
    wait(c, lambda m: m["t"] == "welcome")
    return c


def test_all():
    d = tempfile.mkdtemp()
    port = free_port()
    st = ServerThread(port=port, name="test", data_dir=d)
    st.server.beacon = False
    assert st.start()
    a = mk(port, "a", "Alice"); b = mk(port, "b", "Bobby", "zap")

    # nick taken / invalid
    c = NetClient(); c.connect("127.0.0.1", port, dict(c="hello", uid="c" * 8, nick="alice"))
    assert wait(c, lambda m: m["t"] == "error")["msg"] == "Nick already taken"
    c = NetClient(); c.connect("127.0.0.1", port, dict(c="hello", uid="c" * 8, nick="x"))
    assert wait(c, lambda m: m["t"] == "error")["fatal"]

    # friends
    a.send(c="fadd", nick="Bobby")
    m = wait(b, lambda m: m["t"] == "friends" and m["req"]); assert m["req"] == ["Alice"]
    b.send(c="faccept", nick="Alice")
    m = wait(a, lambda m: m["t"] == "friends" and m["friends"]); assert m["friends"][0]["nick"] == "Bobby" and m["friends"][0]["online"]

    # room + invite
    a.send(c="create", name="Test room", public=True, bots=2, char="flash")
    r = wait(a, lambda m: m["t"] == "room"); code = r["code"]
    a.send(c="invite", nick="Bobby")
    inv = wait(b, lambda m: m["t"] == "invite"); assert inv["code"] == code
    b.send(c="rooms"); rooms = wait(b, lambda m: m["t"] == "rooms"); assert rooms["rooms"][0]["code"] == code
    b.send(c="join", code=code, char="zap")
    r = wait(a, lambda m: m["t"] == "room" and m["n"] == 2); assert {p["nick"] for p in r["players"]} == {"Alice", "Bobby"}
    # friends see room code
    m = wait(a, lambda m: m["t"] == "friends" and m["friends"][0]["room"] == code)

    # non-host cannot start
    b.send(c="start"); time.sleep(0.2)
    assert not [x for x in (b.__dict__.setdefault("_buf", []) + b.poll()) if x["t"] == "roster"]
    a.send(c="start")
    ro = wait(b, lambda m: m["t"] == "roster")
    assert len(ro["p"]) == 4, ro
    sa, sb = NetSession(a, "a" * 8), NetSession(b, "b" * 8)
    sa.roster = ro["p"]
    # play for ~6 s, moving both
    t0 = time.time(); got = 0; last = None
    while time.time() - t0 < 6:
        for cl, ss in ((a, sa), (b, sb)):
            for m in cl.__dict__.setdefault("_buf", []) + cl.poll():
                ss.handle(m)
            cl._buf = []
        sb.set_input(1, 0, False, False, False); sa.set_input(0, 1, True, False, False)
        time.sleep(0.02)
    assert sa.state and sa.state["ph"] in ("countdown", "play"), sa.state and sa.state["ph"]
    assert len(sa.state["p"]) == 4
    xs = [p for p in sb.state["p"] if p["id"] == "b" * 8][0]
    print("snap ok; phase", sb.state["ph"], "t", sb.state["t"], "ping", a.ping)
    # leaving: host transfer
    a.send(c="leave"); r = wait(b, lambda m: m["t"] == "room" and m["n"] == 1); assert r["host"] == "b" * 8
    # persistence
    st.server.save()
    assert os.path.exists(os.path.join(d, "accounts.json"))
    # offline friend shows offline
    a.close()
    m = wait(b, lambda m: m["t"] == "friends" and not m["friends"][0]["online"])
    b.close(); st.stop()


if __name__ == "__main__":
    test_all(); print("ok net")

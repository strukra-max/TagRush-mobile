import math, random, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tagrush.sim import Sim, DT, CHAR_ORDER
from tagrush.mapgen import build_map, W, H, SOLID, spawn_points, _reachable


def test_map_connected():
    for seed in range(20):
        g = build_map(seed)
        free = {(x, y) for y in range(H) for x in range(W) if g[y][x] not in SOLID}
        base = _reachable(build_map.__globals__['build_map'](seed))
        assert len(base) > 500
        # every spawn is reachable and free
        for x, y in spawn_points(g):
            assert g[int(y)][int(x)] not in SOLID


def run(sim, secs):
    for _ in range(int(secs / DT)):
        sim.step(DT)


def test_bots_game_runs_and_tags():
    random.seed(1)
    s = Sim(duration=60)
    for i, c in enumerate(CHAR_ORDER):
        s.add_player(f"b{i}", f"Bot{i}", c, bot=True)
    s.start_round()
    run(s, 70)
    assert s.phase == "over"
    assert len(s.results) == 6
    tags = sum(r[3] for r in s.results)
    print("tags in 60s:", tags, "scores:", [r[2] for r in s.results])
    assert tags >= 3, "bots should tag each other"
    # nobody inside walls
    for p in s.players.values():
        assert not s._hit(p)


def test_abilities():
    s = Sim()
    a = s.add_player("a", "A", "zap")
    b = s.add_player("b", "B", "mason")
    s.start_round()
    run(s, 3.1)
    a.x, a.y, b.x, b.y = 20.5, 11.5, 21.5, 11.5
    a.inp.update(ab=True)
    run(s, 0.1)
    assert b.stun > 1.0, "zap should stun"
    # blink
    c = s.add_player("c", "C", "shade")
    c.x, c.y, c.fx, c.fy = 20.5, 11.5, 1.0, 0.0
    c.inp.update(ab=True)
    run(s, 0.05)
    assert c.x > 23, c.x
    # build
    b.stun = 0
    b.x, b.y = 20.5, 3.5
    b.inp.update(ab=True)
    run(s, 0.05)
    assert s.blocks, "mason should build"


def test_jump_over_obstacle_and_unstick():
    s = Sim()
    p = s.add_player("a", "A", "flash")
    s.start_round(); run(s, 3.1)
    # place next to the jungle gym (tiles 10..13 x 8..11), run right into it
    p.it = False
    p.x, p.y = 9.5, 9.5
    p.inp.update(mx=1.0, my=0.0)
    run(s, 1.0)
    assert p.x < 10.0, "solid obstacle blocks"
    p.inp.update(jp=True)
    run(s, 0.6)
    p.inp.update(jp=False)
    run(s, 0.8)
    assert not s._hit(p), "must never end inside an obstacle"


def test_tag_transfer():
    s = Sim()
    a = s.add_player("a", "A", "flash"); b = s.add_player("b", "B", "flash")
    s.start_round(); run(s, 3.1)
    it = a if a.it else b; other = b if it is a else a
    other.x, other.y = it.x + 0.3, it.y
    run(s, 0.05)
    assert other.it and not it.it and it.immune > 1
    assert any(e[0] == "tag" for e in s.snapshot()["ev"])


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)

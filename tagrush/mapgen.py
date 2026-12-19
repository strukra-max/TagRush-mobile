"""Playground map generation (pure Python, no dependencies)."""
import random
from collections import deque

W, H = 40, 22
FLOOR, WALL, BUSH, BOOST, PUDDLE, WOOD, GYM, GRASS, RUBBER, DIRT, TIRE = range(11)
SOLID = {WALL, BUSH, WOOD, GYM, TIRE}
HOP = {BUSH, WOOD, GYM, TIRE}  # obstacles that can be jumped over


def _reachable(g, start=(20, 11)):
    seen = {start}
    dq = deque([start])
    while dq:
        x, y = dq.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen and g[ny][nx] not in SOLID:
                seen.add((nx, ny))
                dq.append((nx, ny))
    return seen


def build_map(seed=7):
    rnd = random.Random(seed)
    g = [[FLOOR] * W for _ in range(H)]

    def rect(x1, y1, x2, y2, t):
        for y in range(y1, y2 + 1):
            for x in range(x1, x2 + 1):
                g[y][x] = t

    # decor zones
    rect(1, 1, 4, 3, GRASS)
    rect(35, 17, 38, 20, GRASS)
    rect(1, 17, 5, 20, DIRT)
    rect(34, 9, 38, 13, DIRT)
    rect(27, 2, 34, 8, RUBBER)
    rect(27, 14, 34, 19, RUBBER)
    # border
    rect(0, 0, W - 1, 0, WALL)
    rect(0, H - 1, W - 1, H - 1, WALL)
    rect(0, 0, 0, H - 1, WALL)
    rect(W - 1, 0, W - 1, H - 1, WALL)
    # left courtyard (with openings on the sides and middle of left/right walls)
    rect(8, 5, 18, 5, WALL)
    rect(8, 5, 8, 9, WALL)
    rect(18, 5, 18, 9, WALL)
    rect(8, 15, 18, 15, WALL)
    rect(8, 12, 8, 15, WALL)
    rect(18, 12, 18, 15, WALL)
    rect(10, 8, 13, 11, GYM)
    rect(10, 16, 12, 16, TIRE)
    # centre L-shaped walls
    rect(21, 8, 24, 8, WALL)
    rect(24, 8, 24, 10, WALL)
    rect(21, 13, 24, 13, WALL)
    rect(24, 13, 24, 15, WALL)
    # playground bits
    rect(30, 16, 31, 17, WOOD)  # picnic table
    rect(31, 3, 32, 4, GYM)  # slide
    for (x, y) in ((7, 2), (8, 2), (2, 9), (2, 10), (3, 19), (4, 19), (25, 19)):
        g[y][x] = WOOD
    # boost pads and puddles
    for (x, y) in ((20, 2), (20, 19), (25, 11), (36, 11)):
        g[y][x] = BOOST
    for (x, y) in ((22, 3), (23, 3), (36, 12), (15, 18), (16, 18), (16, 17), (33, 11)):
        g[y][x] = PUDDLE
    # random bushes that never break connectivity
    base = _reachable(g)
    placed = 0
    tries = 0
    while placed < 16 and tries < 400:
        tries += 1
        x, y = rnd.randint(2, W - 3), rnd.randint(2, H - 3)
        if g[y][x] not in (FLOOR, GRASS) or (x, y) not in base or (x, y) == (20, 11):
            continue
        g[y][x] = BUSH
        r = _reachable(g)
        if len(r) < len(base) - 1 - placed:
            g[y][x] = FLOOR
            continue
        placed += 1
    return g


def spawn_points(g, n=16, seed=3):
    rnd = random.Random(seed)
    reach = [(x, y) for (x, y) in _reachable(g) if g[y][x] in (FLOOR, GRASS, RUBBER, DIRT)]
    reach.sort()
    pts = [rnd.choice(reach)]
    while len(pts) < n:
        best = max(reach, key=lambda c: min((c[0] - p[0]) ** 2 + (c[1] - p[1]) ** 2 for p in pts))
        pts.append(best)
    return [(x + 0.5, y + 0.5) for x, y in pts]

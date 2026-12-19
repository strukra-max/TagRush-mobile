"""Procedural pixel art. Pixel generation is pure Python; Kivy is only needed in the *_tex helpers."""
import math

from .mapgen import (W, H, FLOOR, WALL, BUSH, BOOST, PUDDLE, WOOD, GYM, GRASS, RUBBER, DIRT, TIRE)

T = 16  # tile size in source pixels
SW, SH = 16, 20  # sprite size
OUTLINE = (34, 26, 52, 255)


def rgb(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def shade(c, f):
    return (max(0, min(255, int(c[0] * f))), max(0, min(255, int(c[1] * f))), max(0, min(255, int(c[2] * f))), c[3])


class Img:
    def __init__(self, w, h, fill=(0, 0, 0, 0)):
        self.w, self.h = w, h
        self.d = [fill] * (w * h)

    def px(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.d[y * self.w + x] = c

    def get(self, x, y):
        return self.d[y * self.w + x]

    def rect(self, x1, y1, x2, y2, c):
        for y in range(y1, y2 + 1):
            for x in range(x1, x2 + 1):
                self.px(x, y, c)

    def blit(self, o, ox, oy):
        for y in range(o.h):
            for x in range(o.w):
                c = o.d[y * o.w + x]
                if c[3]:
                    self.px(ox + x, oy + y, c)

    def outline(self, col=OUTLINE):
        src = list(self.d)
        for y in range(self.h):
            for x in range(self.w):
                if src[y * self.w + x][3] == 0:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < self.w and 0 <= ny < self.h and src[ny * self.w + nx][3] > 200:
                            self.d[y * self.w + x] = col
                            break

    def flip_h(self):
        o = Img(self.w, self.h)
        for y in range(self.h):
            for x in range(self.w):
                o.d[y * self.w + x] = self.d[y * self.w + (self.w - 1 - x)]
        return o

    def bytes_bottom_up(self):
        """RGBA bytes, bottom row first (what Kivy's blit_buffer expects)."""
        out = bytearray()
        for y in range(self.h - 1, -1, -1):
            for x in range(self.w):
                out += bytes(self.d[y * self.w + x])
        return bytes(out)


# ------------------------------------------------------------------ sprites
PALETTES = {
    "flash": dict(skin="f2c4a0", hair="ffd23f", shirt="e8412c", shirt2="b02a1c", pants="2b3a67", shoes="ffffff", hat="band", acc="ffd23f"),
    "mason": dict(skin="e0a67a", hair="5a3a22", shirt="f4a21d", shirt2="c47a0c", pants="3d5a80", shoes="6b4a2f", hat="hardhat", acc="ffe14a"),
    "zap": dict(skin="f2c4a0", hair="9b5de5", shirt="3a86ff", shirt2="2458b8", pants="22223b", shoes="ffe14a", hat="spiky", acc="00e5ff"),
    "hopper": dict(skin="c98b5e", hair="2d6a4f", shirt="52b788", shirt2="2d8f5f", pants="f2e8cf", shoes="e8412c", hat="cap", acc="e8412c"),
    "guard": dict(skin="f2c4a0", hair="8d99ae", shirt="8d99ae", shirt2="5c677d", pants="2b2d42", shoes="1d1e2c", hat="helmet", acc="4cc9f0"),
    "shade": dict(skin="e8b896", hair="2b2d42", shirt="4a3b6b", shirt2="30244f", pants="1d1b2f", shoes="9b5de5", hat="hood", acc="c77dff"),
}


def _hat(im, p, view, hc, ac):
    kind = p["hat"]
    hair, dark = rgb(p["hair"]), shade(rgb(p["hair"]), 0.7)
    if view == "side":
        x0, x1, brim = 5, 11, (8, 13)
    else:
        x0, x1, brim = 4, 11, (3, 12)
    if kind == "cap":
        im.rect(x0, 1, x1, 3, hair)
        im.rect(x0 + 1, 0, x1 - 1, 0, hair)
        if view == "front":
            im.rect(brim[0], 4, brim[1], 4, dark)
        elif view == "side":
            im.rect(10, 4, 14, 4, dark)
        else:
            im.rect(x0, 4, x1, 5, hair)
    elif kind == "hardhat":
        c = rgb(p["acc"])
        im.rect(x0, 1, x1, 3, c)
        im.rect(x0 + 1, 0, x1 - 1, 0, c)
        im.rect(7, 0, 8, 3, shade(c, 1.15))
        if view != "back":
            im.rect(brim[0], 4, brim[1], 4, shade(c, 0.75))
    elif kind == "spiky":
        im.rect(x0, 2, x1, 3, hair)
        for sx in range(x0, x1 + 1, 2):
            im.rect(sx, 0, sx, 1, hair)
        im.rect(x0 + 1, 1, x1 - 1, 1, hair)
        if view == "back":
            im.rect(x0, 4, x1, 6, hair)
    elif kind == "helmet":
        c = rgb(p["hair"])
        im.rect(x0, 1, x1, 3, c)
        im.rect(x0 + 1, 0, x1 - 1, 0, c)
        im.rect(x0, 4, x1, 4, rgb(p["acc"]) if view != "back" else c)
        im.rect(7, 0, 8, 0, rgb(p["acc"]))
    elif kind == "hood":
        c = rgb(p["shirt"])
        im.rect(x0 - 1, 1, x1 + 1, 9, c)
        im.rect(x0, 0, x1, 0, c)
        if view == "front":
            im.rect(5, 4, 10, 8, rgb(p["skin"]))
            im.rect(5, 4, 10, 4, shade(rgb(p["skin"]), 0.65))
        elif view == "side":
            im.rect(8, 4, 11, 8, rgb(p["skin"]))
            im.rect(8, 4, 11, 4, shade(rgb(p["skin"]), 0.65))
    else:  # band: spiky-ish blond hair with a headband
        im.rect(x0, 1, x1, 3, hair)
        im.rect(x0 + 1, 0, x1 - 1, 0, hair)
        im.rect(x0, 4, x1, 4, rgb(p["shirt"]))
        if view == "back":
            im.rect(x0, 4, x1, 6, hair)
            im.rect(x0, 4, x1, 4, rgb(p["shirt"]))


def make_sprite(char, view="front", frame=0):
    """view: front|back|side(facing right). frame: 0 idle, 1/2 walking."""
    p = PALETTES[char]
    skin, shirt, shirt2 = rgb(p["skin"]), rgb(p["shirt"]), rgb(p["shirt2"])
    pants, shoes = rgb(p["pants"]), rgb(p["shoes"])
    im = Img(SW, SH)
    lift_l = 1 if frame == 1 else 0
    lift_r = 1 if frame == 2 else 0
    if view == "side":
        # legs
        im.rect(6, 14, 8, 17 - lift_l, pants)
        im.rect(5, 18 - lift_l, 8, 19 - lift_l, shoes)
        im.rect(8, 14, 10, 17 - lift_r, shade(pants, 0.85))
        im.rect(8, 18 - lift_r, 11, 19 - lift_r, shade(shoes, 0.85))
        # torso + arm
        im.rect(5, 9, 10, 13, shirt)
        im.rect(5, 12, 10, 13, shirt2)
        ax = 6 + (1 if frame == 1 else -1 if frame == 2 else 0)
        im.rect(ax, 9, ax + 1, 12, shade(shirt, 1.12))
        im.rect(ax, 13, ax + 1, 13, skin)
        # head
        im.rect(5, 3, 11, 8, skin)
        im.px(5, 3, (0, 0, 0, 0)); im.px(11, 3, (0, 0, 0, 0))
        im.rect(10, 5, 10, 6, (30, 30, 40, 255))
    else:
        im.rect(5, 14, 7, 17 - lift_l, pants)
        im.rect(4, 18 - lift_l, 7, 19 - lift_l, shoes)
        im.rect(8, 14, 10, 17 - lift_r, pants)
        im.rect(8, 18 - lift_r, 11, 19 - lift_r, shoes)
        im.rect(4, 9, 11, 13, shirt)
        im.rect(4, 12, 11, 13, shirt2)
        # emblem
        ac = rgb(p["acc"])
        if view == "front":
            im.rect(7, 10, 8, 11, ac)
        # arms swing
        la = 1 if frame == 1 else 0
        ra = 1 if frame == 2 else 0
        im.rect(3, 9 + la, 3, 12 + la, shade(shirt, 1.1))
        im.px(3, 13 + la, skin)
        im.rect(12, 9 + ra, 12, 12 + ra, shade(shirt, 1.1))
        im.px(12, 13 + ra, skin)
        # head
        im.rect(4, 3, 11, 8, skin)
        im.px(4, 3, (0, 0, 0, 0)); im.px(11, 3, (0, 0, 0, 0))
        if view == "front":
            im.rect(6, 5, 6, 6, (30, 30, 40, 255))
            im.rect(9, 5, 9, 6, (30, 30, 40, 255))
            im.px(7, 8, shade(skin, 0.8)); im.px(8, 8, shade(skin, 0.8))
    _hat(im, p, view, p["hat"], p["acc"])
    im.outline()
    return im


def sprite_set(char):
    """dict[(dir, frame)] -> Img ; dir in down/up/left/right."""
    out = {}
    for fr in range(3):
        f, b, s = make_sprite(char, "front", fr), make_sprite(char, "back", fr), make_sprite(char, "side", fr)
        out[("down", fr)], out[("up", fr)] = f, b
        out[("right", fr)], out[("left", fr)] = s, s.flip_h()
    return out


# -------------------------------------------------------------------- tiles
def _n(x, y, salt=0):
    v = (x * 73856093) ^ (y * 19349663) ^ (salt * 83492791)
    v = (v ^ (v >> 13)) * 1274126177 & 0xFFFFFFFF
    return (v >> 8) & 0xFF


def tile_floor(tx, ty):
    im = Img(T, T)
    base = (156, 156, 164, 255)
    for y in range(T):
        for x in range(T):
            c = shade(base, 0.95 + _n(tx * T + x, ty * T + y, 1) / 255 * 0.1)
            if x == 7 or y == 7 or x == 15 or y == 15:
                c = shade(base, 0.8)
            im.px(x, y, c)
    if _n(tx, ty, 5) < 40:  # crack
        x, y = 3 + _n(tx, ty, 6) % 8, 2 + _n(tx, ty, 7) % 5
        for i in range(6):
            im.px(x + i // 2, y + i, shade(base, 0.6))
    return im


def tile_grass(tx, ty):
    im = Img(T, T)
    for y in range(T):
        for x in range(T):
            n = _n(tx * T + x, ty * T + y, 2)
            c = (92, 160, 66, 255) if n < 150 else (104, 176, 74, 255) if n < 225 else (70, 135, 52, 255)
            im.px(x, y, c)
    return im


def tile_dirt(tx, ty):
    im = Img(T, T)
    for y in range(T):
        for x in range(T):
            n = _n(tx * T + x, ty * T + y, 3)
            c = (170, 132, 88, 255) if n < 170 else (150, 115, 76, 255) if n < 235 else (190, 152, 104, 255)
            im.px(x, y, c)
    return im


def tile_rubber(tx, ty):
    im = Img(T, T)
    cols = [(52, 62, 84, 255), (74, 52, 78, 255), (46, 84, 92, 255), (84, 52, 58, 255)]
    base = cols[(tx * 7 + ty * 3) % 4] if (tx + ty) % 2 == 0 else (60, 68, 90, 255)
    for y in range(T):
        for x in range(T):
            n = _n(tx * T + x, ty * T + y, 4)
            im.px(x, y, shade(base, 0.92 + n / 255 * 0.14))
    return im


def tile_wall(tx, ty):
    im = Img(T, T)
    top, brick, mortar = (200, 120, 92, 255), (166, 84, 62, 255), (112, 70, 62, 255)
    im.rect(0, 0, T - 1, 4, top)
    im.rect(0, 4, T - 1, 4, shade(top, 0.8))
    for y in range(5, T):
        row = (y - 5) // 4
        for x in range(T):
            off = 4 if row % 2 else 0
            edge = (y - 5) % 4 == 3 or (x + off) % 8 == 7
            n = _n(tx * T + x, ty * T + y, 8)
            c = mortar if edge else shade(brick, 0.92 + n / 255 * 0.16)
            im.px(x, y, c)
    return im


def tile_bush(tx, ty, under):
    im = under(tx, ty)
    cx, cy = 8, 8
    for y in range(T):
        for x in range(T):
            d = math.hypot((x - cx) / 7.6, (y - cy - 0.5) / 6.6)
            if d < 1.0:
                n = _n(tx * T + x, ty * T + y, 9)
                c = (58, 138, 58, 255) if (x + y) % 5 else (70, 156, 66, 255)
                if y < cy - 1 and x < cx + 2:
                    c = (92, 186, 84, 255)
                if d > 0.82:
                    c = (34, 96, 46, 255)
                if n > 245:
                    c = (232, 90, 120, 255)  # tiny flower
                im.px(x, y, c)
    return im


def tile_wood(tx, ty, under):
    im = under(tx, ty)
    for y in range(2, 14):
        for x in range(1, 15):
            c = (176, 120, 66, 255) if (y % 4) else (122, 80, 44, 255)
            im.px(x, y, c if y > 2 else (206, 150, 90, 255))
    im.rect(1, 13, 14, 14, (96, 60, 36, 255))
    return im


def tile_gym(tx, ty, under):
    im = under(tx, ty)
    for y in range(T):
        for x in range(T):
            if x in (1, 2) or x in (13, 14) or y in (1, 2) or y in (13, 14):
                im.px(x, y, (46, 120, 200, 255) if (x in (1, 2, 13, 14)) else (230, 190, 50, 255))
            elif x in (7, 8) or y in (7, 8):
                im.px(x, y, (230, 190, 50, 255) if x in (7, 8) else (46, 120, 200, 255))
    return im


def tile_tire(tx, ty, under):
    im = under(tx, ty)
    for y in range(T):
        for x in range(T):
            d = math.hypot(x - 7.5, y - 7.5)
            if d < 7.5:
                im.px(x, y, (32, 32, 38, 255) if d > 3.2 else (110, 110, 118, 255))
                if d > 6.0:
                    im.px(x, y, (60, 60, 70, 255))
    return im


def tile_boost(tx, ty):
    im = tile_floor(tx, ty)
    gold, dark = (255, 205, 50, 255), (200, 140, 20, 255)
    for ox in (3, 8):  # two chevrons ">>"
        for i in range(4):
            for t in (0, 1):
                im.px(ox + i, 4 + i + 0 * t, gold)
                im.px(ox + i + 1, 4 + i, dark)
                im.px(ox + i, 11 - i, gold)
                im.px(ox + i + 1, 11 - i, dark)
    return im


def tile_puddle(tx, ty):
    im = tile_floor(tx, ty)
    for y in range(T):
        for x in range(T):
            d = math.hypot((x - 8) / 7.2, (y - 8) / 4.8)
            if d < 1.0:
                im.px(x, y, (96, 156, 214, 255) if d > 0.75 else (126, 186, 236, 255))
    im.px(5, 6, (230, 245, 255, 255)); im.px(6, 6, (230, 245, 255, 255))
    return im


def build_map_image(grid):
    """Whole static map as one Img (W*T x H*T)."""
    im = Img(W * T, H * T)
    base = {FLOOR: tile_floor, GRASS: tile_grass, DIRT: tile_dirt, RUBBER: tile_rubber,
            WALL: tile_wall, BOOST: tile_boost, PUDDLE: tile_puddle}
    for ty in range(H):
        for tx in range(W):
            t = grid[ty][tx]
            # what is under obstacles: use neighbour decor if any
            under = tile_floor
            if t in (BUSH, WOOD, GYM, TIRE):
                for nx, ny in ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1)):
                    if 0 <= nx < W and 0 <= ny < H:
                        nt = grid[ny][nx]
                        if nt in (GRASS, DIRT, RUBBER):
                            under = base[nt]
                            break
            if t == BUSH:
                tile = tile_bush(tx, ty, under)
            elif t == WOOD:
                tile = tile_wood(tx, ty, under)
            elif t == GYM:
                tile = tile_gym(tx, ty, under)
            elif t == TIRE:
                tile = tile_tire(tx, ty, under)
            else:
                tile = base[t](tx, ty)
            im.blit(tile, tx * T, ty * T)
    # wall shadows on the floor below walls
    for ty in range(1, H):
        for tx in range(W):
            if grid[ty - 1][tx] == WALL and grid[ty][tx] != WALL:
                for y in range(ty * T, ty * T + 4):
                    for x in range(tx * T, tx * T + T):
                        c = im.get(x, y)
                        im.px(x, y, shade(c, 0.72 + (y - ty * T) * 0.06))
    # chalk drawings
    chalk = (236, 236, 244, 255)
    for i in range(3):  # hopscotch at (2..3, 11..14) tiles area
        for row in range(4):
            x0, y0 = 3 * T + (8 if row == 2 else 0), (11 + row) * T + 2
            if grid[11 + row][3] == FLOOR and grid[11 + row][4] == FLOOR:
                im.rect(x0, y0, x0 + 11, y0, chalk)
                im.rect(x0, y0, x0, y0 + 11, chalk)
                im.rect(x0 + 11, y0, x0 + 11, y0 + 11, chalk)
    cx, cy = 22 * T, 16 * T
    for a in range(0, 360, 6):  # chalk circle
        px, py = cx + int(math.cos(math.radians(a)) * 20), cy + int(math.sin(math.radians(a)) * 20)
        if 0 <= px < im.w and 0 <= py < im.h and im.get(px, py)[0] > 120:
            im.px(px, py, chalk)
    return im


# -------------------------------------------------------------- Kivy helpers
def to_texture(im):
    from kivy.graphics.texture import Texture
    tex = Texture.create(size=(im.w, im.h), colorfmt="rgba")
    tex.blit_buffer(im.bytes_bottom_up(), colorfmt="rgba", bufferfmt="ubyte")
    tex.min_filter = "nearest"
    tex.mag_filter = "nearest"
    return tex


def save_png(im, path):
    """Minimal PNG writer so the (slow to generate) map can be cached on disk."""
    import struct
    import zlib
    raw = bytearray()
    for y in range(im.h):
        raw.append(0)
        for c in im.d[y * im.w:(y + 1) * im.w]:
            raw.extend(c)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", im.w, im.h, 8, 6, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(png)
    import os
    os.replace(tmp, path)


class Atlas:
    """All textures the game needs, created once after the Kivy window exists."""

    def __init__(self, grid, map_tex=None):
        self.map = map_tex if map_tex is not None else to_texture(build_map_image(grid))
        self.sprites = {}
        for ch in PALETTES:
            self.sprites[ch] = {k: to_texture(v) for k, v in sprite_set(ch).items()}
        self.shadow = to_texture(_shadow_img())

    def sprite(self, char, d, frame):
        return self.sprites[char][(d, frame)]


def _shadow_img():
    im = Img(16, 8)
    for y in range(8):
        for x in range(16):
            d = math.hypot((x - 7.5) / 7.5, (y - 3.5) / 3.5)
            if d < 1:
                im.px(x, y, (0, 0, 0, 90 if d < 0.7 else 50))
    return im

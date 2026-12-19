"""Synthesised sound effects + music. WAV files are generated once into the app's data dir."""
import array
import math
import os
import random
import struct
import wave

RATE = 22050
VERSION = "v2"


def _save(path, samples, rate=RATE):
    pcm = array.array("h", (max(-32767, min(32767, int(s * 32767))) for s in samples))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def _env(i, n, a=0.01, r=0.3):
    t = i / n
    if t < a:
        return t / a
    return max(0.0, 1.0 - (t - a) / (1 - a)) ** (1 + r)


def tone(freq, dur, kind="square", vol=0.4, slide=0.0, rate=RATE, vib=0.0):
    n = int(dur * rate)
    out = []
    ph = 0.0
    for i in range(n):
        f = freq + slide * i / n + (math.sin(i / rate * 40) * vib if vib else 0)
        ph += f / rate
        fr = ph % 1.0
        if kind == "square":
            v = 1.0 if fr < 0.5 else -1.0
        elif kind == "saw":
            v = 2 * fr - 1
        elif kind == "tri":
            v = 4 * abs(fr - 0.5) - 1
        elif kind == "noise":
            v = random.uniform(-1, 1)
        else:
            v = math.sin(ph * math.tau)
        out.append(v * vol * _env(i, n))
    return out


def seq(*parts):
    out = []
    for p in parts:
        out += p
    return out


def mix(*tracks):
    n = max(len(t) for t in tracks)
    out = [0.0] * n
    for t in tracks:
        for i, v in enumerate(t):
            out[i] += v
    return out


def _music(rate=11025):
    """16 bar chiptune loop: bass + arpeggio + lead."""
    bpm = 132
    step = 60.0 / bpm / 2  # eighth note
    # chord roots (Hz) Am F C G
    prog = [(220.0, 'min'), (174.6, 'maj'), (261.6, 'maj'), (196.0, 'maj')]
    lead_notes = [0, 2, 4, 2, 7, 4, 2, 4, 0, 4, 7, 9, 7, 4, 2, 0]
    out = []
    for bar in range(8):
        root, kind = prog[bar % 4]
        for s in range(8):
            ratio = lambda semis: 2 ** (semis / 12)
            arp = [0, 4 if kind == 'maj' else 3, 7, 12][s % 4]
            bass = tone(root / 2, step, "tri", 0.30, rate=rate)
            a = tone(root * ratio(arp), step, "square", 0.07, rate=rate)
            ln = lead_notes[(bar % 2) * 8 + s]
            lead = tone(root * 2 * ratio(ln), step * (0.9 if s % 2 == 0 else 0.5), "square", 0.06, rate=rate)
            lead += [0.0] * (len(a) - len(lead))
            hat = tone(1, step, "noise", 0.04 if s % 2 else 0.07, rate=rate)
            for i in range(len(hat)):
                hat[i] *= max(0.0, 1 - i / (len(hat) * (0.35 if s % 2 else 0.6)))
            out += mix(bass, a, lead, hat)
    return out


def generate(folder):
    os.makedirs(folder, exist_ok=True)
    random.seed(5)
    snd = {
        "click": tone(880, 0.06, "square", 0.25),
        "back": tone(440, 0.07, "square", 0.25, slide=-120),
        "beep": tone(660, 0.14, "square", 0.3),
        "go": seq(tone(880, 0.1, "square", 0.3), tone(1320, 0.28, "square", 0.3)),
        "tag": mix(tone(220, 0.35, "saw", 0.4, slide=-160), tone(1, 0.25, "noise", 0.25)),
        "tagged": mix(seq(tone(520, 0.08, "square", 0.3), tone(390, 0.08, "square", 0.3), tone(260, 0.2, "square", 0.3)), tone(1, 0.3, "noise", 0.12)),
        "jump": tone(330, 0.22, "square", 0.28, slide=420),
        "stun": mix(tone(1200, 0.5, "saw", 0.22, slide=-900, vib=60), tone(1, 0.5, "noise", 0.2)),
        "turbo": mix(tone(200, 0.5, "saw", 0.25, slide=900), tone(1, 0.4, "noise", 0.12)),
        "wall": mix(tone(110, 0.3, "square", 0.3, slide=-40), tone(1, 0.18, "noise", 0.3)),
        "shield": seq(tone(660, 0.09, "sine", 0.4), tone(880, 0.09, "sine", 0.4), tone(1320, 0.25, "sine", 0.4)),
        "blink": tone(1500, 0.22, "sine", 0.35, slide=-1200),
        "leap": tone(260, 0.35, "square", 0.25, slide=560),
        "boost": mix(tone(400, 0.3, "saw", 0.2, slide=700), tone(1, 0.25, "noise", 0.1)),
        "win": seq(*(tone(f, 0.13, "square", 0.3) for f in (523, 659, 784, 1047)), tone(1047, 0.4, "square", 0.3)),
        "lose": seq(tone(392, 0.2, "square", 0.3), tone(330, 0.2, "square", 0.3), tone(262, 0.45, "square", 0.3)),
        "invite": seq(tone(784, 0.1, "sine", 0.4), tone(1047, 0.2, "sine", 0.4)),
    }
    for name, s in snd.items():
        _save(os.path.join(folder, "%s_%s.wav" % (name, VERSION)), s)
    _save(os.path.join(folder, "music_%s.wav" % VERSION), _music(), rate=11025)
    return True


class Audio:
    """Thin wrapper over kivy SoundLoader. Silently does nothing if audio is unavailable."""

    NAMES = ["click", "back", "beep", "go", "tag", "tagged", "jump", "stun", "turbo", "wall", "shield",
             "blink", "leap", "boost", "win", "lose", "invite"]

    def __init__(self, folder):
        self.folder = folder
        self.sounds = {}
        self.music = None
        self.enabled = True
        self.music_on = True
        self.ready = False

    def prepare(self):
        """Call from a worker thread: synthesises files if needed."""
        try:
            if not os.path.exists(os.path.join(self.folder, "music_%s.wav" % VERSION)):
                generate(self.folder)
        except Exception:
            pass

    def load(self):
        """Call from the main thread after prepare()."""
        try:
            from kivy.core.audio import SoundLoader
            for n in self.NAMES:
                s = SoundLoader.load(os.path.join(self.folder, "%s_%s.wav" % (n, VERSION)))
                if s:
                    self.sounds[n] = s
            self.music = SoundLoader.load(os.path.join(self.folder, "music_%s.wav" % VERSION))
            if self.music:
                self.music.loop = True
                self.music.volume = 0.35
            self.ready = True
            self.apply_music()
        except Exception:
            self.ready = False

    def play(self, name, vol=1.0):
        if not self.enabled:
            return
        s = self.sounds.get(name)
        if s:
            try:
                s.stop()
                s.volume = vol
                s.play()
            except Exception:
                pass

    def apply_music(self):
        if not self.music:
            return
        try:
            if self.music_on and self.enabled:
                if self.music.state != "play":
                    self.music.play()
            else:
                self.music.stop()
        except Exception:
            pass

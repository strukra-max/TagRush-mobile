"""Headless UI smoke test (needs xvfb + software GL). Takes screenshots of every screen and plays a local round."""
import os, sys, time, glob
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["KIVY_NO_ARGS"] = "1"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(OUT, exist_ok=True)
from kivy.config import Config
Config.set("graphics", "width", "1280"); Config.set("graphics", "height", "720")
Config.set("graphics", "maxfps", "60")
from kivy.clock import Clock
from kivy.core.window import Window
from tagrush.ui import TagRushApp
from tagrush.client import LocalSession

app = TagRushApp()
log = []


def shot(name):
    Window.screenshot(name=os.path.join(OUT, name + ".png"))


def step(fn, delay):
    Clock.schedule_once(lambda dt: fn(), delay)


def seq(actions):
    t = 0
    for fn, d in actions:
        t += d
        step(fn, t)


def go(n):
    return lambda: app.goto(n)


def start_game():
    app.profile["char"] = "flash"
    app.start_session(LocalSession("Tester", "flash", 4, duration=12.0))


def press(keys):
    app.sm.get_screen("game").view.keys = set(keys)


def finish():
    gv = app.sm.get_screen("game").view
    log.append(("phase", app.session.state["ph"], "players", len(app.session.state["p"])))
    print("SMOKE RESULT", log)
    app.stop()


def on_ready():
    assert app.atlas is not None, "atlas not loaded"
    seq([
        (lambda: shot("01_menu"), 0.6),
        (go("play"), 0.3), (lambda: shot("02_play"), 0.5),
        (go("profile"), 0.3), (lambda: shot("03_profile"), 0.5),
        (go("settings"), 0.3), (lambda: shot("04_settings"), 0.5),
        (go("lan"), 0.3), (lambda: shot("05_lan"), 0.6),
        (go("rooms"), 0.3), (lambda: shot("06_rooms"), 0.5),
        (go("friends"), 0.3), (lambda: shot("07_friends"), 0.5),
        (start_game, 0.3),
        (lambda: shot("08_countdown"), 1.0),
        (lambda: press({100}), 2.6),      # hold D after countdown
        (lambda: shot("09_play"), 1.5),
        (lambda: press({100, 32}), 0.1),   # jump
        (lambda: shot("10_jump"), 0.25),
        (lambda: press({101}), 0.3),       # ability
        (lambda: shot("11_ability"), 0.2),
        (lambda: press({97, 304}), 1.5),   # sprint left
        (lambda: shot("12_play2"), 0.5),
        (lambda: press(set()), 9.0),
        (lambda: shot("13_results"), 1.0),
        (finish, 0.3),
    ])


def poll(dt):
    if app.atlas is not None and app.sm.current == "menu":
        Clock.unschedule(poll)
        on_ready()


class Wrap(TagRushApp):
    def on_start(self):
        Clock.schedule_interval(poll, 0.2)

app = Wrap()
app.run()

import os
os.environ.setdefault("KIVY_NO_ARGS", "1")
from kivy.config import Config
Config.set("kivy", "exit_on_escape", "0")
Config.set("input", "mouse", "mouse,multitouch_on_demand")

from tagrush.ui import TagRushApp

if __name__ == "__main__":
    TagRushApp().run()

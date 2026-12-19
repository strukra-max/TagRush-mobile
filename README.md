# Tag Rush (Python + Kivy, Android phones & tablets)

2D online/offline tag game. 6 characters with unique specials, bots, LAN, online rooms, friends & invites.

## Get the APK (no installs on your PC)
1. Create a free GitHub account, make a new repository, upload ALL files of this folder (keep `.github/workflows`).
2. Open the **Actions** tab -> "Build Android APK" runs automatically (first build ~20-30 min).
3. Download the `TagRush-apk` artifact, unzip, copy the `.apk` to your phone, install (allow unknown sources).

## Play modes
- **VS BOTS** - offline.
- **LAN GAME / HOST SERVER** - one device taps HOST SERVER, others on the same Wi-Fi open LAN GAME.
- **ONLINE** - run `python run_server.py` on any VPS/PC with port 47776 open (TCP). Put its address into
  Settings (or edit `DEFAULT_SERVER` in `tagrush/client.py`). Friends and public rooms live on that server.

## Controls
Touch: left stick, DASH (hold), JUMP, special. Keyboard: WASD/arrows, Shift, Space, E.

## Tests
`python tests/test_sim.py && python tests/test_net.py`

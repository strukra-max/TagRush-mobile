[app]
title = Tag Rush
package.name = tagrush
package.domain = org.tagrush
source.dir = .
source.include_exts = py
source.exclude_dirs = tests,.github,data,bin,.buildozer
version = 1.0.0
requirements = python3,kivy==2.3.0
orientation = landscape
fullscreen = 1

android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,CHANGE_WIFI_MULTICAST_STATE,VIBRATE
android.api = 33
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1

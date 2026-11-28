[app]
title = Scrap Scope
package.name = scrapscope
package.domain = com.scrapscope
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json
version = 1.0.0
requirements = python3,kivy==2.3.1,pyjnius,charset-normalizer==2.1.1
icon.filename = %(source.dir)s/assets/crosshair.png
orientation = portrait,landscape
fullscreen = 0

android.permissions = INTERNET,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a
android.allow_backup = True
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1

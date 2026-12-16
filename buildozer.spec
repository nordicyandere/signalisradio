[app]
title = Signalis Radio
package.name = signalisradio
package.domain = org.lstr512
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,xml
version = 0.1
icon.filename = %(source.dir)s/icon.png
requirements = python3,kivy==2.3.0,pyjnius,pykakasi
orientation = landscape
fullscreen = 1
android.permissions = INTERNET,RECORD_AUDIO,WAKE_LOCK
android.api = 33
android.minapi = 24
android.ndk = 25b
p4a.branch = release-2024.01.21
android.accept_sdk_license = True
android.archs = arm64-v8a
android.allow_backup = True
android.manifest.application_arguments = android:usesCleartextTraffic="true"
android.add_resources = network_security_config.xml:xml/network_security_config.xml
android.manifest.application_arguments = android:networkSecurityConfig="@xml/network_security_config" android:usesCleartextTraffic="true"



[buildozer]
log_level = 2
warn_on_root = 1

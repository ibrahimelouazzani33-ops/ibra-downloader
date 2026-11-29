[app]
title = IBRA- DOWNLOADER
package.name = ibradownloader
package.domain = org.ibra.downloader

source.dir = .
source.include_exts = py,png,jpg,jpeg,webp,mp4,webm,kv,atlas,html,css,js

version = 1.0.0

requirements = python3,kivy,flask,yt-dlp,certifi,urllib3,charset-normalizer,idna,requests,websockets,pyjnius,android

p4a.branch = release-2024.01.21

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1

import os
import socket
import sys
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import app as flask_app_module


def is_port_open(host="127.0.0.1", port=5000):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def start_server():
    flask_app_module.app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)


def request_android_permissions():
    try:
        from android.permissions import Permission, request_permissions
        request_permissions([
            Permission.INTERNET,
            Permission.READ_EXTERNAL_STORAGE,
            Permission.WRITE_EXTERNAL_STORAGE,
        ])
    except Exception:
        pass


def main():
    if not is_port_open("127.0.0.1", 5000):
        t = threading.Thread(target=start_server, daemon=True)
        t.start()
        for _ in range(40):
            if is_port_open("127.0.0.1", 5000):
                break
            time.sleep(0.2)

    try:
        from android.runnable import run_on_ui_thread
        from jnius import autoclass

        request_android_permissions()

        WebView = autoclass("android.webkit.WebView")
        WebViewClient = autoclass("android.webkit.WebViewClient")
        WebSettings = autoclass("android.webkit.WebSettings")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")

        @run_on_ui_thread
        def launch_webview():
            activity = PythonActivity.mActivity
            wv = WebView(activity)
            settings = wv.getSettings()
            settings.setJavaScriptEnabled(True)
            settings.setDomStorageEnabled(True)
            settings.setAllowFileAccess(True)
            settings.setMediaPlaybackRequiresUserGesture(False)
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW)
            wv.setWebViewClient(WebViewClient())
            wv.loadUrl("http://127.0.0.1:5000")
            activity.setContentView(wv)

        launch_webview()
        while True:
            time.sleep(1)

    except Exception:
        import webbrowser
        webbrowser.open("http://127.0.0.1:5000")
        while True:
            time.sleep(1)


if __name__ == "__main__":
    main()

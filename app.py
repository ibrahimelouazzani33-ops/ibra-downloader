import os
import re
import threading
import uuid
from flask import Flask, render_template, request, jsonify, send_from_directory
import yt_dlp

app = Flask(__name__)

# مسار الحفظ المباشر في الاستوديو على الأندرويد
DOWNLOAD_DIR = "/sdcard/Download/SnapVideos"
if not os.path.exists("/sdcard/Download"):
    DOWNLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

jobs = {}
jobs_lock = threading.Lock()
MAX_BATCH = 5
sem = threading.Semaphore(MAX_BATCH)

# إعدادات قوية لتخطي قيود المواقع و User-Agent حديث
BASE_YDL_OPTS = {
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "geo_bypass": True,
    "nocheckcertificate": True,
    "retries": 10,
    "fragment_retries": 10,
    "file_access_retries": 5,
    "socket_timeout": 20,
    "http_chunk_size": 1048576 * 4,
    "concurrent_fragment_downloads": 4,
    "http_headers": {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Mobile Safari/537.36"
        ),
        "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
    },
    "extractor_args": {
        "youtube": {
            "player_client": ["android", "web", "ios"],
        },
        "tiktok": {
            "api_hostname": "api22-normal-c-useast2a.tiktokv.com",
        },
    },
}


def format_duration(seconds):
    if not seconds:
        return "غير معروف"
    try:
        seconds = int(seconds)
    except (ValueError, TypeError):
        return "غير معروف"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def format_bytes(size):
    if not size:
        return "0 MB"
    try:
        size = float(size)
    except (ValueError, TypeError):
        return "0 MB"
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def clean_ansi(text):
    if not text:
        return ""
    return re.sub(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])", "", str(text)).strip()


def run_download(job_id, url, mode):
    with sem:
        def progress_hook(d):
            if d["status"] == "downloading":
                downloaded = d.get("downloaded_bytes", 0)
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                speed = d.get("speed") or 0
                eta = d.get("eta")

                if total > 0:
                    pct_val = round((downloaded / total) * 100, 1)
                else:
                    pct_str = clean_ansi(d.get("_percent_str", "0%")).replace("%", "")
                    try:
                        pct_val = float(pct_str)
                    except ValueError:
                        pct_val = 0.0

                speed_str = f"{format_bytes(speed)}/s" if speed else clean_ansi(d.get("_speed_str", "--"))
                size_str = f"{format_bytes(downloaded)} / {format_bytes(total)}" if total else format_bytes(downloaded)
                eta_str = format_duration(eta) if eta is not None else clean_ansi(d.get("_eta_str", "--"))

                with jobs_lock:
                    if job_id in jobs:
                        jobs[job_id].update({
                            "status": "downloading",
                            "progress": pct_val,
                            "speed": speed_str,
                            "size": size_str,
                            "eta": eta_str,
                            "message": "جاري التحميل بأقصى سرعة..."
                        })

            elif d["status"] == "finished":
                with jobs_lock:
                    if job_id in jobs:
                        jobs[job_id].update({
                            "status": "processing",
                            "progress": 99.0,
                            "speed": "مكتمل",
                            "eta": "00:00",
                            "message": "جاري المعالجة والدمج النهائي..."
                        })

        out_template = os.path.join(DOWNLOAD_DIR, "%(title).90s [%(id)s].%(ext)s")

        if mode == "mp3":
            ydl_opts = {
                **BASE_YDL_OPTS,
                "format": "bestaudio/best",
                "outtmpl": out_template,
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192"
                }],
                "progress_hooks": [progress_hook],
            }
        elif mode.startswith("h_"):
            try:
                target_h = int(mode.split("_", 1)[1])
            except ValueError:
                target_h = 1080
            ydl_opts = {
                **BASE_YDL_OPTS,
                "format": f"bv*[height<={target_h}]+ba/b[height<={target_h}]/bv*+ba/b",
                "merge_output_format": "mp4",
                "outtmpl": out_template,
                "progress_hooks": [progress_hook],
            }
        else:
            height_map = {
                "best": "bv*+ba/b",
                "2160": "bv*[height<=2160]+ba/b[height<=2160]/bv*+ba/b",
                "1440": "bv*[height<=1440]+ba/b[height<=1440]/bv*+ba/b",
                "1080": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
                "720": "bv*[height<=720]+ba/b[height<=720]/b[height<=720]/b",
                "480": "bv*[height<=480]+ba/b[height<=480]/b[height<=480]/b",
            }
            ydl_opts = {
                **BASE_YDL_OPTS,
                "format": height_map.get(mode, "bv*+ba/b"),
                "merge_output_format": "mp4",
                "outtmpl": out_template,
                "progress_hooks": [progress_hook],
            }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                filename = ydl.prepare_filename(info)
                base, _ = os.path.splitext(filename)
                if mode == "mp3":
                    final_path = base + ".mp3"
                else:
                    final_path = base + ".mp4" if os.path.exists(base + ".mp4") else filename

                final_size = format_bytes(os.path.getsize(final_path)) if os.path.exists(final_path) else "--"
                with jobs_lock:
                    jobs[job_id].update({
                        "status": "done",
                        "progress": 100.0,
                        "speed": "--",
                        "eta": "00:00",
                        "size": final_size,
                        "message": "تم الحفظ في الاستوديو (SnapVideos)!",
                        "filename": os.path.basename(final_path),
                        "title": info.get("title", os.path.basename(final_path))
                    })
        except Exception as e:
            with jobs_lock:
                jobs[job_id].update({
                    "status": "error",
                    "message": f"تعذر التحميل: {str(e)[:95]}"
                })


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/bg")
def serve_bg():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    for n in ("bg.jpg", "bg.png", "bg.webp", "bg.jpeg"):
        fp = os.path.join(d, n)
        if os.path.exists(fp):
            return send_from_directory(d, n)
    return ("", 404)


@app.route("/bg-video")
def serve_bg_vid():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    for n in ("bg.mp4", "bg.webm"):
        fp = os.path.join(d, n)
        if os.path.exists(fp):
            return send_from_directory(d, n)
    return ("", 404)


@app.route("/info", methods=["POST"])
def get_info():
    url = (request.get_json(force=True).get("url") or "").strip()
    if not url:
        return jsonify({"error": "الرجاء إدخال رابط صحيح أولاً."}), 400
    try:
        with yt_dlp.YoutubeDL(BASE_YDL_OPTS) as ydl:
            info = ydl.extract_info(url, download=False)
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            filesize = info.get("filesize") or info.get("filesize_approx")
            formats = info.get("formats") or []
            available_heights = sorted({
                f.get("height")
                for f in formats
                if isinstance(f.get("height"), int) and f.get("height") >= 144
            }, reverse=True)

            qualities = [{"value": "best", "label": "👑 أعلى جودة متوفرة تلقائياً (حتى 4K MP4)"}]
            for h in available_heights:
                if h >= 2160:
                    q_label = f"🔥 فائقة الدقة 4K ({h}p MP4)"
                elif h >= 1440:
                    q_label = f"💎 عالية جداً 2K ({h}p MP4)"
                elif h >= 1080:
                    q_label = f"🎬 دقة كاملة Full HD ({h}p MP4)"
                elif h >= 720:
                    q_label = f"📺 دقة عالية HD ({h}p MP4)"
                else:
                    q_label = f"📱 جودة ({h}p MP4)"
                qualities.append({"value": f"h_{h}", "label": q_label})
            qualities.append({"value": "mp3", "label": "🎵 صوت فقط (MP3 192kbps)"})

            return jsonify({
                "title": info.get("title", "بدون عنوان"),
                "thumbnail": info.get("thumbnail", ""),
                "duration": format_duration(info.get("duration")),
                "uploader": info.get("uploader", "غير معروف"),
                "platform": info.get("extractor_key", "ويب"),
                "filesize": format_bytes(filesize) if filesize else "تلقائي",
                "qualities": qualities
            })
    except Exception:
        return jsonify({"error": "تعذر جلب تفاصيل الرابط. تأكد أن المنشور عام وليس خاصاً."}), 400


@app.route("/start", methods=["POST"])
def start_download():
    data = request.get_json(force=True) or {}
    raw_urls = data.get("urls")
    if isinstance(raw_urls, list):
        urls = [str(u).strip() for u in raw_urls if str(u).strip()]
    else:
        single_url = (data.get("url") or "").strip()
        urls = [u.strip() for u in single_url.splitlines() if u.strip()] if single_url else []

    mode = data.get("mode") or "1080"
    if not urls:
        return jsonify({"error": "الرجاء إدخال رابط صحيح واحد على الأقل."}), 400
    if len(urls) > MAX_BATCH:
        return jsonify({"error": f"الحد الأقصى للتحميل دفعة واحدة هو {MAX_BATCH} فيديوهات."}), 400

    created_jobs = []
    for idx, u in enumerate(urls, start=1):
        job_id = str(uuid.uuid4())
        with jobs_lock:
            jobs[job_id] = {
                "id": job_id,
                "title": f"فيديو #{idx}",
                "status": "starting",
                "progress": 0.0,
                "speed": "0 KB/s",
                "size": "جاري الحساب...",
                "eta": "--:--",
                "message": "في طابور التحميل السريع...",
                "filename": None
            }
        threading.Thread(target=run_download, args=(job_id, u, mode), daemon=True).start()
        created_jobs.append(job_id)

    return jsonify({"job_id": created_jobs[0], "job_ids": created_jobs})


@app.route("/status/<job_id>")
def check_status(job_id):
    with jobs_lock:
        return jsonify(dict(jobs.get(job_id, {"status": "error", "message": "المهمة غير موجودة"})))


@app.route("/history")
def get_history():
    try:
        files = []
        for f in os.listdir(DOWNLOAD_DIR):
            fp = os.path.join(DOWNLOAD_DIR, f)
            if os.path.isfile(fp) and not f.endswith((".part", ".ytdl", ".temp")):
                files.append({
                    "name": f,
                    "size": format_bytes(os.path.getsize(fp)),
                    "mtime": os.path.getmtime(fp)
                })
        files.sort(key=lambda x: x["mtime"], reverse=True)
        return jsonify(files[:15])
    except Exception:
        return jsonify([])


@app.route("/file/<path:filename>")
def download_file(filename):
    return send_from_directory(DOWNLOAD_DIR, os.path.basename(filename), as_attachment=True)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)

import yt_dlp
from yt_dlp.utils import download_range_func
from pytubefix import YouTube
from faster_whisper import WhisperModel
from google import genai
import cv2
import subprocess, os, glob, json, re, urllib.request

def load_whisper_model():
    return WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)

def bersihkan_file_lama():
    pola = ["klip_*.mp4", "raw_klip_*.mp4", "sub_*.srt", "video.mp4", "audio_saja.*"]
    for p in pola:
        for f in glob.glob(p):
            try:
                os.remove(f)
            except OSError:
                pass

def _base_ydl_opts(cookie_file=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "retries": 2,
        "fragment_retries": 2,
        "concurrent_fragment_downloads": 4,
        "geo_bypass": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android_vr", "ios", "tv", "web"]
            }
        },
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        },
    }
    if cookie_file and os.path.exists(cookie_file):
        opts["cookiefile"] = cookie_file
    return opts

def ambil_transkrip_youtube_instan(url, cookie_file=None):
    """Ambil subtitle bawaan YouTube dalam < 1 detik tanpa perlu Whisper!"""
    ydl_opts = _base_ydl_opts(cookie_file)
    ydl_opts.update({
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["id", "en"],
    })
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        judul = info.get("title", "Video YouTube")

        subs = info.get("subtitles") or {}
        auto_subs = info.get("automatic_captions") or {}

        # Cari bahasa Indonesia dulu, lalu Inggris
        sub_url = None
        for lang in ["id", "en"]:
            for sumber in [subs, auto_subs]:
                if lang in sumber:
                    for fmt in sumber[lang]:
                        if fmt.get("ext") == "json3":
                            sub_url = fmt.get("url")
                            break
                if sub_url:
                    break
            if sub_url:
                break

        if sub_url:
            req = urllib.request.urlopen(sub_url, timeout=10)
            data = json.loads(req.read().decode("utf-8"))
            segments = []
            for ev in data.get("events", []):
                if "segs" in ev and "tStartMs" in ev:
                    start_s = ev["tStartMs"] / 1000.0
                    dur_s = ev.get("dDurationMs", 2000) / 1000.0
                    teks = "".join(s.get("utf8", "") for s in ev["segs"]).strip()
                    teks = re.sub(r"\s+", " ", teks)
                    if teks and teks != "\n":
                        segments.append({
                            "start": start_s,
                            "end": start_s + dur_s,
                            "text": teks
                        })
            if len(segments) > 5:
                return judul, segments

    return judul, None

def download_audio_fallback(url, cookie_file=None):
    ydl_opts = _base_ydl_opts(cookie_file)
    ydl_opts.update({
        "format": "worstaudio[ext=m4a]/bestaudio[ext=m4a]/bestaudio",
        "outtmpl": "audio_saja.%(ext)s",
    })
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)

def download_potongan_video(url, start_sec, end_sec, output_path, cookie_file=None):
    try:
        ydl_opts = _base_ydl_opts(cookie_file)
        ydl_opts.update({
            "format": "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480][ext=mp4]/best[height<=720][ext=mp4]/best",
            "outtmpl": output_path,
            "merge_output_format": "mp4",
            "download_ranges": download_range_func(None, [(max(0, start_sec - 0.5), end_sec + 0.5)]),
            "force_keyframes_at_cuts": True,
        })
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        if os.path.exists(output_path):
            return True
    except Exception:
        pass
    return False

def download_video_full_fallback(url, cookie_file=None):
    try:
        ydl_opts = _base_ydl_opts(cookie_file)
        ydl_opts.update({
            "format": "best[height<=480][ext=mp4]/best[height<=720][ext=mp4]/best",
            "outtmpl": "video.mp4",
        })
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        if os.path.exists("video.mp4"):
            return
    except Exception:
        pass

    yt = YouTube(url, use_po_token=True)
    p_stream = yt.streams.filter(progressive=True, file_extension="mp4").order_by("resolution").asc().first()
    if p_stream:
        p_stream.download(filename="video.mp4")
        return
    raise RuntimeError("Gagal mengunduh video dari YouTube. Gunakan tab 'Upload Video MP4'.")

def format_waktu_srt(detik):
    jam = int(detik // 3600)
    menit = int((detik % 3600) // 60)
    dtk = int(detik % 60)
    ms = int((detik - int(detik)) * 1000)
    return f"{jam:02d}:{menit:02d}:{dtk:02d},{ms:03d}"

def buat_file_srt(segments, start_clip, end_clip, nama_file):
    nomor = 1
    with open(nama_file, "w", encoding="utf-8") as f:
        for seg in segments:
            if seg["end"] >= start_clip and seg["start"] <= end_clip:
                s = max(0.0, seg["start"] - start_clip)
                e = min(end_clip - start_clip, seg["end"] - start_clip)
                if e > s:
                    kata = seg["text"].strip().split()
                    baris = [" ".join(kata[i:i+4]) for i in range(0, len(kata), 4)]
                    f.write(f"{nomor}\n{format_waktu_srt(s)} --> {format_waktu_srt(e)}\n" + "\n".join(baris) + "\n\n")
                    nomor += 1

def deteksi_posisi_wajah_cepat(video_path, start_sec=0.0, end_sec=None):
    cap = cv2.VideoCapture(video_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    crop_w = int(height * 9 / 16)

    if end_sec is None:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        end_sec = total_frames / fps

    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    titik_x = []
    durasi = max(1.0, end_sec - start_sec)

    for i in range(2):
        cap.set(cv2.CAP_PROP_POS_MSEC, (start_sec + (durasi * (i + 1) / 3)) * 1000)
        ret, frame = cap.read()
        if not ret:
            continue
        small = cv2.resize(frame, (0, 0), fx=0.4, fy=0.4)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=4)
        if len(faces) > 0:
            x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
            titik_x.append(int((x + w // 2) / 0.4))
    cap.release()

    if titik_x:
        rata_x = int(sum(titik_x) / len(titik_x))
        crop_x = max(0, min(width - crop_w, rata_x - crop_w // 2))
    else:
        crop_x = max(0, (width - crop_w) // 2)

    return crop_w, height, crop_x

def cari_klip_gemini(segments, tema, jumlah_klip, api_key):
    transkrip = "\n".join([f"[{s['start']:.1f} - {s['end']:.1f}] {s['text']}" for s in segments])
    prompt = f"""
    Kamu editor video viral (TikTok/Reels/Shorts). Pilih {jumlah_klip} momen terbaik bertema '{tema}'.
    Syarat: Durasi 20-45 detik, mulai dari hook pembuka yang kuat, berakhir pas di akhir kalimat.
    Balas HANYA JSON array murni tanpa markdown: [{{"start": 12.0, "end": 42.5, "judul": "Judul Hook Menarik"}}]
    Transkrip:\n{transkrip[:20000]}
    """
    client = genai.Client(api_key=api_key)
    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
    match = re.search(r"\[.*\]", res.text, re.DOTALL)
    return json.loads(match.group(0)) if match else []

def cari_klip_cadangan(segments, jumlah_klip):
    clips, idx = [], 0
    while idx < len(segments) and len(clips) < jumlah_klip:
        start_t = segments[idx]["start"]
        end_t = segments[idx]["end"]
        judul_t = segments[idx]["text"].strip()[:55] + "..."
        while idx + 1 < len(segments) and (end_t - start_t) < 30:
            idx += 1
            end_t = segments[idx]["end"]
        clips.append({"start": start_t, "end": end_t, "judul": judul_t})
        idx += 5
    return clips


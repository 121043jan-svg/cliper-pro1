import yt_dlp
from pytubefix import YouTube
from faster_whisper import WhisperModel
from google import genai
import cv2
import subprocess, os, glob, json, re

def load_whisper_model():
    return WhisperModel("tiny", device="cpu", compute_type="int8")

def bersihkan_file_lama():
    pola = ["klip_*.mp4", "sub_*.srt", "video.mp4", "audio_saja.*", "vid_fb.mp4", "aud_fb.m4a"]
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
        "retries": 5,
        "fragment_retries": 5,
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

def download_audio_dulu(url, cookie_file=None):
    # Cara 1: yt-dlp dengan rotasi player_client anti-403
    try:
        ydl_opts = _base_ydl_opts(cookie_file)
        ydl_opts.update({
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": "audio_saja.%(ext)s",
        })
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            judul = info.get("title", "Video YouTube")
            file_audio = ydl.prepare_filename(info)
            if os.path.exists(file_audio):
                return judul, file_audio
    except Exception:
        pass

    # Cara 2 (Cadangan otomatis jika yt-dlp kena 403): pytubefix PO Token
    yt = YouTube(url, use_po_token=True)
    a_stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
    if not a_stream:
        raise RuntimeError("Gagal mengambil audio YouTube. Coba upload cookies.txt atau upload video MP4 langsung.")
    a_stream.download(filename="audio_saja.m4a")
    return yt.title, "audio_saja.m4a"

def download_video_utama(url, cookie_file=None):
    # Cara 1: yt-dlp maksimal 720p
    try:
        ydl_opts = _base_ydl_opts(cookie_file)
        ydl_opts.update({
            "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]/best",
            "outtmpl": "video.mp4",
            "merge_output_format": "mp4",
        })
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        if os.path.exists("video.mp4"):
            return
    except Exception:
        pass

    # Cara 2 (Cadangan otomatis jika yt-dlp kena 403): pytubefix
    yt = YouTube(url, use_po_token=True)
    v_stream = yt.streams.filter(adaptive=True, file_extension="mp4", only_video=True).order_by("resolution").desc().first()
    a_stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()

    if v_stream and a_stream:
        v_stream.download(filename="vid_fb.mp4")
        a_stream.download(filename="aud_fb.m4a")
        subprocess.run(
            ["ffmpeg", "-y", "-i", "vid_fb.mp4", "-i", "aud_fb.m4a", "-c:v", "copy", "-c:a", "aac", "video.mp4"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
        )
        return

    p_stream = yt.streams.filter(progressive=True, file_extension="mp4").order_by("resolution").desc().first()
    if p_stream:
        p_stream.download(filename="video.mp4")
        return

    raise RuntimeError("YouTube memblokir unduhan (403 Forbidden). Gunakan tab 'Upload Video MP4' atau pasang cookies.txt.")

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

def deteksi_posisi_wajah(video_path, start_sec, end_sec):
    cap = cv2.VideoCapture(video_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    crop_w = int(height * 9 / 16)

    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    titik_x = []
    durasi = max(1.0, end_sec - start_sec)

    for i in range(5):
        cap.set(cv2.CAP_PROP_POS_MSEC, (start_sec + (durasi * i / 5)) * 1000)
        ret, frame = cap.read()
        if not ret:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5)
        if len(faces) > 0:
            x, y, w, h = max(faces, key=lambda b: b[2] * b[3])
            titik_x.append(x + w // 2)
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
    Syarat: Durasi 20-55 detik, mulai dari hook pembuka yang kuat, berakhir pas di akhir kalimat.
    Balas HANYA JSON array murni tanpa markdown: [{{"start": 12.0, "end": 45.5, "judul": "Judul Hook Menarik"}}]
    Transkrip:\n{transkrip[:20000]}
    """
    client = genai.Client(api_key=api_key)
    res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
    match = re.search(r"\[.*\]", res.text, re.DOTALL)
    return json.loads(match.group(0)) if match else []

def cari_klip_cadangan(segments, jumlah_klip):
    clips, idx = [], 0
    while idx < len(segments) and len(clips) < jumlah_klip:
        start_t = segments[idx]["start"]
        end_t = segments[idx]["end"]
        judul_t = segments[idx]["text"].strip()[:55] + "..."
        while idx + 1 < len(segments) and (end_t - start_t) < 35:
            idx += 1
            end_t = segments[idx]["end"]
        clips.append({"start": start_t, "end": end_t, "judul": judul_t})
        idx += 4
    return clips

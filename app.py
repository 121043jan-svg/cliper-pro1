import streamlit as st
import cv2, subprocess, os
from utils import (
    load_whisper_model,
    bersihkan_file_lama,
    download_audio_dulu,
    download_video_utama,
    buat_file_srt,
    deteksi_posisi_wajah,
    cari_klip_gemini,
    cari_klip_cadangan,
)

st.set_page_config(page_title="Cliper Pro AI Turbo", page_icon="⚡", layout="centered")
st.title("⚡ Cliper Pro AI (yt-dlp Turbo)")
st.caption("100% Gratis • Audio-First Super Cepat • AI Hook • Face Tracking • Subtitle")

@st.cache_resource
def get_whisper():
    return load_whisper_model()

with st.sidebar:
    st.header("⚙️ Pengaturan")
    default_key = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""
    gemini_key = st.text_input("Gemini API Key (Opsional)", value=default_key, type="password")
    jumlah_klip = st.slider("Jumlah Klip Maksimal", 1, 5, 3)
    pakai_sub = st.checkbox("Tempel Auto Subtitle", value=True)
    pakai_face = st.checkbox("Aktifkan Auto Face-Tracking", value=True)

link = st.text_input("🔗 Paste Link YouTube di sini", placeholder="https://youtube.com...")
tema = st.selectbox("🎯 Pilih Tema", ["Auto", "Edukasi", "Komedi", "Podcast", "Gaming", "Dakwah", "Jualan"])

if st.button("⚡ Buat Klip Sekarang", type="primary", use_container_width=True):
    if not link.strip():
        st.warning("Masukkan link YouTube terlebih dahulu!")
        st.stop()

    bersihkan_file_lama()

    try:
        with st.status("Memproses video dengan mode Turbo...", expanded=True) as status:
            st.write("🎵 **1/5** Mengambil audio ringan dari YouTube (`yt-dlp`)...")
            judul_asli, file_audio = download_audio_dulu(link.strip())

            st.write("🎙️ **2/5** Membuat transkrip suara...")
            model = get_whisper()
            raw_segments, _ = model.transcribe(file_audio, language="id")
            segments = [{"start": s.start, "end": s.end, "text": s.text} for s in raw_segments]

            if not segments:
                st.error("Tidak ada dialog terdeteksi di video ini.")
                st.stop()

            st.write("🧠 **3/5** AI mencari momen viral terbaik...")
            clips = []
            if gemini_key.strip():
                try:
                    clips = cari_klip_gemini(segments, tema, jumlah_klip, gemini_key.strip())
                except Exception as err:
                    st.warning(f"Mode AI dilewati ({err}), memakai pemotong otomatis.")

            if not clips:
                clips = cari_klip_cadangan(segments, jumlah_klip)

            st.write("📥 **4/5** Mengunduh video HD untuk dipotong...")
            download_video_utama(link.strip())

            st.write("🎬 **5/5** Render 9:16, Face-Tracking & Subtitle...")
            for idx, c in enumerate(clips):
                out_file = f"klip_{idx+1}.mp4"
                srt_file = f"sub_{idx+1}.srt"

                if pakai_face:
                    crop_w, height, crop_x = deteksi_posisi_wajah("video.mp4", c["start"], c["end"])
                else:
                    cap = cv2.VideoCapture("video.mp4")
                    w_vid = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    cap.release()
                    crop_w = int(height * 9 / 16)
                    crop_x = max(0, (w_vid - crop_w) // 2)

                vf = f"crop={crop_w}:{height}:{crop_x}:0,scale=720:1280"
                if pakai_sub:
                    buat_file_srt(segments, c["start"], c["end"], srt_file)
                    style = "FontName=Arial,FontSize=18,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=55"
                    vf += f",subtitles={srt_file}:force_style='{style}'"

                cmd = [
                    "ffmpeg", "-y", "-ss", str(c["start"]), "-to", str(c["end"]),
                    "-i", "video.mp4", "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", out_file
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            status.update(label="✅ Selesai dalam sekejap!", state="complete", expanded=False)

        st.success(f"Berhasil membuat **{len(clips)} klip** dari: *{judul_asli}*")
        for idx, c in enumerate(clips):
            out_file = f"klip_{idx+1}.mp4"
            if os.path.exists(out_file):
                st.divider()
                st.subheader(f"Klip #{idx+1}: {c['judul']}")
                st.caption(f"⏱️ {c['start']:.1f}s – {c['end']:.1f}s")
                st.video(out_file)
                with open(out_file, "rb") as f:
                    st.download_button(f"⬇️ Download Klip #{idx+1}", f, file_name=f"cliper_{idx+1}.mp4", mime="video/mp4", key=f"dl_{idx}", use_container_width=True)

    except Exception as e:
        st.error(f"Terjadi kesalahan: {e}")

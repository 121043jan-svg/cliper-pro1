import streamlit as st
import cv2, subprocess, os
from utils import (
    load_whisper_model,
    bersihkan_file_lama,
    ambil_transkrip_youtube_instan,
    download_audio_fallback,
    download_potongan_video,
    download_video_full_fallback,
    buat_file_srt,
    deteksi_posisi_wajah_cepat,
    cari_klip_gemini,
    cari_klip_cadangan,
)

st.set_page_config(page_title="Cliper Pro AI Instan", page_icon="⚡", layout="centered")
st.title("⚡ Cliper Pro AI (Mode Instan)")
st.caption("100% Gratis • Transkrip Instan 1 Detik • AI Hook • Face Tracking")

@st.cache_resource
def get_whisper():
    return load_whisper_model()

with st.sidebar:
    st.header("⚙️ Pengaturan")
    default_key = st.secrets.get("GEMINI_API_KEY", "") if hasattr(st, "secrets") else ""
    gemini_key = st.text_input("Gemini API Key (Opsional)", value=default_key, type="password")
    
    uploaded_cookie = st.file_uploader(
        "Upload cookies.txt (Opsional)",
        type=["txt"],
        help="Gunakan jika YouTube memblokir unduhan"
    )
    
    jumlah_klip = st.slider("Jumlah Klip Maksimal", 1, 5, 2)
    pakai_sub = st.checkbox("Tempel Auto Subtitle", value=True)
    pakai_face = st.checkbox("Aktifkan Auto Face-Tracking", value=True)

tab1, tab2 = st.tabs(["🔗 Dari Link YouTube", "📁 Upload Video MP4"])

with tab1:
    link = st.text_input("Paste Link YouTube di sini", placeholder="https://youtube.com...")
with tab2:
    uploaded_video = st.file_uploader("Upload file video dari HP/Laptop (MP4/MOV/MKV)", type=["mp4", "mov", "mkv"])

tema = st.selectbox("🎯 Pilih Tema Konten", ["Auto", "Edukasi", "Komedi", "Podcast", "Gaming", "Dakwah", "Jualan"])

if st.button("⚡ Buat Klip Sekarang", type="primary", use_container_width=True):
    if not link.strip() and uploaded_video is None:
        st.warning("Masukkan link YouTube atau upload file video terlebih dahulu!")
        st.stop()

    bersihkan_file_lama()

    cookie_path = None
    if uploaded_cookie is not None:
        cookie_path = "temp_cookies.txt"
        with open(cookie_path, "wb") as f:
            f.write(uploaded_cookie.getbuffer())

    try:
        with st.status("Memproses dengan mode instan...", expanded=True) as status:
            segments = None
            mode_upload = False

            if uploaded_video is not None:
                st.write("📂 **1/3** Membaca video & membuat transkrip...")
                with open("video.mp4", "wb") as f:
                    f.write(uploaded_video.getbuffer())
                judul_asli = uploaded_video.name
                mode_upload = True

                model = get_whisper()
                raw_segments, _ = model.transcribe("video.mp4", language="id", beam_size=1, vad_filter=True)
                segments = [{"start": s.start, "end": s.end, "text": s.text} for s in raw_segments]
            else:
                st.write("⚡ **1/3** Mengambil transkrip instan dari YouTube...")
                judul_asli, segments = ambil_transkrip_youtube_instan(link.strip(), cookie_path)

                if not segments:
                    st.write("🎙️ Subtitle YouTube kosong, beralih ke transkrip audio cepat...")
                    file_audio = download_audio_fallback(link.strip(), cookie_path)
                    model = get_whisper()
                    raw_segments, _ = model.transcribe(file_audio, language="id", beam_size=1, vad_filter=True)
                    segments = [{"start": s.start, "end": s.end, "text": s.text} for s in raw_segments]

            if not segments:
                st.error("Tidak ada dialog terdeteksi di video ini.")
                st.stop()

            st.write("🧠 **2/3** Memilih momen viral terbaik...")
            clips = []
            if gemini_key.strip():
                try:
                    clips = cari_klip_gemini(segments, tema, jumlah_klip, gemini_key.strip())
                except Exception as err:
                    st.warning(f"Mode AI dilewati ({err}), memakai pemotong otomatis.")

            if not clips:
                clips = cari_klip_cadangan(segments, jumlah_klip)

            st.write("🎬 **3/3** Render cepat format 9:16...")
            perlu_fallback_full = False

            for idx, c in enumerate(clips):
                out_file = f"klip_{idx+1}.mp4"
                srt_file = f"sub_{idx+1}.srt"
                raw_part = f"raw_klip_{idx+1}.mp4"

                if mode_upload:
                    sumber_potong = "video.mp4"
                    ss_args = ["-ss", str(c["start"]), "-to", str(c["end"])]
                else:
                    sukses_part = download_potongan_video(link.strip(), c["start"], c["end"], raw_part, cookie_path)
                    if sukses_part:
                        sumber_potong = raw_part
                        ss_args = []
                    else:
                        if not perlu_fallback_full:
                            download_video_full_fallback(link.strip(), cookie_path)
                            perlu_fallback_full = True
                        sumber_potong = "video.mp4"
                        ss_args = ["-ss", str(c["start"]), "-to", str(c["end"])]

                if pakai_face:
                    if ss_args:
                        crop_w, height, crop_x = deteksi_posisi_wajah_cepat(sumber_potong, c["start"], c["end"])
                    else:
                        crop_w, height, crop_x = deteksi_posisi_wajah_cepat(sumber_potong)
                else:
                    cap = cv2.VideoCapture(sumber_potong)
                    w_vid = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    cap.release()
                    crop_w = int(height * 9 / 16)
                    crop_x = max(0, (w_vid - crop_w) // 2)

                # Scale 540:960 jauh lebih ringan di CPU gratis tapi tetap tajam di layar HP
                vf = f"crop={crop_w}:{height}:{crop_x}:0,scale=540:960"
                if pakai_sub:
                    buat_file_srt(segments, c["start"], c["end"], srt_file)
                    style = "FontName=Arial,FontSize=15,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=45"
                    vf += f",subtitles={srt_file}:force_style='{style}'"

                cmd = [
                    "ffmpeg", "-y", *ss_args,
                    "-i", sumber_potong,
                    "-vf", vf,
                    "-threads", "2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                    "-c:a", "aac", "-b:a", "96k",
                    out_file
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            status.update(label="✅ Selesai!", state="complete", expanded=False)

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
    finally:
        if cookie_path and os.path.exists(cookie_path):
            os.remove(cookie_path)

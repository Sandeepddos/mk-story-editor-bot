import os
import json
import glob
import subprocess
import requests
import google.generativeai as genai

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

genai.configure(api_key=GEMINI_API_KEY)
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"

def send_tg_msg(text):
    requests.post(f"{TG_API}/sendMessage", data={"chat_id": CHAT_ID, "text": text})

def download_tg_file(file_id, save_path):
    res = requests.get(f"{TG_API}/getFile?file_id={file_id}").json()
    file_path = res["result"]["file_path"]
    file_url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}"
    data = requests.get(file_url).content
    with open(save_path, "wb") as f:
        f.write(data)

def fetch_telegram_inputs():
    os.makedirs("media", exist_ok=True)
    res = requests.get(f"{TG_API}/getUpdates").json()
    updates = res.get("result", [])
    
    if not updates:
        send_tg_msg("❌ Telegram ನಲ್ಲಿ ಯಾವುದೇ ಹೊಸ ಫೈಲ್‌ಗಳು ಕಂಡುಬಂದಿಲ್ಲ!")
        return None, None, None

    # ಕೊನೆಯ /clear ನಂತರದ ಮೆಸೇಜ್‌ಗಳನ್ನು ಮಾತ್ರ ತೆಗೆದುಕೊಳ್ಳುವುದು
    start_idx = 0
    for i, u in enumerate(updates):
        msg = u.get("message", {})
        if msg.get("text", "").strip() == "/clear":
            start_idx = i + 1

    active_updates = updates[start_idx:]
    voice_path = None
    bgm_path = None
    directions = []
    media_count = 1

    for u in active_updates:
        msg = u.get("message", {})
        if str(msg.get("chat", {}).get("id")) != str(CHAT_ID):
            continue

        caption = msg.get("caption", "").strip().lower()
        text = msg.get("text", "").strip()

        # 1. ಫೋಟೋಗಳು
        if "photo" in msg:
            file_id = msg["photo"][-1]["file_id"]
            if "anchor" in caption:
                download_tg_file(file_id, "media/anchor.jpg")
            else:
                download_tg_file(file_id, f"media/scene_{media_count:02d}.jpg")
                media_count += 1

        # 2. ವಿಡಿಯೋ ಕ್ಲಿಪ್‌ಗಳು (.mp4)
        elif "video" in msg:
            file_id = msg["video"]["file_id"]
            if "anchor" in caption:
                download_tg_file(file_id, "media/anchor.mp4")
            else:
                download_tg_file(file_id, f"media/scene_{media_count:02d}.mp4")
                media_count += 1

        # 3. ವಾಯ್ಸ್ / ಆಡಿಯೋ
        elif "voice" in msg or "audio" in msg:
            file_obj = msg.get("voice") or msg.get("audio")
            file_id = file_obj["file_id"]
            if "bgm" in caption:
                bgm_path = "bgm.mp3"
                download_tg_file(file_id, bgm_path)
            else:
                voice_path = "voice.mp3"
                download_tg_file(file_id, voice_path)

        # 4. ಡಾಕ್ಯುಮೆಂಟ್ ರೂಪದಲ್ಲಿ ಕಳಿಸಿದ ಫೈಲ್‌ಗಳು (Uncompressed)
        elif "document" in msg:
            doc = msg["document"]
            fname = doc.get("file_name", "").lower()
            file_id = doc["file_id"]
            if fname.endswith((".jpg", ".jpeg", ".png")):
                if "anchor" in caption or "anchor" in fname:
                    download_tg_file(file_id, "media/anchor.jpg")
                else:
                    download_tg_file(file_id, f"media/scene_{media_count:02d}.jpg")
                    media_count += 1
            elif fname.endswith(".mp4"):
                download_tg_file(file_id, f"media/scene_{media_count:02d}.mp4")
                media_count += 1
            elif fname.endswith((".mp3", ".wav", ".m4a")):
                if "bgm" in caption or "bgm" in fname:
                    bgm_path = "bgm.mp3"
                    download_tg_file(file_id, bgm_path)
                else:
                    voice_path = "voice.mp3"
                    download_tg_file(file_id, voice_path)

        # 5. ಎಡಿಟಿಂಗ್ ಸೂಚನೆಗಳು (Text)
        elif text and not text.startswith("/"):
            directions.append(text)

    director_prompt = " ".join(directions) if directions else "Professional YouTube suspense storytelling style"
    return voice_path, bgm_path, director_prompt

def get_audio_duration(audio_path):
    cmd = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_path
    ]
    return float(subprocess.check_output(cmd).decode().strip())

def generate_edit_plan(voice_path, media_files, director_instruction):
    send_tg_msg("🧠 Gemini AI ನಿಮ್ಮ ವಾಯ್ಸ್ ಕೇಳಿ ಮತ್ತು ಫೋಟೋ/ವಿಡಿಯೋಗಳನ್ನು ನೋಡಿ ಎಡಿಟಿಂಗ್ ಪ್ಲಾನ್ ಮಾಡುತ್ತಿದೆ...")
    uploaded_audio = genai.upload_file(path=voice_path)
    
    uploaded_media = []
    media_names = []
    for m in media_files:
        fname = os.path.basename(m)
        media_names.append(fname)
        uploaded_media.append(genai.upload_file(path=m))

    total_duration = get_audio_duration(voice_path)

    prompt = f"""
    You are a pro YouTube Story Explainer Video Editor.
    Total voiceover duration: {total_duration:.2f} seconds.
    Available media files: {media_names} ('anchor.jpg' or 'anchor.mp4' is the host/anchor).
    User's Editing Instruction: "{director_instruction}"

    Listen carefully to the Kannada voiceover audio and inspect all attached images/videos.
    Create a frame-accurate JSON editing timeline from 0.0 to {total_duration:.2f}s.

    RULES:
    1. Start with 'anchor.jpg' (or 'anchor.mp4') for the intro/hook.
    2. When the narrator describes a story event/character, switch IMMEDIATELY to the matching scene image or video clip.
    3. During suspense twists, emotional pauses, or the ending moral, switch BACK to the anchor.
    4. Keep cuts dynamic (3 to 7 seconds per shot).
    5. Motion options for images: 'zoom_in', 'zoom_out', 'pan_left', 'shake'.

    Output ONLY a valid JSON list:
    [
      {{"start": 0.0, "end": 5.5, "file": "anchor.jpg", "motion": "zoom_in"}},
      {{"start": 5.5, "end": 11.0, "file": "scene_01.jpg", "motion": "pan_left"}}
    ]
    """

    model = genai.GenerativeModel("gemini-2.5-flash")
    response = model.generate_content([prompt, uploaded_audio] + uploaded_media)
    
    raw_text = response.text.strip()
    if raw_text.startswith("```json"):
        raw_text = raw_text[7:-3].strip()
    elif raw_text.startswith("```"):
        raw_text = raw_text[3:-3].strip()
        
    return json.loads(raw_text)

def make_talking_anchor(anchor_img, audio_segment, out_video):
    cmd = [
        "python", "Wav2Lip/inference.py",
        "--checkpoint_path", "Wav2Lip/checkpoints/wav2lip_gan.pth",
        "--face", anchor_img,
        "--audio", audio_segment,
        "--outfile", out_video,
        "--resize_factor", "1",
        "--nosmooth"
    ]
    subprocess.run(cmd, check=True)

def render_video(edit_plan, voice_path, bgm_path, output_path):
    send_tg_msg("🎬 ಆಂಕರ್ Lip-Sync ಮತ್ತು ವಿಡಿಯೋ ಎಡಿಟಿಂಗ್ ಶುರುವಾಗಿದೆ...")
    clip_files = []

    for idx, scene in enumerate(edit_plan):
        start = float(scene["start"])
        end = float(scene["end"])
        duration = max(0.5, end - start)
        fname = scene["file"]
        fpath = os.path.join("media", fname)
        temp_clip = f"temp_clip_{idx}.mp4"

        if not os.path.exists(fpath):
            fallback = glob.glob("media/*")
            fpath = fallback[0] if fallback else None
            fname = os.path.basename(fpath)

        # 1. ಆಂಕರ್ ಫೋಟೋ ಇದ್ದರೆ Lip-Sync ಮಾಡುವುದು
        if fname == "anchor.jpg" and os.path.exists("Wav2Lip/inference.py"):
            seg_audio = f"seg_audio_{idx}.wav"
            raw_lip_vid = f"raw_lip_{idx}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-i", voice_path, "-ss", str(start), "-t", str(duration),
                "-ar", "16000", "-ac", "1", seg_audio
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            make_talking_anchor(fpath, seg_audio, raw_lip_vid)
            
            subprocess.run([
                "ffmpeg", "-y", "-i", raw_lip_vid,
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", temp_clip
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # 2. ವಿಡಿಯೋ ಕ್ಲಿಪ್ (.mp4) ಇದ್ದರೆ ಕಟ್ ಮಾಡಿ ಫಿಟ್ ಮಾಡುವುದು
        elif fname.endswith(".mp4"):
            subprocess.run([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", fpath, "-t", str(duration),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", temp_clip
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # 3. ಸ್ಟೋರಿ ಫೋಟೋ ಇದ್ದರೆ ಡೈನಾಮಿಕ್ Zoom/Motion ಹಾಕುವುದು
        else:
            frames = int(duration * 30)
            motion = scene.get("motion", "zoom_in")
            if motion == "zoom_in":
                vf = f"scale=3840:2160,zoompan=z='min(zoom+0.0015,1.25)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30"
            elif motion == "zoom_out":
                vf = f"scale=3840:2160,zoompan=z='if(lte(zoom,1.0),1.25,max(1.001,zoom-0.0015))':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30"
            elif motion == "shake":
                vf = f"scale=2050:1150,crop=1920:1080:'65+25*sin(n*1.5)':'35+20*cos(n*1.5)',fps=30"
            else:
                vf = f"scale=2200:1238,crop=1920:1080:'(iw-1920)*t/{duration}':'(ih-1080)/2',fps=30"

            subprocess.run([
                "ffmpeg", "-y", "-loop", "1", "-i", fpath,
                "-vf", vf, "-t", str(duration), "-c:v", "libx264", "-pix_fmt", "yuv420p", temp_clip
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        clip_files.append(temp_clip)

    with open("concat_list.txt", "w") as f:
        for c in clip_files:
            f.write(f"file '{c}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat_list.txt",
        "-c", "copy", "merged_video.mp4"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Voice + BGM ಮಿಕ್ಸಿಂಗ್
    if bgm_path and os.path.exists(bgm_path):
        subprocess.run([
            "ffmpeg", "-y", "-i", "merged_video.mp4", "-i", voice_path, "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex", "[1:a]volume=1.0[v];[2:a]volume=0.15[b];[v][b]amix=inputs=2:duration=first[a]",
            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", output_path
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", "merged_video.mp4", "-i", voice_path,
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", output_path
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == "__main__":
    voice_file, bgm_file, direction = fetch_telegram_inputs()
    if not voice_file:
        send_tg_msg("⚠️ ದಯವಿಟ್ಟು ಮೊದಲು ವಾಯ್ಸ್-ಓವರ್ (`voice.mp3`) ಕಳಿಸಿ!")
    else:
        all_media = sorted(glob.glob("media/*"))
        if not all_media:
            send_tg_msg("⚠️ ದಯವಿಟ್ಟು ಫೋಟೋ ಅಥವಾ ವಿಡಿಯೋಗಳನ್ನು ಕಳಿಸಿ!")
        else:
            plan = generate_edit_plan(voice_file, all_media, direction)
            render_video(plan, voice_file, bgm_file, "final_story_video.mp4")
            with open("final_story_video.mp4", "rb") as v:
                requests.post(
                    f"{TG_API}/sendVideo",
                    data={"chat_id": CHAT_ID, "caption": "✅ ನಿಮ್ಮ ಫೈನಲ್ ಸ್ಟೋರಿ ವಿಡಿಯೋ ರೆಡಿಯಾಗಿದೆ!"},
                    files={"video": v}
                )


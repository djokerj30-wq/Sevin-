import os
from gtts import gTTS

def setup_voice(page):
    audio_player = None
    try:
        import flet_audio as fta
        audio_player = fta.Audio(src="", autoplay=False)
        page.overlay.append(audio_player)
    except Exception:
        try:
            import flet as ft
            audio_player = ft.Audio(src="", autoplay=False)
            page.overlay.append(audio_player)
        except Exception:
            pass

    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_file = os.path.join(temp_dir, "sevinch_ovoz.mp3")

    def speak(text):
        if not audio_player or not text:
            return
        try:
            # gTTS da o'zbek tiliga eng yaqin va aniq o'qiydigan til - turk ('tr')
            tts = gTTS(text=text[:350], lang="tr")
            tts.save(audio_file)
            audio_player.src = audio_file
            audio_player.update()
            audio_player.play()
        except Exception as e:
            print("Ovoz xatosi:", e)

    return speak

import os
import asyncio
import edge_tts
import flet_audio as fta

def setup_voice(page):
    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_file = os.path.join(temp_dir, "sevinch_ovoz.mp3")
    
    audio_player = fta.Audio(src="", autoplay=False)
    page.overlay.append(audio_player)

    async def _speak_async(text):
        try:
            communicate = edge_tts.Communicate(text[:400], "uz-UZ-MadinaNeural")
            await communicate.save(audio_file)
            audio_player.src = audio_file
            audio_player.update()
            await asyncio.sleep(0.1)
            audio_player.play()
        except Exception as e:
            print("Ovoz xatosi:", e)

    def speak(text):
        page.run_task(_speak_async, text)

    return speak

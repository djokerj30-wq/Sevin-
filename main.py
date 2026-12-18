import os
import time
import flet as ft
from google import genai
from gtts import gTTS

DEFAULT_PIN = "1234"


def main(page: ft.Page):
    page.title = "Sevinch AI - Jarvis"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#070b14"
    page.padding = 12

    # --- 1. XOTIRA VA SOZLAMALAR ---
    def get_store(k, default=None):
        try:
            val = page.client_storage.get(k)
            return val if val is not None else default
        except Exception:
            return default

    def set_store(k, val):
        try:
            page.client_storage.set(k, val)
        except Exception:
            pass

    state = {
        "api_key": get_store("gemini_api_key", ""),
        "pin": get_store("app_pin", DEFAULT_PIN),
        "history": get_store("chat_history", []),
        "locked": True,
        "voice_on": True,
    }

    # --- 2. OVOZ TIZIMI (Flet 1.0 va Android APK uchun) ---
    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_player = None
    try:
        import flet_audio as fta
        audio_player = fta.Audio(autoplay=False)
        page.services.append(audio_player)
    except Exception:
        try:
            audio_player = ft.Audio(autoplay=False)
            page.overlay.append(audio_player)
        except Exception:
            pass

    status_text = ft.Text("Tizim tayyor. Buyruq bering!", size=13, color="#00e5ff")
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    user_input = ft.TextField(
        hint_text="Savol yoki buyruq...",
        expand=True,
        border_color="#00e5ff",
        on_submit=lambda e: send_message(e),
    )

    def speak(text):
        if not audio_player or not state["voice_on"] or not text:
            return
        try:
            clean_text = str(text).replace("*", "").replace("#", "")[:350]
            # Har safar yangi fayl nomi yaratiladi (Android kesh muammosini oldini olish uchun)
            audio_file = os.path.join(temp_dir, f"sevinch_{int(time.time() * 1000)}.mp3")
            
            # Eski audio fayllarni tozalash
            for f in os.listdir(temp_dir):
                if f.startswith("sevinch_") and f.endswith(".mp3"):
                    try:
                        os.remove(os.path.join(temp_dir, f))
                    except Exception:
                        pass

            tts = gTTS(text=clean_text, lang="tr")
            tts.save(audio_file)
            audio_player.src = audio_file
            audio_player.update()
            audio_player.play()
        except Exception as e:
            status_text.value = f"Ovoz xatosi: {e}"
            page.update()

    # --- 3. QULFLANGAN EKRAN (PIN-KOD) ---
    pin_input = ft.TextField(
        label="PIN-kod (1234)",
        password=True,
        can_reveal_password=True,
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        border_color="#00e5ff",
        width=250,
        on_submit=lambda e: unlock_app(e),
    )
    pin_error = ft.Text("", color="red", size=14)

    def unlock_app(e):
        if pin_input.value.strip() == state["pin"]:
            state["locked"] = False
            pin_input.value = ""
            pin_error.value = ""
            show_main_ui()
            speak("Xush kelibsiz! Tizim faollashtirildi.")
        else:
            pin_error.value = "Noto'g'ri PIN-kod!"
            page.update()

    def lock_app(e=None):
        state["locked"] = True
        page.controls.clear()
        page.vertical_alignment = ft.MainAxisAlignment.CENTER
        page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        page.add(
            ft.Icon(ft.Icons.SECURITY, size=70, color="#00e5ff"),
            ft.Text("SEVINCH AI — HIMOYA REJIMI", size=20, weight=ft.FontWeight.BOLD, color="#00e5ff"),
            pin_input,
            pin_error,
            ft.ElevatedButton("Qulfni ochish", on_click=unlock_app, bgcolor="#00e5ff", color="black"),
        )
        page.update()

    # --- 4. CHAT VA XOTIRA ---
    def render_history():
        chat_box.controls.clear()
        for item in state["history"][-30:]:
            is_user = item.get("role") == "user"
            chat_box.controls.append(
                ft.Container(
                    content=ft.Text(
                        f"{'Siz' if is_user else 'Sevinch'}: {item.get('text')}",
                        color="white" if is_user else "#00e5ff",
                        size=14,
                    ),
                    bgcolor="#111827" if is_user else "#0d1f2d",
                    padding=10,
                    border_radius=10,
                )
            )

    def clear_memory(e):
        state["history"] = []
        set_store("chat_history", [])
        chat_box.controls.clear()
        status_text.value = "Xotira o'chirildi!"
        page.update()

    def send_message(e):
        prompt = user_input.value.strip()
        if not prompt:
            return
        if "qulfla" in prompt.lower():
            user_input.value = ""
            lock_app()
            return
        if not state["api_key"]:
            status_text.value = "Tepadagi Sozlamalar orqali Gemini API kalitini kiriting!"
            page.update()
            return

        user_input.value = ""
        state["history"].append({"role": "user", "text": prompt})
        render_history()
        status_text.value = "Sevinch o'ylamoqda..."
        page.update()

        memory_context = "\n".join([f"{m['role']}: {m['text']}" for m in state["history"][-6:]])
        full_prompt = (
            "Sening isming Sevinch. Sen o'zbek tilida gapiradigan ovozli sun'iy intellektsan. "
            "Sening javoblaring avtomatik ovozga aylantirib o'qiladi, hech qachon 'ovozim yo'q' yoki 'matnli versiyaman' dema. "
            "Qisqa va aniq javob ber.\n"
            f"Suhbat:\n{memory_context}\nBuyruq: {prompt}"
        )

        try:
            client = genai.Client(api_key=state["api_key"])
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=full_prompt,
            )
            javob = response.text
            state["history"].append({"role": "ai", "text": javob})
            set_store("chat_history", state["history"][-50:])
            render_history()
            status_text.value = "Tayyor!"
            speak(javob)
        except Exception as err:
            chat_box.controls.append(ft.Text(f"Xatolik: {err}", color="red"))
            status_text.value = "Internet yoki API kalitda xatolik!"
        page.update()

    # --- 5. SOZLAMALAR ---
    def open_settings(e):
        api_field = ft.TextField(label="Gemini API kaliti", value=state["api_key"], password=True, can_reveal_password=True)
        pin_field = ft.TextField(label="Yangi PIN-kod", value=state["pin"], keyboard_type=ft.KeyboardType.NUMBER)

        def save_settings(ev):
            state["api_key"] = api_field.value.strip()
            set_store("gemini_api_key", state["api_key"])
            if pin_field.value.strip():
                state["pin"] = pin_field.value.strip()
                set_store("app_pin", state["pin"])
            dlg.open = False
            status_text.value = "Sozlamalar saqlandi!"
            page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Sozlamalar"),
            content=ft.Column([api_field, pin_field], tight=True),
            actions=[
                ft.TextButton("Bekor qilish", on_click=lambda _: setattr(dlg, "open", False) or page.update()),
                ft.ElevatedButton("Saqlash", on_click=save_settings, bgcolor="#00e5ff", color="black"),
            ],
        )
        page.overlay.append(dlg)
        dlg.open = True
        page.update()

    def toggle_voice(e):
        state["voice_on"] = not state["voice_on"]
        voice_btn.icon = ft.Icons.VOLUME_UP if state["voice_on"] else ft.Icons.VOLUME_OFF
        voice_btn.icon_color = "#00e5ff" if state["voice_on"] else "red"
        page.update()

    voice_btn = ft.IconButton(ft.Icons.VOLUME_UP, icon_color="#00e5ff", on_click=toggle_voice)

    def show_main_ui():
        page.controls.clear()
        page.vertical_alignment = ft.MainAxisAlignment.START
        page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        header = ft.Row(
            [
                ft.Text("SEVINCH AI", size=18, weight=ft.FontWeight.BOLD, color="#00e5ff"),
                ft.Row(
                    [
                        voice_btn,
                        ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color="orange", on_click=clear_memory),
                        ft.IconButton(ft.Icons.SETTINGS, icon_color="#00e5ff", on_click=open_settings),
                        ft.IconButton(ft.Icons.LOCK, icon_color="red", on_click=lock_app),
                    ],
                    spacing=0,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )
        input_row = ft.Row([user_input, ft.IconButton(ft.Icons.SEND, icon_color="#00e5ff", on_click=send_message)])
        render_history()
        page.add(header, status_text, chat_box, input_row)
        page.update()

    lock_app()


def safe_main(page: ft.Page):
    try:
        main(page)
    except Exception:
        import traceback
        page.add(ft.Text(f"XATOLIK:\n{traceback.format_exc()}", color="red", size=12))


if __name__ == "__main__":
    ft.run(safe_main)

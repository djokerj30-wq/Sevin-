import flet as ft
from google import genai
from gtts import gTTS
import base64
import io

def main(page: ft.Page):
    page.title = "Sevinch AI - Jarvis"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0a0e17"
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    saved_key = page.client_storage.get("gemini_api_key") or ""
    api_input = ft.TextField(label="Gemini API kalitingizni kiriting", value=saved_key, password=True, can_reveal_password=True, border_color="#00e5ff")
    
    status_text = ft.Text("Salom! Men Sevinchman. Savolingizni yozing:", size=18, color="#00e5ff", text_align=ft.TextAlign.CENTER)
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True)
    user_input = ft.TextField(hint_text="Buyruq yoki savol yozing...", expand=True, border_color="#00e5ff")
    audio_player = ft.Audio(autoplay=True)
    page.overlay.append(audio_player)

    def save_key(e):
        page.client_storage.set("gemini_api_key", api_input.value.strip())
        status_text.value = "API kaliti saqlandi! Endi savol bering."
        page.update()

    def speak(text):
        try:
            tts = gTTS(text=text, lang='tr')
            fp = io.BytesIO()
            tts.write_to_fp(fp)
            fp.seek(0)
            b64 = base64.b64encode(fp.read()).decode()
            audio_player.src_base64 = b64
            audio_player.update()
        except Exception:
            pass

    def send_message(e):
        key = api_input.value.strip()
        if not key:
            status_text.value = "Avval tepaga API kalitingizni kiriting!"
            page.update()
            return
        prompt = user_input.value.strip()
        if not prompt:
            return
        user_input.value = ""
        chat_box.controls.append(ft.Text(f"Siz: {prompt}", color="white", weight=ft.FontWeight.BOLD))
        status_text.value = "Sevinch o'ylamoqda..."
        page.update()

        try:
            client = genai.Client(api_key=key)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"Sen o'zbek tilida gapiradigan aqlli Jarvis yordamchisan. Isming Sevinch. Qisqa va aniq javob ber. Savol: {prompt}"
            )
            javob = response.text
            chat_box.controls.append(ft.Text(f"Sevinch: {javob}", color="#00e5ff"))
            status_text.value = "Tayyor!"
            speak(javob)
        except Exception as err:
            chat_box.controls.append(ft.Text(f"Xatolik: {err}", color="red"))
            status_text.value = "Internet yoki API kalitda xatolik!"
        page.update()

    save_btn = ft.ElevatedButton("Saqlash", on_click=save_key)
    send_btn = ft.IconButton(icon=ft.Icons.SEND, icon_color="#00e5ff", on_click=send_message)

    page.add(
        ft.Row([api_input, save_btn]),
        ft.Icon(ft.Icons.GRAPHIC_EQ, size=50, color="#00e5ff"),
        status_text,
        ft.Divider(color="#1f2937"),
        chat_box,
        ft.Row([user_input, send_btn])
    )

ft.app(target=main)



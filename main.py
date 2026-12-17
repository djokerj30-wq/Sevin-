import base64
import io
import json
from PIL import Image, ImageOps
import docx
from fpdf import FPDF
from google import genai
from gtts import gTTS
import openpyxl
import flet as ft

# Boshlang'ich kirish paroli (PIN-kod) - xohlasangiz o'zgartiring
DEFAULT_PIN = "1234"


def main(page: ft.Page):
    page.title = "Sevinch AI - Jarvis"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#070b14"
    page.padding = 12

    # --- 1. XOTIRA VA SOZLAMALARNI YUKLASH ---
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
        "attached_file": None,
        "attached_name": "",
        "locked": True,
        "device_ip": get_store("device_ip", "192.168.1.100"),
        "cam_url": get_store("cam_url", ""),
    }

    # --- OVOZ CHIQARISH (TTS) ---
    audio_player = None
    try:
        audio_player = ft.Audio(autoplay=True)
        page.overlay.append(audio_player)
    except Exception:
        pass

    def speak(text):
        if not audio_player:
            return
        try:
            tts = gTTS(text=text[:300], lang="tr")
            fp = io.BytesIO()
            tts.write_to_fp(fp)
            fp.seek(0)
            audio_player.src_base64 = base64.b64encode(fp.read()).decode()
            audio_player.update()
        except Exception:
            pass
    from voice import setup_voice
    speak = setup_voice(page)

    # --- 2. QULFLANGAN EKRAN (PIN-KOD VA FAVQULODDA QULF) ---
    pin_input = ft.TextField(
        label="PIN-kodni kiriting (Boshlang'ich: 1234)",
        password=True,
        can_reveal_password=True,
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        border_color="#00e5ff",
        width=260,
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
            ft.Text(
                "SEVINCH AI — HIMOYA REJIMI",
                size=20,
                weight=ft.FontWeight.BOLD,
                color="#00e5ff",
            ),
            ft.Text(
                "Tizim qulflangan. Kirish uchun parolni tering:",
                size=13,
                color="grey",
            ),
            pin_input,
            pin_error,
            ft.ElevatedButton(
                "Qulfni ochish",
                on_click=unlock_app,
                bgcolor="#00e5ff",
                color="black",
            ),
        )
        page.update()

    # --- 3. ASOSIY JARVIS INTERFEYSI ---
    status_text = ft.Text(
        "Tizim tayyor. Buyruq bering!", size=14, color="#00e5ff"
    )
    file_badge = ft.Text("", size=12, color="#69f0ae")
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    user_input = ft.TextField(
        hint_text="Savol, g'oya yoki buyruq...",
        expand=True,
        border_color="#00e5ff",
        multiline=True,
        min_lines=1,
        max_lines=3,
    )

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
        status_text.value = "Xotira to'liq o'chirildi!"
        page.update()

    # --- 4. FAYLLARGA ISHLOV BERISH (+ TUGMASI) ---
    def process_file_result(e: ft.FilePickerResultEvent):
        if not e.files:
            return
        f = e.files[0]
        state["attached_file"] = f.path
        state["attached_name"] = f.name
        file_badge.value = f"Biriktirildi: {f.name}"
        status_text.value = (
            f"'{f.name}' yuklandi. Buyruq yozing (masalan: PDF qil, tahlil qil)."
        )
        page.update()

    file_picker = ft.FilePicker(on_result=process_file_result)
    page.overlay.append(file_picker)

    def handle_local_file_tools(prompt, path, name):
        lower_p = prompt.lower()
        ext = name.lower().split(".")[-1] if "." in name else ""

        # Wordni PDF qilish
        if ext == "docx" and "pdf" in lower_p:
            doc = docx.Document(path)
            pdf = FPDF()
            pdf.add_page()
            pdf.set_font("Arial", size=12)
            for p in doc.paragraphs:
                clean_txt = p.text.encode("latin-1", "replace").decode(
                    "latin-1"
                )
                pdf.multi_cell(0, 8, clean_txt)
            out_path = path.replace(".docx", "_sevinch.pdf")
            pdf.output(out_path)
            return f"Word hujjat PDF formatiga o'tkazildi: {out_path}"

        # Excel faylni o'qish va tahlil qilish
        if ext in ["xlsx", "xls"]:
            wb = openpyxl.load_workbook(path, data_only=True)
            sheet = wb.active
            rows_data = []
            for row in list(sheet.iter_rows(values_only=True))[:15]:
                rows_data.append(str(row))
            return "Excel ma'lumotlari:\n" + "\n".join(rows_data)

        # Word matnini o'qish
        if ext == "docx":
            doc = docx.Document(path)
            return "\n".join([p.text for p in doc.paragraphs[:25]])

        # Rasmga ishlov berish (oq-qora, aylantirish)
        if ext in ["png", "jpg", "jpeg", "webp"]:
            img = Image.open(path)
            if "oq-qora" in lower_p or "qora" in lower_p:
                out_img = ImageOps.grayscale(img)
                out_path = path + "_bw.jpg"
                out_img.save(out_path)
                return f"Rasm oq-qora formatga o'tkazildi va saqlandi: {out_path}"
            if "aylantir" in lower_p:
                out_img = img.rotate(90, expand=True)
                out_path = path + "_rot.jpg"
                out_img.save(out_path)
                return f"Rasm 90 darajaga aylantirildi: {out_path}"
            return f"Rasm yuklandi ({img.size[0]}x{img.size[1]} piksel)."

        return ""

    # --- 5. XABAR VA BUYRUQLARNI YUBORISH ---
    def send_message(e):
        prompt = user_input.value.strip()
        if not prompt:
            return

        # Maxsus tezkor buyruq: Qulflash
        if "qulfla" in prompt.lower() or "blokla" in prompt.lower():
            user_input.value = ""
            lock_app()
            return

        if not state["api_key"]:
            status_text.value = (
                "Tepadagi Sozlamalar (⚙️) orqali Gemini API kalitini kiriting!"
            )
            page.update()
            return

        user_input.value = ""
        state["history"].append({"role": "user", "text": prompt})
        render_history()
        status_text.value = "Sevinch tahlil qilmoqda..."
        page.update()

        file_context = ""
        if state["attached_file"]:
            try:
                file_context = handle_local_file_tools(
                    prompt, state["attached_file"], state["attached_name"]
                )
            except Exception as fe:
                file_context = f"Fayl qayta ishlash natijasi: {fe}"
            state["attached_file"] = None
            state["attached_name"] = ""
            file_badge.value = ""

        # Oxirgi xotirani kontekst sifatida berish
        memory_context = "\n".join(
            [f"{m['role']}: {m['text']}" for m in state["history"][-6:]]
        )
        full_prompt = (
            "Sen o'zbek tilida gapiradigan Jarvis darajasidagi aqlli sun'iy intellekt — Sevinchsan. "
            "Foydalanuvchining g'oyalariga ishlov ber, hujjat va jadvallarda yordam ber. "
            f"\nOldingi suhbat xotirasi:\n{memory_context}\n"
            f"\nBiriktirilgan fayl natijasi:\n{file_context}\n"
            f"\nYangi buyruq: {prompt}"
        )

        try:
            client = genai.Client(api_key=state["api_key"])
            response = client.models.generate_content(
                model="gemini-2.5-flash", contents=full_prompt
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

    # --- 6. SOZLAMALAR, QURILMALAR VA KAMERA OYNASI ---
    def open_settings(e):
        api_field = ft.TextField(
            label="Gemini API kaliti",
            value=state["api_key"],
            password=True,
            can_reveal_password=True,
        )

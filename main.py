import os
import re
import json
import time
import base64
import asyncio
import datetime
import urllib.request
import edge_tts
import flet as ft
from google import genai
from pdf2docx import Converter
from docx import Document
from fpdf import FPDF

DEFAULT_PIN = "1234"


def get_output_dir():
    android_dl = "/storage/emulated/0/Download"
    if os.path.exists(android_dl) and os.access(android_dl, os.W_OK):
        return android_dl
    return os.environ.get("FLET_APP_STORAGE_TEMP", ".")


def pdf_to_word(pdf_path):
    base_name = os.path.splitext(os.path.basename(pdf_path))[0]
    out_path = os.path.join(get_output_dir(), f"{base_name}_tayyor.docx")
    cv = Converter(pdf_path)
    cv.convert(out_path)
    cv.close()
    return out_path


def word_to_pdf(docx_path):
    base_name = os.path.splitext(os.path.basename(docx_path))[0]
    out_path = os.path.join(get_output_dir(), f"{base_name}_tayyor.pdf")
    doc = Document(docx_path)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    usable_width = pdf.w - pdf.l_margin - pdf.r_margin
    for para in doc.paragraphs:
        text_line = para.text.strip()
        if not text_line:
            pdf.ln(5)
            continue
        clean_line = text_line.encode("latin-1", "replace").decode("latin-1")
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(usable_width, 8, txt=clean_line)
    pdf.output(out_path)
    return out_path


def rasm_to_word(img_path, api_key):
    base_name = os.path.splitext(os.path.basename(img_path))[0]
    out_path = os.path.join(get_output_dir(), f"{base_name}_rasmdan.docx")
    client = genai.Client(api_key=api_key)
    uploaded = client.files.upload(file=img_path)
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            uploaded,
            "Ushbu rasmdagi barcha matnlarni xatosiz, o'z holicha (kirill bo'lsa kirill, lotin bo'lsa lotin) matn ko'rinishida yozib ber. Ortiqcha izoh qo'shma.",
        ],
    )
    doc = Document()
    for line in response.text.split("\n"):
        doc.add_paragraph(line)
    doc.save(out_path)
    return out_path


def create_word_from_text(title_hint, content_text):
    safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", title_hint)[:30].strip("_") or "Sevinch_hujjat"
    out_path = os.path.join(get_output_dir(), f"{safe_name}_{int(time.time())}.docx")
    doc = Document()
    for line in content_text.split("\n"):
        clean = line.replace("**", "").replace("###", "").replace("##", "").replace("#", "")
        doc.add_paragraph(clean)
    doc.save(out_path)
    return out_path


def check_security_risk(text):
    t = text.lower()
    urls = re.findall(r"(https?://[^\s]+|www\.[^\s]+|[a-z0-9-]+\.(?:xyz|top|club|online|site|tk|ml|ga|cf|icu|click|link|info|uz|ru|com)(?:/[^\s]*)?)", t)
    scam_keywords = [
        "karta raqam", "pin kod", "sms kod", "tasdiqlash kodi", "pul yutdingiz",
        "sovrin", "yutuq", "tekin pul", "aksiyada yutdingiz", "plastik karta",
        "cvv", "parolni kiriting", "hisobingiz bloklandi", "uzcard", "humo",
        "click", "payme", "sovg'a", "konkurs", "havola orqali o'ting", "mukofot"
    ]
    danger_domains = [".xyz", ".top", ".tk", ".ml", ".ga", ".cf", ".icu", ".click", "bit.ly", "tinyurl", "t.me/+"]

    reasons = []
    if urls:
        for u in urls:
            if any(d in u for d in danger_domains) or u.startswith("http://"):
                reasons.append(f"Shubhali yoki himoyalanmagan havola aniqlandi: {u}")
            elif any(k in t for k in scam_keywords):
                reasons.append(f"Firibgarlik xabariga o'xshash havola: {u}")

    matched_words = [w for w in scam_keywords if w in t]
    if len(matched_words) >= 2:
        reasons.append(f"Firibgarlik belgilari mavjud ({', '.join(matched_words[:3])})")

    if reasons:
        return (
            "DIQQAT! XAVF OGOHLANTIRISHI:\n"
            + "\n".join(f"- {r}" for r in reasons)
            + "\nTavsiya: Ushbu havolaga kirmang, SMS kod va karta ma'lumotlaringizni hech kimga bermang!"
        )
    return None


def get_weather_and_alerts(lat=37.94, lon=67.57, region_name="Surxondaryo"):
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,wind_speed_10m,precipitation,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,wind_speed_10m_max,precipitation_sum"
        "&timezone=auto&forecast_days=2"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "SevinchAI/1.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    curr = data.get("current", {})
    daily = data.get("daily", {})
    temp = curr.get("temperature_2m", "?")
    wind = curr.get("wind_speed_10m", 0)
    precip = curr.get("precipitation", 0)

    max_winds = daily.get("wind_speed_10m_max", [0])
    min_temps = daily.get("temperature_2m_min", [0])
    max_temps = daily.get("temperature_2m_max", [0])
    precip_sums = daily.get("precipitation_sum", [0])

    warnings = []
    if wind >= 35 or (max_winds and max_winds[0] >= 40):
        warnings.append(f"Kuchli shamol va chang xavfi! Shamol tezligi {max(wind, max_winds[0])} km/soat gacha yetishi mumkin.")
    if min_temps and min_temps[0] <= -5:
        warnings.append(f"Kuchli sovuq ogohlantirishi! Harorat {min_temps[0]}°C gacha tushadi.")
    if max_temps and max_temps[0] >= 40:
        warnings.append(f"Anomal issiq xavfi! Harorat +{max_temps[0]}°C gacha ko'tariladi.")
    if precip >= 5 or (precip_sums and precip_sums[0] >= 15):
        warnings.append(f"Kuchli yog'ingarchilik va sel xavfi ehtimoli bor ({precip_sums[0]} mm).")

    summary = (
        f"{region_name} hududida hozirgi ob-havo:\n"
        f"- Harorat: {temp}°C (bugun {min_temps[0]}°C ... {max_temps[0]}°C)\n"
        f"- Shamol tezligi: {wind} km/soat\n"
        f"- Yog'ingarchilik: {precip} mm"
    )
    if warnings:
        summary += "\n\nOB-HAVO XAVFI OGOHLANTIRISHI:\n" + "\n".join(f"! {w}" for w in warnings)
    else:
        summary += "\n\nHozircha tabiiy va ob-havo xavfi aniqlanmadi, vaziyat barqaror."

    return summary, len(warnings) > 0


async def main(page: ft.Page):
    page.title = "Sevinch AI - Jarvis"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#070b14"
    page.padding = 12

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
        "attached_file": None,
    }

    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_holder = {"player": None}

    status_text = ft.Text("Tizim tayyor. Buyruq bering!", size=13, color="#00e5ff")
    alert_banner = ft.Container(
        content=ft.Text("", color="white", size=13, weight=ft.FontWeight.BOLD),
        bgcolor="#b71c1c",
        padding=8,
        border_radius=8,
        visible=False,
    )
    file_badge = ft.Text("", size=12, color="#69f0ae")
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    user_input = ft.TextField(
        hint_text="Savol, buyruq yoki shubhali xabarni tashlang...",
        expand=True,
        border_color="#00e5ff",
        on_submit=lambda e: page.run_task(send_message, e),
    )

    async def speak(text):
        if not state["voice_on"] or not text:
            return
        try:
            clean_text = str(text).replace("*", "").replace("#", "").replace("`", "")[:450]
            audio_file = os.path.join(temp_dir, f"sevinch_{int(time.time() * 1000)}.mp3")

            communicate = edge_tts.Communicate(clean_text, "uz-UZ-MadinaNeural")
            await communicate.save(audio_file)

            with open(audio_file, "rb") as f:
                b64_audio = base64.b64encode(f.read()).decode("utf-8")

            try:
                os.remove(audio_file)
            except Exception:
                pass

            import flet_audio as fta
            if audio_holder["player"] is None:
                audio_holder["player"] = fta.Audio(src_base64=b64_audio, autoplay=True)
                page.services.append(audio_holder["player"])
                page.update()
            else:
                audio_holder["player"].src_base64 = b64_audio
                audio_holder["player"].autoplay = True
                page.update()
                await audio_holder["player"].play()
        except Exception:
            pass

    async def run_startup_weather_check():
        try:
            weather_msg, has_danger = await asyncio.to_thread(get_weather_and_alerts)
            if has_danger:
                alert_banner.content.value = "DIQQAT! Hududingizda noqulay ob-havo xavfi aniqlandi. Batafsil ko'rish uchun 'ob-havo' deb yozing."
                alert_banner.visible = True
                page.update()
                await speak("Diqqat! Hududingizda noqulay ob-havo xavfi aniqlandi.")
        except Exception:
            pass

    async def try_open_app_or_url(prompt_lower):
        apps = {
            "telegram": ("tg://resolve", "https://t.me"),
            "teligram": ("tg://resolve", "https://t.me"),
            "youtube": ("vnd.youtube://", "https://www.youtube.com"),
            "yutub": ("vnd.youtube://", "https://www.youtube.com"),
            "instagram": ("instagram://app", "https://www.instagram.com"),
            "whatsapp": ("whatsapp://send", "https://wa.me"),
            "google": ("https://www.google.com", "https://www.google.com"),
            "brauzer": ("https://www.google.com", "https://www.google.com"),
        }
        for key, (deep_link, web_link) in apps.items():
            if key in prompt_lower:
                try:
                    await page.launch_url(deep_link)
                    return f"{key.capitalize()} ilovasi ochildi!"
                except Exception:
                    try:
                        await page.launch_url(web_link)
                        return f"{key.capitalize()} brauzerda ochildi!"
                    except Exception:
                        return None
        return None

    async def handle_file_pick(action_type, extensions):
        try:
            picker = ft.FilePicker()
            files = await picker.pick_files(allow_multiple=False, allowed_extensions=extensions)
            if not files:
                return
            file_path = files[0].path
            file_name = files[0].name

            if action_type == "pdf2word":
                status_text.value = "PDF Wordga aylantirilmoqda..."
                page.update()
                out = await asyncio.to_thread(pdf_to_word, file_path)
                file_badge.value = f"Saqlandi: {out}"
                status_text.value = "PDF muvaffaqiyatli Word bo'ldi!"
                await speak("Fayl Word formatiga o'tkazildi.")

            elif action_type == "word2pdf":
                status_text.value = "Word PDFga aylantirilmoqda..."
                page.update()
                out = await asyncio.to_thread(word_to_pdf, file_path)
                file_badge.value = f"Saqlandi: {out}"
                status_text.value = "Word muvaffaqiyatli PDF bo'ldi!"
                await speak("Hujjat PDF formatiga o'tkazildi.")

            elif action_type == "rasm2word":
                if not state["api_key"]:
                    status_text.value = "Avval Sozlamalardan Gemini API kalitini kiriting!"
                    page.update()
                    return
                status_text.value = "Rasmdagi matn o'qilmoqda..."
                page.update()
                out = await asyncio.to_thread(rasm_to_word, file_path, state["api_key"])
                file_badge.value = f"Saqlandi: {out}"
                status_text.value = "Rasmdan Word tayyorlandi!"
                await speak("Rasmdagi matn o'qilib, Word faylga saqlandi.")

            else:
                state["attached_file"] = file_path
                file_badge.value = f"Biriktirildi: {file_name}"
                status_text.value = "Fayl tayyor! Endi pastga savol yozib yuboring."
        except Exception as err:
            status_text.value = f"Fayl xatosi: {err}"
        page.update()

    plus_menu = ft.PopupMenuButton(
        icon=ft.Icons.ADD_CIRCLE_OUTLINE,
        icon_color="#00e5ff",
        icon_size=28,
        tooltip="Fayl yuklash va aylantirish",
        items=[
            ft.PopupMenuItem(
                content=ft.Text("AI ga fayl/rasm yuborish"),
                on_click=lambda _: page.run_task(handle_file_pick, "ai_attach", ["jpg", "jpeg", "png", "pdf", "txt"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("PDF -> Word qilish"),
                on_click=lambda _: page.run_task(handle_file_pick, "pdf2word", ["pdf"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("Word -> PDF qilish"),
                on_click=lambda _: page.run_task(handle_file_pick, "word2pdf", ["docx"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("Rasm -> Word qilish"),
                on_click=lambda _: page.run_task(handle_file_pick, "rasm2word", ["jpg", "jpeg", "png"]),
            ),
        ],
    )

    pin_input = ft.TextField(
        label="PIN-kod (1234)",
        password=True,
        can_reveal_password=True,
        keyboard_type=ft.KeyboardType.NUMBER,
        text_align=ft.TextAlign.CENTER,
        border_color="#00e5ff",
        width=250,
        on_submit=lambda e: page.run_task(unlock_app, e),
    )
    pin_error = ft.Text("", color="red", size=14)

    async def unlock_app(e=None):
        if pin_input.value.strip() == state["pin"]:
            state["locked"] = False
            pin_input.value = ""
            pin_error.value = ""
            show_main_ui()
            await speak("Xush kelibsiz! Tizim faollashtirildi.")
            page.run_task(run_startup_weather_check)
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
            ft.Button("Qulfni ochish", on_click=lambda e: page.run_task(unlock_app, e), bgcolor="#00e5ff", color="black"),
        )
        page.update()

    def render_history():
        chat_box.controls.clear()
        for item in state["history"][-30:]:
            is_user = item.get("role") == "user"
            is_alert = item.get("alert", False)
            chat_box.controls.append(
                ft.Container(
                    content=ft.Text(
                        f"{'Siz' if is_user else 'Sevinch'}: {item.get('text')}",
                        color="white" if (is_user or is_alert) else "#00e5ff",
                        size=14,
                    ),
                    bgcolor="#7f1d1d" if is_alert else ("#111827" if is_user else "#0d1f2d"),
                    padding=10,
                    border_radius=10,
                )
            )

    def clear_memory(e):
        state["history"] = []
        set_store("chat_history", [])
        chat_box.controls.clear()
        file_badge.value = ""
        alert_banner.visible = False
        status_text.value = "Xotira o'chirildi!"
        page.update()

    def toggle_voice(e):
        state["voice_on"] = not state["voice_on"]
        e.control.icon = ft.Icons.VOLUME_UP if state["voice_on"] else ft.Icons.VOLUME_OFF
        status_text.value = "Ovoz yoqildi" if state["voice_on"] else "Ovoz o'chirildi"
        page.update()

    def open_settings(e):
        api_field = ft.TextField(
            label="Gemini API kaliti",
            value=state["api_key"],
            password=True,
            can_reveal_password=True,
            border_color="#00e5ff",
        )
        new_pin_field = ft.TextField(
            label="Yangi PIN-kod",
            value=state["pin"],
            keyboard_type=ft.KeyboardType.NUMBER,
            border_color="#00e5ff",
        )

        def save_settings(ev):
            state["api_key"] = api_field.value.strip()
            set_store("gemini_api_key", state["api_key"])
            if new_pin_field.value.strip():
                state["pin"] = new_pin_field.value.strip()
                set_store("app_pin", state["pin"])
            page.pop_dialog()
            status_text.value = "Sozlamalar saqlandi!"
            page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Sozlamalar", color="#00e5ff"),
            content=ft.Column([api_field, new_pin_field], tight=True, spacing=12),
            actions=[
                ft.TextButton("Bekor qilish", on_click=lambda ev: page.pop_dialog()),
                ft.Button("Saqlash", on_click=save_settings, bgcolor="#00e5ff", color="black"),
            ],
        )
        page.show_dialog(dlg)

    async def send_message(e=None):
        prompt = user_input.value.strip()
        if not prompt and not state["attached_file"]:
            return

        p_low = prompt.lower()
        if "qulfla" in p_low:
            user_input.value = ""
            lock_app()
            return

        if "to'xta" in p_low or "tuxta" in p_low:
            user_input.value = ""
            if audio_holder["player"] is not None:
                try:
                    await audio_holder["player"].pause()
                except Exception:
                    pass
            state["history"].append({"role": "user", "text": prompt})
            state["history"].append({"role": "model", "text": "Tushundim, jarayon to'xtatildi."})
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = "To'xtatildi."
            page.update()
            return

        # 1-XAVF TEKSHIRUVI: Shubhali havolalar va SMS firibgarlik
        sec_warning = check_security_risk(prompt)
        if sec_warning:
            user_input.value = ""
            alert_banner.content.value = "XAVFSIZLIK OGOHLANTIRISHI: Shubhali havola yoki firibgarlik xabari aniqlandi!"
            alert_banner.visible = True
            state["history"].append({"role": "user", "text": prompt})
            state["history"].append({"role": "model", "text": sec_warning, "alert": True})
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = "Xavf aniqlandi!"
            page.update()
            await speak("Diqqat! Xavf ogohlantirishi! Bu shubhali havola yoki firibgarlik xabari bo'lishi mumkin. Unga kirmang!")
            return

        # 3-XAVF TEKSHIRUVI: Ob-havo va tabiiy xavflar
        if any(w in p_low for w in ["ob-havo", "ob havo", "shamol", "chang", "xavf bormi", "harorat", "yomg'ir", "qor"]):
            user_input.value = ""
            state["history"].append({"role": "user", "text": prompt})
            render_history()
            status_text.value = "Ob-havo va tabiiy xavflar tekshirilmoqda..."
            page.update()
            try:
                w_msg, has_danger = await asyncio.to_thread(get_weather_and_alerts)
                if has_danger:
                    alert_banner.content.value = "OB-HAVO XAVFI OGOHLANTIRISHI!"
                    alert_banner.visible = True
                state["history"].append({"role": "model", "text": w_msg, "alert": has_danger})
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = "Ob-havo tekshirildi."
                page.update()
                await speak(w_msg)
                return
            except Exception:
                pass

        if any(w in p_low for w in ["och", "ishga tushir", "kir"]):
            opened_msg = await try_open_app_or_url(p_low)
            if opened_msg:
                user_input.value = ""
                state["history"].append({"role": "user", "text": prompt})
                state["history"].append({"role": "model", "text": opened_msg})
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = opened_msg
                page.update()
                await speak(opened_msg)
                return

        if not state["api_key"]:
            status_text.value = "Avval Sozlamalardan Gemini API kalitini kiriting!"
            page.update()
            return

        attached_path = state["attached_file"]
        display_prompt = prompt if prompt else f"Fayl: {os.path.basename(attached_path)}"
        state["history"].append({"role": "user", "text": display_prompt})
        render_history()
        user_input.value = ""
        state["attached_file"] = None
        file_badge.value = ""
        status_text.value = "Sevinch o'ylamoqda..."
        page.update()

        wants_word = any(w in p_low for w in ["word", "vord", "docx", "fayl qilib", "faylga", "hujjat qilib"])

        def _ask_gemini():
            client = genai.Client(api_key=state["api_key"])
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

            recent_turns = state["history"][-10:]
            context_lines = []
            for turn in recent_turns[:-1]:
                who = "Foydalanuvchi" if turn.get("role") == "user" else "Sevinch"
                context_lines.append(f"{who}: {turn.get('text')}")
            history_block = "\n".join(context_lines)

            sys_prompt = (
                f"Sening isming Sevinch. Sen foydalanuvchining shaxsiy o'zbekcha ovozli yordamchisisiz. "
                f"Hozirgi mahalliy sana va vaqt: {now_str}. "
                f"Oldingi suhbat kontekstini eslab qol va gapni mantiqan davom ettir. "
                f"Shuningdek, foydalanuvchi yuborgan xabar, rasm yoki faylda firibgarlik, zararli havola yoki xavf sezilsa darhol ogohlantir. "
                f"Agar foydalanuvchi Word/hujjat so'rasa, hujjat ichiga yoziladigan to'liq, tayyor matnni yozib ber (ilova uni avtomatik .docx faylga saqlaydi)."
            )

            contents = [sys_prompt]
            if history_block:
                contents.append(f"Oldingi suhbat tarixi:\n{history_block}")
            if attached_path:
                contents.append(client.files.upload(file=attached_path))
            contents.append(f"Foydalanuvchining hozirgi xabari: {prompt if prompt else 'Ushbu faylni tahlil qilib ber.'}")

            response = client.models.generate_content(model="gemini-3.5-flash-lite", contents=contents)
            return response.text or "Javob olinmadi."

        try:
            reply = await asyncio.to_thread(_ask_gemini)

            if wants_word and reply:
                saved_docx = await asyncio.to_thread(create_word_from_text, prompt[:25], reply)
                file_badge.value = f"Word fayl saqlandi: {saved_docx}"
                reply_display = f"{reply}\n\n[Tayyor Word fayl yuklamalar papkasiga saqlandi: {saved_docx}]"
            else:
                reply_display = reply

            state["history"].append({"role": "model", "text": reply_display})
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = "Tayyor!"
            page.update()
            await speak("Word fayl tayyorlab, yuklamalar papkasiga saqladim." if wants_word else reply)
        except Exception as err:
            status_text.value = f"Xatolik: {err}"
            page.update()

    def show_main_ui():
        page.controls.clear()
        page.vertical_alignment = ft.MainAxisAlignment.START
        page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        header = ft.Row([
            ft.Text("SEVINCH AI", size=18, weight=ft.FontWeight.BOLD, color="#00e5ff", expand=True),
            ft.IconButton(icon=ft.Icons.VOLUME_UP if state["voice_on"] else ft.Icons.VOLUME_OFF, icon_color="#00e5ff", on_click=toggle_voice),
            ft.IconButton(icon=ft.Icons.DELETE_OUTLINE, icon_color="#ff5252", on_click=clear_memory),
            ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="#00e5ff", on_click=open_settings),
            ft.IconButton(icon=ft.Icons.LOCK_OUTLINE, icon_color="#ffd740", on_click=lock_app),
        ])
        input_row = ft.Row([
            plus_menu,
            user_input,
            ft.IconButton(icon=ft.Icons.SEND, icon_color="#00e5ff", icon_size=28, on_click=lambda e: page.run_task(send_message, e)),
        ])
        render_history()
        page.add(header, alert_banner, status_text, file_badge, ft.Divider(color="#1e293b", height=1), chat_box, input_row)
        page.update()

    lock_app()


ft.run(main)

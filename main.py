import os
import re
import time
import json
import base64
import asyncio
import zipfile
import urllib.request
import urllib.parse
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

import edge_tts
import flet as ft
import flet_audio as fta
import flet_audio_recorder as far
from google import genai
from google.genai import types
from pdf2docx import Converter
from docx import Document
from fpdf import FPDF

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None


def get_output_dir():
    android_dl = "/storage/emulated/0/Download"
    if os.path.exists(android_dl) and os.access(android_dl, os.W_OK):
        return android_dl
    return os.environ.get("FLET_APP_STORAGE_TEMP", ".")


def build_clean_docx(text_content, out_path):
    paragraphs = []
    for raw_line in str(text_content).split("\n"):
        clean = xml_escape(raw_line.replace("**", "").replace("###", "").replace("##", "").replace("#", ""))
        paragraphs.append(f"<w:p><w:r><w:t xml:space=\"preserve\">{clean}</w:t></w:r></w:p>")
    body_xml = "".join(paragraphs) if paragraphs else "<w:p><w:r><w:t></w:t></w:r></w:p>"

    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>{body_xml}</w:body>
</w:document>"""

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
    return out_path


def extract_text_locally(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".txt":
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    elif ext == ".docx":
        doc = Document(file_path)
        return "\n".join([p.text for p in doc.paragraphs if p.text.strip()]).strip()
    elif ext == ".pdf":
        if PdfReader is None:
            return "PDF o'qish moduli (pypdf) o'rnatilmagan."
        reader = PdfReader(file_path)
        pages_txt = []
        for p in reader.pages[:15]:
            t = p.extract_text()
            if t:
                pages_txt.append(t)
        return "\n".join(pages_txt).strip()
    return ""


def inspect_apk_safety(apk_path):
    dangerous_perms = {
        b"READ_SMS": "SMS xabarlarni yashirin o'qish (bank kodlarini o'g'irlash xavfi)",
        b"RECEIVE_SMS": "Kelgan SMS xabarlarni tutib olish",
        b"SEND_SMS": "Sizning nomingizdan pullik SMS yuborish",
        b"BIND_ACCESSIBILITY_SERVICE": "Telefon ekranini to'liq boshqarish va parollarni kuzatish (eng xavfli ruxsat!)",
        b"SYSTEM_ALERT_WINDOW": "Boshqa ilovalar ustidan soxta oyna chiqarish",
        b"READ_CONTACTS": "Kontaktlar ro'yxatini ko'chirib olish",
        b"RECORD_AUDIO": "Mikrofon orqali yashirin ovoz yozish",
        b"CAMERA": "Kameradan yashirin foydalanish",
        b"READ_CALL_LOG": "Qo'ng'iroqlar tarixini o'qish",
        b"REQUEST_INSTALL_PACKAGES": "Boshqa noma'lum ilovalarni yashirin o'rnatish",
    }
    try:
        if not zipfile.is_zipfile(apk_path):
            return True, "DIQQAT, XAVF! Bu fayl haqiqiy APK emas yoki buzilgan. Uni o'rnatmang!"
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = zf.namelist()
            if "AndroidManifest.xml" not in names:
                return True, "DIQQAT, XAVF! Ilova tuzilmasi shubhali (Manifest topilmadi). O'rnatish tavsiya etilmaydi!"
            manifest_bytes = zf.read("AndroidManifest.xml")
            found = []
            for key, desc in dangerous_perms.items():
                if key in manifest_bytes:
                    found.append(desc)

            if len(found) >= 3 or b"BIND_ACCESSIBILITY_SERVICE" in manifest_bytes or b"READ_SMS" in manifest_bytes:
                reasons = "; ".join(found[:4])
                return True, f"DIQQAT, BU ILOVA XAVFLI! Unda quyidagi xavfli ruxsatlar aniqlandi: {reasons}. Ushbu ilovani o'rnatmaslikni maslahat beraman!"
            elif found:
                reasons = "; ".join(found)
                return False, f"Tekshiruv yakunlandi. Ilova o'rtacha ruxsatlar so'rayapti: {reasons}. Faqat ishonchli manbadan olgan bo'lsangiz o'rnating."
            else:
                return False, "Ilova tekshirildi: unda o'ta xavfli yashirin ruxsatlar topilmadi."
    except Exception as err:
        return True, f"APK faylni tekshirishda xatolik yuz berdi ({err}). Ehtiyot bo'ling!"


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
    usable_w = max(50, pdf.w - pdf.l_margin - pdf.r_margin)
    for para in doc.paragraphs:
        txt = para.text.strip()
        if not txt:
            pdf.ln(6)
            continue
        clean_line = txt.encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(usable_w, 8, txt=clean_line)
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
    return build_clean_docx(response.text or "", out_path)


def check_security_threat(text):
    t = text.lower()
    urls = re.findall(r"(https?://\S+|www\.\S+|\S+\.(?:xyz|top|click|site|online|club|tk|ml|ga|cf|gq|pw|cc|buzz|info|bid)\b\S*)", t)
    scam_keywords = [
        "karta raqam", "karta kod", "sms kod", "tasdiqlash kodi", "parolni yuboring",
        "pul yutdingiz", "yutuq chiqdi", "sovrin", "aksiya yutug", "hisobingiz blok",
        "tezkor o'tkazma", "klik kod", "payme kod", "uzcard kod", "humo kod",
        "cvv", "pin kod", "havola orqali o'ting", "ustiga bosing"
    ]
    found_words = [w for w in scam_keywords if w in t]
    risky_domains = [u for u in urls if any(ext in u for ext in [".xyz", ".top", ".click", ".site", ".tk", ".ml", ".ga", "http://", "bit.ly", "tinyurl"])]

    if risky_domains or (urls and found_words) or len(found_words) >= 2:
        reasons = []
        if risky_domains:
            reasons.append("shubhali yoki himoyalanmagan havola aniqlandi")
        if found_words:
            reasons.append(f"firibgarlikka xos so'zlar bor ({', '.join(found_words[:3])})")
        return True, "DIQQAT, XAVF! Ushbu xabarda " + " va ".join(reasons) + ". Hech qachon havolaga kirmang va karta yoki SMS kodlaringizni bermang!"
    return False, ""


def fetch_weather_alerts():
    try:
        url = "https://api.open-meteo.com/v1/forecast?latitude=37.94&longitude=67.57&current=temperature_2m,wind_speed_10m,weather_code&daily=temperature_2m_max,temperature_2m_min,wind_speed_10m_max,precipitation_sum&timezone=Asia%2FTashkent&forecast_days=1"
        req = urllib.request.urlopen(url, timeout=6)
        data = json.loads(req.read().decode("utf-8"))
        cur = data.get("current", {})
        daily = data.get("daily", {})

        temp = cur.get("temperature_2m", 0)
        wind = cur.get("wind_speed_10m", 0)
        max_t = (daily.get("temperature_2m_max") or [temp])[0]
        min_t = (daily.get("temperature_2m_min") or [temp])[0]
        max_wind = (daily.get("wind_speed_10m_max") or [wind])[0]
        rain = (daily.get("precipitation_sum") or [0])[0]

        warnings = []
        if max_wind >= 35 or wind >= 35:
            warnings.append(f"kuchli shamol va chang bo'roni xavfi (shamol {max_wind} km/soatgacha)")
        if max_t >= 40:
            warnings.append(f"anomal issiq ob-havo (+{max_t}°C gacha)")
        if min_t <= -5:
            warnings.append(f"kuchli sovuq va muzlama xavfi ({min_t}°C gacha)")
        if rain >= 15:
            warnings.append(f"kuchli yog'ingarchilik va sel xavfi ({rain} mm)")

        summary = f"Surxondaryoda hozir harorat {temp}°C, shamol {wind} km/soat (bugun {min_t}°C..+{max_t}°C)."
        if warnings:
            return True, "OB-HAVO OGOHLANTIRISHI: " + "; ".join(warnings) + ". " + summary
        return False, summary
    except Exception:
        return False, ""


def generate_image_file(prompt_text, api_key, temp_dir):
    out_file = os.path.join(temp_dir, f"sevinch_img_{int(time.time() * 1000)}.png")
    en_prompt = prompt_text
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            tr = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=f"Translate this image request into a clear, detailed English image generation prompt. Return ONLY the English prompt, nothing else: {prompt_text}",
            )
            if tr.text and tr.text.strip():
                en_prompt = tr.text.strip()
        except Exception:
            pass

    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            res = client.models.generate_images(
                model="imagen-3.0-generate-002",
                prompt=en_prompt,
                config=types.GenerateImagesConfig(number_of_images=1, output_mime_type="image/png"),
            )
            if res.generated_images:
                img_bytes = res.generated_images[0].image.image_bytes
                with open(out_file, "wb") as f:
                    f.write(img_bytes)
                return out_file
        except Exception:
            pass

    encoded = urllib.parse.quote(en_prompt)
    fallback_url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=768&nologo=true"
    req = urllib.request.Request(fallback_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read()
        if not data or len(data) < 500:
            raise RuntimeError("Rasm yuklanmadi")
        with open(out_file, "wb") as f:
            f.write(data)
    return out_file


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
        "history": get_store("chat_history", []),
        "voice_on": True,
        "attached_file": None,
        "last_reply": "",
        "recording": False,
        "rec_path": "",
        "is_speaking": False,
    }

    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_player = fta.Audio(autoplay=False)
    recorder = far.AudioRecorder()
    page.services.extend([audio_player, recorder])

    avatar_img = ft.Image(
        src="sevinch_jim.png",
        width=96,
        height=96,
        fit=ft.BoxFit.COVER,
        border_radius=48,
    )
    avatar_ring = ft.Container(
        content=avatar_img,
        width=102,
        height=102,
        border_radius=51,
        border=ft.Border.all(2, "#00e5ff"),
        alignment=ft.alignment.center,
    )

    status_text = ft.Text("Tizim tayyor. Buyruq bering!", size=13, color="#00e5ff")
    alert_banner = ft.Container(visible=False, bgcolor="#7f1d1d", padding=10, border_radius=8)
    file_badge = ft.Text("", size=12, color="#69f0ae")
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    user_input = ft.TextField(
        hint_text="Savol, buyruq yoki rasm...",
        expand=True,
        border_color="#00e5ff",
    )

    async def animate_avatar():
        toggle = False
        while state["is_speaking"]:
            toggle = not toggle
            avatar_img.src = "sevinch_gap.png" if toggle else "sevinch_jim.png"
            avatar_ring.border = ft.Border.all(3, "#69f0ae" if toggle else "#00e5ff")
            page.update()
            await asyncio.sleep(0.18)
        avatar_img.src = "sevinch_jim.png"
        avatar_ring.border = ft.Border.all(2, "#00e5ff")
        page.update()

    def on_audio_state_change(e):
        if str(getattr(e, "data", "")).lower() in ["completed", "stopped", "paused"]:
            state["is_speaking"] = False

    audio_player.on_state_changed = on_audio_state_change

    def show_alert(msg):
        alert_banner.content = ft.Row(
            [
                ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color="#fca5a5", size=24),
                ft.Text(msg, color="white", size=13, weight=ft.FontWeight.BOLD, expand=True),
                ft.IconButton(
                    icon=ft.Icons.CLOSE,
                    icon_color="white",
                    on_click=lambda _: hide_alert(),
                ),
            ]
        )
        alert_banner.visible = True
        page.update()

    def hide_alert():
        alert_banner.visible = False
        page.update()

    async def speak(text):
        if not state["voice_on"] or not text:
            return
        try:
            clean_text = str(text).replace("*", "").replace("#", "").replace("`", "")[:450]
            audio_file = os.path.join(temp_dir, f"sevinch_{int(time.time() * 1000)}.mp3")
            communicate = edge_tts.Communicate(clean_text, "uz-UZ-MadinaNeural")
            await communicate.save(audio_file)

            audio_player.src = audio_file
            audio_player.autoplay = True
            state["is_speaking"] = True
            page.run_task(animate_avatar)
            page.update()
            await asyncio.sleep(0.2)
            audio_player.play()

            est_duration = max(1.5, len(clean_text) * 0.065)
            await asyncio.sleep(est_duration)
            state["is_speaking"] = False
        except Exception as e:
            state["is_speaking"] = False
            status_text.value = f"Ovoz xatosi: {e}"
            page.update()

    async def stop_audio():
        state["is_speaking"] = False
        try:
            audio_player.pause()
        except Exception:
            pass

    async def open_in_office(file_path):
        try:
            if not os.path.exists(file_path):
                status_text.value = "Fayl topilmadi!"
                page.update()
                return
            uri = file_path if file_path.startswith("file://") else f"file://{file_path}"
            await page.launch_url(uri)
            status_text.value = f"Office dasturida ochildi: {os.path.basename(file_path)}"
        except Exception as err:
            status_text.value = f"Fayl manzili: {file_path} ({err})"
        page.update()

    async def save_copy_to_downloads(file_path):
        try:
            if not os.path.exists(file_path):
                status_text.value = "Manba fayl topilmadi!"
                page.update()
                return
            fname = os.path.basename(file_path)
            with open(file_path, "rb") as f:
                raw_bytes = f.read()
            saved = await ft.FilePicker().save_file(
                dialog_title="Faylni saqlash",
                file_name=fname,
                src_bytes=raw_bytes,
            )
            if saved:
                status_text.value = f"Saqlandi: {saved}"
            else:
                dl_path = os.path.join(get_output_dir(), fname)
                if os.path.abspath(file_path) != os.path.abspath(dl_path):
                    with open(dl_path, "wb") as out_f:
                        out_f.write(raw_bytes)
                status_text.value = f"Download papkasida saqlandi: {dl_path}"
        except Exception as err:
            status_text.value = f"Yuklash xatosi: {err}"
        page.update()

    def build_file_card(file_path, label_text):
        fname = os.path.basename(file_path)
        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.DESCRIPTION, color="#69f0ae", size=24),
                            ft.Column(
                                [
                                    ft.Text(label_text, color="#69f0ae", size=12, weight=ft.FontWeight.BOLD),
                                    ft.Text(fname, color="white", size=13),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                        ]
                    ),
                    ft.Row(
                        [
                            ft.Button(
                                content=ft.Text("Office da ochish"),
                                icon=ft.Icons.OPEN_IN_NEW,
                                bgcolor="#00e5ff",
                                color="black",
                                on_click=lambda _: page.run_task(open_in_office, file_path),
                            ),
                            ft.Button(
                                content=ft.Text("Yuklab olish"),
                                icon=ft.Icons.DOWNLOAD,
                                bgcolor="#1e293b",
                                color="#69f0ae",
                                on_click=lambda _: page.run_task(save_copy_to_downloads, file_path),
                            ),
                        ],
                        wrap=True,
                        spacing=8,
                    ),
                ],
                spacing=8,
            ),
            bgcolor="#0f2922",
            border=ft.Border.all(1, "#69f0ae"),
            padding=10,
            border_radius=10,
        )

    def build_image_card(img_path, caption_text):
        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(caption_text, color="#00e5ff", size=13, weight=ft.FontWeight.BOLD),
                    ft.Image(
                        src=img_path,
                        width=300,
                        height=300,
                        fit=ft.BoxFit.CONTAIN,
                        border_radius=8,
                    ),
                    ft.Button(
                        content=ft.Text("Rasmni yuklab olish"),
                        icon=ft.Icons.DOWNLOAD,
                        bgcolor="#00e5ff",
                        color="black",
                        on_click=lambda _: page.run_task(save_copy_to_downloads, img_path),
                    ),
                ],
                spacing=8,
            ),
            bgcolor="#0d1f2d",
            border=ft.Border.all(1, "#00e5ff"),
            padding=10,
            border_radius=10,
        )

    async def handle_file_action(action_type, extensions):
        try:
            files = await ft.FilePicker().pick_files(
                allow_multiple=False,
                allowed_extensions=extensions,
            )
            if not files:
                return
            file_path = files[0].path
            file_name = files[0].name

            if action_type == "apk_check":
                status_text.value = "APK xavfsizligi tekshirilmoqda..."
                page.update()
                is_danger, apk_msg = await asyncio.to_thread(inspect_apk_safety, file_path)
                if is_danger:
                    show_alert(apk_msg)
                state["history"].append({"role": "user", "text": f"APK tekshiruvi: {file_name}"})
                state["history"].append({"role": "model", "text": apk_msg})
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = "Tekshiruv tugadi!"
                page.update()
                await speak(apk_msg)

            elif action_type == "read_local":
                status_text.value = "Fayl matni o'qilmoqda..."
                page.update()
                extracted = await asyncio.to_thread(extract_text_locally, file_path)
                if not extracted:
                    extracted = "Fayldan matn topilmadi yoki fayl bo'sh."
                preview = extracted[:1500]
                reply_txt = f"Fayl mazmuni ({file_name}):\n\n{preview}"
                state["history"].append({"role": "user", "text": f"Faylni o'qi: {file_name}"})
                state["history"].append({"role": "model", "text": reply_txt})
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = "Fayl o'qildi!"
                page.update()
                await speak(extracted[:400])

            elif action_type == "pdf2word":
                status_text.value = "PDF Wordga aylantirilmoqda..."
                page.update()
                out = await asyncio.to_thread(pdf_to_word, file_path)
                file_badge.value = f"Tayyor: {os.path.basename(out)}"
                status_text.value = "PDF muvaffaqiyatli Word bo'ldi!"
                chat_box.controls.append(build_file_card(out, "PDF dan Wordga o'girildi"))
                page.update()
                await speak("Fayl Word formatiga o'tkazildi. Quyidagi tugma orqali Office dasturida ochishingiz mumkin.")

            elif action_type == "word2pdf":
                status_text.value = "Word PDFga aylantirilmoqda..."
                page.update()
                out = await asyncio.to_thread(word_to_pdf, file_path)
                file_badge.value = f"Tayyor: {os.path.basename(out)}"
                status_text.value = "Word muvaffaqiyatli PDF bo'ldi!"
                chat_box.controls.append(build_file_card(out, "Word dan PDFga o'girildi"))
                page.update()
                await speak("Hujjat PDF formatiga o'tkazildi. Quyidagi tugma orqali ochishingiz mumkin.")

            elif action_type == "rasm2word":
                if not state["api_key"]:
                    status_text.value = "Avval Sozlamalardan Gemini API kalitini kiriting!"
                    page.update()
                    return
                status_text.value = "Rasmdagi matn o'qilmoqda..."
                page.update()
                out = await asyncio.to_thread(rasm_to_word, file_path, state["api_key"])
                file_badge.value = f"Tayyor: {os.path.basename(out)}"
                status_text.value = "Rasmdan Word tayyorlandi!"
                chat_box.controls.append(build_file_card(out, "Rasmdan Word hujjati yaratildi"))
                page.update()
                await speak("Rasmdagi matn o'qilib, Word faylga saqlandi.")

            else:
                state["attached_file"] = file_path
                file_badge.value = f"Biriktirildi: {file_name}"
                ext = os.path.splitext(file_path)[1].lower()
                if ext in [".jpg", ".jpeg", ".png"]:
                    chat_box.controls.append(build_image_card(file_path, f"Yuklangan rasm: {file_name}"))
                status_text.value = "Fayl tayyor. Endi savol yozing!"
                page.update()
        except Exception as err:
            status_text.value = f"Fayl xatosi: {err}"
            page.update()

    plus_menu = ft.PopupMenuButton(
        icon=ft.Icons.ADD_CIRCLE_OUTLINE,
        icon_color="#00e5ff",
        icon_size=28,
        tooltip="Fayl yuklash va tekshirish",
        items=[
            ft.PopupMenuItem(
                content=ft.Text("AI ga fayl/rasm yuborish"),
                on_click=lambda _: page.run_task(handle_file_action, "ai_attach", ["jpg", "jpeg", "png", "pdf", "txt", "docx"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("APK xavfsizligini tekshirish"),
                on_click=lambda _: page.run_task(handle_file_action, "apk_check", ["apk"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("Faylni o'qish (PDF/Word/TXT)"),
                on_click=lambda _: page.run_task(handle_file_action, "read_local", ["pdf", "docx", "txt"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("PDF -> Word qilish"),
                on_click=lambda _: page.run_task(handle_file_action, "pdf2word", ["pdf"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("Word -> PDF qilish"),
                on_click=lambda _: page.run_task(handle_file_action, "word2pdf", ["docx"]),
            ),
            ft.PopupMenuItem(
                content=ft.Text("Rasm -> Word qilish"),
                on_click=lambda _: page.run_task(handle_file_action, "rasm2word", ["jpg", "jpeg", "png"]),
            ),
        ],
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
            if item.get("file_path") and os.path.exists(item.get("file_path")):
                chat_box.controls.append(build_file_card(item["file_path"], item.get("file_label", "Tayyor fayl")))
            if item.get("image_path") and os.path.exists(item.get("image_path")):
                chat_box.controls.append(build_image_card(item["image_path"], item.get("image_caption", "Yaratilgan rasm")))

    def clear_memory(e):
        state["history"] = []
        state["last_reply"] = ""
        set_store("chat_history", [])
        chat_box.controls.clear()
        file_badge.value = ""
        hide_alert()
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

        def save_settings(ev):
            state["api_key"] = api_field.value.strip()
            set_store("gemini_api_key", state["api_key"])
            page.pop_dialog()
            status_text.value = "Sozlamalar saqlandi!"
            page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Sozlamalar", color="#00e5ff"),
            content=ft.Column([api_field], tight=True, spacing=12),
            actions=[
                ft.TextButton("Bekor qilish", on_click=lambda ev: page.pop_dialog()),
                ft.Button(
                    content=ft.Text("Saqlash"),
                    on_click=save_settings,
                    bgcolor="#00e5ff",
                    color="black",
                ),
            ],
        )
        page.show_dialog(dlg)

    async def try_open_app_command(prompt_lower):
        apps = [
            (["telegram", "teligram"], "https://t.me/", "Telegram ochilmoqda."),
            (["instagram", "insta"], "https://www.instagram.com/", "Instagram ochilmoqda."),
            (["youtube", "yutub"], "https://m.youtube.com/", "YouTube ochilmoqda."),
            (["google", "gugl"], "https://www.google.com/", "Google ochilmoqda."),
            (["whatsapp", "vatsap"], "https://wa.me/", "WhatsApp ochilmoqda."),
        ]
        if any(w in prompt_lower for w in ["och", "ishga tushir", "kir"]):
            for keys, url, msg in apps:
                if any(k in prompt_lower for k in keys):
                    await page.launch_url(url)
                    return msg
        return None

    async def handle_voice_record(e):
        if not state["api_key"]:
            status_text.value = "Ovozli buyruq uchun avval Sozlamalardan API kalit kiriting!"
            page.update()
            return
        try:
            if not state["recording"]:
                has_perm = await recorder.has_permission()
                if not has_perm:
                    status_text.value = "Mikrofonga ruxsat berilmadi!"
                    page.update()
                    return

                rec_path = os.path.join(temp_dir, f"mic_{int(time.time() * 1000)}.m4a")
                state["rec_path"] = rec_path
                await recorder.start_recording(output_path=rec_path)
                state["recording"] = True
                e.control.icon = ft.Icons.STOP_CIRCLE
                e.control.icon_color = "#ff5252"
                status_text.value = "Eshityapman... Gapiring va yana bosing!"
                page.update()
            else:
                out_audio = await recorder.stop_recording()
                if not out_audio:
                    out_audio = state.get("rec_path", "")
                state["recording"] = False
                e.control.icon = ft.Icons.MIC
                e.control.icon_color = "#00e5ff"
                status_text.value = "Ovoz matnga aylantirilmoqda..."
                page.update()

                if out_audio and os.path.exists(out_audio):
                    def _transcribe():
                        client = genai.Client(api_key=state["api_key"])
                        up = client.files.upload(file=out_audio)
                        res = client.models.generate_content(
                            model="gemini-3.5-flash-lite",
                            contents=[up, "Ushbu audiodagi o'zbekcha nutqni aynan matn qilib yozib ber. Ortiqcha izoh qo'shma."],
                        )
                        return (res.text or "").strip()

                    spoken_text = await asyncio.to_thread(_transcribe)
                    if spoken_text:
                        user_input.value = spoken_text
                        page.update()
                        await send_message(None)
                    else:
                        status_text.value = "Ovoz tushunilmadi, qayta urinib ko'ring."
                        page.update()
        except Exception as err:
            state["recording"] = False
            e.control.icon = ft.Icons.MIC
            e.control.icon_color = "#00e5ff"
            status_text.value = f"Mikrofon xatosi: {err}"
            page.update()

    async def send_message(e):
        prompt = user_input.value.strip()
        if not prompt and not state["attached_file"]:
            return

        p_low = prompt.lower()
        if p_low in ["to'xta", "toxta", "sevinch to'xta", "jim"]:
            user_input.value = ""
            await stop_audio()
            status_text.value = "To'xtatildi."
            page.update()
            return

        if state["attached_file"] and any(w in p_low for w in ["o'qi", "oqi", "matnini chiqar"]):
            fpath = state["attached_file"]
            ext = os.path.splitext(fpath)[1].lower()
            if ext in [".txt", ".docx", ".pdf"]:
                user_input.value = ""
                state["attached_file"] = None
                file_badge.value = ""
                extracted = await asyncio.to_thread(extract_text_locally, fpath)
                reply_txt = extracted[:2000] if extracted else "Fayldan matn topilmadi."
                state["history"].append({"role": "user", "text": prompt})
                state["history"].append({"role": "model", "text": reply_txt})
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = "Fayl o'qildi!"
                page.update()
                await speak(reply_txt[:400])
                return

        is_threat, threat_msg = check_security_threat(prompt)
        if is_threat:
            show_alert(threat_msg)
            await speak(threat_msg)

        app_opened_msg = await try_open_app_command(p_low)
        if app_opened_msg:
            user_input.value = ""
            state["history"].append({"role": "user", "text": prompt})
            state["history"].append({"role": "model", "text": app_opened_msg})
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = app_opened_msg
            page.update()
            await speak(app_opened_msg)
            return

        if any(w in p_low for w in ["ob-havo", "ob havo", "shamol", "xavf bormi", "ogohlantirish"]):
            user_input.value = ""
            status_text.value = "Ob-havo xavflari tekshirilmoqda..."
            page.update()
            has_w, w_msg = await asyncio.to_thread(fetch_weather_alerts)
            reply_w = w_msg if w_msg else "Hozircha ob-havo ma'lumotini olib bo'lmadi, internetni tekshiring."
            if has_w:
                show_alert(reply_w)
            state["history"].append({"role": "user", "text": prompt})
            state["history"].append({"role": "model", "text": reply_w})
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = "Tekshirildi!"
            page.update()
            await speak(reply_w)
            return

        image_triggers = [
            "rasm ko'rsat", "rasm korsat", "rasmini ko'rsat", "rasmini korsat",
            "rasm chiz", "rasmini chiz", "rasm yarat", "rasm tayyorla",
            "rasm top", "rasmini top", "surat ko'rsat", "surat chiz"
        ]
        if any(trg in p_low for trg in image_triggers):
            user_input.value = ""
            state["history"].append({"role": "user", "text": prompt})
            render_history()
            status_text.value = "Rasm tayyorlanmoqda, biroz kuting..."
            page.update()
            try:
                img_path = await asyncio.to_thread(generate_image_file, prompt, state["api_key"], temp_dir)
                reply_img = "Mana so'ralgan rasm:"
                state["history"].append({
                    "role": "model",
                    "text": reply_img,
                    "image_path": img_path,
                    "image_caption": prompt,
                })
                set_store("chat_history", state["history"][-30:])
                render_history()
                status_text.value = "Rasm tayyor!"
                page.update()
                await speak(reply_img)
            except Exception as img_err:
                err_txt = f"Rasm yaratishda xatolik: {img_err}"
                state["history"].append({"role": "model", "text": err_txt})
                render_history()
                status_text.value = err_txt
                page.update()
            return

        if not state["api_key"]:
            status_text.value = "Avval Sozlamalardan Gemini API kalitini kiriting!"
            page.update()
            return

        display_prompt = prompt if prompt else f"Fayl: {os.path.basename(state['attached_file'])}"
        state["history"].append({"role": "user", "text": display_prompt})
        render_history()
        user_input.value = ""
        status_text.value = "Sevinch o'ylamoqda..."
        page.update()

        try:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            recent_context = "\n".join(
                [f"{'Foydalanuvchi' if h['role']=='user' else 'Sevinch'}: {h['text']}" for h in state["history"][-10:-1]]
            )

            want_word = ("word" in p_low or "docx" in p_low or "fayl" in p_low) and any(
                w in p_low for w in ["tayyorla", "yarat", "saqla", "joylashtir", "chiqar", "qil"]
            )

            def _ask_gemini():
                client = genai.Client(api_key=state["api_key"])
                contents = [
                    f"Sening isming Sevinch. Sen foydalanuvchining o'zbek tilidagi aqlli shaxsiy yordamchisisan. "
                    f"Hozirgi sana va vaqt: {now_str}. "
                    f"Oldingi suhbatni eslab qol va gapni mantiqan davom ettir. "
                    f"Agar foydalanuvchi rasm yoki fayl yuborgan bo'lsa, unda firibgarlik yoki xavf belgisi bor-yo'qligini ham tekshir. "
                    f"Oldingi suhbat:\n{recent_context}"
                ]
                if state["attached_file"]:
                    contents.append(client.files.upload(file=state["attached_file"]))
                contents.append(prompt if prompt else "Ushbu faylni tahlil qilib ber.")
                res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=contents)
                return res.text or "Javob olinmadi."

            reply = await asyncio.to_thread(_ask_gemini)
            state["attached_file"] = None
            file_badge.value = ""
            state["last_reply"] = reply

            saved_docx = None
            if want_word:
                doc_text = reply
                if len(reply) < 80 and state["history"] and len(state["history"]) >= 2:
                    for prev in reversed(state["history"][-6:]):
                        if prev["role"] == "model" and len(prev["text"]) > 80:
                            doc_text = prev["text"]
                            break
                out_docx = os.path.join(get_output_dir(), f"Sevinch_hujjat_{int(time.time())}.docx")
                saved_docx = await asyncio.to_thread(build_clean_docx, doc_text, out_docx)
                reply += f"\n\nWord fayl tayyorlandi: {os.path.basename(saved_docx)}"

            msg_entry = {"role": "model", "text": reply}
            if saved_docx:
                msg_entry["file_path"] = saved_docx
                msg_entry["file_label"] = "Tayyor Word hujjati"

            state["history"].append(msg_entry)
            set_store("chat_history", state["history"][-30:])
            render_history()
            status_text.value = "Tayyor!"
            page.update()
            await speak(reply)
        except Exception as err:
            status_text.value = f"Xatolik: {err}"
            page.update()

    user_input.on_submit = send_message

    mic_btn = ft.IconButton(
        icon=ft.Icons.MIC,
        icon_color="#00e5ff",
        icon_size=26,
        tooltip="Ovozli buyruq",
        on_click=handle_voice_record,
    )

    header = ft.Row(
        [
            ft.Text("SEVINCH AI", size=20, weight=ft.FontWeight.BOLD, color="#00e5ff", expand=True),
            ft.IconButton(
                icon=ft.Icons.VOLUME_UP if state["voice_on"] else ft.Icons.VOLUME_OFF,
                icon_color="#00e5ff",
                on_click=toggle_voice,
            ),
            ft.IconButton(icon=ft.Icons.DELETE_OUTLINE, icon_color="#ff5252", on_click=clear_memory),
            ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="#00e5ff", on_click=open_settings),
        ]
    )

    avatar_section = ft.Row(
        [avatar_ring],
        alignment=ft.MainAxisAlignment.CENTER,
    )

    input_row = ft.Row(
        [
            plus_menu,
            user_input,
            mic_btn,
            ft.IconButton(
                icon=ft.Icons.SEND,
                icon_color="#00e5ff",
                icon_size=28,
                on_click=send_message,
            ),
        ]
    )

    render_history()
    page.add(header, avatar_section, alert_banner, status_text, file_badge, ft.Divider(color="#1e293b", height=1), chat_box, input_row)
    page.update()

    has_w, w_msg = await asyncio.to_thread(fetch_weather_alerts)
    if has_w:
        show_alert(w_msg)
        await speak(w_msg)
    elif w_msg:
        status_text.value = w_msg
        page.update()


ft.run(main, assets_dir="assets")

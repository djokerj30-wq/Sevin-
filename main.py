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
<Types xmlns="http://openxmlformats.org">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://openxmlformats.org">
  <Relationship Id="rId1" Type="http://openxmlformats.org" Target="word/document.xml"/>
</Relationships>"""

    document_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://openxmlformats.org">
  <w:body>{body_xml}</w:body>
</w:document>"""

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
    return out_path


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
        url = "https://open-meteo.com"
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
    fallback_url = f"https://pollinations.ai{encoded}?width=768&height=768&nologo=true"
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
    }

    temp_dir = os.environ.get("FLET_APP_STORAGE_TEMP", ".")
    audio_player = fta.Audio(autoplay=False)
    recorder = far.AudioRecorder()
    page.services.extend([audio_player, recorder])

    status_text = ft.Text("Tizim tayyor. Buyruq bering!", size=13, color="#00e5ff")
    alert_banner = ft.Container(visible=False, bgcolor="#7f1d1d", padding=10, border_radius=8)
    file_badge = ft.Text("", size=12, color="#69f0ae")
    chat_box = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)
    user_input = ft.TextField(
        hint_text="Savol, buyruq yoki rasm...",
        expand=True,
        border_color="#00e5ff",
    )

    def show_alert(msg):
        alert_banner.content = ft.Row(
            [
                ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color="#fca5a5", size=24),

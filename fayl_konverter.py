import os
from pdf2docx import Converter
from docx import Document
from fpdf import FPDF

def pdf_to_word(pdf_yoli):
    """PDF faylni Word (.docx) formatiga o'tkazadi"""
    chiqish_yoli = os.path.splitext(pdf_yoli)[0] + "_tayyor.docx"
    cv = Converter(pdf_yoli)
    cv.convert(chiqish_yoli)
    cv.close()
    return chiqish_yoli

def word_to_pdf(docx_yoli):
    """Word (.docx) matnini PDF formatiga o'tkazadi"""
    chiqish_yoli = os.path.splitext(docx_yoli)[0] + "_tayyor.pdf"
    doc = Document(docx_yoli)
    pdf = FPDF()
    pdf.add_page()
    # Kirill va Lotin harflarini qo'llab-quvvatlash uchun tizim shrifti yoki standart shrift:
    pdf.set_font("Arial", size=12)
    
    for para in doc.paragraphs:
        matn = para.text.encode('latin-1', 'replace').decode('latin-1')
        pdf.multi_cell(0, 10, txt=matn)
        
    pdf.output(chiqish_yoli)
    return chiqish_yoli

def rasm_to_word(rasm_yoli, gemini_client):
    """Rasmdagi matn va jadvallarni Gemini AI orqali o'qib, Word (.docx) yasaydi"""
    chiqish_yoli = os.path.splitext(rasm_yoli)[0] + "_rasmdan.docx"
    
    yuklangan = gemini_client.files.upload(file=rasm_yoli)
    javob = gemini_client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            yuklangan,
            "Ushbu rasmdagi barcha matnlarni xatosiz, o'z holicha (kirill bo'lsa kirill, lotin bo'lsa lotin) matn ko'rinishida yozib ber. Ortiqcha izoh qo'shma."
        ]
    )
    
    doc = Document()
    for qator in javob.text.split("\n"):
        doc.add_paragraph(qator)
    doc.save(chiqish_yoli)
    return chiqish_yoli

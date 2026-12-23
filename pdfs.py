import io
from html import escape
from pypdf import PdfReader
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
from detect import payment_details

def read_invoice(file):
    text = "\n".join(p.extract_text() or "" for p in PdfReader(file).pages)
    if not text.strip():
        raise ValueError("No text found. Scanned invoices need OCR, which is not included.")
    return payment_details(text)

def make_pdf(lines):
    buf, style = io.BytesIO(), getSampleStyleSheet()
    SimpleDocTemplate(buf).build([Paragraph(escape(str(x)), style["Heading2" if str(x).isupper() else "BodyText"]) for x in lines])
    return buf.getvalue()

def mask(v):
    return "XXXX" + v[-4:] if v.isdigit() else v

def report(subject, res):
    out = ["PAYMENTGUARD ANALYSIS REPORT", f"Thread: {subject}", f"Risk: {res['score']}/100 ({res['level']})",
           "Indicators are signs for review, not proof of fraud.", "RECOMMENDED ACTION", res["action"], "INDICATORS AND EVIDENCE"]
    out += [f"{n}: {e}" for n, ev in res["found"].items() for e in ev] or ["None"]
    out += ["OLD VS NEW PAYMENT DETAILS"] + [f"{r['Field']}: {mask(r['Verified (old)'])} -> {mask(r['Latest request (new)'])}{' (CHANGED)' if r['Changed'] else ''}" for r in res["rows"]]
    out += ["INVOICE CHECK"] + ([f"{r['Field']}: {mask(r['Invoice'])}; email {r['vs email']}; record {r['vs verified record']}" for r in res["invoice"]] or ["No invoice uploaded"])
    return make_pdf(out)

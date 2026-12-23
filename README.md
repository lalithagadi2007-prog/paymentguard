# PaymentGuard
Rule-based detection of payment diversion in email threads. ("AI-Powered" is aspirational: there is no ML model.)

## Run (Python 3.10+)
    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    streamlit run app.py

## Structure
- app.py: all pages (Dashboard, Analyse, Suppliers, Approvals, Risk Rules)
- detect.py: parsing, comparison, domain/Reply-To/urgency checks, scoring
- db.py: SQLite tables and two-person approval
- pdfs.py: invoice extraction and PDF report
- samples/: three fictional threads; .streamlit/: light blue theme

## Demo
Sign in: asha / analyst123, ravi / approve123, meera / approve456.
1. As asha, analyse A (Low), B (High), C (Medium). Add the sample invoice to B.
2. Sign out, sign in as ravi, open Approvals, reject B with a reason, verify and approve C.
3. Re-analyse C: it now matches the verified record.

Delete paymentguard.db to reset. Change INTERNAL in detect.py to your company domain.

## Upload format
    {"subject": "...", "emails": [{"From": "a@x.example", "Reply-To": "a@x.example", "Date": "2026-12-01T10:00:00+05:30", "Body": "..."}]}

## Privacy
Email bodies and invoices are not written to the database. History keeps subject, supplier, score and indicator names.
Supplier and pending bank details are stored unencrypted. PDF reports mask account numbers but may quote suspicious sentences.

## Limitations
- Demo passwords are stored in the code and shown on the sign-in screen. Not real access control.
- English keyword rules and simple regex; unusual formats, quoted replies or several accounts in one email can be missed.
- No SPF/DKIM/DMARC checks, so a spoofed or compromised genuine mailbox can look normal.
- No OCR for scanned invoices. Lookalike matching can give false positives or misses.
- A Low result does not prove a payment is safe.

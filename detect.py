"""Rule-based detection logic (no UI, easy to test)."""
import json, re
from difflib import SequenceMatcher
from email.utils import parseaddr
import pandas as pd

INTERNAL = {"acme-buyer.example"}  # your own company's domain(s)
WEIGHTS = {"Bank details changed": 35, "Lookalike domain": 30, "Unfamiliar sender domain": 15,
           "Reply-To mismatch": 15, "Urgency / manipulation": 15, "Invoice mismatch": 20, "Unknown supplier": 30}
URGENCY = {
    r"\burgent(ly)?\b|\basap\b": "Pressure to act before checking.",
    r"\b(transfer|pay|remit)\b.{0,30}\b(immediately|today|now)\b": "Demands an instant payment.",
    r"\b(do not|don'?t) delay\b|\bfinal (warning|notice)\b": "Threatens consequences to rush you.",
    r"\bconfidential\b|\bdo not (call|tell|discuss)\b": "Secrecy discourages verification.",
    r"\b(change|update)\b.{0,30}\bbank(ing)? details\b.{0,30}\b(immediately|today|now|urgently)\b": "Rushes a bank detail change.",
}
LABELS = {"beneficiary": "Beneficiary name", "account": "Account number", "ifsc": "IFSC code"}

def parse_thread(raw):
    data = json.loads(raw)
    emails = data.get("emails") if isinstance(data, dict) else data
    subject = data.get("subject", "Untitled") if isinstance(data, dict) else "Untitled"
    if not isinstance(emails, list) or not emails:
        raise ValueError("JSON needs a non-empty list of emails.")
    # Accept field names in any capitalisation, e.g. "from" or "REPLY-TO"
    names = {k.lower(): k for k in ("From", "Reply-To", "Date", "Body")}
    emails = [{names.get(k.lower(), k): v for k, v in e.items()} if isinstance(e, dict) else e for e in emails]
    for i, e in enumerate(emails, 1):
        for k in ("From", "Reply-To", "Date", "Body"):
            if not isinstance(e, dict) or not isinstance(e.get(k), str):
                raise ValueError(f"Email {i}: '{k}' is missing or not text.")
        for k in ("From", "Reply-To"):
            if "@" not in parseaddr(e[k])[1]:
                raise ValueError(f"Email {i}: invalid {k} address.")
        e["_date"] = pd.to_datetime(e["Date"], utc=True)
        if pd.isna(e["_date"]):
            raise ValueError(f"Email {i}: invalid Date.")
    return str(subject), sorted(emails, key=lambda e: e["_date"])

def address(v):
    return parseaddr(v)[1].lower()

def domain(v):
    return address(v).split("@")[-1]

def payment_details(text):
    out = {}
    m = re.search(r"(?:a/c|account|acct)\.?\s*(?:no\.?|number)?\s*[:#-]?\s*(\d(?:[ -]?\d){8,17})\b", text, re.I)
    if m: out["account"] = re.sub(r"\D", "", m[1])
    m = re.search(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", text, re.I)
    if m: out["ifsc"] = m[0].upper()
    m = re.search(r"(?:beneficiary|account (?:holder|name)|payee)(?: name)?\s*[:-][ \t]*([^\n,;]+)", text, re.I)
    if m: out["beneficiary"] = m[1].strip(" .")
    return out

def norm(field, value):
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())

def skeleton(d):
    for a, b in (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("-", "")):
        d = d.replace(a, b)
    return d

def lookalike(d, trusted):
    for t in trusted:
        a, b = skeleton(d.split(".")[0]), skeleton(t.split(".")[0])
        if d != t and (a == b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.8):
            return t

def match_supplier(emails, suppliers):
    external = [e for e in emails if domain(e["From"]) not in INTERNAL]
    for e in external:
        for s in suppliers:
            if domain(e["From"]) == s["domain"] or lookalike(domain(e["From"]), [s["domain"]]):
                return s
    for s in suppliers:
        if any(s["name"].lower() in (e["From"] + e["Body"]).lower() for e in emails):
            return s

def analyse(emails, supplier, suppliers, invoice=None, weights=WEIGHTS):
    found = {}  # indicator -> evidence list
    def flag(name, text):
        if text not in found.setdefault(name, []):
            found[name].append(text)
    trusted = [s["domain"] for s in suppliers]
    latest, where, first_change, sentences = {}, {}, {}, []
    if not supplier or supplier["status"] != "Verified":
        flag("Unknown supplier", "No verified supplier record to compare against.")
        supplier = None
    for i, e in enumerate(emails, 1):
        d, r = domain(e["From"]), domain(e["Reply-To"])
        if address(e["From"]) != address(e["Reply-To"]) and d != r:
            flag("Reply-To mismatch", f"Email {i}: From {address(e['From'])}, Reply-To {address(e['Reply-To'])}. Replies go to a different domain.")
        for host in {d, r} - INTERNAL:
            if supplier and host != supplier["domain"]:
                t = lookalike(host, trusted)
                if t: flag("Lookalike domain", f"Email {i}: '{host}' imitates trusted '{t}'.")
                else: flag("Unfamiliar sender domain", f"Email {i}: '{host}' differs from '{supplier['domain']}'.")
        if d in INTERNAL:
            continue  # our own staff's text is not a supplier instruction
        for s in re.split(r"(?<=[.!?])\s+|\n+", e["Body"]):
            why = [w for p, w in URGENCY.items() if re.search(p, s, re.I)]
            if why:
                sentences.append((i, s, " ".join(why)))
                flag("Urgency / manipulation", f"Email {i}: “{s}” {' '.join(why)}")
        for k, v in payment_details(e["Body"]).items():
            latest[k], where[k] = v, i
            if supplier and norm(k, v) != norm(k, supplier[k]):
                first_change.setdefault((k, norm(k, v)), (i, e["Date"]))
    rows = []
    for k, label in LABELS.items():
        old, new = (supplier or {}).get(k, ""), latest.get(k, "")
        changed = bool(supplier and new and norm(k, old) != norm(k, new))
        when = first_change.get((k, norm(k, new))) if changed else None
        rows.append({"Field": label, "key": k, "Verified (old)": old or "—", "Latest request (new)": new or "Not stated",
                     "Changed": changed, "First seen": f"Email {when[0]} · {when[1]}" if when else "—"})
        if changed:
            flag("Bank details changed", f"{label} differs from the verified record (first seen in email {when[0]}).")
    invoice_rows = []
    if invoice is not None:
        for k, label in LABELS.items():
            v = invoice.get(k, "")
            vs_email = "Not comparable" if not (v and latest.get(k)) else "Match" if norm(k, v) == norm(k, latest[k]) else "MISMATCH"
            vs_record = "Not comparable" if not (v and supplier) else "Match" if norm(k, v) == norm(k, supplier[k]) else "MISMATCH"
            invoice_rows.append({"Field": label, "Invoice": v or "Not found", "vs email": vs_email, "vs verified record": vs_record})
            if "MISMATCH" in (vs_email, vs_record):
                flag("Invoice mismatch", f"{label}: invoice vs email {vs_email}, vs record {vs_record}.")
    score = min(100, sum(weights[n] for n in found))
    changed = any(r["Changed"] for r in rows)
    # A bank change alone is never rated High: it needs verification, not an accusation.
    level = "High" if score >= 60 else "Medium" if score >= 30 or changed else "Low"
    action = {"High": "HOLD payment. Do not reply to this thread. Call the supplier on a number already on file and alert your security team.",
              "Medium": "HOLD payment until the details are independently verified and a second person approves.",
              "Low": "No major indicators. Follow normal payment checks."}[level]
    return {"score": score, "level": level, "action": action, "found": found, "rows": rows, "sentences": sentences,
            "invoice": invoice_rows, "latest": latest, "changed": changed}

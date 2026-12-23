import hashlib, json
from html import escape
from pathlib import Path
import pandas as pd
import streamlit as st
import bank_api, db, detect, pdfs

st.set_page_config("PaymentGuard", layout="wide")
st.markdown("""<style>
h1,h2,h3{letter-spacing:-.02em;color:#0f172a}
[data-testid="stMetricValue"],table,time{font-variant-numeric:tabular-nums}
[data-testid="stText"]{white-space:pre-wrap;overflow-wrap:anywhere}
.mail{max-width:65ch;line-height:1.6;overflow-wrap:anywhere}
button:focus-visible{outline:3px solid #1d4ed8!important;outline-offset:2px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style>""", unsafe_allow_html=True)
db.init()
USERS = {"asha (Analyst)": "Analyst", "ravi (Approver)": "Approver", "meera (Approver)": "Approver"}
SAMPLES = {"A. Safe supplier email": "safe", "B. Payment diversion attempt": "fraud", "C. Genuine-looking bank change": "genuine"}
# Demo credentials only. This is not secure authentication.
LOGINS = {"asha": ("analyst123", "asha (Analyst)"), "ravi": ("approve123", "ravi (Approver)"), "meera": ("approve456", "meera (Approver)")}
google = bool(db.secret("auth"))
if google:
    if not st.user.is_logged_in:
        st.title("PaymentGuard")
        st.write("Check a supplier’s bank details before the money moves.")
        st.button("Sign in with Google", type="primary", on_click=st.login)
        st.stop()
    email = str(st.user.get("email", "")).lower()
    role = dict(db.secret("roles") or {}).get(email)
    if role not in ("Analyst", "Approver") or not st.user.get("email_verified"):
        st.error("This account does not have access. Ask the administrator to add it.")
        st.button("Sign out", on_click=st.logout)
        st.stop()
    st.session_state.user = email
    USERS[email] = role
elif db.secret("DATABASE_URL"):
    st.error("Google sign-in must be configured before using a hosted database.")
    st.stop()
else:
    if "user" not in st.session_state:
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.title("PaymentGuard")
            st.subheader("Check the account before the money moves.")
            st.write("Compare a supplier’s payment request with the bank details you have already verified.")
            with st.container(border=True):
                st.caption("Example of a change that gets held (fictional data)")
                old, new = st.columns(2)
                old.markdown("Verified account  \n**XXXX9012**")
                new.markdown("Requested in email  \n:red[**XXXX9900**]")
            st.markdown("1. Analyse the email thread and invoice.\n2. Review what changed and why it was flagged.\n3. A second person approves or rejects.")
        with right:
            with st.form("login"):
                st.subheader("Sign in")
                name = st.text_input("Username").strip().lower()
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Sign in", type="primary"):
                    if name in LOGINS and password == LOGINS[name][0]:
                        st.session_state.user = LOGINS[name][1]
                        st.rerun()
                    else:
                        st.error("Username or password is incorrect. Check the demo accounts below.")
            with st.expander("Demo accounts (simulated)"):
                st.table(pd.DataFrame([{"Username": n, "Password": pw, "Role": USERS[u]} for n, (pw, u) in LOGINS.items()]))
        st.stop()
st.sidebar.title("PaymentGuard")
page = st.sidebar.radio("Navigation", ["Dashboard", "Analyse Email", "Suppliers", "Approvals", "Risk Rules"])
user = st.session_state.user
st.sidebar.markdown(f"Signed in as **{user}**")
if st.sidebar.button("Sign out"):
    st.session_state.clear()
    if google:
        st.logout()
    else:
        st.rerun()
st.sidebar.caption("Prototype. It never makes or initiates payments.")
weights = st.session_state.setdefault("weights", dict(detect.WEIGHTS))
suppliers = db.q("SELECT * FROM suppliers ORDER BY name")

if page == "Dashboard":
    st.title("Payment checks")
    h = pd.DataFrame(db.q("SELECT * FROM history ORDER BY at DESC"), columns=["hash", "at", "subject", "supplier", "score", "level", "changed", "alerts"])
    counts = h.level.value_counts().reindex(["High", "Medium", "Low"], fill_value=0)
    pending = len(db.q("SELECT 1 FROM requests WHERE status='Pending'"))
    for col, (label, v) in zip(st.columns(3), [("Waiting for approval", pending), ("Suspicious bank changes", int(((h.changed == 1) & (h.level == "High")).sum())), ("Threads analysed", len(h))]):
        col.metric(label, v)
    if h.empty:
        st.info("No threads analysed yet. Open Analyse Email and try sample B.")
    else:
        left, right = st.columns([1, 2], gap="large")
        with left:
            st.subheader("Risk levels")
            for level, colour in [("High", "red"), ("Medium", "orange"), ("Low", "green")]:
                st.progress(int(counts[level]) / len(h), text=f":{colour}[{level}]: {counts[level]}")
        with right:
            st.subheader("Needs attention")
            alerts = h[h.level != "Low"].head(10)[["at", "subject", "supplier", "score", "level", "alerts"]]
            alerts.columns = ["Analysed", "Thread", "Supplier", "Score", "Risk", "Indicators"]
            if len(alerts):
                st.dataframe(alerts, hide_index=True)
            else:
                st.success("No Medium or High risk threads.")

elif page == "Analyse Email":
    st.title("Email Thread Analysis")
    src = st.radio("Source", list(SAMPLES) + ["Upload JSON"], horizontal=True)
    up = st.file_uploader("Email thread (.json)", type="json") if src == "Upload JSON" else None
    inv = st.file_uploader("Invoice (.pdf, optional)", type="pdf")
    names = ["Auto-detect"] + [s["name"] for s in suppliers]
    pick = st.selectbox("Supplier", names)
    st.download_button("Download a sample diverted invoice", pdfs.make_pdf(["INVOICE", "Beneficiary: NW Global Traders", "Account Number: 556677889900", "IFSC: YESB0009876"]), "sample_invoice.pdf")
    if st.button("Analyse thread", type="primary", disabled=src == "Upload JSON" and not up):
        st.session_state.pop("result", None)
        try:
            if src == "Upload JSON":
                if not up or up.size > 1_000_000:
                    raise ValueError("Upload a JSON file under 1 MB.")
                raw = up.getvalue().decode("utf-8-sig")
            else:
                raw = Path(__file__).with_name("samples").joinpath(SAMPLES[src] + ".json").read_text()
            subject, emails = detect.parse_thread(raw)
            if inv and inv.size > 5_000_000:
                raise ValueError("Invoice must be under 5 MB.")
            invoice = pdfs.read_invoice(inv) if inv else None
            sup = detect.match_supplier(emails, suppliers) if pick == "Auto-detect" else suppliers[names.index(pick) - 1]
            res = detect.analyse(emails, sup, suppliers, invoice, weights)
            key = hashlib.sha256(raw.encode()).hexdigest()
            db.q("DELETE FROM history WHERE hash=?", (key,))
            db.q("INSERT INTO history VALUES(?,?,?,?,?,?,?,?)", (key, db.now(), subject,
                 sup["name"] if sup else "Unknown", res["score"], res["level"], int(res["changed"]), ", ".join(res["found"])))
            if res["changed"]:
                new = {**sup, **res["latest"]}
                db.request_change(sup["id"], new, f"Email: {subject} (risk {res['score']}, {res['level']})", user)
            st.session_state.result = (subject, emails, res)
        except Exception as ex:
            st.error(f"Could not analyse: {ex}")
    if "result" not in st.session_state:
        st.info("Choose a sample or upload a thread, then select Analyse thread.")
    else:
        subject, emails, res = st.session_state.result
        st.header(subject)
        show = {"High": st.error, "Medium": st.warning, "Low": st.success}[res["level"]]
        show(f"**{res['level']} Risk · {res['score']}/100**\n\n{res['action']}")
        st.caption("These are indicators for review, not confirmed fraud. This result is from the time of analysis.")
        if res["changed"]:
            st.info("Payment on HOLD. A verification request was raised; see Approvals.")
        st.subheader("Verified vs requested payment details")
        table = pd.DataFrame(res["rows"]).drop(columns="key")
        st.dataframe(table.style.apply(lambda r: ["background-color:#fee2e2" if r.Changed else ""] * len(r), axis=1), hide_index=True)
        if res["invoice"]:
            st.subheader("Invoice cross-verification")
            st.dataframe(pd.DataFrame(res["invoice"]), hide_index=True)
            st.caption("Verify any mismatch independently before payment.")
        st.subheader("Why this score")
        for name, evidence in res["found"].items():
            with st.expander(f"{name} (+{weights[name]})", expanded=True):
                for e in evidence: st.text("• " + e)
        if not res["found"]: st.write("No indicators detected.")
        st.subheader("Conversation")
        for i, e in enumerate(emails, 1):
            with st.container(border=True):
                st.text(f"Email {i} · {e['Date']}\nFrom: {e['From']}\nReply-To: {e['Reply-To']}")
                found = detect.payment_details(e["Body"])
                st.caption(", ".join(f"{detect.LABELS[k]}: {v}" for k, v in found.items()) or "No payment details in this email")
                body = escape(e["Body"])
                for n, s, _ in res["sentences"]:
                    if n == i: body = body.replace(escape(s), f"<mark>{escape(s)}</mark>")
                st.markdown("<div class='mail'>" + body.replace("\n", "<br>") + "</div>", unsafe_allow_html=True)
        st.download_button("Download PDF report", pdfs.report(subject, res), "paymentguard_report.pdf", "application/pdf")

elif page == "Suppliers":
    st.title("Suppliers")
    st.dataframe(pd.DataFrame(suppliers).drop(columns="id").rename(columns={"name": "Supplier", "email": "Email", "domain": "Domain", "beneficiary": "Beneficiary", "account": "Account", "ifsc": "IFSC", "status": "Status", "verified_on": "Last verified"}), hide_index=True)
    choice = st.selectbox("Add or edit", ["New supplier"] + [s["name"] for s in suppliers])
    old = next((s for s in suppliers if s["name"] == choice), {})
    with st.form(f"supplier-{choice}"):
        labels = ["Supplier name", "Verified email", "Trusted domain", "Beneficiary name", "Account number", "IFSC code"]
        data = {k: st.text_input(l, old.get(k, "")).strip() for k, l in zip(db.FIELDS, labels)}
        if st.form_submit_button("Submit for approval"):
            data["ifsc"], data["domain"], data["email"] = data["ifsc"].upper(), data["domain"].lower(), data["email"].lower()
            if not all(data.values()): st.error("All fields are required.")
            elif data["email"].split("@")[-1] != data["domain"] or "@" not in data["email"]: st.error("Email must be on the trusted domain.")
            elif not (data["account"].isdigit() and 9 <= len(data["account"]) <= 18): st.error("Account number must be 9–18 digits.")
            elif not detect.re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", data["ifsc"]): st.error("Invalid IFSC code.")
            elif any(s["name"].lower() == data["name"].lower() and s["id"] != old.get("id") for s in suppliers): st.error("Supplier name already exists.")
            else:
                db.request_change(old.get("id"), data, "Manual supplier entry", user)
                st.success("Sent to Approvals. It takes effect only after a second person approves.")

elif page == "Approvals":
    st.title("Approvals")
    st.caption("Demo accounts are simulated. A second person must approve every change.")
    if not db.q("SELECT 1 FROM requests WHERE status='Pending'"):
        st.info("Nothing is waiting for approval.")
    for r in db.q("SELECT * FROM requests WHERE status='Pending'"):
        with st.container(border=True):
            st.text(f"Request #{r['id']} · PAYMENT ON HOLD\n{r['source']}\nRequested by {r['requester']} at {r['created']}")
            old = next((s for s in suppliers if s["id"] == r["supplier_id"]), {})
            new = json.loads(r["data"])
            st.table(pd.DataFrame([{"Field": dict(zip(db.FIELDS, ["Supplier", "Email", "Domain", "Beneficiary", "Account number", "IFSC code"]))[k], "Current": old.get(k, "—"), "Proposed": new[k], "Changed": old.get(k) != new[k]} for k in db.FIELDS]))
            allowed = USERS[user] == "Approver" and user != r["requester"]
            if not allowed: st.warning("Sign in as an Approver who did not raise this request.")
            if db.secret("BANK_API_URL") and st.button("Check account with bank service", key=f"bank{r['id']}"):
                try:
                    match = bank_api.name_matches(new["account"], new["ifsc"], new["beneficiary"])
                    (st.success if match else st.error)("Account holder name matches." if match else "Account holder name does NOT match.")
                except Exception:
                    st.error("Bank check failed. Verify by phone.")
            reason = st.text_input("Reason", key=f"why{r['id']}")
            checked = st.checkbox("I verified this using a contact already on file", key=f"ok{r['id']}")
            if allowed and not checked: st.caption("Tick the verification box to enable Approve. Both actions need a reason.")
            a, b = st.columns(2)
            ok = a.button("Approve", key=f"a{r['id']}", disabled=not (allowed and checked))
            no = b.button("Reject", key=f"r{r['id']}", disabled=not allowed)
            if ok or no:
                try:
                    db.decide(r["id"], ok, user, USERS[user], reason)
                    st.session_state.pop("result", None)
                    st.rerun()
                except Exception as ex: st.error(str(ex))
    st.subheader("Decision record")
    st.dataframe(pd.DataFrame(db.q("SELECT id,source,requester,created,status,reviewer,decided,reason FROM requests WHERE status!='Pending'")), hide_index=True)

else:
    st.title("Configurable Risk Rules")
    st.caption("Low < 30, Medium 30–59, High ≥ 60. Any bank change is at least Medium. Weights last for this session.")
    for k in weights:
        weights[k] = st.slider(k, 0, 50, weights[k], disabled=USERS[user] != "Approver")

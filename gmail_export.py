"""Save one Gmail thread as PaymentGuard JSON (read-only). Run on your own computer:
   python gmail_export.py "from:supplier@example.com"      """
import base64, json, re, sys
from datetime import datetime, timezone
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

def text(part, mime):
    if part.get("mimeType") == mime and part.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
    return "".join(text(p, mime) for p in part.get("parts", []))

flow = InstalledAppFlow.from_client_secrets_file("credentials.json", ["https://www.googleapis.com/auth/gmail.readonly"])
api = build("gmail", "v1", credentials=flow.run_local_server(port=0)).users()
found = api.threads().list(userId="me", q=sys.argv[1], maxResults=1).execute().get("threads")
if not found:
    sys.exit("No matching email thread.")
emails, subject = [], "Gmail thread"
for m in api.threads().get(userId="me", id=found[0]["id"], format="full").execute()["messages"]:
    h = {x["name"].lower(): x["value"] for x in m["payload"]["headers"]}
    subject = h.get("subject", subject)
    body = text(m["payload"], "text/plain") or re.sub(r"<[^>]+>", " ", text(m["payload"], "text/html"))
    emails.append({"From": h["from"], "Reply-To": h.get("reply-to", h["from"]),
                   "Date": datetime.fromtimestamp(int(m["internalDate"]) / 1000, timezone.utc).isoformat(), "Body": body})
with open("thread.json", "w", encoding="utf-8") as f:
    json.dump({"subject": subject, "emails": emails}, f, indent=1)
print("Saved thread.json. Upload it in the app, then delete it.")

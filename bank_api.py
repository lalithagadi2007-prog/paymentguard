"""Template for a licensed bank account verification provider.
Change the request and response fields to match your provider's documentation."""
import json, urllib.request
import db

def name_matches(account, ifsc, name):
    url = db.secret("BANK_API_URL")
    if not url.startswith("https://"):
        raise ValueError("BANK_API_URL must use https")
    req = urllib.request.Request(url, json.dumps({"account": account, "ifsc": ifsc, "name": name}).encode(),
        {"Authorization": "Bearer " + db.secret("BANK_API_KEY"), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.load(res)["name_match"] is True

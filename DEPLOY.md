# Going online
1. Google sign-in: in Google Cloud Console set up the consent screen (add team members as test users)
   and a "Web application" OAuth client with redirect URI http://localhost:8501/oauth2callback.
2. Copy .streamlit/secrets.example.toml to secrets.toml. Fill in the client ID, secret,
   a random cookie_secret and each user's email under [roles]. Use lowercase emails.
3. Database: create a free PostgreSQL project on Neon or Supabase and set DATABASE_URL
   (on Supabase use the "Session pooler" connection string).
4. GitHub: create a PRIVATE repository and push this folder. .gitignore keeps secrets out.
5. Streamlit Community Cloud: create an app from the repository, main file app.py, Python 3.13.
   Paste secrets.toml into Settings > Secrets and change redirect_uri to
   https://YOUR-APP.streamlit.app/oauth2callback (add the same URI in Google).
6. Gmail: enable the Gmail API, create a "Desktop app" OAuth client, save it as credentials.json,
   then: pip install -r requirements-gmail.txt and python gmail_export.py "from:someone@example.com"
   Bank check: needs a licensed provider. Edit bank_api.py, then set BANK_API_URL and BANK_API_KEY.

Not production ready: needs audit logging, encryption of bank details and a security review.

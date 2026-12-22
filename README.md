# ApplyDesk

Local website that turns LinkedIn DevOps hiring posts into Gmail applications with your resume attached.

## What it does

1. You open a LinkedIn search such as DevOps hiring posts from the last 24 hours.
2. You copy posts that ask candidates to email a resume.
3. ApplyDesk extracts recruiter emails, skips duplicates, and fills your template.
4. You review the queue, then send from your Gmail account with the PDF resume attached.
5. When a company replies, ApplyDesk reads the Gmail thread, detects the details they asked for, and drafts a response from your saved candidate profile.

LinkedIn does not provide a public API for this search, and automated scraping of logged-in LinkedIn pages can violate LinkedIn's terms. This app collects posts from text you paste.

## Start the website

Create a virtual environment, install the MongoDB driver, and put the Atlas URI in `.env`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`.env` should contain `MONGODB_URI` and `MONGODB_DB=applydesk`. ApplyDesk stores extracted recruiter emails and sent applications in that database, and it skips any email that was already used.

```bash
.venv/bin/python app.py
```

On Windows, double-click `start.bat`.

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Host it for free

Netlify cannot run this Python app. Use Render:

1. Create a free Render web service from this GitHub repo.
2. Set `MONGODB_URI`, `MONGODB_DB=applydesk`, and `APP_PASSWORD`.
3. After Render gives you a URL, add `https://YOUR-APP.onrender.com/oauth2callback` to the Google OAuth client redirect URIs.
4. Open the Render URL, sign in with `APP_PASSWORD`, then reconnect Gmail if needed.

## Gmail

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Create a project and enable the Gmail API.
3. Configure the OAuth consent screen.
4. Create an OAuth client of type **Web application**.
5. Add redirect URI `http://127.0.0.1:5000/oauth2callback`.
6. Download the JSON file and save it as `credentials.json` in this folder.
7. In ApplyDesk Settings, click **Connect Gmail** and upload your resume PDF.
8. Reconnect Gmail after this update so ApplyDesk can read recruiter replies as well as send mail.
9. Fill **Candidate details for recruiter replies** with CTC, notice period, experience, location, and the other fields companies usually ask for.

## Daily use

1. Open the saved LinkedIn search.
2. Paste hiring posts into **Collect posts**.
3. Extract emails.
4. Review the queue and send selected applications.
5. Open **Recruiter replies**, click **Check Gmail replies**, review the drafted answers, and send them.

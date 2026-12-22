# ApplyDesk

Local website that turns LinkedIn DevOps hiring posts into Gmail applications with your resume attached.

## What it does

1. You open a LinkedIn search such as DevOps hiring posts from the last 24 hours.
2. You copy posts that ask candidates to email a resume.
3. ApplyDesk extracts recruiter emails, skips duplicates, and fills your template.
4. You review the queue, then send from your Gmail account with the PDF resume attached.

LinkedIn does not provide a public API for this search, and automated scraping of logged-in LinkedIn pages can violate LinkedIn's terms. This app collects posts from text you paste.

## Start the website

```bat
cd /d c:\Users\Ashwani.x.Kumar1\Music\LinkedIn
python app.py
```

Or double-click `start.bat`.

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Gmail

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Create a project and enable the Gmail API.
3. Configure the OAuth consent screen.
4. Create an OAuth client of type **Web application**.
5. Add redirect URI `http://127.0.0.1:5000/oauth2callback`.
6. Download the JSON file and save it as `credentials.json` in this folder.
7. In ApplyDesk Settings, click **Connect Gmail** and upload your resume PDF.

## Daily use

1. Open the saved LinkedIn search.
2. Paste hiring posts into **Collect posts**.
3. Extract emails.
4. Review the queue and send selected applications.

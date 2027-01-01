# Voice of Punjab

## Environment variables
- GOOGLE_API_KEY, GEMINI_MODEL (a free-tier model ID from AI Studio)
- SHEET_URL (Apps Script web app URL), SHEET_KEY (same secret as in apps_script.gs)
- GMAIL_USER, GMAIL_APP_PASSWORD
- CLOUDINARY_URL
- ADMIN_EMAIL (gets every new complaint)
- SECRET_KEY (long random string)
- STAFF_KEY (staff and reviewer), DEPARTMENT_EMAILS (optional; admin receives otherwise)
- BASE_URL (your deployed URL, no trailing slash)

## Colab
    !unzip -o voice_of_punjab.zip && pip install -q -r requirements.txt
    # set os.environ[...] from Colab Secrets, BASE_URL="http://127.0.0.1:8000"
    !nohup uvicorn main:app --port 8000 > log.txt &
Use a cloudflared tunnel to open /docs.

## Vercel
Push to GitHub, import in Vercel, add the variables, deploy.

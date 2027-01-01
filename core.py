import os, json, time, ssl, hmac, hashlib, secrets, smtplib, base64, math
from email.message import EmailMessage
import urllib.request
import cloudinary.uploader
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage

CATEGORIES = {"manhole": ("Water & Sanitation", "an open or broken manhole"),
              "street_light": ("Street Lights", "a damaged or broken street light"),
              "garbage": ("Waste Management", "uncollected garbage"),
              "road": ("Roads", "a damaged road or pothole")}
FIELDS = ["id", "created", "name", "cnic", "email", "contact", "category", "department", "description",
          "address", "lat", "lon", "photo", "image_status", "status", "duplicate_of"]

def llm():
    return ChatGoogleGenerativeAI(model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                                  google_api_key=os.environ["GOOGLE_API_KEY"])

class Tab:
    """A Google Sheet tab, reached through the Apps Script web app."""
    def __init__(self, name, header):
        self.name, self.header = name, header

    def call(self, op, **extra):
        body = {"key": os.environ["SHEET_KEY"], "tab": self.name, "header": self.header, "op": op, **extra}
        req = urllib.request.Request(os.environ["SHEET_URL"], json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as res:
            reply = json.load(res)
        if "error" in reply:
            raise RuntimeError("Sheet error: " + reply["error"])
        return reply["data"]

    def get_all_records(self):
        data = self.call("read")
        return [dict(zip(data[0], r)) for r in data[1:]]

    def append_row(self, values, **_):
        self.call("append", values=values)

    def update_cell(self, row, col, value):
        self.call("cell", row=row, col=col, value=value)

    def update(self, values, range_name):
        self.call("row", row=int(range_name.split(":")[0][1:]), values=values[0])

def tab(name, header=FIELDS):
    return Tab(name, header)

def rows(name):
    return tab(name).get_all_records()

def find(cid):
    for name in ("Verified", "Pending_Review"):
        for i, r in enumerate(rows(name), start=2):
            if r["id"] == cid:
                return name, i, r
    return None

def add(name, row):
    tab(name).append_row([row[f] for f in FIELDS], value_input_option="RAW")

def set_status(name, i, status):
    tab(name).update_cell(i, FIELDS.index("status") + 1, status)

def sign(text):
    return hmac.new(os.environ["SECRET_KEY"].encode(), text.encode(), hashlib.sha256).hexdigest()

def make_token(email):
    exp = int(time.time()) + 900
    return f"{exp}.{sign(f'{email}|{exp}')}"

def valid_token(email, token):
    exp, _, sig = token.partition(".")
    return exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig.encode(), sign(f"{email}|{exp}").encode())

def send_mail(to, subject, body):
    user = os.getenv("GMAIL_USER", admin_email()).strip()
    password = "".join(os.environ["GMAIL_APP_PASSWORD"].split())
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = user, to, subject
    m.set_content(body)
    for attempt in range(3):
        try:
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(user, password)
                s.send_message(m)
            return
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2)

STATUS_NOTE = {"Forwarded": "It has been forwarded to the concerned department.",
               "Received": "We have received it and it will be forwarded to the department.",
               "Pending review": "Our team will review the photo before forwarding it.",
               "In process": "The department has started working on it.",
               "Done": "The department has marked the work as completed.",
               "Rejected": "It could not be accepted. You may file it again with a clear photo and details."}

def compose(row):
    """Agent-written body, with a fixed fallback if Gemini is unavailable."""
    note = STATUS_NOTE.get(row["status"], "")
    try:
        q = ("You are the Voice of Punjab agent. Write a short, polite email body (3-4 sentences, plain text) "
             "to a citizen about their complaint. No greeting, no sign-off, and no promises or dates that are not given.\n"
             f"Tracking ID: {row['id']}\nCategory: {row['category']}\nStatus: {row['status']}\nMeaning: {note}")
        text = str(llm().invoke(q).text).strip()
    except Exception as e:
        print("draft failed:", e)
        text = ""
    if str(row["id"]) not in text:
        text = f"Your complaint {row['id']} ({row['category']}) is now: {row['status']}. {note}"
    return f"Dear {row['name']},\n\n{text}\n\nRegards,\nVoice of Punjab"

def notify(row):
    try:
        send_mail(row["email"], f"Voice of Punjab: complaint {row['id']} is {row['status']}", compose(row))
        return True
    except Exception as e:
        print("mail failed:", e)
        return False

def forward(row):
    to = json.loads(os.getenv("DEPARTMENT_EMAILS", "{}")).get(row["department"]) or admin_email()
    try:
        send_mail(to, f"New complaint {row['id']}",
                  f"{row['category']}: {row['description']}\n{row['address']}\n"
                  f"https://maps.google.com/?q={row['lat']},{row['lon']}\nPhoto: {row['photo']}")
        return True
    except Exception as e:
        print("forward failed:", e)
        return False

def admin_email():
    return os.getenv("ADMIN_EMAIL", "hamnameryem1@gmail.com")

def notify_admin(row):
    try:
        send_mail(admin_email(), f"New complaint {row['id']}: {row['image_status']}",
                  f"{row['category']}: {row['description']}\n{row['address']}\nContact: {row['contact']}\n"
                  f"https://maps.google.com/?q={row['lat']},{row['lon']}\nPhoto: {row['photo']}\n"
                  f"Review page: {os.getenv('BASE_URL', '')}/review")
    except Exception as e:
        print("admin mail failed:", e)

def photo_matches(data, mime, category):
    try:
        url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        q = f"Does this photo clearly show {CATEGORIES[category][1]}? Answer NO if the object is there but shows no such problem. Reply only YES or NO."
        reply = llm().invoke([HumanMessage(content=[{"type": "text", "text": q},
                                                    {"type": "image_url", "image_url": url}])])
        return str(reply.text).strip().upper().startswith("YES")
    except Exception as e:
        print("photo check failed:", e)
        return False   # goes to human review

def upload_photo(data):
    return cloudinary.uploader.upload(data, folder="complaints")["secure_url"]

def nearby(category, lat, lon):
    for r in rows("Verified"):
        if r["category"] == category and r["status"] not in ("Done", "Rejected"):
            dy = (float(r["lat"]) - lat) * 111_320
            dx = (float(r["lon"]) - lon) * 111_320 * math.cos(math.radians(lat))
            if math.hypot(dx, dy) <= 50:
                return r["id"]
    return ""

import os, json, time, hmac, secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from fastapi import FastAPI, Form, File, UploadFile, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr, Field
import core, agent, pages

mcp_app = agent.mcp.streamable_http_app()

@asynccontextmanager
async def lifespan(app):
    async with agent.mcp.session_manager.run():
        yield

app = FastAPI(title="Voice of Punjab", lifespan=lifespan)
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/mcp", mcp_app)
Category = Enum("Category", {c: c for c in core.CATEGORIES}, type=str)
OTP_HEADER = ["email", "hash", "expires", "tries"]

def otp_row(email):
    for i, r in enumerate(core.tab("OTP", OTP_HEADER).get_all_records(), start=2):
        if r["email"] == email:
            return i, r
    return None, None

@app.post("/otp/send")
def send_otp(email: EmailStr = Form(...)):
    email = email.lower()
    i, r = otp_row(email)
    if r and float(r["expires"]) - time.time() > 540:
        raise HTTPException(429, "Wait a minute before requesting another code")
    code = f"{secrets.randbelow(10**6):06d}"
    row = [email, core.sign(email + code), time.time() + 600, 0]
    ws = core.tab("OTP", OTP_HEADER)
    if i:
        ws.update(values=[row], range_name=f"A{i}:D{i}")
    else:
        ws.append_row(row, value_input_option="RAW")
    core.send_mail(email, "Your verification code", f"Your code is {code}. It expires in 10 minutes.")
    return {"message": "Code sent"}

@app.post("/otp/verify")
def verify_otp(email: EmailStr = Form(...), code: str = Form(...)):
    email = email.lower()
    i, r = otp_row(email)
    if not r or float(r["expires"]) < time.time() or int(r["tries"]) >= 5:
        raise HTTPException(400, "Code expired. Request a new one")
    ws = core.tab("OTP", OTP_HEADER)
    if not hmac.compare_digest(str(r["hash"]), core.sign(email + code)):
        ws.update_cell(i, 4, int(r["tries"]) + 1)
        raise HTTPException(400, "Wrong code")
    ws.update_cell(i, 3, 0)
    return {"token": core.make_token(email)}

@app.post("/complaints")
def file_complaint(
    token: str = Form(...), email: EmailStr = Form(...), category: Category = Form(...),
    name: str = Form(..., min_length=2), cnic: str = Form(..., pattern=r"^\d{5}-\d{7}-\d$"),
    contact: str = Form(..., pattern=r"^(\+92|0)3\d{9}$"),
    description: str = Form(..., min_length=5), address: str = Form(..., min_length=5),
    latitude: float = Form(..., ge=-90, le=90), longitude: float = Form(..., ge=-180, le=180),
    photo: UploadFile = File(...)):
    email = email.lower()
    if not core.valid_token(email, token):
        raise HTTPException(401, "Verify your email first")
    if not all(x.strip() for x in (name, description, address)):
        raise HTTPException(422, "Fields cannot be blank")
    data = photo.file.read()
    if photo.content_type not in ("image/jpeg", "image/png", "image/webp") or not 0 < len(data) <= 4_000_000:
        raise HTTPException(422, "Upload a JPG, PNG or WebP under 4 MB")
    cat = category.value
    ok = core.photo_matches(data, photo.content_type, cat)
    row = dict(id="VOP-" + secrets.token_hex(4).upper(), created=datetime.now(timezone.utc).isoformat(),
               name=name.strip(), cnic=cnic, email=email, contact=contact, category=cat, department=core.CATEGORIES[cat][0],
               description=description.strip(), address=address.strip(), lat=latitude, lon=longitude,
               photo=core.upload_photo(data), image_status="Verified" if ok else "Human review needed",
               status="Forwarded" if ok else "Pending review", duplicate_of=core.nearby(cat, latitude, longitude))
    if ok and not core.forward(row):
        row["status"] = "Received"
    core.add("Verified" if ok else "Pending_Review", row)
    core.notify(row)
    core.notify_admin(row)
    return {"id": row["id"], "status": row["status"], "duplicate_of": row["duplicate_of"]}

def check_staff(key):
    if not hmac.compare_digest(key.encode(), os.getenv("STAFF_KEY", "abc123").encode()):
        raise HTTPException(401, "Invalid staff key")

@app.get("/staff/complaints")
def staff_list(x_staff_key: str = Header(...)):
    check_staff(x_staff_key)
    items = core.rows("Verified") + [r for r in core.rows("Pending_Review") if r["status"] == "Pending review"]
    return [{**r, "cnic": "*****" + str(r["cnic"])[-4:]} for r in items]

@app.post("/staff/status")
def staff_status(complaint_id: str = Form(...), status: Literal["Forwarded", "In process", "Done", "Rejected"] = Form(...),
                 x_staff_key: str = Header(...)):
    check_staff(x_staff_key)
    hit = core.find(complaint_id)
    if not hit:
        raise HTTPException(404, "Not found")
    sheet, i, row = hit
    reviewing = sheet == "Pending_Review"
    if reviewing and (row["status"] != "Pending review" or status not in ("Forwarded", "Rejected")):
        raise HTTPException(403, "Not allowed")
    row["status"] = status
    if reviewing and status == "Rejected":
        core.tab(sheet).update_cell(i, core.FIELDS.index("image_status") + 1, "Rejected by human")
    if reviewing and status == "Forwarded":   # approved by a human
        row["image_status"] = "Approved by human"
        core.add("Verified", row)
        core.forward(row)
        core.set_status(sheet, i, "Approved")
    else:
        core.set_status(sheet, i, status)
    return {"status": status, "email_sent": core.notify(row)}

@app.get("/", response_class=HTMLResponse)
def form_page():
    return pages.FORM

@app.get("/review", response_class=HTMLResponse)
def review_page():
    return pages.STAFF

class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

@app.post("/chat")
async def chat(body: Chat):
    return {"reply": await agent.chat(body.message)}

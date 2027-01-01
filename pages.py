HEAD = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font-family:system-ui;max-width:32rem;margin:auto;padding:1rem}input,select,textarea,button{display:block;width:100%;box-sizing:border-box;margin:.4rem 0;padding:.6rem;font:inherit}img{max-width:100%}</style>"""

FORM = HEAD + """<title>Voice of Punjab</title><h2>Voice of Punjab · آوازِ پنجاب</h2>
<form id="f">
<input name="name" placeholder="Name / نام" required minlength="2">
<input name="cnic" placeholder="CNIC 12345-1234567-1" required pattern="\\d{5}-\\d{7}-\\d">
<input name="contact" placeholder="Contact 03001234567" required pattern="(\\+92|0)3\\d{9}">
<input name="email" id="email" type="email" placeholder="Email" required>
<button type="button" id="send">Send OTP</button>
<input id="code" placeholder="Enter OTP" inputmode="numeric" required>
<select name="category" required><option value="">Select category / قسم</option><option value="manhole">Manhole</option><option value="street_light">Street light</option><option value="garbage">Garbage</option><option value="road">Road</option></select>
<textarea name="description" placeholder="Description / تفصیل" required minlength="5"></textarea>
<input name="address" placeholder="Address / پتہ" required minlength="5">
<button type="button" id="locate">Get my location</button>
<input id="photo" type="file" accept="image/*" required>
<button id="submit">Submit / جمع کریں</button></form><p id="msg"></p>
<h3>Help / Track</h3><input id="q" placeholder="Ask, e.g. status of VOP-..."><button id="ask">Ask</button><p id="answer"></p>
<script>
let token = "", tokenEmail = "", place = null;
const $ = id => document.getElementById(id);
async function post(url, body) {
  const res = await fetch(url, {method: "POST", body});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Error(
    typeof data.detail === "string" ? data.detail :
    res.status === 422 ? "Please check all fields" :
    "Server error. Please try again later."
  );
  return data;
}
const form = o => { const d = new FormData(); for (const k in o) d.append(k, o[k]); return d; };
$("send").onclick = async () => {
  if (!$("email").reportValidity()) return;
  try { await post("/otp/send", form({email: $("email").value})); $("msg").textContent = "OTP sent. Check your email."; }
  catch (e) { $("msg").textContent = e.message; }
};
$("locate").onclick = () => navigator.geolocation.getCurrentPosition(
  p => { place = p.coords; $("locate").textContent = `Location captured (about ${Math.round(place.accuracy)} m)`; },
  () => $("msg").textContent = "Turn on location and allow access.", {enableHighAccuracy: true, timeout: 20000});
async function compress(file) {
  const img = await createImageBitmap(file), s = Math.min(1, 1280 / Math.max(img.width, img.height));
  const c = Object.assign(document.createElement("canvas"), {width: Math.round(img.width * s), height: Math.round(img.height * s)});
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return new Promise(r => c.toBlob(r, "image/jpeg", 0.8));
}
$("f").onsubmit = async e => {
  e.preventDefault();
  if (!place) return $("msg").textContent = "Please get your location first.";
  $("submit").disabled = true; $("msg").textContent = "Submitting...";
  try {
    const email = $("email").value.toLowerCase();
    if (!token || tokenEmail !== email) { token = (await post("/otp/verify", form({email, code: $("code").value.trim()}))).token; tokenEmail = email; }
    const data = new FormData($("f"));
    data.append("token", token); data.append("latitude", place.latitude); data.append("longitude", place.longitude);
    data.append("photo", await compress($("photo").files[0]), "photo.jpg");
    const r = await post("/complaints", data);
    $("msg").textContent = `Submitted. Tracking ID: ${r.id}. Status: ${r.status}`;
  } catch (err) { $("msg").textContent = err.message; }
  $("submit").disabled = false;
};
$("ask").onclick = async () => {
  const res = await fetch("/chat", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({message: $("q").value})});
  $("answer").textContent = res.ok ? (await res.json()).reply : "Chat is unavailable right now.";
};
</script>"""

STAFF = HEAD + """<title>Staff and review</title><h2>Staff and reviewer</h2>
<input id="key" type="password" placeholder="Staff key"><button onclick="load()">Load</button><div id="map" style="height:360px"></div><div id="list"></div>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script>
const head = () => ({"X-Staff-Key": key.value});
const el = (tag, text) => Object.assign(document.createElement(tag), {textContent: text || ""});
async function load() {
  const res = await fetch("/staff/complaints", {headers: head()});
  if (!res.ok) return list.textContent = "Invalid key or server error";
  const items = await res.json();
  list.replaceChildren(...items.map(card));
  draw(items);
}
let board, pins;
function draw(items) {
  if (!board) {
    board = L.map("map").setView([31.17, 72.7], 6);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {attribution: "&copy; OpenStreetMap contributors"}).addTo(board);
    pins = L.layerGroup().addTo(board);
  }
  pins.clearLayers();
  const colour = {"Done": "green", "Rejected": "gray", "In process": "orange", "Pending review": "purple"};
  for (const c of items)
    L.circleMarker([c.lat, c.lon], {radius: 8, color: colour[c.status] || "red"})
      .bindPopup(el("b", `${c.id}: ${c.category} (${c.status})`)).addTo(pins);
  if (items.length) board.fitBounds(items.map(c => [c.lat, c.lon]), {maxZoom: 15});
}
function card(c) {
  const box = el("div"), img = el("img"), map = el("a", "Map");
  img.src = c.photo; map.href = `https://maps.google.com/?q=${c.lat},${c.lon}`; map.target = "_blank";
  box.append(el("h3", `${c.id}: ${c.category} (${c.status})`), el("p", `${c.name}, ${c.contact}, CNIC ${c.cnic}`), el("p", `${c.description}, ${c.address}`), img, map);
  const pending = c.status === "Pending review";
  for (const status of pending ? ["Forwarded", "Rejected"] : ["In process", "Done", "Rejected"]) {
    const b = el("button", pending ? (status === "Forwarded" ? "Accept" : "Reject") : status);
    b.onclick = async () => {
      b.disabled = true;
      const res = await fetch("/staff/status", {method: "POST", headers: head(), body: new URLSearchParams({complaint_id: c.id, status})});
      res.ok ? load() : alert("Failed");
    };
    box.append(b);
  }
  return box;
}
</script>"""

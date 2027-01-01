"""Web server. Start it with:  python -m uvicorn app.main:app --port 8000"""
import csv, io, re
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from . import access, agent, config, db, desk, inbox, pdf as pages, reader

@asynccontextmanager
async def lifespan(_):
    if db.setup(): agent.seed()
    agent.resume(); inbox.start(); yield
app = FastAPI(title="accpay", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

OPEN = {"/api/hello", "/api/signin"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
ACTIONS = {**desk.ACTIONS, **agent.ACTIONS, **inbox.ACTIONS}
DEMO = {"sample", "reset", "mail-sample"}

@app.middleware("http")
async def gate(request: Request, call_next):
    """Runs before any upload is read, so strangers can't fill the disk or act through someone's browser."""
    host, origin, where = request.headers.get("host", ""), request.headers.get("origin"), request.url.path
    refuse = lambda code, text: JSONResponse({"detail": text}, code)
    if not config.HOSTED and host.rsplit(":", 1)[0] not in ("localhost", "127.0.0.1", "testserver"): return refuse(400, "Open the app at localhost.")
    if request.method not in ("GET", "HEAD"):
        if (origin and origin.split("://", 1)[-1] != host) or request.headers.get("sec-fetch-site") in ("cross-site", "same-site"): return refuse(403, "That request came from another website.")
        size = request.headers.get("content-length", "")
        if not size.isdigit(): return refuse(411, "The request has no size.")
        if int(size) > config.MAX_BYTES + 100_000: return refuse(413, "That file is larger than 10 MB.")
    if where.startswith("/api/") and where not in OPEN:
        try: user(request)
        except HTTPException as e: return refuse(e.status_code, e.detail)
    answer = await call_next(request)
    answer.headers.update({"Content-Security-Policy": CSP, "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"})
    if "cache-control" not in answer.headers: answer.headers["Cache-Control"] = "no-store" if where.startswith("/api/") else "no-cache"
    return answer

@app.exception_handler(desk.Refused)
async def refused(_, e): return JSONResponse({"detail": str(e)}, 409)

def set_up():
    if config.HOSTED and not access.ready(): raise HTTPException(503, "Set GEMINI_API_KEY, and a different password of 12 or more characters for each person in STAFF_PASSWORDS, in the hosting settings first.")
def user(request: Request):
    set_up()
    if not (u := access.current(request)): raise HTTPException(401, "Sign in first.")
    return u
Me = Depends(user)

# --- pages and sign-in ---
FILES = {"app.js", "render.js", "app.css", "screens.html"}
@app.get("/")
def home(): return FileResponse(config.ROOT / "app/static/index.html")
@app.get("/static/{name}")
def static(name: str):
    if name not in FILES: raise HTTPException(404)
    return FileResponse(config.ROOT / "app/static" / name)
@app.get("/static/fonts/{name}")
def font(name: str):
    if name not in {p.name for p in (config.ROOT / "app/static/fonts").glob("*.woff2")}: raise HTTPException(404)
    return FileResponse(config.ROOT / "app/static/fonts" / name, media_type="font/woff2", headers={"Cache-Control": "public, max-age=604800"})
@app.get("/health")
def health(): return "ok"

class SignIn(BaseModel):
    who: str = Field("", max_length=40)
    password: str = Field("", max_length=200)
locked = lambda: bool(access.passwords()) or config.HOSTED
@app.get("/api/hello")
def hello(request: Request): set_up(); u = access.current(request); return {"me": u and u["id"], "locked": locked()}
@app.post("/api/signin")
def signin(body: SignIn, request: Request, response: Response):
    set_up()
    try: token = access.sign_in(body.who.strip().lower(), body.password)
    except access.Refused as e: raise HTTPException(401, str(e))
    access.SESSIONS.pop(request.cookies.get("desk", ""), None)
    response.set_cookie("desk", token, httponly=True, samesite="strict", secure=config.HOSTED, max_age=access.HOURS * 3600); return {"ok": True}
@app.post("/api/signout")
def signout(request: Request, response: Response):
    access.SESSIONS.pop(request.cookies.get("desk", ""), None); response.delete_cookie("desk"); return {"ok": True}

# --- everything the screens show ---
HIDDEN = {"read", "seq", "trouble", "gap"}
def shown(i): return {k: v for k, v in i.items() if k not in HIDDEN} | {"mark": desk.mark(i), "blurry": desk.unclear(i), "unclear": any(t["t"] == "The picture isn’t clear enough" for t in i.get("trouble") or []), "slip": any(t.get("slip") for t in i.get("trouble") or []), "early": [{k: t[k] for k in ("at", "t", "say")} for t in i.get("trouble") or [] if t["at"] <= 2]}
@app.get("/api/state")
def state(v: int = -1, u=Me):
    """The page asks every few seconds. If nothing changed since version v, the answer is only that."""
    if v == desk.version: return {"v": v}
    with desk.LOCK:
        m = db.memory
        return JSONResponse({"v": desk.version, "who": u["id"], "locked": locked(), "demo": config.DEMO_TOOLS, "ai": reader.mode(), "today": desk.today(), "company": db.COMPANY,
            "orders": [{**o, "invoices": [shown(i) for i in o["invoices"]]} for o in desk.orders()], "strays": [{"po": s["po"], "i": shown(s["i"])} for s in m["stray"].values()], "loose": [{k: s[k] for k in ("vendor", "cur", "why")} | {"i": shown(s["i"])} for s in m["loose"].values()],
            "vendors": list(m["vendor"].values()), "receipts": sorted(m["receipt"].values(), key=lambda r: -r["id"]), "rules": desk.settings(), "lists": [{k: x[k] for k in ("id", "date", "by", "sum", "nos")} for x in sorted(m["list"].values(), key=lambda x: -x["id"])],
            "mail": sorted(m["mail"].values(), key=lambda x: -x["seq"])[:60], "jobs": list(agent.JOBS.values()), "log": db.log(), "inbox": inbox.STATE, "samples": [{k: s[k] for k in ("file", "label", "about")} for s in agent.SAMPLES if s.get("label")]})

@app.post("/api/do/{name}")
def do(name: str, body: dict, u=Me):
    if name not in ACTIONS: raise HTTPException(404, "Unknown action.")
    if name in DEMO and not config.DEMO_TOOLS: raise HTTPException(403, "Demo tools are turned off.")
    return ACTIONS[name](u, body) or {"ok": True}

@app.post("/api/upload")
def upload(file: UploadFile, sender: str = Form("", max_length=200), u=Me):
    sender = sender.strip().lower()
    if sender and not desk.EMAIL.fullmatch(sender): raise HTTPException(400, "Enter an email address for the sender, or leave it empty.")
    data = file.file.read(config.MAX_BYTES + 1)
    if not data: raise HTTPException(400, "That file is empty.")
    if len(data) > config.MAX_BYTES: raise HTTPException(413, "That file is larger than 10 MB.")
    try: data = pages.from_photo(data)
    except Exception: raise HTTPException(400, "That photo can’t be opened, or it is too large.")
    if not data[:1024].lstrip().startswith(b"%PDF"): raise HTTPException(400, "Choose a PDF, JPG or PNG file.")
    return {"job": agent.receive(data, re.sub(r"[\r\n]", " ", file.filename or "invoice.pdf"), sender, "upload", u["name"])}

@app.get("/api/page/{sha}/{n}.png")
def page(sha: str, n: int, u=Me):
    if not re.fullmatch("[0-9a-f]{64}", sha) or not (p := agent.path(sha)).exists(): raise HTTPException(404, "No such page.")
    try: data = pages.png(pages.picture(p.read_bytes(), n - 1, 1.9))
    except Exception: raise HTTPException(404, "This page can’t be shown.")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})      # a file's picture never changes

@app.get("/api/payments/{n}.csv")
def payments(n: int, u=Me):
    if u["id"] not in desk.PAY: raise HTTPException(403, "Only Asha or Meera can download payments.")
    x = db.memory["list"].get(str(n))
    if not x: raise HTTPException(404, "No such list.")
    out = io.StringIO(); w = csv.writer(out); w.writerow("vendor invoice_number order currency amount pay_to_account approved_by".split())
    safe = lambda v: "'" + str(v) if str(v or "")[:1] in ("=", "+", "-", "@", "\t", "\r") else v       # stops a spreadsheet running it as a formula
    for r in x["rows"]: w.writerow([safe(v) for v in (r["vendor"], r["no"], r["po"], r["cur"], r["total"], r["account"], r["by"])])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="payment-list-{n}.csv"'})

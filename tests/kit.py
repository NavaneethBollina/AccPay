"""Shared helpers: a fresh app in a temporary folder, with the AI off."""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(RUNTIME_DIR=tempfile.mkdtemp(), GEMINI_API_KEY="", STAFF_PASSWORDS="", AGENT_EMAIL="", AGENT_EMAIL_PASSWORD="", DEMO_TOOLS="on")
from app import access, agent, db, desk, inbox, rules, studio
from app.desk import Refused

U = access.people
ALL = {**desk.ACTIONS, **agent.ACTIONS, **inbox.ACTIONS}
def fresh(): db.setup(); db.clear(); agent.JOBS.clear(); agent.seed()
def do(who, name, /, **body): return ALL[name](U[who], body)
def refused(who, name, /, **body):
    """Checks that the app says no, and that nothing changed. Returns what it said."""
    before = repr(db.memory)
    try: do(who, name, **body)
    except Refused as e: assert repr(db.memory) == before, "a refused action changed something"; return str(e)
    raise AssertionError(f"{who} was allowed to {name} {body}")
def order(i): return db.memory["order"][i]
def find(no):
    for o, i, where in desk.everything():
        if i["no"] == no: return i
    raise AssertionError(f"no invoice {no}")
def where(no): return next(w for _, i, w in desk.everything() if i["no"] == no)
def wait(job):
    import time
    for _ in range(400):
        if agent.JOBS[job]["done"]: return agent.JOBS[job]["nos"]
        time.sleep(.01)
    raise AssertionError("the file was never finished")
def send(po="PO-1006", no="T-1", q=None, p=None, n=0, **more):
    """Draws an invoice and sends it in, as a real email would. Returns its name."""
    o = order(po); rec = db.memory["vendor"][o["vendor"]]; l = o["lines"][n]; lines = more.get("lines") or [{"n": n, "q": q or 1, "p": p or l["price"]}]
    total = sum(rules.d(x["q"]) * rules.d(x["p"]) * (1 + rules.rate(o["lines"][x["n"]]["tx"])) for x in lines); date, pay = more.get("date") or desk.today(), more.get("payTo", rec["bank"])
    bill = [{"n": x["n"], "item": o["lines"][x["n"]]["item"], "unit": o["lines"][x["n"]]["unit"], "tx": o["lines"][x["n"]]["tx"], "q": x["q"], "price": x["p"]} for x in lines]
    page = studio.paper(o, {"printed": no, "no": no, "date": date, "paper": bill, "paperTotal": float(more.get("total") or round(total, 2)), "paperPo": more.get("show", po), "payTo": pay, "message": more.get("message", "")}, rec, db.COMPANY)
    if "@" in pay: page["bank_account"], page["note"] = None, f"Please pay by UPI to {pay}."
    return wait(agent.receive(studio.draw(page), "test.pdf", more.get("from", rec["email"]), answer=studio.answer(page, rules.day(date).isoformat())))[0]
def read(**change):
    """What the AI could return for a correct invoice on PO-1006, with changes."""
    doc = {"type": "invoice", "description": "Tax invoice", "first_page": 1, "last_page": 1, "vendor_name": "Kaveri Packaging Pvt Ltd", "vendor_tax_id": "36ZZZCK0001A1ZV", "buyer_name": "Nilgiri Home Appliances Pvt Ltd", "buyer_tax_id": "36ZZZCN0001A1ZS", "number": "R-1", "replaces": None, "date": "2026-12-20", "date_printed": "20/12/2026", "po_number": "PO-1006", "currency": "INR", "bank_account": "900100010001", "odd_text": None, "subtotal": 3000, "total": 3540, "advance": None, "amount_due": None,
           "lines": [{"code": None, "description": "Moulded edge protector 50 mm", "quantity": 100, "quantity_printed": "100", "unit": "pc", "unit_price": 30, "amount": 3000}], "taxes": [{"name": "CGST", "rate": 9, "amount": 270}, {"name": "SGST", "rate": 9, "amount": 270}], "unreadable": []}
    line = change.pop("line", None); doc.update(change)
    if line: doc["lines"][0].update(line)
    return doc
def arrive(sender="accounts@kaveri.example", via="email", spoof=False, docs=None, data=None, **change):
    """Hands a reading to the agent as if the AI had just returned it for a new file."""
    import uuid
    from app import reader
    docs = docs or [read(**change)]; data = data or studio.draw({"vendor_name": str(uuid.uuid4()), "buyer_name": db.COMPANY["name"], "lines": [], "taxes": []})
    info = {"sha": agent.store(data), "file": "test.pdf", "from": sender, "via": via, "who": "Asha Rao", "spoof": spoof, "again": False, "tries": 0, "pages": 1}
    got = {"documents": reader.clean({"documents": docs}, 1), "model": "sample", "seconds": 0}
    nos = agent.add(info, got, None, data); return nos if len(docs) > 1 else nos[0]

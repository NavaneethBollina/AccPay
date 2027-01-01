"""Everything people and the agent can do. Each action checks who is asking, changes copies of the records, lets the rules
decide again, and saves all of it together with a line in the activity log. If anything is refused, nothing changes."""
import copy, re, threading
from datetime import datetime
from zoneinfo import ZoneInfo
from . import config, db, intake, money as m, rules
from .money import D0
from .rules import d, long, money, num, plain, units

LOCK = threading.RLock()        # one change at a time, so two invoices can't claim the same goods
PAY, AGENT, INBOX = ("asha", "meera"), "The app", "Inbox"
EMAIL = re.compile(r"[^\s@<>\"]+@[^\s@<>\"]+")
version = 1
class Refused(Exception): ...
def need(ok, text):
    if not ok: raise Refused(text)
def allow(u, *who): need(u["id"] in who, "Your account can’t do this. Ask " + " or ".join(p["name"] for p in db.STAFF if p["id"] in who and p["id"] != "admin") + "." if any(w != "admin" for w in who) else "Only Admin can do this.")
now = lambda: datetime.now(ZoneInfo(config.TIMEZONE))
today = lambda: long(now().date())
stamp = lambda: f"{today()}, {now():%H:%M}"
f = intake.f
clean = lambda x, n=200: " ".join(str(x or "").split())[:n]
def figure(x, text, zero=False):
    """A typed number above zero, with or without commas."""
    v = m.number(str(x if x is not None else "").replace(" ", "")); need(v is not None and (v > 0 or zero and v == 0) and v <= 10**10, text); return f(v)
def typed_date(x):
    for pattern in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try: return long(datetime.strptime(clean(x), pattern).date())
        except ValueError: pass
    raise Refused("Enter a date, such as 16 December 2026.")

def settings(): return db.memory["meta"]["settings"]
def orders(): return sorted(db.memory["order"].values(), key=lambda o: o["pos"])
def everything(t=None):
    """Every invoice as (order or None, invoice, where it is kept)."""
    get = t.all if t else lambda k: list(db.memory[k].values())
    return [*((next(o for o in get("order") if o["id"] == s["po"]), s["i"], "stray") for s in get("stray")), *((None, s["i"], "loose") for s in get("loose")), *((o, i, "order") for o in get("order") for i in o["invoices"])]

class Change:
    """The records as they will be, if the whole action succeeds."""
    def __init__(self): self.new, self.fresh = {}, set()
    def get(self, kind, i):
        key = (kind, str(i))
        if key not in self.new:
            if str(i) not in db.memory[kind]: raise Refused("That no longer exists. Refresh the page.")
            self.new[key] = copy.deepcopy(db.memory[kind][str(i)])
        need(self.new[key] is not None, "That no longer exists. Refresh the page."); return self.new[key]
    def put(self, kind, i, x): self.new[(kind, str(i))] = x; return x
    def drop(self, kind, i): self.new[(kind, str(i))] = None
    def all(self, kind): return [x for x in {**db.memory[kind], **{i: v for (k, i), v in self.new.items() if k == kind}}.values() if x is not None]
    def world(self, rules_=None):
        everyone = {v["name"]: v for v in self.all("vendor")}
        def elders(o, i):       # the vendor's older invoices on other orders
            return [x for p in self.all("order") if p["vendor"] == o["vendor"] and p["id"] != o["id"] for x in p["invoices"] if x["tone"] != "no" and x.get("seq", 0) < i.get("seq", 0)]
        return rules.World(everyone, rules_ or self.all_meta("settings"), elders)
    def all_meta(self, i): return self.new.get(("meta", i)) or db.memory["meta"][i]
    def find(self, no):
        for o in self.all("order"):
            if any(i["no"] == no for i in o["invoices"]): o = self.get("order", o["id"]); return o, next(i for i in o["invoices"] if i["no"] == no), "order"
        if ("stray", no) in self.new or no in db.memory["stray"]: s = self.get("stray", no); return self.get("order", s["po"]), s["i"], "stray"
        if no in db.memory["loose"]: s = self.get("loose", no); return None, s["i"], "loose"
        raise Refused("That invoice no longer exists. Refresh the page.")

    def settle(self, *ids, reread=False):
        """Decides these orders again, then every other order whose answer could depend on them."""
        if reread: self.reread()
        ids = [*ids, *(i for (k, i), v in self.new.items() if k == "order" and v and i not in ids)]
        w = self.world(); names = {self.get("order", i)["vendor"] for i in ids}; todo = list(ids) + [o["id"] for o in self.all("order") if o["vendor"] in names and o["id"] not in ids]
        for i in todo:
            before = self.new.get(("order", i)) or db.memory["order"][i]; after = rules.conclude(w, before)
            if i in ids or after != before: self.put("order", i, after)
        for s in self.all("stray"):
            if s["i"]["tone"] in ("no", "ok"): continue
            o = next(x for x in self.all("order") if x["id"] == s["po"])
            if o["vendor"] in names: s = copy.deepcopy(s); s["i"] = watch(w, o, s["i"]); self.put("stray", s["i"]["no"], s) if s != db.memory["stray"].get(s["i"]["no"]) else None

    def reread(self):
        """A new order, vendor, item or name can explain an invoice that didn't fit before, so what was read is fitted again."""
        for s in list(self.all("loose")):
            if s["i"]["tone"] != "no" and s["i"].get("read") and s["why"] in ("vendor", "order"): self.drop("loose", s["i"]["no"]); self.join(s["i"]["read"], keep(s["i"]))
        for s in list(self.all("stray")):
            if rules.opened(s["i"]) and s["i"].get("read") and not s["i"].get("fixedBy"):
                got = self.build(s["i"]["read"])
                if got["place"] != "stray" or got["po"] != s["po"]: self.drop("stray", s["i"]["no"]); self.join(s["i"]["read"], keep(s["i"]))
        for o in list(self.all("order")):
            for i in o["invoices"]:
                if rules.opened(i) and i.get("read") and i.get("trouble") and not i.get("fixedBy") and not i.get("placedBy"):
                    got = self.build(i["read"])
                    if got["place"] == "order" and got["po"] == o["id"]: self.swap(self.get("order", o["id"]), i["no"], {**i, **got["invoice"], "no": i["no"], "from": i["from"]})
    def build(self, read, text=""): return intake.build(read, self.all("vendor"), sorted(self.all("order"), key=lambda o: o["pos"]), self.all_meta("aliases"), db.COMPANY, text)
    def swap(self, o, no, i):
        """Puts a changed invoice in the place of the old one, so it keeps its turn among the order's invoices."""
        o["invoices"] = [i if x["no"] == no else x for x in o["invoices"]]; bill = {b["n"]: b for b in i["bill"]}
        for n, l in enumerate(o["lines"]):
            at = next((k for k, e in enumerate(l["inv"]) if e[2] == no), -1)
            if n in bill: e = [bill[n]["q"], 0, i["no"]]; l["inv"] = [*l["inv"][:at], e, *l["inv"][at + 1:]] if at >= 0 else [*l["inv"], e]
            else: l["inv"] = [e for e in l["inv"] if e[2] != no]
    def seq(self): c = self.get("meta", "count"); c["n"] += 1; return c["n"]
    def key(self, number):
        """What this invoice is called on the screens. A number that is already taken gets (2), so the two can't be mixed up."""
        used, n = {i["no"] for _, i, _ in everything(self)}, 2; name = number
        while name in used: name = f"{number} ({n})"; n += 1
        return name

    def join(self, read, about, text=""):
        """Adds one invoice that was read. Returns its name. The caller settles the order."""
        got = self.build(read, text); i = {"tone": "hold", "status": "On hold", "why": "", "proof": None, **about, **got["invoice"], "read": read}; old = about.get("no")
        i["printed"] = i["printed"] or ""; i["no"] = old if old and old not in {x["no"] for _, x, _ in everything(self)} else self.key(i["printed"] or f"Unnumbered {i['seq']}")
        i["cov"] = intake.cover(i["bill"]); i["paper"] = i["bill"]; i["paperPo"] = read["doc"]["po_number"] or ""; v = next((v for v in self.all("vendor") if v["name"] == got["vendor"]), None)
        if got["place"] == "loose": self.put("loose", i["no"], {"i": i, "vendor": got["vendor"], "cur": got["cur"], "why": got["why"]}); return i["no"]
        # A clear copy takes the place of one that was too blurry to trust.
        if not unclear(i):
            for o2, x, where in everything(self):
                if where == "order" and o2["vendor"] == got["vendor"] and rules.opened(x) and unclear(x) and (i["printed"] and rules.number_key(rules.printed(x)) == rules.number_key(i["printed"]) or x["date"] == i["date"] and d(x["total"]) == d(i["total"])): i["no"] = self.replace(x["no"], i)
        # An exact copy of an invoice we already have is rejected at once, so it can never be paid twice.
        same = next((x for o2, x, _ in everything(self) if o2 and o2["vendor"] == got["vendor"] and x["tone"] not in ("no", "bad") and rules.printed(x) == i["printed"] and x["date"] == i["date"] and d(x["total"]) == d(i["total"])), None) if i["printed"] else None
        fake = rules.forged(self.world(), {"vendor": got["vendor"]}, i)
        if same and not fake:
            i.update(tone="no", status="Rejected by the app", why=f"It is an exact copy of {same['no']}, which we already have.", copyOf=same["no"]); o = self.get("order", got["po"]); o["invoices"].insert(0, i); i["proof"] = rules.public(rules.examine(self.world(), {**o, "invoices": [i]}, i | {"tone": "hold"})); return i["no"]
        if got["place"] == "stray": o = next(x for x in self.all("order") if x["id"] == got["po"]); self.put("stray", i["no"], {"po": got["po"], "i": watch(self.world(), o, i)}); return i["no"]
        self.put("order", got["po"], rules.beside(self.get("order", got["po"]), i)); return i["no"]

    def replace(self, no, new):
        """Rejects the blurry copy and gives its name to the clear one."""
        o, x, _ = self.find(no); x["no"] = self.key(f"{no} (blurry copy)")
        for l in o["lines"]: l["inv"] = [e for e in l["inv"] if e[2] != no]
        for m in self.all("mail"):
            if no in m["nos"]: m = self.get("mail", m["id"]); m["nos"] = [x["no"] if n == no else n for n in m["nos"]]
        x.update(tone="no", status="Rejected by the app", why="A clear copy of the same invoice arrived, so this one isn’t needed.", copyOf=self.key(new["printed"] or no), proof=x.get("x")); return x["copyOf"]

    def save(self, who, what, detail, ref=None, extra=()):
        """Writes the log for the person and for whatever the app decided because of it, then saves everything at once."""
        global version
        at, was, auto = stamp(), {i["no"]: i["tone"] for _, i, _ in everything()}, []
        for o, i, _ in everything(self):
            if was.get(i["no"]) == i["tone"] or rules.by_person(i) or i["tone"] == "no" and i["status"] != "Rejected by the app" or not o and i["tone"] != "hold": continue
            did = {"ok": "approved", "ready": "passed to a person", "no": "rejected"}.get(i["tone"], "put on hold"); cur = o["cur"] if o else db.memory["loose"].get(i["no"], {}).get("cur") or "INR"
            auto.append(entry(at, AGENT, did, i["no"] + (f", {money(i['total'], cur)}" if i["total"] else "") + ("" if i["tone"] == "ok" else f". {(i['why'] or next((t['say'] for t in i.get('trouble') or []), 'A person has to look at it')).rstrip('.')}"), {"inv": i["no"]}))
        changes = {k: v for k, v in self.new.items() if v != db.memory[k[0]].get(k[1])}
        db.write(changes, [*([entry(at, who, what, detail, ref)] if what else []), *extra, *auto]); version += 1

def unclear(i): return any(t.get("blur") or t.get("slip") for t in i.get("trouble") or [])
def entry(at, who, what, detail, ref=None): return {"at": at, "who": who, "what": what, "detail": detail, "ref": ref}
KEPT = ("no", "seq", "from", "via", "who", "ai", "sha", "page", "pages", "boxes", "file", "spoof", "family", "asked")
def keep(i): return {k: i[k] for k in KEPT if k in i}
def watch(w, o, i):
    """An invoice without its order yet waits on hold, unless it may be a fake."""
    i = {**i, "tone": "hold", "status": "On hold", "why": "It shows a PO number that isn’t one of our open orders." if i.get("poSaid") else "It shows no PO number."}
    if rules.forged(w, o, i): i.update(tone="bad", status="Possible fraud")
    i["x"], i["needs"] = rules.public(rules.examine(w, rules.beside({**o, "invoices": [x for x in o["invoices"] if x["no"] != i["no"]]}, i), i)), ""; return i
def seen(i, u, body):
    """Two people can look at the same invoice. If it changed since this person's page was drawn, they look again first."""
    if body.get("seen") and body["seen"] != mark(i): raise Refused("This invoice changed while you were looking at it. Check it again.")
def mark(i): return f"{i['tone']}/{i['status']}/{i['total']}/{(i.get('x') or {}).get('at')}/{i.get('fixedBy') or ''}"

# ---------------------------------------------------------------- decisions about an invoice
def decide(u, body):
    with LOCK:
        allow(u, *PAY); t, no, to = Change(), clean(body.get("no")), body.get("to"); o, i, where = t.find(no); why = clean(body.get("why"), 500)
        need(rules.opened(i), "This invoice has already been decided."); seen(i, u, body); need(to in ("approve", "reject", "confirm"), "Choose what to do.")
        x = i.get("x") or {"at": 2}; odd = x["at"] >= 0; name = o and rules.nick(o)
        if to == "approve":
            need(i.get("fixedBy") != u["id"], "You checked the AI reading, so someone else has to approve it."); need(where == "order", "Its order has to be confirmed first.")
            need(not x["fake"], f"This may be fraud. Call {name} first."); need(not x["stop"], f"{name} is blocked, so nothing can be paid to them.")
            need(not (x["off"] and (x["off"].get("sums") or x["off"].get("hard"))), "What it asks for isn’t clear, so it can’t be approved like this.")
        if to == "confirm": need(x.get("fake"), "Only an invoice held as possible fraud needs this.")
        need(why or not (to == "reject" or to == "approve" and odd), "Give a reason.")
        proof = i.get("x")
        if to == "approve": i.update(tone="ok", status=f"Approved by {u['name']}", why=f"Exception: {why}" if odd else "Everything matched.", forced=odd, proof=proof)
        elif to == "reject": i.update(tone="no", status=f"Rejected by {u['name']}", why=why, proof=proof)
        else: i.update(tone="hold", status="On hold", called=True)
        if where == "order":
            for l in o["lines"]: l["inv"] = [e for e in l["inv"] if e[2] != no] if to == "reject" else [[e[0], 1, no] if e[2] == no else e for e in l["inv"]]
            t.settle(o["id"])
        elif where == "stray" and to == "confirm": s = t.get("stray", no); s["i"] = watch(t.world(), o, i)
        cur = o["cur"] if o else db.memory["loose"][no]["cur"]
        t.save(u["name"], ("approved as an exception" if odd else "approved") if to == "approve" else "rejected" if to == "reject" else "confirmed by phone", (f"{no}, {money(i['total'], cur)}" if i["total"] else no) + (f". {why}" if why else ""), {"inv": no})

def undo(u, body):
    with LOCK:
        allow(u, *PAY); t, no, why = Change(), clean(body.get("no")), clean(body.get("why"), 500); o, i, where = t.find(no)
        need(not rules.opened(i), "This invoice hasn’t been decided."); need(not i.get("paid"), "It is on a downloaded payment list, so it can’t be undone."); need(where != "order" or o["g"] != "done", "Its order is complete, so it can’t be changed.")
        need(not i.get("fileOnly"), "There is no invoice to decide on. Add the file again instead."); need(why, "Give a reason.")
        i.update(tone="hold", status="On hold", proof=None, forced=False, called=False, undone=u["name"])
        if where == "order":
            if not any(e[2] == no for l in o["lines"] for e in l["inv"]): o = t.put("order", o["id"], rules.beside({**o, "invoices": [x for x in o["invoices"] if x["no"] != no]}, i))
            t.settle(o["id"])
        elif where == "stray": t.get("stray", no)["i"] = watch(t.world(), o, i)
        t.save(u["name"], "undid a decision", f"{no}. {why}", {"inv": no})

def place(u, body):
    """A person says which order an invoice without a PO number belongs to."""
    with LOCK:
        allow(u, *PAY); t, no = Change(), clean(body.get("no")); o, i, where = t.find(no); need(where == "stray" and rules.opened(i), "Its order is already confirmed."); seen(i, u, body); need(i["tone"] != "bad", "This may be fraud. Call the vendor first.")
        i = {**i, "noPo": False, "placedBy": u["name"], "tone": "hold"}; t.drop("stray", no); t.put("order", o["id"], rules.beside(o, i)); t.settle(o["id"]); t.save(u["name"], "confirmed the PO", f"{no} belongs to {o['id']}", {"inv": no})

def same_item(u, body):
    """A person says the vendor's name for an item is ours. The app remembers it for this vendor."""
    with LOCK:
        allow(u, *PAY); t, no = Change(), clean(body.get("no")); o, i, where = t.find(no); ask = i.get("ask"); need(ask and rules.opened(i) and o, "There is nothing to confirm here.")
        t.get("meta", "aliases")[f"{o['vendor']}|{intake.norm(ask['said'])}"] = intake.norm(ask["item"]); t.settle(o["id"], reread=True); t.save(u["name"], "confirmed an item", f"{no}: “{ask['said']}” is “{ask['item']}”", {"inv": no})

def asked(u, body):
    with LOCK:
        allow(u, *PAY); t, no = Change(), clean(body.get("no")); _, i, _ = t.find(no); need(rules.opened(i), "This invoice has already been decided."); i["asked"] = True; t.save(u["name"], "asked the vendor for a correction", no, {"inv": no})

def fix(u, body):
    """The AI misread something, or the picture was too unclear to trust it. The picture stays as it is; the checks run again, and someone else approves."""
    with LOCK:
        allow(u, *PAY); t, no, said = Change(), clean(body.get("no")), []; o, i, where = t.find(no); need(i["tone"] in ("hold", "ready"), "Only an invoice that is waiting can be corrected."); need(where == "order", "Confirm its order first."); seen(i, u, body); x = i["x"]; need(not (x["twin"] or x["fake"]), "Settle the warning first.")
        lines, wrong, cur, gaps = body.get("lines") or [], "Every figure must be above zero.", o["cur"], list(i.get("gaps") or []); need(len(lines) == len(i["bill"]), wrong)
        for b, l in zip(i["bill"], lines):
            q, p = figure(l.get("q"), wrong), figure(l.get("p"), wrong)
            if b["q"] != q: said.append(f"quantity from {num(b['q'])} to {num(q)}")
            if b["price"] != p: said.append(f"unit price from {money(b['price'], cur)} to {money(p, cur)}")
            b.update(q=q, price=p)
        total = figure(body.get("total"), wrong)
        if total != i["total"]: said.append(f"total from {money(i['total'], cur)} to {money(total, cur)}"); i["total"] = total
        new, blurry, same = no, unclear(i), not said
        if "number" in gaps or blurry and "number" in body:
            v = clean(body.get("number"), 60); need(v, "Enter the invoice number.")
            if v != i["printed"]: said.append(f"invoice number to {v}"); i["printed"] = v; new = t.key(v)
        if "date" in gaps or blurry and "date" in body:
            v = typed_date(body.get("date"))
            if v != i["date"]: said.append(f"date to {v}"); i["date"] = v
        need(said or blurry, "Nothing was changed."); note = f"{u['name']} corrected the {' and the '.join(said)}." if said else f"{u['name']} checked every figure against the picture."
        if not same: i["tax"] = None; [b.update(amt=None) for b in i["bill"]]
        i["gaps"] = []; i["trouble"] = [y for y in i.get("trouble") or [] if not y.get("sums")]
        made = {**i, "no": new, "tone": "hold", "fixedBy": u["id"], "fixedName": u["name"], "fixes": [*(i.get("fixes") or []), note], "cov": intake.cover(i["bill"])}
        t.swap(o, no, made); t.settle(o["id"]); t.save(u["name"], "corrected the AI reading" if said else "confirmed the AI reading", f"{new}: {', '.join(said) or 'every figure checked against the picture'}", {"inv": new}); return {"no": new}

def draft_of(w, o, i):
    """The invoice as it is printed, for Admin's form."""
    rec = w.rec(o); return {"from": i.get("from") or rec["email"], "date": i["date"], "po": "" if i.get("noPo") else i.get("paperPo") or o["id"], "payTo": i.get("payTo") or rec["bank"]}

def change(u, body):
    """Admin rewrites an invoice to test the app, which then decides as if it had always been that way."""
    with LOCK:
        allow(u, "admin"); t, no = Change(), clean(body.get("no")); o, i, where = t.find(no); need(where != "loose", "This one never became an invoice on an order, so there is nothing to change.")
        need(not i.get("paid"), "It is on a downloaded payment list, so it can’t be changed."); need(where == "stray" or o["g"] != "done", "Its order is complete, so it can’t be changed.")
        sender, pay, po, bad = clean(body.get("from")), clean(body.get("payTo")), clean(body.get("po")).upper(), "Every quantity, price and total must be above zero."
        need(EMAIL.fullmatch(sender), "Enter an email address for the sender."); when = typed_date(body.get("date")); need(not po or po == o["id"], f"Enter {o['id']}, or leave the PO number empty."); need(pay, "Enter where it asks to be paid.")
        lines = body.get("lines") or []; need(len(lines) == len(i["paper"]), bad); total = figure(body.get("total"), bad)
        bill = [{**{k: b[k] for k in ("n", "item", "unit", "tx")}, "q": figure(l.get("q"), bad), "price": figure(l.get("p"), bad)} for b, l in zip(i["paper"], lines)]
        old = draft_of(t.world(), o, i); need((sender, when, po, pay, [(b["q"], b["price"]) for b in bill], total) != (old["from"], old["date"], old["po"], old["payTo"], [(b["q"], b["price"]) for b in i["paper"]], i.get("paperTotal") or i["total"]), "Nothing was changed.")
        made = {**keep(i), "printed": rules.printed(i), "date": when, "bill": bill, "paper": bill, "total": total, "paperTotal": total, "paperPo": po, "noPo": not po, "poSaid": "", "from": sender, "payTo": pay, "payNote": i.get("payNote") if pay == i.get("payTo") else "", "message": i.get("message") or "", "odd": bool(i.get("odd")), "buyer": db.COMPANY["name"], "cov": intake.cover(bill), "typed": True, "ai": None, "via": "email", "tone": "hold", "status": "On hold", "why": "", "proof": None}
        made.pop("spoof", None); made.pop("asked", None)
        if where == "order" and po and any(e[2] == no for l in o["lines"] for e in l["inv"]): t.swap(o, no, made)
        else:
            for l in o["lines"]: l["inv"] = [e for e in l["inv"] if e[2] != no]
            o["invoices"] = [x for x in o["invoices"] if x["no"] != no]
            if where == "stray": t.drop("stray", no)
            if po: o = t.put("order", o["id"], rules.beside(o, made))
        if not po: t.put("stray", no, {"po": o["id"], "i": watch(t.world(), o, made)})
        t.settle(o["id"]); clash = rules.paid_clash(t.world(), t.get("order", o["id"])); need(not clash, clash)
        from . import agent     # draws the changed invoice, so its picture says the same
        pic = agent.redraw(t.get("order", o["id"]), made, t.world().rec(o)); _, i, _ = t.find(no); i.update(pic); t.save(u["name"], "edited an invoice", f"{no}, for testing", {"inv": no})

# ---------------------------------------------------------------- orders and deliveries
def tax_text(l):
    if l.get("tx") != "other": need(re.fullmatch(r"No tax|([A-Za-z][A-Za-z ]{0,18} \d+(\.\d+)?%)( \+ [A-Za-z][A-Za-z ]{0,18} \d+(\.\d+)?%)?", str(l.get("tx"))), "Choose a tax."); return l["tx"]
    r = m.number(l.get("tr")); need(re.fullmatch(r"[A-Za-z][A-Za-z ]{0,18}", clean(l.get("tn"))) and r and 0 < r < 100, f"{clean(l.get('item'))}: enter the tax name and a rate between 0 and 100."); return f"{clean(l['tn'])} {num(r)}%"

def create_order(u, body):
    with LOCK:
        allow(u, "arjun", "admin"); t = Change(); v = db.memory["vendor"].get(clean(body.get("vendor"))); need(v, "Choose a vendor."); need(not v.get("blocked"), "That vendor is blocked. Unblock them first, or choose another."); cur, terms = body.get("cur"), body.get("terms"); need(cur in rules.CURRENCIES, "Choose a currency.")
        if terms == "part": pct = m.number(body.get("pct")); need(pct and 0 < pct < 100, "Enter the share paid in advance, from 1 to 99."); terms = f"{num(pct)}% in advance"
        else: need(terms in ("After delivery", "In advance"), "Choose the payment terms.")
        lines, names = [], set(); need(0 < len(body.get("lines") or []) <= 12, "Add from one to twelve items.")
        for n, l in enumerate(body["lines"], 1):
            name, unit, kind = clean(l.get("item"), 80), clean(l.get("unit"), 12), l.get("kind"); need(name, f"Item {n}: enter a name."); q, p = figure(l.get("q"), f"{name}: enter a quantity above zero."), figure(l.get("p"), f"{name}: enter a price above zero.")
            need(unit, f"{name}: enter a unit, such as pc or month."); need(plain(name) not in names, f"{name} is listed twice."); names.add(plain(name)); need(kind in ("goods", "service", "charge"), "Choose what kind of item it is.")
            lines.append({"item": name, "unit": unit, "price": p, "ordered": q, "received": 0, "inv": [], "charge": kind == "charge", "kind": kind, "tx": tax_text(l)})
        need(any(not l["charge"] for l in lines), "Add at least one item besides charges."); i = f"PO-{max(int(o['id'][3:]) for o in db.memory['order'].values()) + 1}"
        t.put("order", i, {"id": i, "pos": min(o["pos"] for o in db.memory["order"].values()) - 1, "vendor": v["name"], "cur": cur, "date": today(), "by": u["name"], "terms": terms, "lines": lines, "invoices": [], "changes": [], "g": "waiting", "t": "", "n": "", "bad": False, "dup": False}); t.settle(i, reread=True); t.save(u["name"], "created a PO", f"{i} for {v['name']}", {"po": i}); return {"id": i}

def save_order(u, body):
    with LOCK:
        allow(u, "admin"); t, said = Change(), []; o = t.get("order", clean(body.get("id"))); need(o["g"] != "done", "This order is complete, so it can’t be edited."); cur, lines, left = o["cur"], [], {n: l for n, l in enumerate(o["lines"])}
        for x in body.get("lines") or []:
            name = clean(x.get("item"), 80); need(name, "Enter a name for the new item, or remove it."); bad = f"{name}: enter a quantity and a price above zero."; q, p = figure(x.get("q"), bad), figure(x.get("p"), bad); l = left.pop(x.get("k"), None)
            if l is None: need(not any(plain(y["item"]) == plain(name) for y in o["lines"] + lines), f"{name} is listed twice."); unit = clean(x.get("unit"), 12) or "pc"; said.append(f"Added {num(q)} {unit} of {name}."); lines.append({"item": name, "unit": unit, "price": p, "ordered": q, "received": 0, "inv": [], "charge": False, "kind": "goods", "tx": tax_text(x)}); continue
            if q != l["ordered"]: said.append(f"{l['item']}: ordered from {num(l['ordered'])} to {num(q)}.")
            if p != l["price"]: said.append(f"{l['item']}: price from {money(l['price'], cur)} to {money(p, cur)}.")
            lines.append({**l, "ordered": q, "price": p})
        need(not left and len(lines) <= 20, "An item is missing. Refresh the page."); need(said, "Nothing was changed."); o.update(lines=lines, changes=[*({"text": s} for s in said), *o["changes"]]); t.settle(o["id"], reread=True); clash = rules.paid_clash(t.world(), t.get("order", o["id"])); need(not clash, clash); t.save(u["name"], "edited a PO", f"{o['id']}. {' '.join(said)}", {"po": o["id"]})

def held_for(o, l): return next((i for i in o["invoices"] if i["tone"] == "hold"), None) if not o["bad"] and not o["dup"] and o["g"] == "waiting" and rules.late(o) and rules.asks(l) > d(l["received"]) else None
def receive(u, body):
    with LOCK:
        t = Change(); o = t.get("order", clean(body.get("po"))); n = body.get("n"); need(isinstance(n, int) and 0 <= n < len(o["lines"]) and not o["lines"][n]["charge"], "That item isn’t on the order."); l = o["lines"][n]; service, back, why = l["kind"] == "service", body.get("from") is not None, clean(body.get("why"), 300)
        allow(u, "admin", "arjun" if service else "kiran"); q = d(figure(body.get("q"), "Enter how much was done." if service else "Enter how much arrived.")); left = d(l["ordered"]) - d(l["received"])
        if back:
            need(o["g"] != "done", "This order is complete, so it can’t be changed."); src = t.get("receipt", body["from"]); need(src["po"] == o["id"] and src["n"] == n and src["q"] > 0, "That entry can’t be removed.")
            spare = d(l["received"]) - (rules.taken(l) if rules.late(o) and u["id"] != "admin" else 0); most = min(d(src["q"]) - d(src.get("back") or 0), spare)
            need(q <= most, f"At most {units(most, l['unit'])} {'were recorded here.' if u['id'] == 'admin' else 'can be removed. The rest is on an accepted invoice.'}" if most > 0 else "All of this is on an accepted invoice, so it can’t be removed."); need(why, "Give a reason."); src["back"] = f(d(src.get("back") or 0) + q)
        else: need(q <= left, f"Only {units(left, l['unit'])} {'is' if left == 1 else 'are'} still expected." if left > 0 else "All of this has already been recorded.")
        before = {i["no"]: i["status"] for i in o["invoices"]}; l["received"] = f(d(l["received"]) + (-q if back else q)); r = t.seq(); t.put("receipt", r, {"id": r, "po": o["id"], "n": n, "q": f(-q if back else q), "date": today(), "by": u["name"], "why": why})
        t.settle(o["id"]); o = t.get("order", o["id"]); l = o["lines"][n]; clash = rules.paid_clash(t.world(), o); need(not clash, clash)
        moved, wait = next((i for i in o["invoices"] if i["status"] != before[i["no"]]), None), held_for(o, l); bill = lambda i: f"Invoice {i['no']} for {money(i['total'], o['cur'])}"
        then = (f"{bill(moved)} was approved by the app." if moved["tone"] == "ok" else f"{bill(moved)} was already accepted, so it is back on hold." if moved["tone"] == "hold" else f"{bill(moved)} is ready for Asha or Meera to approve.") if moved else f"{bill(wait)} is still waiting. {rules.missing(l)}." if wait else "This order’s invoice still has a problem to settle." if o["g"] == "attention" else "No invoice was waiting for this."
        amount = f"{units(q, l['unit'])} of {l['item']}"; t.save(u["name"], "removed goods" if back else "recorded a service" if service else "recorded goods", f"{o['id']}: {amount}" + (f". {why}" if why else ""), {"po": o["id"]})
        return {"po": o["id"], "head": f"Removed {amount}" if back else f"Recorded {amount} as done" if service else f"Recorded {amount}", "then": then}

# ---------------------------------------------------------------- vendors
def add_vendor(u, body):
    with LOCK:
        allow(u, "arjun", "admin"); t = Change(); v = {k: clean(body.get(k), 120) for k in ("name", "city", "cur", "email", "phone", "bank", "tax")}; v["cur"] = v["cur"].upper(); need(v["name"], "Enter the company name.")
        need(not any(intake.company_name(x["name"]) == intake.company_name(v["name"]) for x in db.memory["vendor"].values()), "That vendor is already on the list."); need(v["cur"] in rules.CURRENCIES, f"Enter one of these currencies: {', '.join(rules.CURRENCIES)}."); need(EMAIL.fullmatch(v["email"]), "Enter the email they bill from."); need(v["phone"], "Enter a phone number, so fraud warnings can be checked by calling."); need(len(plain(v["bank"])) >= 6, "Enter the bank account.")
        t.put("vendor", v["name"], v); t.settle(reread=True); t.save(u["name"], "added a vendor", v["name"], {"ven": v["name"]}); return {"name": v["name"]}

def set_vendor(u, t, v, what, detail):
    t.settle(*[o["id"] for o in t.all("order") if o["vendor"] == v["name"]], reread=True); t.save(u["name"], what, detail, {"ven": v["name"]})
tail = lambda b: f"account ending {b.replace(' ', '')[-4:]}"
def vendor(u, body):
    with LOCK:
        t, do, why = Change(), body.get("do"), clean(body.get("why"), 300); v = t.get("vendor", clean(body.get("name"))); wait = v.get("pending"); name = v["name"]
        if do == "block": allow(u, *PAY, "admin"); need(why, "Give a reason."); was = v.get("blocked"); v["blocked"] = "" if was else why; return set_vendor(u, t, v, "unblocked a vendor" if was else "blocked a vendor", f"{name}. {why}")
        if do == "edit":
            allow(u, "admin"); e, p, b, x = (clean(body.get(k), 120) for k in ("email", "phone", "bank", "tax")); need(EMAIL.fullmatch(e), "Enter an email address."); need(len(plain(b)) >= 6, "Enter the bank account."); v.update(email=e, phone=p, bank=b, tax=x); return set_vendor(u, t, v, "edited a vendor", f"{name}, for testing")
        allow(u, *PAY)
        if do == "bank": b = clean(body.get("bank"), 60); need(not wait, "A change is already waiting for confirmation."); need(len(plain(b)) >= 6, "Enter the new bank account."); need(plain(b) != plain(v["bank"]), "That is already the account on record."); v["pending"] = {"bank": b, "by": u["name"]}; return set_vendor(u, t, v, "asked for a bank change", f"{name}, to {tail(b)}")
        need(wait, "There is no change to answer.")
        if do == "confirm": need(wait["by"] != u["name"], "The other approver has to call the vendor and confirm it."); v.update(old=[*(v.get("old") or []), v["bank"]], bank=wait["bank"], pending=None); return set_vendor(u, t, v, "confirmed a bank change", f"{name}, now {tail(v['bank'])}")
        need(do == "refuse", "Choose what to do."); v["pending"] = None; set_vendor(u, t, v, "withdrew a bank change" if wait["by"] == u["name"] else "rejected a bank change", name)

# ---------------------------------------------------------------- settings and payments
def read_settings(body):
    out = {"auto": bool(body.get("auto")), "limits": {}, "diff": {}}
    for k, most in (("limits", 10**10), ("diff", 1000)):
        for c, x in (body.get(k) or {}).items():
            if str(x if x is not None else "").strip() == "": continue
            need(c in rules.CURRENCIES, "That currency isn’t supported."); v = figure(x, "Every amount must be a number.", zero=True); need(v <= most, f"{c}: the difference allowed can be at most 1,000."); out[k][c] = v
    return out
def moved(new):
    t = Change(); w = t.world(new); out = []
    for o in t.all("order"):
        for a, b in zip(o["invoices"], rules.conclude(w, copy.deepcopy(o))["invoices"]):
            if a["tone"] != b["tone"]: out.append({"no": a["no"], "to": b["tone"]})
    return out
def preview(u, body): 
    with LOCK: allow(u, "meera", "admin"); return {"moves": moved(read_settings(body))}
def change_settings(u, body):
    with LOCK:
        allow(u, "meera", "admin"); t, old, new = Change(), settings(), read_settings(body); need(old != new, "Nothing was changed."); show = lambda x: "none" if x is None else num(x)
        said = ([f"Automatic approval {'on' if new['auto'] else 'off'}"] if old["auto"] != new["auto"] else []) + [f"{c} limit from {show(old['limits'].get(c))} to {show(new['limits'].get(c))}" for c in rules.CURRENCIES if old["limits"].get(c) != new["limits"].get(c)] + [f"{c} difference from {show(old['diff'].get(c, 0))} to {show(new['diff'].get(c, 0))}" for c in rules.CURRENCIES if old["diff"].get(c, 0) != new["diff"].get(c, 0)]
        t.put("meta", "settings", new); t.settle(*[o["id"] for o in t.all("order")]); t.save(u["name"], "changed the settings", ". ".join(said))

def pay(u, body):
    """Closes the payment list. Each approved invoice goes on exactly one list, and only to the account on record."""
    with LOCK:
        allow(u, *PAY); t, rows, sums = Change(), [], {}; day = today()
        for o in sorted(t.all("order"), key=lambda o: o["pos"]):
            for i in o["invoices"]:
                if i["tone"] == "ok" and not i.get("paid"):
                    t.get("order", o["id"]); rec = db.memory["vendor"][o["vendor"]]; rows.append({"no": i["no"], "vendor": o["vendor"], "po": o["id"], "cur": o["cur"], "total": i["total"], "account": rec["bank"], "by": i["status"].removeprefix("Approved by ").replace("the app", "The app")}); sums[o["cur"]] = sums.get(o["cur"], D0) + d(i["total"])
        need(rows, "Nothing is waiting to be paid."); nos = {r["no"] for r in rows}
        for o in {r["po"] for r in rows}:
            for i in t.get("order", o)["invoices"]:
                if i["no"] in nos: i["paid"] = day
        n = t.seq(); text = f"{len(rows)} {'invoice' if len(rows) == 1 else 'invoices'}, {', '.join(money(x, c) for c, x in sums.items())}"
        t.put("list", n, {"id": n, "date": day, "by": u["name"], "nos": sorted(nos), "sum": text, "rows": rows}); t.save(u["name"], "downloaded a payment list", text); return {"id": n, "sum": text}

ACTIONS = {"decide": decide, "undo": undo, "place": place, "same-item": same_item, "asked": asked, "fix": fix, "change": change, "order": create_order, "order-edit": save_order, "receive": receive, "vendor-add": add_vendor, "vendor": vendor, "settings": change_settings, "settings-preview": preview, "pay": pay}

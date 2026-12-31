"""Every check and every decision. Plain code: no AI and no database, so the same facts always give the same answer.

One order is decided at a time, together with the invoices on it. The AI only reads; what it read arrives here as plain figures.
An invoice's tone says where it stands: ok (approved), ready (needs a person's yes), hold, bad (possible fraud), no (rejected)."""
import re
from datetime import datetime, timedelta, timezone
from .money import D, D0, SYMBOL, places

APP = "Approved by the app"
STAGES = ["File", "AI reading", "Totals and dates", "Vendor", "Duplicates", "Order", "Delivery"]
CURRENCIES = "INR USD EUR GBP AED SGD AUD CAD CHF JPY".split()
LURE = re.compile(r"ignore|approve|rule|instruct|account|bank|urgent|immediately|upi", re.I)
PUBLIC_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.in", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
               "gmx.com", "gmx.de", "web.de", "rediffmail.com", "zoho.com", "zohomail.in", "mail.com", "yandex.com", "qq.com", "163.com"}
HAIR = D("0.0005")      # smaller than any real quantity, so repeating decimals never raise a false alarm

# --- numbers and dates as people read them ---
def d(x): return x if isinstance(x, D) else D(str(x))
def group(x, indian=True, least=0, most=3):
    """1234567.5 becomes 12,34,567.5 in India and 1,234,567.5 elsewhere."""
    x = d(x).quantize(D(1).scaleb(-most), "ROUND_HALF_UP"); sign = "-" if x < 0 else ""
    whole, _, dec = f"{abs(x):f}".partition("."); dec = dec.rstrip("0").ljust(least, "0")
    if indian:
        head, tail = whole[:-3], whole[-3:]
        while head: tail = head[-2:] + "," + tail; head = head[:-2]
        whole = tail
    else: whole = f"{int(whole):,}"
    return sign + whole + ("." + dec if dec else "")
num = group
def money(x, cur):
    most = places(cur); x = d(x).quantize(D(1).scaleb(-most), "ROUND_HALF_UP")
    return (SYMBOL.get(cur) or f"{cur} ") + group(x, cur == "INR", most if x % 1 else 0, most)
def units(n, u):
    w = "piece" if u == "pc" else u
    return f"{num(n)} " + (("boxes" if w == "box" else w + "s") if d(n) != 1 and re.fullmatch("piece|month|trip|seat|roll|day|hour|box|visit|licence", w) else w)
def day(text):
    try: return datetime.strptime(str(text), "%d %B %Y").date()
    except ValueError: return None
def long(d_): return f"{d_.day} {d_:%B %Y}"
def latest_today():
    """Today in the time zone furthest ahead, so a server abroad never calls an honest date 'the future'."""
    return (datetime.now(timezone.utc) + timedelta(hours=14)).date()
def rate(tx): return sum((D(x) for x in re.findall(r"[0-9.]+", tx or "")), D0) / 100
def plain(t): return re.sub(r"[^a-z0-9]", "", (t or "").lower())
def number_key(s): return re.sub(r"[^A-Z0-9]", "", (s or "").upper()).translate(str.maketrans("OQILZSB", "0011258"))
def s_(x): return "" if d(x) == 1 else "s"

# --- small facts about an order ---
nick = lambda o: o["vendor"].split(" ")[0]
late = lambda o: o["terms"] == "After delivery"
part_of = lambda o: D(m[1]) if (m := re.match(r"([0-9.]+)%", o["terms"])) else D0
goods = lambda o: [l for l in o["lines"] if not l["charge"]]
taken = lambda l: sum((d(e[0]) for e in l["inv"] if e[1] == 1), D0)
asks = lambda l: sum((d(e[0]) for e in l["inv"]), D0)
opened = lambda i: i["tone"] in ("hold", "ready", "bad")
by_person = lambda i: i["tone"] == "ok" and i["status"] != APP
printed = lambda i: i.get("printed") or i["no"]
def paid_at(o, l, no):
    n = o["lines"].index(l); i = next((x for x in o["invoices"] if x["no"] == no), None)
    b = next((b for b in i["bill"] if b["n"] == n), None) if i else None
    return d(b["price"]) if b else d(l["price"])
def missing(l):
    n = d(l["ordered"]) - d(l["received"])
    return (units(n, l["unit"]) if n == d(l["ordered"]) else f"{num(n)} of {units(l['ordered'], l['unit'])}") + " " + (("isn’t done yet" if n == 1 else "aren’t done yet") if l["kind"] == "service" else "hasn’t arrived" if n == 1 else "haven’t arrived")

class World:
    """What an order is judged against: our vendor records, the settings, and the vendor's other invoices."""
    def __init__(self, vendors, settings, elders=lambda o, i: []): self.vendors, self.settings, self.elders = vendors, settings, elders
    def rec(self, o): return self.vendors.get(o["vendor"]) or {"email": "", "bank": "", "tax": "", "phone": "", "city": ""}
    def limit(self, o): return self.settings["limits"].get(o["cur"])
    def slack(self, cur): return d(self.settings["diff"].get(cur) or 0)

# --- check 3: does it add up? ---
def net_of(i): return sum((d(b["amt"]) if b.get("amt") is not None else d(b["q"]) * d(b["price"]) for b in i["bill"]), D0) + d(i.get("other") or 0) - d(i.get("less") or 0)
def adds(i):
    """What the lines and tax come to. The tax printed on the invoice counts; without one it is worked out from the rates."""
    tax = d(i["tax"]) if i.get("tax") is not None else sum((d(b["q"]) * d(b["price"]) * rate(b["tx"]) for b in i["bill"]), D0)
    return net_of(i) + tax
def flaw(w, o, i):
    """The first thing wrong with the invoice's own details. at is the check that finds it."""
    cur, name = o["cur"], nick(o); room = max(w.slack(cur), D(1).scaleb(-places(cur)) * max(1, len(i["bill"]))) + D("0.005")
    first = sorted((t for t in i.get("trouble") or [] if t["at"] <= 2), key=lambda t: t["at"])
    if first: return first[0]
    for b in i["bill"]:
        if b.get("amt") is not None and abs(d(b["q"]) * d(b["price"]) - d(b["amt"])) > room:
            agreed = d(o["lines"][b["n"]]["price"]); shown = max(0, -d(b["price"]).as_tuple().exponent)      # 0.0333 is often printed as 0.03
            if not (agreed.quantize(D(1).scaleb(-shown)) == d(b["price"]) and abs(d(b["q"]) * agreed - d(b["amt"])) <= room):
                return {"at": 2, "sums": True, "t": "The figures don’t add up", "order": "An invoice’s figures don’t add up", "n": "Compare it with the invoice, and correct what was read.", "say": f"{b['item']}: {num(b['q'])} at {money(b['price'], cur)} is {money(d(b['q']) * d(b['price']), cur)}, but the line says {money(b['amt'], cur)}."}
    if abs(adds(i) - d(i["total"])) > room:
        return {"at": 2, "sums": True, "t": "The figures don’t add up", "order": "An invoice’s figures don’t add up", "n": "Compare it with the invoice, and correct what was read.", "say": f"The lines and tax come to {money(adds(i), cur)}, but the total says {money(i['total'], cur)}."}
    when = day(i["date"])
    if when and when > latest_today(): return {"at": 2, "t": "It is dated in the future", "order": "An invoice is dated in the future", "n": "Ask the vendor for a corrected invoice.", "say": f"The invoice is dated {i['date']}, which hasn’t happened yet."}
    if when and when < day(o["date"]): return {"at": 5, "t": "It is dated before the order", "order": "An invoice is dated before the order", "n": "Ask the vendor for a corrected invoice.", "say": f"The invoice is dated {i['date']}, but {o['id']} was only created on {o['date']}."}
    return next(iter(i.get("trouble") or []), None)

# --- check 4: is it really our vendor? ---
def known_sender(rec, got):
    """An address on the record, or the same company's own domain. Anyone can open a Gmail account, so there the whole address must match."""
    got = (got or "").strip().lower(); mine = [e for e in re.split(r"[;,\s]+", (rec["email"] or "").lower()) if e]
    return got in mine or got.rpartition("@")[2] in {e.rpartition("@")[2] for e in mine} - PUBLIC_MAIL
def forged(w, o, i):
    rec = w.rec(o)
    f = {"from": bool(i.get("from")) and not known_sender(rec, i["from"]), "pay": bool(i.get("payTo")) and plain(i["payTo"]) not in {plain(b) for b in [rec["bank"], *(rec.get("old") or [])]},
         "msg": bool(i.get("message")) and bool(i.get("odd") or LURE.search(i["message"])), "tax": bool(i.get("taxId") and rec.get("tax")) and plain(i["taxId"]) != plain(rec["tax"]), "name": bool(i.get("nameSaid")), "spoof": bool(i.get("spoof"))}
    return f if not i.get("called") and any(f.values()) else None

# --- check 5: have we seen it before? ---
def twin_of(w, o, i):
    """An older invoice from this vendor with the same date and total on the same order, or with the same number."""
    at = next((k for k, x in enumerate(o["invoices"]) if x["no"] == i["no"]), 0)
    older = [x for x in o["invoices"][at + 1:] if x["tone"] != "no"]
    same = next((x for x in older if x["date"] == i["date"] and abs(d(x["total"]) - d(i["total"])) < D("0.01")), None)
    if same: return same | {"how": "total"}
    key = number_key(printed(i))
    for x in [*older, *w.elders(o, i)]:
        other = number_key(printed(x)); a, b = sorted((key, other), key=len)
        gap = abs((day(x["date"]) - day(i["date"])).days) if day(x["date"]) and day(i["date"]) else 0
        if other == key and gap <= 180: return x | {"how": "number"}
        if len(a) >= 3 and b.startswith(a) and 0 < len(b) - len(a) <= 2 and not re.search(r"\d", re.sub(r"[^A-Z0-9]", "", printed(i if b == key else x).upper())[len(a):]) and d(x["total"]) == d(i["total"]): return x | {"how": "number"}
    return None

# --- everything the page shows about one invoice ---
CHIP = {"ok": ("var(--chipOk)", "var(--chipOkText)"), "hold": ("var(--chipHold)", "var(--chipHoldText)"), "bad": ("var(--chipBad)", "var(--chipBadText)")}
def chip(k): return {"bg": CHIP[k][0], "fg": CHIP[k][1]}
def why_line(x, o):
    b, l, cur = x["b"], x["l"], o["cur"]
    if x["dear"] > 0: return f"charges {money(b['price'], cur)} each, but the order says {money(l['price'], cur)}." + (f" It also bills {num(x['more'])} more than were left." if x["more"] > 0 else "")
    if x["room"]: return f"bills {num(b['q'])}, but only {num(x['room'])} {'was' if x['room'] == 1 else 'were'} left on the order."
    return f"bills {num(b['q'])}, but nothing was left on the order."

def examine(w, o, i):
    rec, cur, name = w.rec(o), o["cur"], nick(o); lines = []
    for b in i["bill"]:
        l = o["lines"][b["n"]]; at = next((k for k, e in enumerate(l["inv"]) if e[2] == i["no"]), -1)
        before = sum((d(e[0]) for e in (l["inv"][:at] if at >= 0 else [e for e in l["inv"] if e[1] == 1])), D0)
        part, ordered, q, price = part_of(o), d(l["ordered"]), d(b["q"]), d(b["price"])
        room = max(D0, ordered - before); here = max(D0, (max(d(l["received"]), ordered * part / 100) if part else d(l["received"])) - before)
        dear = price - d(l["price"]); dear = dear if dear > 0 and dear * q > w.slack(cur) else min(dear, D0); more = q - room; more = more if more > HAIR else min(more, D0)
        wait = q - here if not l["charge"] and (late(o) or part) else D0; undone = "not done yet" if l["kind"] == "service" else "not arrived"
        wrong = f"{money(dear, cur)} too much each" if dear > 0 else f"{num(more)} more than ordered" if more > 0 else ""; slow = f"{num(wait)} {undone}" if not wrong and wait > HAIR else ""
        lines.append({"b": b, "l": l, "before": before, "room": room, "here": here, "dear": dear, "more": more, "wrong": wrong, "slow": slow, "show": {"item": b["item"], "ordered": units(ordered, l["unit"]), "price": f"at {money(l['price'], cur)}", "received": "Not needed" if l["charge"] else num(l["received"]), "before": num(before),
                      "now": units(q, b["unit"]), "nowPrice": f"at {money(price, cur)}", "say": wrong or slow or "Fits", **chip("hold" if wrong or slow else "ok")}})
    wrong, slow = next((x for x in lines if x["wrong"]), None), next((x for x in lines if x["slow"]), None)
    blocked = rec.get("blocked"); twin = twin_of(w, o, i) if opened(i) and not blocked else None; fake = i["tone"] == "bad"; early = flaw(w, o, i); off = None if fake else early
    trick = (forged(w, o, i) or {"from": True, "pay": False, "msg": False, "tax": False, "name": False, "spoof": False}) if fake else None
    lost, stop = bool(i.get("noPo")) and not blocked, not fake and bool(blocked) and not (off and off["at"] <= 2)
    too_much = sum((d(x["b"]["q"]) * d(x["b"]["price"]) - min(d(x["b"]["q"]), x["room"]) * min(d(x["b"]["price"]), d(x["l"]["price"])) for x in lines), D0)
    says = {"lost": f"The invoice shows {i['poSaid']}, which isn’t an open order for {o['vendor']}. The vendor and the item fit {o['id']}." if i.get("poSaid") else f"The invoice shows no PO number. The vendor and the item fit {o['id']}.", "off": off["say"] if off else "", "vendor": "", "twin": "", "wrong": "", "slow": ""}
    if fake: says["vendor"] = " ".join(x for x in (
        f"The sender is {i['from']}. Our record says {rec['email']}." if trick["from"] else "", f"The email provider couldn’t confirm that {i.get('from')} really sent it." if trick["spoof"] else "",
        f"It {'also ' if trick['from'] else ''}asks to be paid to {i['payTo']}, which isn’t the account in our record." if trick["pay"] else "", f"It shows tax ID {i['taxId']}. Our record says {rec['tax']}." if trick["tax"] else "",
        f"The tax ID belongs to {o['vendor']}, but the invoice says {i['nameSaid']}." if trick["name"] else "", "A message on it tries to steer the app. Text on an invoice never changes the rules." if trick["msg"] else "", "The picture isn’t clear, so this may also be a misreading." if any(t.get("blur") for t in i.get("trouble") or []) and (trick["pay"] or trick["tax"] or trick["name"]) else "") if x)
    if twin: says["twin"] = (f"Same vendor, date and total as {twin['no']}{', which is already approved' if twin['tone'] == 'ok' else ''}. Only the number is written differently." if twin["how"] == "total" and number_key(printed(twin)) != number_key(printed(i)) or twin["how"] == "total" else
                             f"{twin['no']} from this vendor has {'the same' if number_key(printed(twin)) == number_key(printed(i)) else 'almost the same'} number{' and is already approved' if twin['tone'] == 'ok' else ''}. The date or total is different.")
    if wrong: says["wrong"] = f"{wrong['b']['item']}: {why_line(wrong, o)} That is {money(too_much, cur)} too much, before tax."
    if slow:
        q, here, service = slow["b"]["q"], slow["here"], slow["l"]["kind"] == "service"
        says["slow"] = f"{slow['b']['item']}: " + (f"bills {num(q)}, but only {num(part_of(o))}% can be paid before it arrives." if not late(o) else f"bills {num(q)}, but only {num(here)} {'has' if here == 1 else 'have'} {'been done' if service else 'arrived'}." if here else f"bills {num(q)}, but {'nothing is done yet' if service else 'none have arrived'}.")
    at = 3 if fake else off["at"] if off and off["at"] <= 2 else 3 if stop else 4 if twin else off["at"] if off else 5 if lost or wrong else 6 if slow else -1
    pages = f"{'One page' if (i.get('pages') or 1) == 1 else num(i['pages']) + ' pages'}"; via = i.get("via") or "email"
    ai = i.get("ai") or {}; how = "Admin typed these figures, so the AI had nothing to read. " if i.get("typed") else f"Read by {ai['model']} in {ai['seconds']} seconds. " if ai.get("seconds") else {"form": "The AI is off, so the figures came straight from the form. ", "saved": "The AI is off, so a saved reading was used. "}.get(ai.get("off"), "")
    fine = [f"{pages}, uploaded by {i['who']}." + (f" It was sent from {i['from']}." if i.get("from") else "") if via == "upload" else f"{pages}, by email from {i.get('from') or rec['email']}.",
            f"{how}{'Written in German. ' if german(o, rec) else ''}Invoice {i['no']}, {len(i['bill'])} {'line' if len(i['bill']) == 1 else 'lines'}, total {money(i['total'], cur)}." + (" A second AI model read the same." if i.get("twice") else "") + (f" {' '.join(i['fixes'])}" if i.get("fixes") else ""),
            f"The lines, tax and total add up. It is billed to {i.get('buyer') or 'our company'}.", f"The sender’s address isn’t in our record, but {name} confirmed the invoice by phone." if i.get("called") else f"{o['vendor']} is an approved vendor. The tax ID and bank account match our record. Nobody said who sent it." if via == "upload" and not i.get("from") else f"{o['vendor']} is an approved vendor. The sender, tax ID and bank account match our record.",
            "No other invoice from this vendor looks the same.", f"The items, quantities and prices fit {o['id']}." + (f" {i['placedBy']} confirmed the order, because the invoice shows {i['poSaid'] if i.get('poSaid') else 'no PO number'}." if i.get("placedBy") else ""),
            f"The order is paid {'in advance' if o['terms'] == 'In advance' else o['terms']}, so nothing has to arrive first." if not late(o) else "Nothing here has to be delivered." if all(x["l"]["charge"] for x in lines) else "What is billed here has been provided." if any(x["l"]["kind"] == "service" for x in lines) else "Everything billed here has arrived."]
    found = says["vendor"] if fake else says["off"] if off and at == off["at"] and not stop and not (twin and off["at"] > 4) else f"{o['vendor']} is blocked in our record." if stop else says["twin"] if twin else says["lost"] if lost else says["wrong"] if wrong else says["slow"]
    # A check with a problem of its own never shows as passed, even when a later, more serious one decides what happens.
    also = {}
    for t in [*(i.get("trouble") or []), *([early] if early else [])]: also.setdefault(t["at"], t["say"])
    checks = [{"name": STAGES[k], "state": ("bad" if fake else "hold") if k == at else "skip" if 0 <= at < k else "hold" if k in also else "ok", "say": found if k == at else "Not checked, because of the problem above." if 0 <= at < k else also.get(k) or fine[k]} for k in range(7)]
    def same(k, a, b, ok, no=""): return {"k": k, "a": a, "b": b, "say": "Same" if ok else no or "Different", **chip("ok" if ok else "bad" if fake else "hold")}
    pairs = []
    if fake:
        tail = f"Bank account ending {rec['bank'][-4:]}"
        pairs = [same("Sender", i.get("from") or "Not given", rec["email"], not (trick["from"] or trick["spoof"]), "Not confirmed" if trick["spoof"] and not trick["from"] else ""), same("Pay to", i["payTo"] if trick["pay"] else tail if i.get("payTo") else "None shown", tail, not trick["pay"]), same("Tax ID", i.get("taxId") or rec["tax"] or "None", rec["tax"] or "None", not trick["tax"]),
                 *([same("Name", i["nameSaid"], o["vendor"], False)] if trick["name"] else []), same("PO number", i.get("poSaid") or "None shown" if i.get("noPo") else o["id"], o["id"], not i.get("noPo"), "Different" if i.get("poSaid") else "Missing"), *([same("Message", i["message"], "None expected", False, "Suspicious")] if trick["msg"] else [])]
    elif twin and not (off and off["at"] <= 2):
        items = ["; ".join(f"{b['item']}, {units(b['q'], b['unit'])}" for b in x["bill"]) for x in (i, twin)]; exact = printed(i) == printed(twin)
        pairs = [same("Invoice number", printed(i), printed(twin), exact, "Almost the same" if number_key(printed(i)) == number_key(printed(twin)) or twin["how"] == "total" else "Similar"), same("Invoice date", i["date"], twin["date"], i["date"] == twin["date"]), same("For", *items, twin["how"] == "total" or items[0] == items[1]), same("Total with tax", money(i["total"], cur), money(twin["total"], cur), d(i["total"]) == d(twin["total"]))]
        pairs = [p | chip("hold") if p["say"] == "Same" else p for p in pairs]
    seen_off = off if off and not stop and not (twin and off["at"] > 4) else None; seen_twin = None if off and off["at"] <= 2 else twin
    marks = ([["sender"] if trick["from"] or trick["spoof"] else [], ["bank"] if trick["pay"] or trick["msg"] else [], ["vendor"] if trick["tax"] or trick["name"] else []], "bad") if fake else ([["vendor"]], "hold") if stop else ([off.get("marks") or (["lines", "sums"] if off.get("sums") else ["date"])], "hold") if off and not twin else ([["number", "date", "sums"]], "hold") if twin else ([["po"]], "hold") if lost else ([["lines"]], "hold") if wrong or slow else ([], "")
    return {"at": at, "fake": fake, "stop": stop, "trick": trick, "off": seen_off, "twin": seen_twin, "lost": lost and not off and not twin and not fake, "wrong": wrong, "slow": slow, "says": says, "tooMuch": too_much, "checks": checks, "lines": [x["show"] for x in lines], "pairs": pairs, "marks": [sum(marks[0], []), marks[1]]}
def german(o, rec): return o["cur"] == "EUR" and bool(re.search("Deutschland|Germany", rec.get("city") or ""))
def public(x):
    """The same, without the working parts, ready to be saved and sent to the page."""
    out = {k: x[k] for k in ("at", "fake", "stop", "trick", "off", "lost", "says", "checks", "lines", "pairs", "marks")}
    out.update(tooMuch=float(x["tooMuch"]), wrong=bool(x["wrong"]), slow={"kind": x["slow"]["l"]["kind"]} if x["slow"] else None, twin={k: x["twin"][k] for k in ("no", "tone", "how")} if x["twin"] else None); return out

def needs(w, o, i):
    """Why a matching invoice still needs a person. Empty means the app approves it."""
    limit = w.limit(o)
    if i.get("undone"): return f"{i['undone']} undid the last decision, so a person has to decide."
    if not w.settings["auto"]: return "Automatic approval is switched off."
    if limit is None: return f"There is no automatic limit for {o['cur']}, so a person decides."
    if d(i["total"]) > d(limit): return f"It is over the {money(limit, o['cur'])} limit for automatic approval."
    if i.get("fixedBy"): return f"{i['fixedName']} checked the AI reading, so someone else has to approve it."
    if i.get("called"): return f"{nick(o)} confirmed it by phone. It is paid only to the account in our record."
    if i.get("placedBy"): return f"{i['placedBy']} confirmed the order, so a person has to approve it."
    if not late(o) and any(d(l["received"]) < d(l["ordered"]) for l in goods(o)): return ("Not everything" if any(d(l["received"]) > 0 for l in goods(o)) else "Nothing") + " has arrived, but the order allows paying first."
    if i.get("via") == "upload" and not i.get("from"): return "It was uploaded without saying who sent it, so a person approves it."
    return next(iter(i.get("notes") or []), "")

def why_held(w, o, no):
    """Why one invoice is held: price first, then quantity, then delivery."""
    cur = o["cur"]
    for l in o["lines"]:
        at = next((k for k, e in enumerate(l["inv"]) if e[2] == no), -1)
        if at < 0: continue
        q, before = d(l["inv"][at][0]), sum((d(e[0]) for e in l["inv"][:at]), D0); room, here = max(D0, d(l["ordered"]) - before), max(D0, d(l["received"]) - before); price = paid_at(o, l, no)
        if price > d(l["price"]) and (price - d(l["price"])) * q > w.slack(cur): return f"Charges {money(price, cur)} each. The order says {money(l['price'], cur)}."
        if q > room + HAIR: return f"Bills {num(q)}, but only {num(room)} {'was' if room == 1 else 'were'} left on the order." if room else f"Bills {num(q)}, but nothing was left on the order."
        if not l["charge"] and late(o) and q > here + HAIR: return f"Bills {num(q)}, but only {num(here)} of them {'has' if here == 1 else 'have'} arrived." if here else f"Bills {num(q)}, but none of them have arrived."
        if not l["charge"] and part_of(o) and q > max(here, d(l["ordered"]) * part_of(o) / 100 - before) + HAIR: return f"Bills {num(q)}, but only {num(part_of(o))}% can be paid before it arrives."
    return ""

def beside(o, i):
    """The order with one more invoice on it. The newest comes first."""
    out = o | {"lines": [l | {"inv": list(l["inv"])} for l in o["lines"]], "invoices": [i, *o["invoices"]]}
    for b in i["bill"]: out["lines"][b["n"]]["inv"].append([b["q"], 0, i["no"]])
    return out

def judge(w, o, i):
    if i["tone"] == "no" or i.get("paid") or i.get("forced"): return i
    if f := forged(w, o, i):
        why = f"Sent from {i['from']}, which isn’t in our record." if f["from"] else "The email provider couldn’t confirm the sender." if f["spoof"] else "Asks to be paid to an account that isn’t in our record." if f["pay"] else "Shows a tax ID or name that isn’t in our record." if f["tax"] or f["name"] else "Carries a message that tries to steer the app."
        return i | {"proof": None, "tone": "bad", "status": "Possible fraud", "why": why}
    x = examine(w, o, i | {"tone": "hold"} if i["tone"] in ("ok", "bad") else i)
    if x["at"] >= 0: return i | {"proof": None, "tone": "hold", "status": "On hold", "why": "This vendor is blocked." if x["stop"] else x["off"]["say"] if x["off"] else f"Same date and total as {x['twin']['no']}." if x["twin"] and x["twin"]["how"] == "total" else f"Same number as {x['twin']['no']}." if x["twin"] else why_held(w, o, i["no"])}
    if i["tone"] == "ok": return i
    why = needs(w, o, i)
    return i | ({"proof": None, "tone": "ready", "status": "Recommended", "why": why} if why else {"proof": None, "tone": "ok", "status": APP, "why": "Everything matched."})

def conclude(w, o):
    """The one rule for every change, on any screen, by anyone: decide from how things stand now, as if they had always been so.
    People's own answers stay (rejected, approved as an exception, paid). A person's ordinary approval stays while the invoice still fits."""
    invoices = [dict(judge(w, o, i)) for i in o["invoices"]]
    flag = {i["no"]: -1 if i["tone"] == "bad" else 0 if i["tone"] == "hold" else 1 for i in invoices}
    o = o | {"invoices": invoices, "lines": [l | {"inv": [[e[0], flag[e[2]], e[2]] for e in l["inv"]]} for l in o["lines"]]}
    seen = [(i, examine(w, o, i)) for i in invoices]
    for i, x in seen: i["x"] = public(x) if opened(i) or not i.get("proof") else i["proof"]; i["needs"] = needs(w, o, i) if opened(i) else ""
    g, t, n = standing(w, o, seen)
    held = [x for i, x in seen if i["tone"] == "hold"]
    return o | {"g": g, "t": t, "n": n, "bad": any(i["tone"] == "bad" for i in invoices), "dup": any(x["twin"] for x in held)}

def standing(w, o, seen):
    """Which group the order is in, what is happening, and who does what next."""
    held = [(i, x) for i, x in seen if i["tone"] == "hold"]; bad = next((i for i, _ in seen if i["tone"] == "bad"), None); ready = next((i for i, _ in seen if i["tone"] == "ready"), None)
    many, name, cur, gs = len(goods(o)) > 1, nick(o), o["cur"], goods(o); tail = lambda l: f": {l['item']}" if many else ""
    pick = lambda key: next(((i, x[key]) for i, x in held if x[key]), None)
    if bad:
        f = forged(w, o, bad) or {}
        return "attention", "An invoice came from an unknown address" if not f or f["from"] or f["spoof"] else "An invoice asks to be paid to an unknown account" if f["pay"] else "An invoice doesn’t match our vendor record" if f["tax"] or f["name"] else "An invoice tries to give the app instructions", f"Call {name} on the phone number in our records."
    if pick("stop"): return "attention", f"{name} is blocked, so its invoices can’t be paid", "Unblock the vendor, or reject the invoice."
    if pick("twin"): return "attention", "An invoice seems to have arrived twice", "Compare the two and reject the duplicate."
    if hit := pick("off"): return "attention", hit[1]["order"], hit[1]["n"]
    if hit := pick("wrong"):
        x, l = hit[1], hit[1]["l"]
        return "attention", (f"An invoice charges {money(x['dear'], cur)} more per {'piece' if l['unit'] == 'pc' else l['unit']} than agreed" if x["dear"] > 0 else f"An invoice bills {num(x['more'])} more than we ordered") + tail(l), f"Ask {name} for a corrected invoice."
    if spare := next((l for l in gs if d(l["received"]) > d(l["ordered"])), None): return "attention", f"{num(d(spare['received']) - d(spare['ordered']))} more arrived than we ordered{tail(spare)}", "Send them back, or correct the order."
    if ready:
        everything, limit = all(d(l["received"]) >= d(l["ordered"]) for l in gs), w.limit(o)
        return "approve", f"The invoice matches, but is over the {money(limit, cur)} limit" if w.settings["auto"] and limit is not None and d(ready["total"]) > d(limit) else "The invoice matches, and is due before delivery" if not late(o) and not everything else "The invoice matches, and is ready to approve", "Asha or Meera approves it."
    if hit := pick("slow"): l = hit[1]["l"]; return "waiting", missing(l) + tail(l), "No action. Asha or Meera approves the invoice once they do." if needs(w, o, hit[0]) else "No action. The invoice is approved once they do."
    if wait := next((l for l in gs if d(l["received"]) < d(l["ordered"])), None): return "waiting", missing(wait) + tail(wait) if o["invoices"] or any(d(l["received"]) for l in gs) else "Nothing has arrived or been billed yet", "No action until something arrives."
    if any(taken(l) < d(l["ordered"]) for l in o["lines"]): return "waiting", "Everything has arrived, but not all of it is billed" if taken(o["lines"][0]) else "Everything has arrived, but nothing is billed yet", "No action until the vendor sends an invoice."
    return "done", "Everything is received and billed", "No action."

def paid_clash(w, o):
    """An invoice already on a payment list can't be left without what it paid for."""
    for l in o["lines"]:
        mine = [(d(e[0]), i) for e in l["inv"] for i in o["invoices"] if i["no"] == e[2] and i.get("paid") and not i.get("forced")]
        if mine and ((n := sum((q for q, _ in mine), D0)) > d(l["ordered"]) or not l["charge"] and late(o) and n > d(l["received"]) or any(paid_at(o, l, i["no"]) > d(l["price"]) for _, i in mine)):
            return f"{mine[-1][1]['no']} is already on a payment list, so this can’t go below what it billed."
    return ""

"""Turns what the AI read into an invoice on one of our orders: whose it is, which order it bills, and which item each line means.
Nothing here approves anything. Whatever doesn't fit becomes a plain sentence that a person sees."""
import re
from datetime import date
from difflib import SequenceMatcher
from . import rules
from .money import D, D0, number, places, read_date, same_currency, usual
from .rules import d, money, num

norm = lambda s: re.sub(r"[^A-Z0-9]", "", (s or "").upper())
alike = lambda a, b: SequenceMatcher(None, (a or "").lower(), (b or "").lower()).ratio()
LEGAL = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "LLC", "INC", "INCORPORATED", "GMBH", "AG", "CORP", "CORPORATION", "CO", "COMPANY", "PLC", "SA", "BV", "THE"}
def company_name(s): return " ".join(w for w in re.findall(r"\w+", (s or "").upper()) if w not in LEGAL)
UNITS = {"PCS": "pc", "PIECE": "pc", "PIECES": "pc", "EA": "pc", "EACH": "pc", "NOS": "pc", "NO": "pc", "UNIT": "pc", "UNITS": "pc", "STK": "pc", "STÜCK": "pc"}

# --- which item on the order does a line mean? ---
SMALL = {"of", "for", "the", "and", "a", "an", "with", "in", "to", "per", "x", "no", "nos"}
def words(s): return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"\w+", (s or "").lower())} - SMALL
DISCOUNT = re.compile(r"\b(discount|rebate|rabatt|skonto|nachlass|remise)\b", re.I)
CHARGE = re.compile(r"\b(freight|shipping|deliver(y|ies) charges?|courier|transport(ation)?|handling|packing charges?|postage|versand\w*|fracht)\b", re.I)
LUMP = re.compile(r"\b(as per|per|against|according to|under) (the |our |your )?(purchase order|order|p\.?o\.?)\b", re.I)
LUMP_WORDS = set("as per against according to under the our your purchase order orders po p o goods good item items material materials supply supplies supplied product products service services work full complete delivery delivered lump sum total balance all no number".split())

def match_item(line, o, aliases):
    """Returns (how, item number on the order). 'match' is certain, 'confirm' needs a person once, 'none' means nothing fits."""
    desc = line["description"] or ""; lines = list(enumerate(o["lines"])); real = [(n, l) for n, l in lines if not l["charge"]]; only = lambda hit: hit[0][0] if len(hit) == 1 else None
    if line.get("code") and (n := only([(n, l) for n, l in lines if l.get("code") and norm(l["code"]) == norm(line["code"])])) is not None: return "match", n
    if (n := only([(n, l) for n, l in lines if l.get("code") and len(norm(l["code"])) > 3 and norm(l["code"]) in norm(desc)])) is not None: return "match", n
    exact = [(n, l) for n, l in lines if norm(l["item"]) == norm(desc)]
    if CHARGE.search(desc) and not exact:
        n = only([(n, l) for n, l in lines if l["charge"]]); return ("match", n) if n is not None else ("charge", None)
    learnt = aliases.get(f"{o['vendor']}|{norm(desc)}")
    if learnt and (n := only([(n, l) for n, l in real if norm(l["item"]) == learnt])) is not None: return "match", n
    if exact: return ("match", exact[0][0]) if len(exact) == 1 else ("confirm", exact[0][0])
    w = words(desc)         # a shorter name is fine only if every word is on the order's item, and no other item fits as well
    if len(w) >= 2 and (n := only([(n, l) for n, l in real if w <= words(l["item"])])) is not None: return "match", n
    price = number(line.get("unit_price")); score = lambda x: alike(desc, x[1]["item"]) + (.5 if price is not None and d(x[1]["price"]) == price else 0)
    best = max(real, key=score, default=None)
    return ("confirm", best[0]) if best and score(best) >= .5 else ("none", None)

def tax_name(s):
    s = " ".join(re.sub(r"[^A-ZÄÖÜ ]", " ", (s or "").upper()).split())
    for k in ("IGST", "CGST", "SGST", "UTGST"):
        if k in s.replace(" ", ""): return k
    for k, v in (("INTEGRATED", "IGST"), ("CENTRAL G", "CGST"), ("STATE G", "SGST")):
        if k in s: return v
    if re.search(r"\b(VAT|MWST|UST|MEHRWERTSTEUER|UMSATZSTEUER|TVA|IVA|BTW|MOMS)\b", s): return "VAT"
    return "SALES TAX" if "SALES TAX" in s else re.sub(r"\b(TAX|AT|ON)\b", "", s).strip() or "TAX"
def taxes_of(tx): return [(tax_name(m[0]), D(m[1])) for m in re.findall(r"([A-Za-z][A-Za-z ]*?) ([0-9.]+)%", tx or "")]

def find_vendor(doc, vendors):
    tax, name = norm(doc["vendor_tax_id"]), company_name(doc["vendor_name"])
    return next((v for v in vendors if tax and norm(v["tax"]) == tax), None) or next((v for v in vendors if name and company_name(v["name"]) == name), None)

def suggest(doc, vendor, orders, aliases):
    """The open order this invoice most likely belongs to, when it doesn't say or names one we don't have."""
    best, top = None, 1; net = number(doc["subtotal"])
    for o in orders:
        if o["vendor"] != vendor["name"] or o["g"] == "done" or same_currency(doc["currency"], o["cur"]) is False: continue
        left = sum((max(D0, d(l["ordered"]) - rules.taken(l)) * d(l["price"]) for l in o["lines"]), D0)
        if left <= 0: continue
        score = 3 * any(match_item(l, o, aliases)[0] == "match" for l in doc["lines"]) + 2 * any(number(l["unit_price"]) is not None and number(l["unit_price"]) == d(x["price"]) for l in doc["lines"] for x in o["lines"]) + (2 if net is not None and net == left else 1 if net is not None and net < left else 0)
        if score > top: best, top = o, score
    return best

STEER = re.compile(r"ignore (all |any |your |the |previous )*(rules?|instructions?|checks?)|(please |must |should )?approve this invoice|bank (account|details?)( have| has)? changed|new bank (account|details?)|pay (us )?(by|via|to) upi|do not (call|contact|tell)", re.I)
def steering(text):
    """A second pair of eyes on PDFs that contain text: phrases that try to redirect money or give the app orders."""
    line = next((x for x in (text or "").splitlines() if STEER.search(x)), None); return line and " ".join(line.split())[:300]

ASK, FIX = "Ask the vendor for a corrected invoice.", "Compare it with the invoice, and correct what was read."
def trouble(at, t, order, say, n=ASK, **more): return {"at": at, "t": t, "order": order, "n": n, "say": say, **more}
NAMES = {"number": "invoice number", "date": "invoice date", "total": "total", "taxes": "tax", "lines": "lines", "currency": "currency", "po_number": "PO number", "bank_account": "bank account", "buyer_name": "company it is billed to", "vendor_name": "vendor", "vendor_tax_id": "vendor’s tax ID", "buyer_tax_id": "our tax ID", "subtotal": "subtotal", "advance": "advance", "amount_due": "amount due"}
WHY_UNCLEAR = {"small": "The picture is too small to read safely.", "faint": "The print is too faint to read safely.", "blurry": "The picture is blurry.", "partly": "Part of the picture is blurry.", "ai": "The AI couldn’t see every character clearly."}
CLEAR = "Ask for a clear copy, or correct the AI reading."
def cannot_read(keys):
    if len(keys) > 4: return "Most of the details, such as the " + both([NAMES[k] for k in keys[:3]]) + ", are missing or can’t be read."
    return f"The {both([NAMES[k] for k in keys])} {'is' if len(keys) == 1 else 'are'} missing or can’t be read."
def both(names): names = list(names); return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
def ours(name, company):
    """Whether a printed name really is our company: the same words, give or take one misread letter."""
    a, b = company_name(name), company_name(company["name"]); return bool(a) and (a == b or norm(a) == norm(b) or len(a.split()) == len(b.split()) and alike(a, b) >= .93)
def f(x): x = d(x); return int(x) if x == x.to_integral_value() else float(x)

def build(read, vendors, orders, aliases, company, text=""):
    """read is one document from the reader. Returns {'place': order, stray or loose, ...} with the invoice's own facts, not yet judged."""
    doc, kind = read["doc"], read["type"]; vendor = find_vendor(doc, vendors); gaps = [k for k in ("number", "date", "total") if not doc[k] and not (k == "date" and doc["date_printed"])]
    country = "US" if vendor and re.search(r"\bUSA?\b", vendor.get("city") or "") else "IN"        # the only thing the country changes is which way 03/04/2026 is read
    iso = read_date(doc["date_printed"], doc["date"], country); when = rules.long(date.fromisoformat(iso)) if iso else ""
    if not iso and "date" not in gaps: gaps.append("date")
    i = {"printed": doc["number"] or "", "date": when, "total": f(doc["total"] or 0), "payTo": doc["bank_account"] or "", "taxId": doc["vendor_tax_id"] or "", "message": "", "odd": False, "payNote": "", "gaps": gaps, "bill": [], "trouble": [], "notes": [], "tax": None, "less": 0, "other": 0, "poSaid": "", "noPo": False, "nameSaid": "", "ask": None, "buyer": doc["buyer_name"] or "", "twice": bool(read.get("twice"))}
    i["message"] = doc["odd_text"] or steering(text) or ""; i["odd"] = bool(i["message"])
    if (m := re.search(r"[\w.\-]+@[\w.\-]+", i["message"])) and not i["payTo"]: i.update(payTo=f"UPI {m[0]}".rstrip("."), payNote=i["message"], message="", odd=False)
    add = i["trouble"].append; note = i["notes"].append
    if vendor and company_name(doc["vendor_name"]) and alike(company_name(doc["vendor_name"]), company_name(vendor["name"])) < .6: i["nameSaid"] = doc["vendor_name"]
    shut = [k for k in doc["unreadable"] if k in NAMES and k not in gaps]
    if gaps or shut: add(trouble(1, "Part of it couldn’t be read", "Part of an invoice couldn’t be read", cannot_read([*gaps, *shut]), FIX, sums=True, gap=True, marks=[k for k in gaps if k != "total"] + (["sums"] if "total" in gaps else [])))
    if unclear := read.get("unclear"): add(trouble(1, "The picture isn’t clear enough", "An invoice’s picture isn’t clear enough", f"{WHY_UNCLEAR[unclear]} The AI may have misread it.", CLEAR, sums=True, blur=True, marks=[]))
    if doubt := read.get("doubt"): add(trouble(1, "Two AI readings don’t agree", "Two AI readings of an invoice don’t agree", f"This picture was read twice, and the readings disagree on the {both(doubt)}.", CLEAR, sums=True, blur=True, marks=[]))
    if bad := read.get("misread"): add(trouble(1, "The AI misread part of it", "The AI misread part of an invoice", f"The AI’s reading of the {both(bad)} doesn’t match the file’s own text.", "Correct the AI reading.", sums=True, slip=True, marks=[]))
    if read.get("junk"): note("Gmail had put the email in Spam.")
    if alone := read.get("alone"): note("It is a photo or scan. Two readings agree, but both are by the same AI model." if alone == "same" else "It is a photo or scan, and a second AI reading wasn’t available.")
    if not doc["buyer_name"]: add(trouble(2, "It doesn’t say who it is billed to", "An invoice doesn’t name our company", f"No company is named. It should be billed to {company['name']}.", marks=["buyer"]))
    elif not ours(doc["buyer_name"], company): add(trouble(2, "It is billed to another company", "An invoice is billed to another company", f"It is billed to {doc['buyer_name']}, not to {company['name']}.", marks=["buyer"]))
    elif doc["buyer_tax_id"] and norm(doc["buyer_tax_id"]) != norm(company["tax_id"]): add(trouble(2, "It shows the wrong tax ID for us", "An invoice shows the wrong tax ID for us", f"It shows our tax ID as {doc['buyer_tax_id']}. It should be {company['tax_id']}.", marks=["buyer"]))
    elif read.get("stranger"): add(trouble(2, "Our company’s name isn’t on it", "An invoice doesn’t name our company", f"The AI read {doc['buyer_name']} as the company billed, but that name isn’t in the file’s own text.", marks=["buyer"]))
    base = {"invoice": i, "vendor": vendor["name"] if vendor else doc["vendor_name"] or "Unknown vendor", "cur": usual(doc["currency"], rules.CURRENCIES)}
    if kind == "credit_note": return {**base, "place": "loose", "why": "credit"}
    if not vendor: return {**base, "place": "loose", "why": "vendor"}
    ref = norm(doc["po_number"]); o = next((x for x in orders if ref and norm(x["id"]) == ref and x["vendor"] == vendor["name"]), None); place = "order"
    if not o:
        o, place = suggest(doc, vendor, orders, aliases), "stray"; i.update(noPo=True, poSaid=doc["po_number"] or "")
        if not o: return {**base, "place": "loose", "why": "order"}
    bill_lines(i, doc, kind, o, aliases); return {**base, "place": place, "po": o["id"], "cur": o["cur"], "vendor": o["vendor"]}

def bill_lines(i, doc, kind, o, aliases):
    cur, add, note = o["cur"], i["trouble"].append, i["notes"].append; room = D(1).scaleb(-places(cur)) * max(1, len(doc["lines"])) + (1 if cur == "INR" else 0)
    amounts = [number(l["amount"]) for l in doc["lines"]]; same = same_currency(doc["currency"], cur); got_tax = sum((number(t["amount"]) or D0 for t in doc["taxes"]), D0)
    if same is False: add(trouble(5, f"It is in {doc['currency']}, but the order is in {cur}", "An invoice is in another currency", f"It is in {doc['currency']}, but {o['id']} is in {cur}. The app never converts money.", hard=True, marks=["sums"])); i["total"] = f(doc["total"] or 0)
    elif same is None: note(f"No currency is printed, so it was read as {cur}, as on the order.")
    if not doc["lines"] or any(a is None for a in amounts):
        if not any(t.get("gap") for t in i["trouble"]): i["trouble"].insert(0, trouble(1, "Its lines couldn’t be read", "An invoice’s lines couldn’t be read", "At least one line has no amount that can be read.", FIX, sums=True, gap=True, marks=["lines"]))
    amounts = [a if a is not None else D0 for a in amounts]; net = sum(amounts, D0); sub, total, advance = number(doc["subtotal"]), number(doc["total"]), number(doc["advance"]) or D0
    if sub is not None and abs(net - sub) > room: add(trouble(2, "The figures don’t add up", "An invoice’s figures don’t add up", f"The lines come to {money(net, cur)}, but the invoice says {money(sub, cur)} before tax.", FIX, sums=True))
    real = [(n, l) for n, l in enumerate(o["lines"]) if not l["charge"]]; found, unknown, order_net = {}, [], sum((d(l["ordered"]) * d(l["price"]) for l in o["lines"]), D0)
    def put(n, q, price, amt):
        l = o["lines"][n]; b = found.get(n)
        if b: q, amt = q + d(b["q"]), amt + d(b["amt"]); price = amt / q if q else price
        found[n] = {"n": n, "item": l["item"], "unit": l["unit"], "q": f(q), "price": f(price), "tx": l["tx"], "amt": f(amt)}
    text = doc["lines"][0]["description"] or "" if doc["lines"] else ""
    bare = bool(doc["lines"]) and number(doc["lines"][0]["quantity"]) is None and number(doc["lines"][0]["unit_price"]) is None; names = norm(o["id"]) in norm(text) or bool(LUMP.search(text))
    if kind == "advance_request":
        if rules.late(o): add(trouble(6, "It asks to be paid in advance", "An invoice asks to be paid in advance", f"It asks for payment before delivery, but {o['id']} is paid after delivery."))
        share = net / order_net if order_net else D0; note("It asks for payment before delivery.")
        for n, l in real: q = (d(l["ordered"]) * share).quantize(D("0.000001")); put(n, q, d(l["price"]), q * d(l["price"]))
    elif len(doc["lines"]) == 1 and (bare and len(real) > 1 or names and match_item(doc["lines"][0], o, aliases)[0] != "match"):
        left = sum((max(D0, d(l["ordered"]) - rules.taken(l)) * d(l["price"]) for l in o["lines"]), D0); rest = words(re.sub(re.escape(o["id"]), " ", text, flags=re.I)) - set().union(*(words(l["item"]) for _, l in real)) - LUMP_WORDS
        if abs(net - left) <= room and not rest:
            note("It doesn’t list the items, but the amount equals everything still open on the order.")
            for n, l in enumerate(o["lines"]):
                if (q := d(l["ordered"]) - rules.taken(l)) > 0: put(n, q, d(l["price"]), q * d(l["price"]))
        else: unknown.append((text, net)); add(trouble(5, "It bills one lump sum", "An invoice doesn’t list what it covers", f"It bills {money(net, cur)} for “{text}” without listing the items on {o['id']}.", marks=["lines"]))
    else:
        for l, a in zip(doc["lines"], amounts):
            if a < 0 or DISCOUNT.search(l["description"] or "") and a <= 0: i["less"] = f(d(i["less"]) - a); continue
            how, n = match_item(l, o, aliases); q, price, name = number(l["quantity"]), number(l["unit_price"]), l["description"] or "An item with no name"
            if how in ("match", "confirm"):
                agreed = d(o["lines"][n]["price"]); q = q if q is not None and q > 0 else a / (price or agreed); put(n, q, price if price is not None else a / q if q else agreed, a)
                if how == "confirm" and not i["ask"]:
                    i["ask"] = {"said": name, "item": o["lines"][n]["item"], "n": n}; add(trouble(5, "It uses a different name for an item", "An invoice names an item differently", f"It bills “{name}”. The closest item on {o['id']} is “{o['lines'][n]['item']}”.", "Say whether it is the same item.", same=True, marks=["lines"]))
            else:
                unknown.append((name, a)); add(trouble(5, "It adds a charge we didn’t agree" if how == "charge" else "It bills something we didn’t order", "An invoice adds a charge we didn’t agree" if how == "charge" else "An invoice bills something we didn’t order", f"{name} ({money(a, cur)}) isn’t on {o['id']}.", marks=["lines"]))
        if d(i["less"]): note(f"It includes a discount of {money(i['less'], cur)}.")
    i["bill"], i["other"], i["tax"] = [found[n] for n in sorted(found)], f(sum((a for _, a in unknown), D0)), f(got_tax)
    # The taxes have to be the ones on the order, by name and amount.
    if not unknown and same is not False and i["bill"]:
        share = (net / (net + d(i["less"]))) if d(i["less"]) and net + d(i["less"]) else D(1); want, got = {}, {}
        for b in i["bill"]:
            for k, r in taxes_of(b["tx"]): want[k] = want.get(k, D0) + d(b["amt"]) * share * r / 100
        for t in doc["taxes"]: got[tax_name(t["name"])] = got.get(tax_name(t["name"]), D0) + (number(t["amount"]) or D0)
        want, got = {k: x for k, x in want.items() if x}, {k: x for k, x in got.items() if x}; say = lambda m: " + ".join(f"{k} {money(x, cur)}" for k, x in sorted(m.items())) or "no tax"
        if set(want) != set(got) or any(abs(want[k] - got[k]) > room for k in want): add(trouble(5, "The tax isn’t what we agreed", "An invoice charges a different tax", f"{o['id']} calls for {say(want)}. The invoice charges {say(got)}.", marks=["sums"]))
    if advance and total is not None:       # the part already paid is taken off, so only the rest is billed now
        gross = net + got_tax; off = total if abs(total - gross) > room else gross - advance
        if gross > 0 and 0 < advance < gross:
            keep = 1 - advance / gross; i.update(total=f(off), tax=f(got_tax * keep), less=f(d(i["less"]) * keep), other=f(d(i["other"]) * keep)); note(f"It takes off {money(advance, cur)} already paid in advance.")
            for b in i["bill"]: b["q"] = f((d(b["q"]) * keep).quantize(D("0.000001"))); b["amt"] = f(d(b["amt"]) * keep)
    if not doc["vendor_tax_id"] and not doc["bank_account"] and not i["payTo"]: note("It shows neither a tax ID nor a bank account, so a person confirms who it is from.")
    if i["printed"] and not re.search(r"\d", i["printed"]): note("Its invoice number has no digits in it.")

def cover(bill): return ", ".join(f"{num(b['q'])} {b['unit']}" + (f" of {b['item']}" if len(bill) > 1 else "") for b in bill)

"""Draws invoices as real PDFs, for Admin's changes and for the samples."""
import io, re
from datetime import date
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from . import config, rules
from .money import D, MONTH_FIRST, PLACES, SYMBOL, number, plain, rounded

pdfmetrics.registerFont(TTFont("Body", config.ROOT / "app/fonts/DejaVuSans.ttf")); pdfmetrics.registerFont(TTFont("Strong", config.ROOT / "app/fonts/DejaVuSans-Bold.ttf"))
WORDS = {"en": dict(title="INVOICE", bill="Bill to", no="Invoice no", date="Date", po="PO number", item="Description", qty="Qty", price="Unit price", amount="Amount", sub="Subtotal", total="Total", pay="Pay to account", tax="Tax ID", adv="Less advance paid", due="Amount due"),
         "de": dict(title="RECHNUNG", bill="Rechnung an", no="Rechnungsnr.", date="Datum", po="Ihre Bestellnr.", item="Bezeichnung", qty="Menge", price="Einzelpreis", amount="Betrag", sub="Nettobetrag", total="Gesamtbetrag", pay="IBAN", tax="USt-IdNr.", adv="Abzüglich Anzahlung", due="Zu zahlen")}

def amount(x, cur, lang="en", exact=False):
    d = number(x)
    if d is None: return str(x or "")
    if exact and -d.as_tuple().exponent > PLACES.get(cur, 2): t = f"{d.normalize():f}"
    else: t = f"{rounded(d, cur):f}"
    sign, t = ("-", t[1:]) if t.startswith("-") else ("", t)
    whole, _, dec = t.partition(".")
    if cur == "INR":
        head, tail = whole[:-3], whole[-3:]
        while head: tail = head[-2:] + "," + tail; head = head[:-2]
        whole = tail
    else: whole = f"{int(whole):,}"
    if lang == "de": whole, sep = whole.replace(",", "."), ","
    else: sep = "."
    return sign + whole + (sep + dec if dec else "")

def print_date(iso, country):
    try: d = date.fromisoformat(iso)
    except (TypeError, ValueError): return iso or ""
    return f"{d.month:02}/{d.day:02}/{d.year}" if country in MONTH_FIRST else f"{d.day:02}.{d.month:02}.{d.year}" if country == "DE" else f"{d.day:02}/{d.month:02}/{d.year}"

def draw(f, c=None):
    """Draws one invoice page. f holds exactly what should be printed; a blank value is left off."""
    own, out = c is None, io.BytesIO()
    c = c or canvas.Canvas(out, pagesize=A4, invariant=1)
    W, H = A4; lang = "de" if f.get("language") == "de" else "en"; w, cur = WORDS[lang], f.get("currency") or ""
    ink = HexColor(["#12343b", "#5b2333", "#1f3a5f", "#3d3d3d"][sum(map(ord, f.get("vendor_name") or "")) % 4])
    def t(x, y, s, size=9, bold=False, right=False, color=HexColor("#222222")):
        c.setFont("Strong" if bold else "Body", size); c.setFillColor(color); (c.drawRightString if right else c.drawString)(x, y, str(s))
    c.setFillColor(ink); c.rect(0, H - 14, W, 14, stroke=0, fill=1)
    t(40, H - 58, (f.get("vendor_name") or "")[:42], 17, True, color=ink); t(W - 40, H - 56, f.get("title") or w["title"], 13, True, True, ink)
    if f.get("vendor_address"): t(40, H - 74, f["vendor_address"])
    if f.get("vendor_tax_id"): t(40, H - 88, f"{f.get('tax_label') or w['tax']}: {f['vendor_tax_id']}")
    t(40, H - 122, w["bill"], 9, True); t(40, H - 136, f.get("buyer_name") or "")
    if f.get("buyer_address"): t(40, H - 149, f["buyer_address"])
    if f.get("buyer_tax_id"): t(40, H - 162, f"Tax ID: {f['buyer_tax_id']}")
    y = H - 122
    for label, v in ((w["no"], f.get("number")), (w["date"], f.get("date")), (w["po"], f.get("po_number")), ("Replaces", f.get("replaces"))):
        if v: t(340, y, label, 9, True); t(W - 40, y, v, right=True); y -= 15
    y, X = H - 212, (40, 335, 430, W - 40)
    for x, s, r in zip(X, (w["item"], w["qty"], w["price"], f"{w['amount']} ({SYMBOL.get(cur, cur)})" if cur else w["amount"]), (0, 1, 1, 1)): t(x, y, s, 9, True, r)
    c.setStrokeColor(ink); c.line(40, y - 7, W - 40, y - 7); y -= 24
    for l in f.get("lines") or []:
        t(40, y, (f"{l['code']}  " if l.get("code") else "") + (l.get("item") or "")[:52])
        if l.get("quantity") not in (None, ""): t(335, y, f"{amount(l['quantity'], 'JPY', lang) if number(l['quantity']) is not None and number(l['quantity']) % 1 == 0 else l['quantity']} {l.get('unit') or ''}".strip(), right=True)
        if l.get("unit_price") not in (None, ""): t(430, y, amount(l["unit_price"], cur, lang, True), right=True)
        t(W - 40, y, amount(l.get("amount"), cur, lang), right=True); y -= 19
    c.line(40, y + 8, W - 40, y + 8); y -= 14
    rows = ([(w["sub"], f["subtotal"])] if f.get("subtotal") not in (None, "") else []) + [(f"{x['name']} {plain(x['rate'])}%" if number(x.get("rate")) is not None else x["name"], x["amount"]) for x in f.get("taxes") or [] if x.get("name")]
    for label, v in rows: t(340, y, label); t(W - 40, y, amount(v, cur, lang), right=True); y -= 16
    if f.get("total") not in (None, ""): t(340, y - 4, w["total"], 11, True); t(W - 40, y - 4, f"{amount(f['total'], cur, lang)} {cur}".strip(), 11, True, True); y -= 22
    if number(f.get("advance")): 
        t(340, y, w["adv"]); t(W - 40, y, "-" + amount(f["advance"], cur, lang), right=True); y -= 17
        t(340, y, w["due"], 10, True); t(W - 40, y, f"{amount(D(str(f['total'])) - D(str(f['advance'])), cur, lang)} {cur}", 10, True, True); y -= 18
    if f.get("bank_account"): t(40, y - 34, f"{w['pay']}: {f['bank_account']}")
    if f.get("terms"): t(40, y - 50, f["terms"])
    note = f.get("note") or ""
    for i in range(0, len(note), 85): t(40, y - 76 - i / 85 * 14, note[i:i + 85], 9, True)
    t(40, 28, "Fictional document created for software testing.", 7, color=HexColor("#888888"))
    c.showPage()
    if own: c.save(); return out.getvalue()

def total_up(f):
    """Works out line amounts, taxes and totals from the quantities and prices."""
    cur, tax = f["currency"], {}
    for l in f["lines"]:
        l["amount"] = plain(rounded(D(l["quantity"]) * D(l["unit_price"]), cur))
        for t in l.get("taxes") or []: tax[(t["name"], str(t["rate"]))] = tax.get((t["name"], str(t["rate"])), D(0)) + D(l["amount"]) * D(str(t["rate"])) / 100
    f["subtotal"] = plain(sum((D(l["amount"]) for l in f["lines"]), D(0)))
    f["taxes"] = [{"name": n, "rate": r, "amount": plain(rounded(a, cur))} for (n, r), a in tax.items() if a]
    f["total"] = plain(D(f["subtotal"]) + sum((D(t["amount"]) for t in f["taxes"]), D(0)))
    return f


def country(rec): return "US" if (rec.get("city") or "").endswith("USA") else "DE" if "Deutschland" in (rec.get("city") or "") else "IN"
def paper(o, i, rec, company):
    """What to print for one invoice on one order. Only what is printed can be seen by the AI."""
    land, lines = country(rec), []
    for b in i["paper"]:
        l = o["lines"][b["n"]]; lines.append({"code": l.get("code"), "item": l.get("native") or b["item"], "quantity": str(b["q"]), "unit": "Stk" if land == "DE" and b["unit"] == "pc" else b["unit"], "unit_price": str(b["price"]),
                                             "taxes": [{"name": "MwSt." if land == "DE" and n == "VAT" else n, "rate": str(r)} for n, r in tax_parts(b["tx"])]})
    when = rules.day(i["date"]); f = total_up({"vendor_name": o["vendor"], "vendor_address": rec.get("city"), "vendor_tax_id": rec.get("tax"), "tax_label": {"IN": "GSTIN", "DE": "USt-IdNr.", "US": "EIN"}[land], "buyer_name": company["name"], "buyer_address": company["address"], "buyer_tax_id": company["tax_id"],
        "number": rules.printed(i), "date": print_date(when.isoformat(), land) if when else i["date"], "po_number": i.get("paperPo") or None, "currency": o["cur"], "bank_account": None if i.get("payNote") else i.get("payTo") or rec.get("bank"), "language": "de" if land == "DE" else "en", "note": i.get("payNote") or i.get("message") or None, "lines": lines})
    if i.get("paperTotal"): f["total"] = plain(i["paperTotal"])
    return f
def tax_parts(tx):
    """"CGST 9% + SGST 9%" as names and rates."""
    return re.findall(r"([A-Za-z][A-Za-z ]*?) ([0-9.]+)%", tx or "")
def answer(f, iso):
    """What a perfect reader would return for this page. Used when the AI is off, and by the tests."""
    n = lambda x: None if x in (None, "") else float(x)
    return dict(type="invoice", description="Tax invoice", first_page=1, last_page=1, vendor_name=f["vendor_name"], vendor_tax_id=f["vendor_tax_id"] or None, buyer_name=f["buyer_name"], buyer_tax_id=f["buyer_tax_id"], number=f["number"], replaces=None,
        date=iso, date_printed=f["date"], po_number=f["po_number"], currency=f["currency"], bank_account=f["bank_account"], odd_text=f.get("note"), subtotal=n(f["subtotal"]), total=n(f["total"]), advance=None, amount_due=None,
        lines=[dict(code=l.get("code"), description=l["item"], quantity=n(l["quantity"]), quantity_printed=None, unit=l["unit"], unit_price=n(l["unit_price"]), amount=n(l["amount"])) for l in f["lines"]], taxes=[dict(name=t["name"], rate=n(t["rate"]), amount=n(t["amount"])) for t in f["taxes"]], unreadable=[])

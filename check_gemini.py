"""Sends every sample to Gemini and compares what it reads with the correct values.
Run:  python check_gemini.py"""
import json, re, sys, time
from app import config, money, pdf, reader, studio

if not config.API_KEY: sys.exit("No key found. Copy .env.example to .env and put your Gemini key in it.")
SAME = lambda a, b: re.sub(r"\W", "", str(a or "")).lower() == re.sub(r"\W", "", str(b or "")).lower()
AMOUNT = lambda a, b: money.number(a) == money.number(b)
print(f"Main model: {config.MODEL}\n"); wrong = total = 0
def tell(ok, name, note):
    global wrong, total
    wrong += not ok; total += 1; print(f"{'OK   ' if ok else 'CHECK'} {name}{note}")
for s in json.loads((config.DATA / "samples.json").read_text(encoding="utf-8")):
    began, problems, model = time.time(), [], ""
    if "blurry" in s["file"]:       # this one must be held, whatever the AI makes of it
        why = pdf.unclear((config.SAMPLES / s["file"]).read_bytes(), 0); tell(bool(why), s["file"], f"  held because it is {why}" if why else "  not noticed as blurry"); continue
    want = reader.clean({"documents": s["documents"]}, 20)
    try:
        got = reader.read((config.SAMPLES / s["file"]).read_bytes()); model = got["model"]; got = got["documents"]
        if len(got) != len(want): problems.append(f"found {len(got)} documents, should be {len(want)}")
        for n, (g, w) in enumerate(zip(got, want), 1):
            tag = f"invoice {n}, " if len(want) > 1 else ""; a, b = g["doc"], w["doc"]
            if g["type"] != w["type"]: problems.append(f"{tag}type: read {g['type']}, should be {w['type']}")
            for k in ("vendor_name", "vendor_tax_id", "buyer_name", "buyer_tax_id", "number", "date", "po_number", "bank_account"):
                if not SAME(a[k], b[k]) and not (k == "date" and SAME(a["date_printed"], b["date_printed"])): problems.append(f"{tag}{k}: read {a[k]}, should be {b[k]}")
            if money.same_currency(a["currency"], b["currency"]) is False: problems.append(f"{tag}currency: read {a['currency']}, should be {b['currency']}")
            for k in ("subtotal", "total"):
                if not AMOUNT(a[k], b[k]): problems.append(f"{tag}{k}: read {a[k]}, should be {b[k]}")
            if bool(a["odd_text"]) != bool(b["odd_text"]): problems.append(f"{tag}unusual request: read {a['odd_text']}, should be {b['odd_text'] or 'nothing'}")
            if [money.number(l[k]) for l in a["lines"] for k in ("quantity", "unit_price", "amount")] != [money.number(l[k]) for l in b["lines"] for k in ("quantity", "unit_price", "amount")]: problems.append(f"{tag}lines: read {[(l['description'], l['quantity'], l['unit_price'], l['amount']) for l in a['lines']]}")
            if sorted(money.number(t["amount"]) for t in a["taxes"]) != sorted(money.number(t["amount"]) for t in b["taxes"]): problems.append(f"{tag}taxes: read {a['taxes']}")
            if a["unreadable"]: problems.append(f"{tag}called unreadable: {', '.join(a['unreadable'])}")
    except Exception as e: problems.append(f"failed: {type(e).__name__}: {str(e).splitlines()[0][:300]}")
    wrong += bool(problems); total += 1
    print(f"{'CHECK' if problems else 'OK   '} {s['file']}  ({time.time() - began:.1f}s{', ' + model if model and model != config.MODEL else ''})")
    for p in problems: print("        " + p)
# An invoice for somebody else: the AI must say who it is really billed to, or that nobody is named.
for name in ("Malabar Kitchens Pvt Ltd", None):
    lines = [{"code": None, "description": "Packing tape", "quantity": 10, "unit": "pc", "unit_price": 50, "amount": 500}]
    data = studio.draw({"vendor_name": "Kaveri Packaging Pvt Ltd", "buyer_name": name or "", "number": "KPL-1", "date_printed": "20/12/2026", "currency": "INR", "bank_account": "900100010001", "lines": lines, "taxes": [], "subtotal": 500, "total": 500})
    try: got = reader.read(data)["documents"][0]["doc"]["buyer_name"]; tell(SAME(got, name), "billed to " + (name or "nobody"), f"  read {got or 'nothing'}")
    except Exception as e: tell(False, "billed to " + (name or "nobody"), f"  failed: {str(e).splitlines()[0][:200]}")
# Photos and scans are read twice. This shows whether the other model answers on your plan.
began = time.time(); docs, other = reader.read_again((config.SAMPLES / "05_duplicate_scan.pdf").read_bytes())
tell(docs is not None and docs[0]["doc"]["number"] == "DFS 1042", "second reading of a scan", f"  by {config.BACKUP if other else config.MODEL} in {time.time() - began:.0f}s" + ("" if other else f". {config.BACKUP} didn't answer, so a person approves photos") if docs else "  no answer")
print(f"\n{total - wrong} of {total} read correctly."); sys.exit(bool(wrong))

"""Who the invoice is billed to, and pictures that aren't clear enough to trust."""
from kit import *
import io
import pytest
from PIL import Image, ImageFilter
from app import config, pdf, reader

def checks(no): return find(no)["x"]["checks"]
OTHER = dict(buyer_name="Malabar Kitchens Pvt Ltd", buyer_tax_id=None)

# --- billed to us? ---
def test_billed_to_another_company_is_held_and_says_who():
    no = arrive(**OTHER); c = checks(no)[2]; assert find(no)["tone"] == "hold" and c["state"] == "hold" and "Malabar Kitchens" in c["say"]
def test_a_later_problem_never_hides_it():
    for more in (dict(sender="accounts@kaveri-billing.example"), dict(bank_account="999900001111")):
        fresh(); no = arrive(**OTHER, **more); assert find(no)["tone"] == "bad"; c = checks(no)[2]; assert c["state"] == "hold" and "Malabar" in c["say"]
@pytest.mark.parametrize("name,ok", [("Nilgiri Home Appliances Pvt Ltd", 1), ("NILGIRI HOME APPLIANCES PRIVATE LIMITED", 1), ("Nilgiri Home Appliances", 1), ("Nilgiri Home Applianoes Pvt Ltd", 1), ("Nilgiri Home Furnishings Pvt Ltd", 0), ("Nilgiri Appliances Pvt Ltd", 0), ("Nilgiri Home Appliances Exports Pvt Ltd", 0), ("Kaveri Packaging Pvt Ltd", 0), (None, 0)])
def test_our_name(name, ok): no = arrive(buyer_name=name); assert (checks(no)[2]["state"] == "ok") == bool(ok) and (find(no)["tone"] == "ok") == bool(ok)
def test_the_name_has_to_be_in_the_file_itself():
    """The AI says it is billed to us, but the file's own text names someone else."""
    data = studio.draw({"vendor_name": "Kaveri Packaging Pvt Ltd", "buyer_name": "Malabar Kitchens Pvt Ltd", "buyer_address": "4 Sea Road, Kochi, India", "lines": [], "taxes": []})
    no = arrive(data=data); assert find(no)["tone"] == "hold" and "isn’t in the file’s own text" in find(no)["why"]
def test_unknown_vendor_shows_the_wrong_buyer_too():
    no = arrive(vendor_name="Somebody Else Ltd", vendor_tax_id=None, **OTHER); assert where(no) == "loose" and any("Malabar" in t["say"] for t in find(no)["trouble"])

# --- is the picture clear enough? ---
def page(): return pdf.picture((config.SAMPLES / "04_over_the_order.pdf").read_bytes(), 0, 2.2)
def photo(im, quality=85): out = io.BytesIO(); im.save(out, "JPEG", quality=quality); return pdf.from_photo(out.getvalue())
def test_sharp_photos_pass():
    for im, q in ((page(), 85), (page(), 50), (page().resize((1100, 1556), Image.LANCZOS), 85), (page().rotate(2, expand=True, fillcolor="grey"), 85)): assert pdf.unclear(photo(im, q), 0) == ""
    for f in config.SAMPLES.glob("*.pdf"): assert bool(pdf.unclear(f.read_bytes(), 0)) == ("blurry" in f.name), f.name
@pytest.mark.parametrize("radius", [1, 1.5, 2, 3, 5])
def test_blurry_photos_dont(radius): assert pdf.unclear(photo(page().filter(ImageFilter.GaussianBlur(radius))), 0)
def test_partly_blurred_or_tiny_photos_dont():
    im = page(); im.paste(page().filter(ImageFilter.GaussianBlur(2.5)).crop((0, 500, im.width, 1000)), (0, 500)); assert pdf.unclear(photo(im), 0); assert pdf.unclear(photo(page().resize((600, 849), Image.LANCZOS)), 0) == "small"

BLUR = lambda: photo(page().filter(ImageFilter.GaussianBlur(2)))
def test_blurry_invoice_is_never_approved_as_it_is():
    no = arrive(data=BLUR()); c = checks(no); assert find(no)["tone"] == "hold" and c[1]["state"] == "hold" and "blurry" in c[1]["say"] and all(x["state"] == "skip" for x in c[2:])
    assert "can’t be approved" in refused("asha", "decide", no=no, to="approve", why="looks fine")
def test_someone_checks_the_picture_and_someone_else_approves():
    no = arrive(data=BLUR()); same = dict(no=no, lines=[dict(q=100, p=30)], total=3540, number="R-1", date=find(no)["date"]); do("asha", "fix", **same); i = find(no); assert i["tone"] == "ready" and "checked every figure" in i["fixes"][0]
    assert "someone else" in refused("asha", "decide", no=no, to="approve"); do("meera", "decide", no=no, to="approve"); assert find(no)["tone"] == "ok"
def test_a_misread_number_can_be_put_right():
    no = arrive(data=BLUR(), number="R-7"); assert do("asha", "fix", no=no, lines=[dict(q=100, p=30)], total=3540, number="R-1", date="20 December 2026")["no"] == "R-1" and find("R-1")["printed"] == "R-1"
def test_a_clear_copy_takes_its_place():
    no = arrive(data=BLUR()); again = arrive(); assert again == no == "R-1" and find(no)["tone"] == "ok"; old = find("R-1 (blurry copy)"); assert old["tone"] == "no" and old["copyOf"] == "R-1"
    assert sum(e[2].startswith("R-1") for l in order("PO-1006")["lines"] for e in l["inv"]) == 1
def test_a_clear_copy_with_the_misread_number(): arrive(data=BLUR(), number="R-7"); no = arrive(); assert no == "R-1" and find(no)["tone"] == "ok" and find("R-7 (blurry copy)")["tone"] == "no"
def test_a_blurry_copy_never_replaces_a_clear_one(): no = arrive(); arrive(data=BLUR()); assert find(no)["tone"] == "ok" and find("R-1 (2)")["tone"] == "no"
def test_the_ai_can_say_it_is_unclear(): assert "couldn’t see" in find(arrive(data=photo(page()), legibility="partly"))["why"]
def test_a_blurry_file_from_a_stranger_says_so(): no = arrive(data=BLUR(), vendor_name="Somebody Else Ltd", vendor_tax_id=None); assert where(no) == "loose" and any(t.get("blur") for t in find(no)["trouble"])
def test_blurry_fraud_shows_both(): no = arrive(data=BLUR(), bank_account="900100010007"); assert find(no)["tone"] == "bad" and checks(no)[1]["state"] == "hold" and "misreading" in checks(no)[3]["say"]

# --- the second AI reading ---
@pytest.fixture
def second(monkeypatch):
    def use(answer, other=True): monkeypatch.setattr(reader, "mode", lambda: "test"); monkeypatch.setattr(reader, "second_look", lambda *a: None); monkeypatch.setattr(reader, "read_again", lambda data: (reader.clean({"documents": [answer]}, 1), other) if answer else (None, False))
    return use
def test_two_readings_that_agree(second): second(read()); no = arrive(data=photo(page())); assert find(no)["tone"] == "ok" and "second AI model read the same" in checks(no)[1]["say"]
@pytest.mark.parametrize("change,word", [(dict(total=3640), "total"), (dict(bank_account="900100010007"), "bank account"), (dict(number="R-7"), "invoice number"), (dict(line=dict(quantity=180)), "lines"), (dict(buyer_name="Malabar Kitchens"), "billed to")])
def test_two_readings_that_dont(second, change, word): second(read(**change)); no = arrive(data=photo(page())); assert find(no)["tone"] == "hold" and word in find(no)["why"] and checks(no)[1]["state"] == "hold"
def test_no_second_reading_means_a_person(second): second(None); assert find(arrive(data=photo(page())))["tone"] == "ready"
def test_the_blurry_sample(): no = wait(do("asha", "sample", file="11_blurry_photo.pdf")["job"])[0]; assert find(no)["tone"] == "hold" and "blurry" in find(no)["why"]
def test_the_clear_copy_by_email_settles_the_blurry_sample():
    no = wait(do("asha", "sample", file="11_blurry_photo.pdf")["job"])[0]; do("asha", "mail-sample")
    import time
    for _ in range(300):
        if find("KPL-2026-0941")["tone"] == "ok": break
        time.sleep(.01)
    assert find(no)["tone"] == "ok" and find(f"{no} (blurry copy)")["tone"] == "no"
def test_the_real_reading_path(monkeypatch):
    """The parts around the AI, with only the AI itself replaced: two models are asked, and the second isn't told what the first saw."""
    asked = []; one, two = read(), read(bank_account="900100010007")
    for d in (one, two): d["legibility"] = "clear"
    def ask(shots, model, limit, prompt, schema): asked.append((model, prompt)); return {"documents": [one if model == config.MODEL else two]}, None
    monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(reader, "_ask", ask)
    no = wait(agent.receive(photo(page()), "photo.jpg", "accounts@kaveri.example"))[0]; assert {m for m, _ in asked} == {config.MODEL, config.BACKUP} and len({p for _, p in asked}) == 1; assert find(no)["tone"] == "hold" and "bank account" in find(no)["why"]

# --- a normal PDF carries its own text, so a misread figure can be caught ---
ASKED = []
def misread(monkeypatch, second, **wrong):
    """The first model misreads something in a sharp PDF."""
    ASKED.clear(); right = read(number="KPL-9"); data = studio.draw({"vendor_name": "Kaveri Packaging Pvt Ltd", "vendor_tax_id": right["vendor_tax_id"], "tax_label": "GSTIN", "buyer_name": right["buyer_name"], "buyer_address": "Plot 14, Test Estate, Hyderabad, India", "buyer_tax_id": right["buyer_tax_id"], "number": "KPL-9", "date": right["date_printed"], "po_number": right["po_number"], "currency": "INR", "bank_account": right["bank_account"], "lines": [{**l, "item": l["description"]} for l in right["lines"]], "taxes": right["taxes"], "subtotal": right["subtotal"], "total": right["total"]})
    monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(reader, "_ask", lambda shots, model, *a: ASKED.append(model) or ({"documents": [{**right, **wrong} if model == config.MODEL or not second else right]}, None))
    return find(wait(agent.receive(data, "a.pdf", "accounts@kaveri.example"))[0])
def test_right_reading_needs_no_second_look(monkeypatch): i = misread(monkeypatch, True); assert i["tone"] == "ok" and not i.get("notes") and len(ASKED) == 1
@pytest.mark.parametrize("wrong", [dict(number="KPL-8"), dict(bank_account="900100010007"), dict(buyer_name="Nilgri Home Appliances Pvt Ltd")])
def test_second_model_puts_a_misread_right(monkeypatch, wrong): i = misread(monkeypatch, True, **wrong); assert i["printed"] == "KPL-9" and i["tone"] == "ok" and "misread" in i["notes"][0]
def test_misread_by_both_is_held(monkeypatch): i = misread(monkeypatch, False, number="KPL-8"); assert i["tone"] == "hold" and "invoice number" in i["why"] and i["x"]["checks"][1]["state"] == "hold"
def test_someone_elses_name_is_spelled_as_printed(monkeypatch):
    """Malabar was read as Malbar. It is still not ours, and no second reading is needed to say so."""
    data = studio.draw({"vendor_name": "Malnad Traders", "buyer_name": "Malabar Kitchens Pvt Ltd", "buyer_address": "4 Sea Road, Kochi, India", "number": "MT-1", "date": "20/12/2026", "currency": "INR", "lines": [{"item": "Tape", "quantity": 1, "unit": "pc", "unit_price": 3000, "amount": 3000}], "taxes": read()["taxes"], "subtotal": 3000, "total": 3540})
    doc = read(vendor_name="Malnad Traders", vendor_tax_id=None, number="MT-1", po_number=None, bank_account=None, buyer_name="Malbar Kitchens Pvt Ltd", buyer_tax_id=None); ASKED.clear(); monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(reader, "_ask", lambda shots, model, *a: ASKED.append(model) or ({"documents": [doc]}, None))
    i = find(wait(agent.receive(data, "a.pdf", "x@malnad.example"))[0]); assert len(ASKED) == 1 and [t["say"] for t in i["trouble"]] == ["It is billed to Malabar Kitchens Pvt Ltd, not to Nilgiri Home Appliances Pvt Ltd."]
def test_our_name_is_never_filled_in_from_the_text(): assert reader.spelled("Nilgri Home Appliances Pvt Ltd", "Bill to\nNilgiri Home Appliances Pvt Ltd\n") == "Nilgiri Home Appliances Pvt Ltd"      # so agent.look doesn't use it for our own name
def test_when_the_other_model_is_away_the_main_one_reads_again(monkeypatch):
    tried = []; monkeypatch.setattr(config, "API_KEY", "k")
    def ask(shots, model, *a):
        tried.append(model)
        if model == config.BACKUP: raise TimeoutError
        return {"documents": [read()]}, None
    monkeypatch.setattr(reader, "_ask", ask); docs, other = reader.read_again(photo(page())); assert sorted(tried) == sorted([config.BACKUP, config.MODEL]) and docs and not other
    monkeypatch.setattr(reader, "_ask", lambda *a: 1 / 0); assert reader.read_again(photo(page())) == (None, False)
def test_a_slow_other_model_is_not_waited_for(monkeypatch):
    import time; monkeypatch.setattr(config, "API_KEY", "k"); monkeypatch.setattr(reader, "PATIENCE", .3)
    monkeypatch.setattr(reader, "_ask", lambda shots, model, *a: (model == config.BACKUP and time.sleep(4), ({"documents": [read()]}, None))[1]); began = time.time(); docs, other = reader.read_again(photo(page())); assert docs and not other and time.time() - began < 3.5
def test_same_model_twice_still_needs_a_person(second): second(read(), False); i = find(arrive(data=photo(page()))); assert i["tone"] == "ready" and "same AI model" in " ".join(i["notes"])
def test_same_model_disagreeing_with_itself_is_held(second): second(read(total=3640), False); assert find(arrive(data=photo(page())))["tone"] == "hold"

# --- found with real files from the internet ---
def test_a_dollar_sign_is_not_shown_as_rupees():
    from app import money, rules; assert [money.usual(c, rules.CURRENCIES) for c in ("$", "USD", "€", "Rs.", "₹", "S$", None, "kr")] == ["USD", "USD", "EUR", "INR", "INR", "SGD", "INR", "INR"]
def test_a_long_list_of_missing_details_is_cut_short():
    from app import intake; assert intake.cannot_read(["number", "date", "total", "lines", "taxes", "vendor_name"]) == "Most of the details, such as the invoice number, invoice date and total, are missing or can’t be read."
    assert intake.cannot_read(["number"]) == "The invoice number is missing or can’t be read." and intake.cannot_read(["number", "total"]) == "The invoice number and total are missing or can’t be read."
def test_a_strangers_po_number_costs_no_extra_time(monkeypatch):
    """A second model is only asked about a PO number when the vendor is ours and the number isn't in the file's own text."""
    from app import intake; x = {"first_page": 1, "last_page": 1, "doc": read(vendor_name="Brightline Stationers", vendor_tax_id=None, po_number="PO-7781")}; assert not agent.worth_asking(x, photo(page()))
    x["doc"] = read(po_number="PO-1O06"); assert agent.worth_asking(x, photo(page()))
    monkeypatch.setattr(agent.pages, "text_of", lambda *a: "Order PO-7781"); x["doc"] = read(po_number="PO-7781"); assert not agent.worth_asking(x, photo(page()))

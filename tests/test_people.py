"""Who may do what, and what can never happen."""
from kit import *
import pytest
HOLD, READY, FAKE, SLOW, OK = "SCPL/26-27/402", "GI-556", "KPL-2026-0934", "PCS-140", "SCPL/26-27/358"

@pytest.mark.parametrize("who", ["kiran", "arjun", "admin"])
def test_only_asha_and_meera_decide(who):
    for name, body in [("decide", dict(no=READY, to="approve")), ("undo", dict(no=OK, why="x")), ("fix", dict(no=HOLD, lines=[dict(q=1, p=1)], total=1)), ("pay", {}), ("place", dict(no=HOLD)), ("asked", dict(no=HOLD))]: assert refused(who, name, **body)
def test_who_records_what():
    assert refused("arjun", "receive", po="PO-1007", n=0, q=1); assert refused("kiran", "receive", po="PO-1005", n=0, q=1); assert refused("asha", "receive", po="PO-1007", n=0, q=1)
    assert "still expected" in refused("kiran", "receive", po="PO-1007", n=0, q=16); assert refused("kiran", "receive", po="PO-1009", n=2, q=1); assert refused("kiran", "receive", po="PO-1007", n=0, q=-1)
    got = do("kiran", "receive", po="PO-1007", n=0, q=15); assert "approved by the app" in got["then"] and find(SLOW)["tone"] == "ok" and order("PO-1007")["g"] == "done"
def test_other_duties():
    v = "Kaveri Packaging Pvt Ltd"; new = dict(vendor=v, cur="INR", terms="After delivery", lines=[dict(item="Tape", kind="goods", q=1, unit="pc", p=1, tx="No tax")])
    for who in ("asha", "meera", "kiran"): assert refused(who, "order", **new); assert refused(who, "order-edit", id="PO-1006", lines=[]); assert refused(who, "vendor-add", name="X")
    assert refused("arjun", "order-edit", id="PO-1006", lines=[dict(k=0, item="x", q=1, p=1)]); assert refused("asha", "settings", auto=False); assert refused("asha", "change", no=HOLD); assert refused("kiran", "vendor", name=v, do="block", why="x"); assert refused("asha", "vendor", name=v, do="edit"); assert refused("kiran", "reset")
def test_reasons_and_fraud():
    assert "reason" in refused("asha", "decide", no=HOLD, to="approve"); assert "reason" in refused("asha", "decide", no=HOLD, to="reject"); assert "fraud" in refused("asha", "decide", no=FAKE, to="approve", why="trust me")
    do("asha", "decide", no=FAKE, to="confirm"); assert find(FAKE)["tone"] == "ready"; assert refused("asha", "decide", no=HOLD, to="confirm")
    do("meera", "decide", no=FAKE, to="approve"); assert find(FAKE)["tone"] == "ok"
def test_exception_stays_and_can_be_undone():
    do("asha", "decide", no=HOLD, to="approve", why="agreed by phone"); assert find(HOLD)["forced"] and order("PO-1004")["g"] == "done"; assert refused("asha", "undo", no=HOLD, why="x")      # its order is complete
    do("asha", "decide", no="DFS 1042", to="reject", why="copy"); do("asha", "undo", no="DFS 1042", why="oops"); assert find("DFS 1042")["tone"] == "hold"
def test_wrong_sums_can_never_be_approved(): no = send(no="S-1", q=10, total="999"); assert find(no)["x"]["off"]["sums"]; assert refused("asha", "decide", no=no, to="approve", why="x")
def test_corrector_cannot_approve():
    i = find(HOLD); do("asha", "fix", no=HOLD, lines=[dict(q=2000, p=50)], total=118000); assert find(HOLD)["tone"] == "ready"; assert "someone else" in refused("asha", "decide", no=HOLD, to="approve"); do("meera", "decide", no=HOLD, to="approve")
    assert refused("asha", "fix", no="DFS 1042", lines=[dict(q=1, p=60000)], total=1); assert refused("asha", "fix", no=FAKE, lines=[dict(q=1, p=1)], total=1)
def test_payment_list_locks():
    got = do("asha", "pay"); rows = db.memory["list"][str(got["id"])]["rows"]; assert len(rows) == 7 and {r["account"] for r in rows if r["vendor"].startswith("Kaveri")} == {"900100010001"}
    assert "waiting" in refused("meera", "pay"); assert refused("asha", "undo", no=OK, why="x"); assert refused("admin", "change", no=OK, **{"from": "a@b.example"}, date="1 December 2026", po="", payTo="1", lines=[dict(q=1, p=1)], total=1)
    assert "payment list" in refused("admin", "order-edit", id="PO-1004", lines=[dict(k=0, item="x", q=7000, p=50)]); src = next(r["id"] for r in db.memory["receipt"].values() if r["po"] == "PO-1009" and r["n"] == 0); assert refused("admin", "receive", po="PO-1009", n=0, q=6, why="x", **{"from": src})
def test_complete_orders_are_locked_for_admin_too():
    assert "complete" in refused("admin", "order-edit", id="PO-1001", lines=[dict(k=0, item="x", q=1, p=1)]); src = next(r["id"] for r in db.memory["receipt"].values() if r["po"] == "PO-1001"); assert "complete" in refused("admin", "receive", po="PO-1001", n=0, q=1, why="x", **{"from": src}); assert "complete" in refused("admin", "change", no="KPL-2026-0871")
def test_bank_change_takes_two_people():
    v = "Kaveri Packaging Pvt Ltd"; do("asha", "vendor", name=v, do="bank", bank="777700001111"); assert db.memory["vendor"][v]["bank"] == "900100010001"; assert "other approver" in refused("asha", "vendor", name=v, do="confirm"); assert refused("admin", "vendor", name=v, do="confirm")
    do("meera", "vendor", name=v, do="confirm"); assert db.memory["vendor"][v]["bank"] == "777700001111"; assert find("KPL-2026-0871")["tone"] == "ok"
def test_blocking():
    v = "Sahyadri Components Pvt Ltd"; assert refused("asha", "vendor", name=v, do="block", why=""); do("asha", "vendor", name=v, do="block", why="dispute"); assert find(OK)["tone"] == "hold" and find(HOLD)["x"]["stop"]; assert refused("asha", "decide", no=OK, to="approve", why="x"); assert "blocked" in refused("arjun", "order", vendor=v)
    do("meera", "vendor", name=v, do="block", why="settled"); assert find(OK)["tone"] == "ready"        # someone approves it afresh
def test_admin_changes_decide_as_if_always_so():
    do("admin", "order-edit", id="PO-1004", lines=[dict(k=0, item="x", q=11000, p=50)]); assert find(HOLD)["x"]["slow"]; do("admin", "receive", po="PO-1004", n=0, q=1000); assert find(HOLD)["tone"] == "ready"           # over the limit, so a person
    do("admin", "order-edit", id="PO-1009", lines=[dict(k=n, item="x", q=8 if n == 0 else l["ordered"], p=l["price"]) for n, l in enumerate(order("PO-1009")["lines"])]); assert find("VT-303")["tone"] == "hold"; do("kiran", "receive", po="PO-1009", n=0, q=2); assert find("VT-303")["status"] == "Approved by the app"
    b = dict(no=FAKE, date="26 December 2026", po="PO-1006", payTo="900100010001", lines=[dict(q=500, p=30)], total=17700); do("admin", "change", **b, **{"from": "accounts@kaveri.example"}); assert find(FAKE)["status"] == "Approved by the app"; assert agent.path(find(FAKE)["sha"]).exists()
    do("admin", "change", **{**b, "po": ""}, **{"from": "accounts@kaveri.example"}); assert where(FAKE) == "stray"
def test_two_people_on_one_invoice(): m = desk.mark(find(READY)); do("asha", "decide", no=READY, to="approve", seen=m); assert "already been decided" in refused("meera", "decide", no=READY, to="reject", why="x", seen=m); assert "changed" in refused("asha", "decide", no="INV-20418", to="approve", seen="old")
def test_settings():
    assert do("meera", "settings-preview", auto=True, limits={"INR": "1,00,000", "USD": "5000", "EUR": 1000}, diff={"INR": 1})["moves"] == [{"no": "INV-20418", "to": "ok"}]
    do("meera", "settings", auto=True, limits={"INR": 100000, "USD": 5000, "EUR": 1000}, diff={"INR": 1}); assert find("INV-20418")["status"] == "Approved by the app"; assert refused("meera", "settings", auto=True, limits={"INR": "abc"}, diff={}); assert refused("meera", "settings", auto=True, limits={}, diff={"INR": 5000})
def test_order_form():
    base = dict(vendor="Godavari Interiors", cur="INR", terms="After delivery"); l = dict(item="Lamp", kind="goods", q="20", unit="pc", p="850", tx="CGST 9% + SGST 9%")
    for bad in (dict(lines=[]), dict(lines=[l | dict(q="0")]), dict(lines=[l | dict(q="x")]), dict(lines=[l, l]), dict(lines=[l | dict(kind="charge")]), dict(lines=[l | dict(tx="<b>")]), dict(lines=[l | dict(tx="other", tn="", tr="5")]), dict(lines=[l], terms="part", pct="100"), dict(lines=[l], vendor="Nobody"), dict(lines=[l], cur="XXX")): assert refused("arjun", "order", **{**base, **bad})
    i = do("arjun", "order", **base, lines=[l | dict(tx="other", tn="Sales tax", tr="8.25")])["id"]; assert i == "PO-1012" and order(i)["lines"][0]["tx"] == "Sales tax 8.25%"; no = send(i, "L-1", q=20); assert find(no)["tone"] == "hold"; do("kiran", "receive", po=i, n=0, q=20); assert find(no)["status"] == "Approved by the app"

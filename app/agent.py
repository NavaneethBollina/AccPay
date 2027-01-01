"""The agent. It takes a file from an upload, an email or a sample, has it read, and hands the figures to the rules.
Files are worked on in the background, and the page can watch each step while it happens."""
import hashlib, logging, re, threading, time
from . import config, db, desk, intake, pdf as pages, reader, rules, studio
from .desk import Change, Refused, clean, need
from .rules import money

log = logging.getLogger("agent")
JOBS, READING, AGAIN = {}, threading.Semaphore(4), (45, 120, 300)      # a burst of emails must not use up the AI's limit; seconds until it tries by itself again
def path(sha): return config.RUNTIME / "files" / f"{sha}.pdf"
def store(data): sha = hashlib.sha256(data).hexdigest(); p = path(sha); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); return sha
def bump(): desk.version += 1

def receive(data, name, sender="", via="email", who="", spoof=False, answer=None, again=False, wait=False, junk=False, hold_mail=None):
    """Stores the file and starts work. Returns the job, which the page can watch."""
    sha = store(data); info = {"sha": sha, "file": clean(name, 120) or "invoice.pdf", "from": sender, "via": via, "who": who, "spoof": spoof, "junk": junk, "again": again, "tries": 0}
    with desk.LOCK:
        t = Change(); i = str(t.seq()); t.get("meta", "waiting")[i] = info
        if hold_mail: t.get("mail", hold_mail)["jobs"].append(i)
        t.save("", "", "")        # so a restart can't lose it
        JOBS[i] = {"id": i, "file": info["file"], "from": sender, "via": via, "who": who, "sha": sha, "pages": 1, "stage": 0, "say": "Opening the file", "done": False, "nos": [], "note": "", "began": time.time()}
        for old in list(JOBS)[:-60]: JOBS.pop(old)
    return start(i, info, answer, wait)
def start(i, info, answer=None, wait=False):
    th = threading.Thread(target=guard, args=(i, info, answer), daemon=True); th.start()
    if wait: th.join()
    return i
def tell(i, say, stage=None, **more):
    if i in JOBS: JOBS[i].update(say=say, **({"stage": stage} if stage is not None else {}), **more); bump()
def finish(i, nos, note=""):
    with desk.LOCK:
        t = Change(); t.get("meta", "waiting").pop(i, None)
        for m in t.all("mail"):
            if i in m["jobs"]: m = t.get("mail", m["id"]); m["jobs"].remove(i); m["nos"] += [n for n in nos if n not in m["nos"]]
        t.save("", "", ""); JOBS.get(i, {}).update(done=True, nos=nos, note=note, stage=2); bump()

def guard(i, info, answer=None):
    try: nos, note = work(i, info, answer)
    except Exception:
        log.exception("job %s failed", i); nos, note = [set_aside(info, "app", "Something went wrong inside the app, so nothing was decided.")], ""
    finish(i, nos, note)

def set_aside(info, why, say, status="On hold", old=None):
    """Keeps a file that never became an invoice, with the reason."""
    with desk.LOCK:
        t = Change(); n = t.seq(); no = old or t.key(info["file"])
        i = {"no": no, "seq": n, "from": info["from"], "via": info["via"], "who": info["who"], "sha": info["sha"], "page": 1, "pages": info.get("pages", 1), "file": info["file"], "date": desk.today(), "total": 0, "bill": [], "paper": [], "tone": "no" if status != "On hold" else "hold", "status": status, "why": say, "fileOnly": True, "proof": None}
        t.put("loose", no, {"i": i, "vendor": info["from"] or f"Uploaded by {info['who']}", "cur": "INR", "why": why, "info": info}); t.save(*((None, "", "") if old else (desk.INBOX if info["via"] == "email" else info["who"], "received a file", f"{no}" + (f", from {info['from']}" if info["from"] else ""), {"inv": no}))); return no

def known(sha):
    """The invoices this exact file already became."""
    return [i["no"] for _, i, _ in sorted(desk.everything(), key=lambda x: x[1].get("seq", 0)) if i.get("sha") == sha and not (i.get("fileOnly") and i["tone"] == "hold")]

def work(i, info, answer):
    data = path(info["sha"]).read_bytes(); had = known(info["sha"])
    if had and not info["again"]:
        t = Change()
        with desk.LOCK: t.save(desk.INBOX if info["via"] == "email" else info["who"], "received the same file again", f"{', '.join(had)}. No second copy was added", {"inv": had[0]})
        return had, "This exact file is already here, so no second copy was added."
    try: count = pages.page_count(data)
    except Exception: return [set_aside(info, "file", "This file can’t be opened. It may be damaged or locked with a password.")], ""
    if not 1 <= count <= config.MAX_PAGES: return [set_aside(info, "file", f"The file has {count} pages. The limit is {config.MAX_PAGES}.")], ""
    info["pages"] = count; tell(i, "Reading every line", 1, pages=count)
    try: got = read(i, data, answer)
    except Exception as e:
        problem = str(e).split("\n")[0][:200].rstrip("."); log.warning("read failed: %s", problem)
        if had: return had, f"The AI couldn’t read it again just now. {problem}. This is the result from before."
        soon = isinstance(e, reader.Busy) and info["tries"] < len(AGAIN) and "today" not in problem; no = set_aside(info, "unread", f"{problem}." + (" The app will try again by itself." if soon else ""))
        if soon: later(no, info["tries"])
        return [no], ""
    ai = {"off": "form" if answer else "saved"} if got["model"] == "sample" else {"model": got["model"], "seconds": got["seconds"]}
    if had:                                     # a sample run again: it was read again for real, but never becomes a second invoice
        with desk.LOCK:
            t = Change(); places = []
            for no in had:
                o, x, _ = t.find(no); x["ai"] = ai
                if o: places.append(o["id"])
            t.settle(*places); t.save(info["who"], "ran a sample again", ", ".join(had), {"inv": had[0]})
        return had, "This sample was already here, so no second copy was added."
    return add(info, got, ai, data), ""

def read(i, data, answer):
    if answer and reader.mode() == "sample": return {"documents": reader.clean({"documents": [answer]}, 1), "model": "sample", "seconds": 0}
    reader.here.tell = lambda text: tell(i, text)
    pics = measure(data); extra = {"pics": pics}
    if pics and not any(pics.values()) and reader.mode() != "sample" and not known(hashlib.sha256(data).hexdigest()):      # a clear photo or scan: both models read it at the same time
        box = {}; th = threading.Thread(target=lambda: box.update(got=reader.read_again(data)), daemon=True); th.start(); extra["second"] = lambda: (th.join(), box.get("got") or (None, False))[1]
    for attempt in (1, 2):
        if not READING.acquire(blocking=False): tell(i, "Waiting for its turn to be read"); READING.acquire()
        try: return reader.read(data) | extra
        except Exception as e:
            if attempt == 2 or isinstance(e, reader.Busy) or reader.mode() == "sample": raise
        finally: READING.release()

def measure(data):
    """{page: why it isn't clear} for the pages that are photos or scans. Other pages are left out."""
    try: return {n: pages.unclear(data, n) for n in range(pages.page_count(data)) if pages.is_picture(data, n)}
    except Exception: log.exception("the picture could not be measured"); return {n: "ai" for n in range(pages.page_count(data))}

def look(real, data, got):
    """Notes how far each reading can be trusted. The app measures pictures itself and has them read a second time, without telling the AI
    what the first reading was. In a normal PDF, the key figures must be in the file's own text. Anything unclear or different is held for a person."""
    pics = got["pics"] if "pics" in got else measure(data); live, known = reader.mode() != "sample", {}
    def second():
        """(documents, whether the other AI model read them)"""
        if not known:
            reader.tell("It is being read a second time, to be sure"); docs, other = got["second"]() if got.get("second") else reader.read_again(data)
            known.update(docs=None if docs is None else [y for y in docs if y["type"] != "other"], other=other)
        return known["docs"], known["other"]
    for n, x in enumerate(real):
        mine = range(x["first_page"] - 1, x["last_page"]); photo = any(k in pics for k in mine); said = x["legibility"]
        x["unclear"] = next((pics[k] for k in mine if pics.get(k)), "ai" if said == "poor" or photo and said != "clear" else "")
        try: words = "" if photo else "\n".join(pages.text_of(data, k) for k in mine)
        except Exception: words = ""
        if len(words) > 100 and live and not x["unclear"] and reader.missing(x["doc"], words):       # misread: another reading may have it right
            name = reader.spelled(x["doc"]["buyer_name"], words)
            if not intake.ours(name, db.COMPANY): x["doc"]["buyer_name"] = name       # only the spelling of somebody else's name
            if gone := reader.missing(x["doc"], words):
                docs, _ = second(); y = docs[n] if docs and len(docs) == len(real) else None; names = list(dict.fromkeys(reader.SAID[k] for k in gone))
                if y and not reader.missing(y["doc"], words): x["doc"] = y["doc"]; x["note"] = f"The {intake.both(names)} {'was' if len(names) == 1 else 'were'} misread at first. A second reading matches the file’s own text."
                else: x["misread"] = names
        x["stranger"] = len(words) > 100 and intake.norm(intake.company_name(db.COMPANY["name"])) not in intake.norm(words)      # our name has to be in the file itself, not just in what the AI said
        if not photo or x["unclear"] or not live: continue
        docs, other = second()
        if docs is None: x["alone"] = "none"; continue
        y = docs[n] if len(docs) == len(real) else None
        if y is None: x["doubt"] = ["number of invoices in the file"]; continue
        ref, his, ours = x["doc"]["po_number"], y["doc"]["po_number"], {rules.plain(o["id"]) for o in desk.orders()}
        if his and rules.plain(his) in ours and rules.plain(ref) not in ours: x["doc"]["po_number"] = his; x["note"] = f"The PO number was first read as {ref or 'missing'}. A second reading found {his}, which is ours."
        if y["legibility"] == "poor": x["unclear"] = "ai"
        elif doubt := reader.differ(x["doc"], y["doc"]): x["doubt"] = doubt
        elif other: x["twice"] = True
        else: x["alone"] = "same"       # the same model agreeing with itself is weaker, so a person still approves

def worth_asking(x, data):
    """Only a vendor of ours can quote one of our PO numbers, and a number that stands in the file's own text was read correctly."""
    if not intake.find_vendor(x["doc"], list(db.memory["vendor"].values())): return False
    try: words = "".join(pages.text_of(data, n) for n in range(x["first_page"] - 1, x["last_page"]))
    except Exception: words = ""
    return rules.plain(x["doc"]["po_number"]) not in rules.plain(words)

def add(info, got, ai, data):
    """Every document in the file goes in together, and then the rules decide."""
    docs = got["documents"]; real = [x for x in docs if x["type"] != "other"]
    if not real: return [set_aside(info, "other", f"This is not an invoice: {docs[0]['description']}.", "Rejected by the app")]
    look(real, data, got)
    for x in real: x["junk"] = bool(info.get("junk"))
    for x in real:                              # a PO number we don't know may simply have been misread, so a second AI model looks once
        ref, ours = x["doc"]["po_number"], {rules.plain(o["id"]) for o in desk.orders()}
        if ref and rules.plain(ref) not in ours and worth_asking(x, data) and (second := reader.second_look(data, x["first_page"], x["last_page"])) and rules.plain(second) in ours: x["doc"]["po_number"] = second; x["note"] = f"The PO number was first read as {ref}. A second AI model read {second}, which is ours."
    with desk.LOCK:
        t = Change(); nos, lines, at = [], [], desk.stamp()
        for x in real:
            try: boxes, text = pages.places(data, x["first_page"] - 1, x["doc"]), "\n".join(pages.text_of(data, n) for n in range(x["first_page"] - 1, x["last_page"]))
            except Exception: boxes, text = {}, ""
            about = {"seq": t.seq(), "from": info["from"], "via": info["via"], "who": info["who"], "ai": ai, "sha": info["sha"], "page": x["first_page"], "pages": x["last_page"] - x["first_page"] + 1, "boxes": boxes, "file": info["file"], "spoof": info["spoof"]}
            nos.append(t.join(x, about, text))
        t.settle()
        for x, no in zip(real, nos):
            o, i, where = t.find(no) if ("loose", no) not in t.new else (None, t.get("loose", no)["i"], "loose"); cur = o["cur"] if o else t.get("loose", no)["cur"]
            if len(nos) > 1: i["family"] = nos
            if x.get("note"): i.setdefault("notes", []).append(x["note"])
            who = info["who"] if info["via"] == "upload" else desk.INBOX
            lines.append(desk.entry(at, who, "uploaded an invoice" if info["via"] == "upload" else "received an invoice", f"{no}, {money(i['total'], cur)}" + (f", from {info['from']}" if info["from"] else ""), {"inv": no}))
        if any(x.get("note") for x in real): t.settle()
        t.save("", "", "", extra=lines[::-1])
    return nos

# --- when the AI didn't answer ---
def later(no, tries): th = threading.Timer(AGAIN[tries], lambda: retry(None, {"no": no}, quiet=True)); th.daemon = True; th.start()
def retry(u, body, quiet=False):
    with desk.LOCK:
        s = db.memory["loose"].get(clean(body.get("no")))
        if quiet and (not s or s["i"]["tone"] != "hold" or not s["i"].get("fileOnly")): return None
        need(s and s["i"].get("fileOnly") and s["i"]["tone"] == "hold", "This has already been read.")
        t = Change(); info = {**s["info"], "tries": s["info"]["tries"] + 1 if quiet else 0}; t.drop("loose", s["i"]["no"]); i = str(t.seq()); t.get("meta", "waiting")[i] = info
        for m in t.all("mail"):
            if s["i"]["no"] in m["nos"]: m = t.get("mail", m["id"]); m["nos"].remove(s["i"]["no"]); m["jobs"].append(i)
        t.save(*((u["name"], "had a file read again", s["i"]["no"]) if u else ("", "", "")))
        JOBS[i] = {"id": i, "file": info["file"], "from": info["from"], "via": info["via"], "who": info["who"], "sha": info["sha"], "pages": 1, "stage": 0, "say": "Opening the file", "done": False, "nos": [], "note": "", "began": time.time()}
    start(i, info); return {"job": i}
def resume():
    """After a restart, files that were being read are read again."""
    for i, info in list(db.memory["meta"]["waiting"].items()):
        JOBS[i] = {"id": i, "file": info["file"], "from": info["from"], "via": info["via"], "who": info["who"], "sha": info["sha"], "pages": 1, "stage": 0, "say": "Opening the file", "done": False, "nos": [], "note": "", "began": time.time()}
        if path(info["sha"]).exists(): start(i, info)
        else: finish(i, [])

# --- pictures the app draws ---
def redraw(o, i, rec):
    page = studio.paper(o, i, rec, db.COMPANY); data = studio.draw(page); when = rules.day(i["date"])
    doc = reader.clean({"documents": [studio.answer(page, when.isoformat() if when else None)]}, 1)[0]["doc"]
    return {"sha": store(data), "page": 1, "pages": 1, "boxes": pages.places(data, 0, doc)}

SAMPLES = db.load("samples.json")
def sample(u, body):
    s = next((s for s in SAMPLES if s["file"] == body.get("file")), None); need(s, "No such sample.")
    return {"job": receive((config.SAMPLES / s["file"]).read_bytes(), s["file"], s["sender"], "email", u["name"], again=True)}

# --- the records the demo starts with ---
def seed():
    """Fills an empty app with a made-up company's records. The earlier invoices use saved readings, but every rule runs on them."""
    db.write({("vendor", v["name"]): v for v in db.load("vendors.json")} | {("order", o["id"]): {**o, "pos": n, "invoices": [], "changes": [], "g": "waiting", "bad": False, "dup": False, "t": "", "n": ""} for n, o in enumerate(db.load("orders.json"))}
             | {("meta", "settings"): db.load("settings.json"), ("meta", "aliases"): {}, ("meta", "waiting"): {}, ("meta", "count"): {"n": 1000}}, [])
    answers = {s["file"]: s for s in SAMPLES}
    with desk.LOCK:
        t = Change()
        for n, r in enumerate(db.load("receipts.json"), 1): t.put("receipt", n, {**r, "id": n})
        for h in db.load("history.json")["invoices"]:
            s = answers.get(h["file"]) or h; data = ((config.SAMPLES if h["file"] in answers else config.EXAMPLES) / h["file"]).read_bytes(); sha = store(data); nos = []
            for x in reader.clean({"documents": s["documents"]}, pages.page_count(data)):
                no = t.join(x, {"seq": t.seq(), "from": s["sender"], "via": "email", "who": "", "ai": None, "sha": sha, "page": x["first_page"], "pages": 1, "boxes": pages.places(data, x["first_page"] - 1, x["doc"]), "file": h["file"], "spoof": False}); nos.append(no)
                if h.get("by"): _, i, _ = t.find(no); i.update(tone="ok", status=f"Approved by {h['by']}", why="Everything matched.")
            if len(nos) > 1:
                for no in nos: t.find(no)[1]["family"] = nos
        t.settle(*[o["id"] for o in t.all("order")])
        for n, m in enumerate(db.load("history.json")["emails"]): t.put("mail", f"past-{n}", {"id": f"past-{n}", "seq": -n, "nos": [m["no"]] if m.get("no") else [], "jobs": [], **{k: m.get(k) or "" for k in ("subject", "from", "when", "file", "skip")}})
        changes = {k: v for k, v in t.new.items()}; first = not db.log(1); db.write(changes, db.load("history.json")["log"][::-1] if first else []); desk.version += 1

def reset(u, body):
    with desk.LOCK:
        if u["id"] != "admin" and u["id"] not in desk.PAY: raise Refused("Only Admin, Asha or Meera can start the demo again.")
        need(all(j["done"] for j in JOBS.values()), "Wait for the current invoice to finish."); db.clear(); JOBS.clear(); seed(); db.write({}, [desk.entry(desk.stamp(), u["name"], "reset the demo", "Every record went back to the start. This log was kept")]); desk.version += 1
ACTIONS = {"retry": retry, "sample": sample, "reset": reset}

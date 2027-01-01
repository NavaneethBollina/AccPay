"""The agent's own mailbox. Every new email's invoices are picked up without anyone uploading or typing anything."""
import datetime, email, hashlib, io, imaplib, logging, re, threading, time, uuid
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
from PIL import Image
from . import agent, config, db, desk, pdf as pages

log = logging.getLogger("inbox")
STATE = {"on": bool(config.AGENT_EMAIL and config.AGENT_PASSWORD), "address": config.AGENT_EMAIL, "checked": None, "error": None}
BUSY = threading.Lock()
MAX_MAIL, EVERY = 30 * 1024 * 1024, 20

def verified(msg, address, server="mx.google.com"):
    """Reads the verdict Gmail itself wrote at the top of the email. Lines further down could have been written by the sender."""
    top = str(next(iter(msg.get_all("Authentication-Results", [])), ""))
    if top.split(";")[0].strip().lower() != server: return None
    text, domain = " ".join(top.lower().split()), address.rpartition("@")[2].lower()
    if "dmarc=pass" in text: return "pass"
    if "dmarc=fail" in text: return "fail"
    aligned = lambda d: d == domain or d.endswith("." + domain) or domain.endswith("." + d)
    if any(aligned(d) for d in re.findall(r"dkim=pass[^;]*?header\.(?:i=@|i=|d=)(?:[^\s;@]*@)?([\w.-]+)", text)) or any(aligned(d) for d in re.findall(r"spf=pass[^;]*?smtp\.mailfrom=(?:[^\s;@]*@)?([\w.-]+)", text)): return "pass"
    return "fail"

def attachments(msg):
    """PDFs and photos, attached or placed in the text. Small or narrow pictures in the text are logos and signatures, so they are left out."""
    def page_sized(data):
        try: return len(data) > 60_000 and min(Image.open(io.BytesIO(data)).size) >= 600
        except Exception: return False
    good, bad = [], []
    for part in msg.walk():
        if part.is_multipart(): continue
        name, data = part.get_filename() or "", part.get_payload(decode=True) or b""
        name = re.sub(r"[\r\n\t]", " ", name)[:120]
        if data[:1024].lstrip().startswith(b"%PDF"): good.append((name or "invoice.pdf", data))
        elif data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            if (len(data) > 25_000 if part.get_content_disposition() == "attachment" else page_sized(data)): good.append((name or "photo.jpg", data))
        elif part.get_content_disposition() == "attachment" and name: bad.append(f"{name}: not a PDF, JPG or PNG")
    return good[:20], bad + [f"{n}: more than 20 files" for n, _ in good[20:]]

def take(raw, junk=False):
    """Handles one email, with or without a subject. Safe to call twice: an email is only ever processed once. Returns the jobs it started.
    junk: Gmail had put it in Spam. It is only shown when it holds an invoice, and a person then decides."""
    msg = email.message_from_bytes(raw, policy=policy.default)
    if not db.first_time(hashlib.sha256(str(msg.get("Message-ID") or "").encode() or raw).hexdigest()): return []
    sender = parseaddr(str(msg.get("From", "")))[1].lower()[:200]; good, bad = attachments(msg); check = verified(msg, sender); files = []
    for name, data in good:
        try:
            if len(data) > config.MAX_BYTES: raise ValueError("larger than 10 MB")
            files.append((name, pages.from_photo(data)))
        except Exception as e: log.warning("attachment %s skipped: %s", name, e); bad.append(f"{name}: can’t be opened")      # one bad file never stops the others
    skip = "" if files else "The file isn’t a PDF or a photo, so it was skipped." if bad else "No invoice was attached, so there was nothing to do."
    if junk and not files: return []
    names = [n for n, _ in files] or [b.split(":")[0] for b in bad]
    with desk.LOCK:
        t = desk.Change(); n = t.seq(); i = f"mail-{n}"
        t.put("mail", i, {"id": i, "seq": n, "subject": " ".join(str(msg.get("Subject", "")).split())[:200] or "No subject", "from": sender, "when": re.sub(r" \d{4},", ",", desk.stamp()), "file": ", ".join(names)[:200] or "no attachment", "skip": skip, "junk": junk, "nos": [], "jobs": ["starting"] if files else []})
        t.save(desk.INBOX if skip else "", "skipped an email" if skip else "", f"From {sender}. {skip}" if skip else "")
    jobs = [agent.receive(data, name, sender, "email", spoof=check == "fail", junk=junk, hold_mail=i) for name, data in files]
    if files:
        with desk.LOCK: t = desk.Change(); t.get("mail", i)["jobs"].remove("starting"); t.save("", "", "")
    return jobs

def sample(u, body):
    """Puts the next made-up email through the same steps as a real one, for trying the inbox without a mailbox."""
    have = {x["file"] for x in db.memory["mail"].values()}; m = next((m for m in db.load("emails.json") if m["file"] not in have), None)
    if not m: raise desk.Refused("Both sample emails have already arrived. Reset the demo in Settings to see them once more.")
    msg = EmailMessage(); msg["From"], msg["To"], msg["Subject"], msg["Message-ID"] = m["from"], STATE["address"] or "invoices@nilgiri.example", m["subject"], f"<{uuid.uuid4()}@sample>"
    msg.set_content(m["text"]); msg.add_attachment((config.SAMPLES / m["pdf"]).read_bytes(), maintype="application", subtype="pdf", filename=m["file"])
    return {"jobs": take(msg.as_bytes())}
def check(u, body):
    if not STATE["on"]: raise desk.Refused("No inbox is connected yet.")
    n = check_now(); return {"found": n, "error": STATE["error"]}

def imap_day(ago):
    d = datetime.date.today() - datetime.timedelta(days=ago); return f"{d.day:02d}-{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[d.month - 1]}-{d.year}"

def check_now():
    """Reads unread emails in the inbox, and recent ones in Spam: Gmail often puts emails with no subject there. Returns how many attachments were picked up."""
    if not STATE["on"]: return 0
    with BUSY:
        found = 0
        try:
            box = imaplib.IMAP4_SSL(config.IMAP_HOST, 993, timeout=30)
            try:
                box.login(config.AGENT_EMAIL, config.AGENT_PASSWORD); places = [("INBOX", False, ["UNSEEN"])]
                junk = next((m[1] for x in box.list()[1] or [] if isinstance(x, bytes) and (m := re.search(r'\\Junk\b.*?\) (?:"[^"]*"|NIL) (.+)$', x.decode("ascii", "replace")))), None)
                if junk: places.append((junk, True, ["UNSEEN", "SINCE", imap_day(2)]))
                todo = ((spam, n) for where, spam, want in places if box.select(where)[0] == "OK" for n in ((box.search(None, *want)[1] or [b""])[0] or b"").split()[:25])
                for spam, n in todo:
                    size = re.search(rb"RFC822\.SIZE (\d+)", b" ".join(x if isinstance(x, bytes) else x[0] for x in box.fetch(n, "(RFC822.SIZE)")[1]))
                    if size and int(size[1]) > MAX_MAIL: box.store(n, "+FLAGS", "\\Seen"); continue
                    raw = next((x[1] for x in box.fetch(n, "(BODY.PEEK[])")[1] if isinstance(x, tuple)), None)
                    if raw: found += len(take(raw, spam))
                    box.store(n, "+FLAGS", "\\Seen")
            finally:
                try: box.logout()
                except Exception: pass
            STATE.update(checked=desk.stamp(), error=None)
        except Exception as e:
            text = str(e)
            STATE["error"] = "The inbox refused the sign-in. Check AGENT_EMAIL and AGENT_EMAIL_PASSWORD (an app password, not the normal one)." if "AUTH" in text.upper() or "credentials" in text.lower() else f"The mailbox can't be reached ({type(e).__name__})."
            log.warning("inbox: %s", type(e).__name__)
        return found

def start():
    if not STATE["on"]: return
    def loop():
        while True: check_now(); time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True).start()

ACTIONS = {"mail-sample": sample, "mail-check": check}

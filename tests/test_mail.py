"""Emails as they really arrive: no subject, photos in the text, and invoices that Gmail put in Spam."""
from kit import *
import io, uuid
from email.message import EmailMessage
import pytest
from PIL import Image
from app import config, inbox, pdf

def mail(subject=None, body="", data=None, kind=("application", "pdf"), name="a.pdf", where="attachment", mid=None):
    m = EmailMessage(); m["From"], m["Message-ID"] = "Kaveri <accounts@kaveri.example>", mid or f"<{uuid.uuid4()}@x>"; m.set_content(body)
    if subject is not None: m["Subject"] = subject
    if data: m.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=name, disposition=where)
    return m.as_bytes()
PDF = lambda: (config.SAMPLES / "email_1.pdf").read_bytes()
def last(): return max(db.memory["mail"].values(), key=lambda m: m["seq"])
def jpg(size): out = io.BytesIO(); Image.effect_noise(size, 90).convert("RGB").save(out, "JPEG", quality=90); return out.getvalue()

@pytest.mark.parametrize("subject", [None, "", "   ", "\u200b"])
def test_no_subject_is_fine(subject): no = wait(inbox.take(mail(subject, data=PDF()))[0])[0]; assert find(no)["tone"] == "ok" and last()["nos"] == [no] and not last()["skip"]
def test_page_photo_in_the_text_is_read_but_logos_are_not():
    assert len(inbox.attachments(inbox.email.message_from_bytes(mail(data=jpg((900, 1200)), kind=("image", "jpeg"), name="p.jpg", where="inline"), policy=inbox.policy.default))[0]) == 1
    for size in ((160, 60), (1400, 300)): assert not inbox.attachments(inbox.email.message_from_bytes(mail(data=jpg(size), kind=("image", "jpeg"), name="logo.jpg", where="inline"), policy=inbox.policy.default))[0]
def test_found_in_spam_goes_to_a_person(): no = wait(inbox.take(mail("", data=PDF()), junk=True)[0])[0]; assert find(no)["tone"] == "ready" and last()["junk"]
def test_ordinary_spam_is_not_shown(): n = len(db.memory["mail"]); assert inbox.take(mail("You won", "Click here"), junk=True) == [] and len(db.memory["mail"]) == n

class Gmail:
    """Enough of Gmail to follow the app around it."""
    boxes, lists, seen = {}, [], set()
    def __init__(self, *a, **k): self.at = None
    def login(self, *a): pass
    def logout(self): pass
    def list(self): return "OK", self.lists
    def select(self, name): self.at = name.strip('"'); return ("OK" if self.at in self.boxes else "NO"), [b""]
    def search(self, charset, *want): assert self.at == "INBOX" or "SINCE" in want; return "OK", [b" ".join(str(n + 1).encode() for n, _ in enumerate(self.boxes[self.at]) if (self.at, n + 1) not in self.seen) or None]
    def fetch(self, n, what): raw = self.boxes[self.at][int(n) - 1]; return "OK", ([b"%s (RFC822.SIZE %d)" % (n, len(raw))] if "SIZE" in what else [(b"1", raw), b")"])
    def store(self, n, *a): self.seen.add((self.at, int(n)))
@pytest.mark.parametrize("spam", ["[Gmail]/Spam", "[Google Mail]/Spam"])
def test_reads_inbox_and_spam(monkeypatch, spam):
    Gmail.seen = set(); Gmail.boxes = {"INBOX": [mail("", data=PDF())], spam: [mail("", "Buy now"), mail("", data=(config.SAMPLES / "01_clean_india.pdf").read_bytes() + b"\n")]}
    Gmail.lists = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"', f'(\\HasNoChildren \\Junk) "/" "{spam}"'.encode(), b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"']
    monkeypatch.setattr(inbox.imaplib, "IMAP4_SSL", Gmail); monkeypatch.setitem(inbox.STATE, "on", True); assert inbox.check_now() == 2 and inbox.STATE["error"] is None and len(Gmail.seen) == 3; assert inbox.check_now() == 0
def test_works_without_a_spam_folder(monkeypatch):
    Gmail.seen = set(); Gmail.boxes, Gmail.lists = {"INBOX": [mail(data=PDF())]}, [b'(\\HasNoChildren) "/" "INBOX"']; monkeypatch.setattr(inbox.imaplib, "IMAP4_SSL", Gmail); monkeypatch.setitem(inbox.STATE, "on", True); assert inbox.check_now() == 1 and not inbox.STATE["error"]

@pytest.fixture(autouse=True)
def finish_reading():
    yield
    [wait(i) for i in list(agent.JOBS)]        # nothing may still be running when the next test starts

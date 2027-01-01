"""Opening and drawing PDFs. The PDF library is not thread-safe, so everything goes through one lock."""
import io, threading
import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageFilter, ImageOps
LOCK = threading.Lock()
MAX_SIDE = 3000     # pixels

def page_count(data):
    with LOCK:
        doc = pdfium.PdfDocument(data)
        try: return len(doc)
        finally: doc.close()

def picture(data, n, scale):
    """Page n (from 0) as a PIL image: exactly what a person would see."""
    with LOCK:
        doc = pdfium.PdfDocument(data)
        try:
            w, h = doc[n].get_size()
            scale = min(scale, MAX_SIDE / max(w, h, 1))      # a tiny file can claim a page metres wide and use up all memory
            return doc[n].render(scale=scale).to_pil().convert("RGB")
        finally: doc.close()

def png(image):
    out = io.BytesIO(); image.save(out, "PNG"); return out.getvalue()

def from_photo(data):
    """Turns a JPG or PNG photo into a one-page PDF. Anything else is returned untouched."""
    if not data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")): return data
    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as im:
        if im.width * im.height > 50_000_000: raise ValueError("too large")     # checked before the picture is unpacked
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO(); im.save(out, "PDF", resolution=max(im.size) / 11.7, quality=85)
        return out.getvalue()

def text_of(data, n):
    with LOCK:
        doc = pdfium.PdfDocument(data)
        try: return doc[n].get_textpage().get_text_range()
        finally: doc.close()

# --- is a photo or scan sharp enough to trust? ---
SOFT, SOFT_PART, SMALL, CELL = .32, .52, 1000, 64      # tuned on sharp, scanned, shaken, out-of-focus, noisy and shrunken copies of the same page
def is_picture(data, n):
    """True when the page is a photo or scan: nothing on it is real text, or one picture covers most of it."""
    with LOCK:
        doc = pdfium.PdfDocument(data)
        try:
            page = doc[n]; w, h = page.get_size(); big = 0
            for x in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
                l, b, r, t = x.get_pos() if hasattr(x, "get_pos") else x.get_bounds(); big = max(big, (min(r, w) - max(l, 0)) * (min(t, h) - max(b, 0)) / max(w * h, 1))
            return big > .4 or len("".join(page.get_textpage().get_text_range().split())) < 40
        finally: doc.close()

def pixels(data, n):
    """The longest side of the biggest picture on the page, in pixels."""
    with LOCK:
        doc = pdfium.PdfDocument(data)
        try: return max((max(x.get_px_size() if hasattr(x, "get_px_size") else x.get_size()) for x in doc[n].get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3)), default=0)
        finally: doc.close()

def softness(image):
    """How blurred the print is, from 0 (crisp) to 1, as (whole page, worst part). None when there is nothing printed to judge by.
    Blurring a sharp page again removes most of its fine edges. Blurring an already blurred page changes little."""
    g = image.convert("L"); k = 1850 / max(g.size)
    g = g.resize((max(CELL, round(g.width * k)), max(CELL, round(g.height * k))), Image.LANCZOS if k < 1 else Image.BICUBIC).filter(ImageFilter.MedianFilter(3))
    again = g.filter(ImageFilter.BoxBlur(3)); W, H = g.width // CELL, g.height // CELL; box = (0, 0, W * CELL, H * CELL); ways = []
    mean = lambda m: memoryview(m.crop(box).convert("F").resize((W, H), Image.BOX).tobytes()).cast("f")
    print_ = []
    for n in range(W * H):
        x, y = n % W * CELL, n // W * CELL; low, high = g.crop((x, y, x + CELL, y + CELL)).getextrema(); print_.append(high - low > 45)
    for dx, dy in ((1, 0), (0, 1)):         # sideways and up-and-down apart, so a shaken photo shows
        a = ImageChops.difference(g, ImageChops.offset(g, dx, dy)); b = ImageChops.difference(again, ImageChops.offset(again, dx, dy))
        ways.append({n: 1 - lost / edge for n, (edge, lost) in enumerate(zip(mean(a), mean(ImageChops.subtract(a, b)))) if print_[n] and edge >= .8})
    mid = lambda r: sorted(r)[len(r) // 2]; whole, worst = [], []
    for way in ways:
        if len(way) < 8: continue
        whole.append(mid(way.values()))
        for top in range(0, H, 2):
            part = [v for n, v in way.items() if top <= n // W < top + 5]
            if len(part) >= 8: worst.append(mid(part))
    return (max(whole), max(worst, default=0)) if whole else None

def unclear(data, n):
    """Why a photo or scan isn't clear enough to trust, or "" when it is. Pages with real text are always clear."""
    if not is_picture(data, n): return ""
    side = pixels(data, n)
    if 0 < side < SMALL: return "small"
    soft = softness(picture(data, n, 2.2))
    if soft is None: return "faint"
    return "blurry" if soft[0] >= SOFT else "partly" if soft[1] >= SOFT_PART else ""

def places(data, n, doc):
    """Where each part of the invoice is printed, so the page can light it up. Each is [left, top, width, height] as a share of the page.
    A scan has no text inside, so nothing is found there and the picture is shown without highlights."""
    with LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[n]; W, H = page.get_size(); tp = page.get_textpage(); chars = []
            for k in range(tp.count_chars()):
                c = tp.get_text_range(k, 1)
                if c.strip(): chars.append((c.lower(), *tp.get_charbox(k, loose=True)))
        finally: pdf.close()
    flat = "".join(c[0][0] for c in chars)
    def find(s, start=0):
        want = "".join(str(s or "").lower().split())[:40]; at = flat.find(want, start) if len(want) > 1 else -1
        if at < 0: return None
        got = chars[at:at + len(want)]; return min(c[1] for c in got), max(c[4] for c in got), max(c[3] for c in got), min(c[2] for c in got), at + len(want)
    def share(found, pad=4):
        found = [x for x in found if x]
        if not found: return None
        l, t, r, b = min(x[0] for x in found) - pad, max(x[1] for x in found) + pad, max(x[2] for x in found) + pad, min(x[3] for x in found) - pad
        return [round(x, 4) for x in (max(0, l / W), max(0, (H - t) / H), min(1, (r - l) / W), min(1, (t - b) / H))]
    name = find(doc["vendor_name"]); buyer = find(doc["buyer_name"], 0); lines = [find(l["description"], name[4] if name else 0) for l in doc["lines"]]; lines = [x for x in lines if x]
    out = {"vendor": share([name, find(doc["vendor_tax_id"])]), "buyer": share([buyer, find(doc["buyer_tax_id"])]), "number": share([find(doc["number"])]), "date": share([find(doc["date_printed"])]), "po": share([find(doc["po_number"])]), "bank": share([find(doc["bank_account"]), find(doc["odd_text"]), find(str(doc["odd_text"] or "")[-24:])])}
    if lines:
        right = max((c[3] for c in chars if min(x[3] for x in lines) - 2 <= c[2] and c[4] <= max(x[1] for x in lines) + 2), default=W * .9); full = [(x[0], x[1], right, x[3], 0) for x in lines]; out["lines"] = share(full, 6)
        low, edge = min(x[3] for x in lines), max(x[1] for x in lines); rest = [c for c in chars if c[4] < low]; total = None
        if doc["total"]:
            digits = "".join(ch for ch in str(doc["total"]) if ch.isdigit()).lstrip("0"); run = []
            for c in rest:          # the lowest printed number that equals the total
                if c[0].isdigit() or c[0] in ".,": run.append(c)
                else:
                    if run and "".join(x[0] for x in run if x[0].isdigit()).rstrip("0") == digits.rstrip("0"): total = run
                    run = []
        if total:
            end = min(c[2] for c in total); block = [c for c in rest if c[2] >= end - 2]
            out["sums"] = share([(min(c[1] for c in block), max(c[4] for c in block), max(c[3] for c in block), end, 0)])
    return {k: v for k, v in out.items() if v}

"""Al Dhafra Connect - Flask + SQLite.
Run:  pip install -r requirements.txt   then   ADMIN_EMAIL=you@x.ae ADMIN_PASSWORD=secret python app.py
Set SITE_URL (for example https://connect.example.ae) so printed QR codes point at the public address.
Demo owner login: set DEMO_OWNER_PASSWORD before initial seeding if needed.
"""
import os, re, io, sys, time, json, csv, hashlib, random, sqlite3, secrets, smtplib, threading
from datetime import datetime, timedelta, date
from functools import wraps
from urllib.parse import urlparse
from flask import (Flask, g, request, session, redirect, url_for, flash, abort, render_template,
                   send_from_directory, Response)
from email.message import EmailMessage
from markupsafe import Markup
from werkzeug.security import generate_password_hash as hp, check_password_hash as cp
import segno
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 36_000_000  # refuse decompression bombs

SITE = os.environ.get("SITE_NAME", "Al Dhafra Connect")
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("DB_PATH", os.path.join(BASE, "dhafra.db"))
UP = os.environ.get("UPLOAD_DIR", os.path.join(BASE, "uploads"))
sys.modules.setdefault("app", sys.modules[__name__])  # lets features.py import this module when run as a script
for _k in "bpdesu": os.makedirs(os.path.join(UP, _k), exist_ok=True)


def _secret():
    if os.environ.get("SECRET_KEY"): return os.environ["SECRET_KEY"]
    p = os.path.join(BASE, ".secret_key")  # persisted so logins survive restarts
    try:
        with open(p, encoding="ascii") as fh: key = fh.read().strip()
    except FileNotFoundError:
        key = secrets.token_hex(32)
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            with open(p, encoding="ascii") as fh: key = fh.read().strip()
        else:
            with os.fdopen(fd, "w", encoding="ascii") as fh: fh.write(key)
    if not key: raise RuntimeError("SECRET_KEY is empty; set SECRET_KEY or replace the local .secret_key file.")
    return key


app = Flask(__name__)
app.secret_key = _secret()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=10 * 1024 * 1024,
                  SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "1")
DEFAULT_CATS = ["Farms and Agriculture", "Food and Products", "Handicrafts", "Traditional Products", "Experiences", "Other"]


class DynCats:
    """Business categories, read from the database so admins can add, rename and disable them."""
    def _l(self):
        try:
            if "cats" not in g:
                g.cats = [r["name"] for r in q("SELECT name FROM categories WHERE is_active=1 ORDER BY sort, id")] or list(DEFAULT_CATS)
            return g.cats
        except Exception: return list(DEFAULT_CATS)
    def __iter__(self): return iter(self._l())
    def __contains__(self, v): return v in self._l()
    def __getitem__(self, i): return self._l()[i]
    def __len__(self): return len(self._l())


CATS = DynCats()
AVAIL = ["Available", "Limited availability", "Currently unavailable", "Seasonal"]
SEASONS = ["Winter", "Spring", "Summer", "Autumn", "Year-round"]
LEGACY_AVAIL = {"Temporarily Unavailable": "Currently unavailable", "Out of Stock": "Currently unavailable"}
UCATS = ["New Products", "Seasonal Availability", "Business Announcements", "Special Offers", "Upcoming Activities"]
DCATS = ["Desert and Nature", "Coastal Experiences", "Islands and Wildlife", "Culture and Heritage", "Attractions and Landmarks"]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAXB = 6 * 1024 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw TEXT, role TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS businesses(id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES users(id), name TEXT, description TEXT, category TEXT, location TEXT,
 contact_email TEXT, contact_phone TEXT, website TEXT, show_contact INTEGER DEFAULT 0, status TEXT DEFAULT 'pending', is_demo INTEGER DEFAULT 0,
 created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE, name TEXT, description TEXT,
 category TEXT, price REAL, availability TEXT, is_seasonal INTEGER DEFAULT 0, updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY, business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE, title TEXT, description TEXT,
 category TEXT, published TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS follows(user_id INTEGER REFERENCES users(id), business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE,
 created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id, business_id));
CREATE TABLE IF NOT EXISTS enquiries(id INTEGER PRIMARY KEY, business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE, product_id INTEGER,
 name TEXT, email TEXT, phone TEXT, message TEXT, status TEXT DEFAULT 'New', created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS destinations(id INTEGER PRIMARY KEY, name TEXT, description TEXT, category TEXT, official_url TEXT, is_published INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, name TEXT, description TEXT, location TEXT, start_date TEXT, end_date TEXT, timings TEXT, official_url TEXT, source_url TEXT, status TEXT DEFAULT 'published');
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS qr_scans(id INTEGER PRIMARY KEY, business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS contact_msgs(id INTEGER PRIMARY KEY, name TEXT, email TEXT, message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, is_active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS saves(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK(kind IN ('destination','business','event','product')),
 ref_id INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id, kind, ref_id));
CREATE TABLE IF NOT EXISTS trips(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS trip_items(id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK(kind IN ('destination','business','event')),
 ref_id INTEGER NOT NULL, position INTEGER NOT NULL DEFAULT 0, UNIQUE(trip_id, kind, ref_id));
CREATE TABLE IF NOT EXISTS event_regs(id INTEGER PRIMARY KEY, event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 status TEXT NOT NULL CHECK(status IN ('going','interested')), created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(event_id, user_id));
CREATE TABLE IF NOT EXISTS analytics(id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE, kind TEXT NOT NULL, ref_id INTEGER, vid TEXT,
 is_sim INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT, title TEXT, body TEXT, url TEXT,
 is_read INTEGER DEFAULT 0, ukey TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(user_id, ukey));
CREATE TABLE IF NOT EXISTS stories(id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL REFERENCES businesses(id) ON DELETE CASCADE, title TEXT, summary TEXT, body TEXT,
 status TEXT DEFAULT 'pending', featured INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, reporter_id INTEGER, kind TEXT NOT NULL CHECK(kind IN ('business','update','story','product')), ref_id INTEGER NOT NULL,
 reason TEXT, detail TEXT, status TEXT DEFAULT 'open', created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_b ON businesses(status, category); CREATE INDEX IF NOT EXISTS ix_p ON products(business_id);
CREATE INDEX IF NOT EXISTS ix_u ON updates(business_id, published); CREATE INDEX IF NOT EXISTS ix_e ON enquiries(business_id, status);
CREATE INDEX IF NOT EXISTS ix_qs ON qr_scans(business_id, created);
"""


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row; g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def _close(e):
    d = g.pop("db", None); d and d.close()


def q(sql, a=(), one=False):
    r = db().execute(sql, a).fetchall(); return (r[0] if r else None) if one else r


def x(sql, a=()):
    c = db().execute(sql, a); db().commit(); return c.lastrowid


def ok(m): flash(m, "ok")
def bad(m): flash(m, "error")


def like(s): return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def slug(s): return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "item"


def safe_url(u):
    """Return a clean http(s) URL, '' for empty input, or None when invalid (blocks javascript: and friends)."""
    u = (u or "").strip()
    if not u: return ""
    if not re.match(r"^https?://", u, re.I):
        if re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", u): u = "https://" + u
        else: return None
    p = urlparse(u)
    return u[:300] if p.scheme in ("http", "https") and p.netloc and " " not in u else None


def valid_date(s):
    try: datetime.strptime(s, "%Y-%m-%d"); return True
    except ValueError: return False


# ---------- images ----------
def upath(kind, oid): return os.path.join(UP, kind, f"{int(oid)}.webp")


def rm_img(kind, oid):
    try: os.remove(upath(kind, oid))
    except OSError: pass


def save_image(fs, kind, oid, side=1600):
    """Validate, strip metadata, resize and re-encode an upload as WebP. Returns an error string or None."""
    raw = fs.read(MAXB + 1)
    if not raw: return "Choose an image first."
    if len(raw) > MAXB: return "Image is larger than 6 MB."
    try:
        im = Image.open(io.BytesIO(raw)); fmt = im.format; im.verify()
        if fmt not in ("JPEG", "PNG", "WEBP"): return "Use a JPG, PNG or WebP image."
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA"); bg = Image.new("RGB", im.size, (250, 248, 243)); bg.paste(im, mask=im.split()[3]); im = bg
        else: im = im.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return "That file is not a valid image."
    im.thumbnail((side, side), Image.LANCZOS)
    p = upath(kind, oid); tmp = p + ".tmp"
    im.save(tmp, "WEBP", quality=82, method=4); os.replace(tmp, p)


def _static_img(kind, name):
    rel = f"img/{kind}/{slug(name)}.webp"
    return url_for("static", filename=rel) if os.path.exists(os.path.join(app.static_folder, rel)) else None


def _up_url(kind, oid):
    p = upath(kind, oid)
    return url_for("media", kind=kind, oid=oid, v=int(os.path.getmtime(p))) if os.path.exists(p) else None


# Wikimedia Commons photographs used as clearly illustrative demo imagery.
# Remote sources are linked on /credits; the site labels the associated businesses/products as simulated.
PHOTO = {
    "liwa": "https://upload.wikimedia.org/wikipedia/commons/6/6f/Liwa_Desert_Dune.jpg",
    "al-mirfa": "https://upload.wikimedia.org/wikipedia/commons/a/a5/Al_Marfa_Beach_Adnoc_pump_1_-_panoramio.jpg",
    "dalma-island": "https://upload.wikimedia.org/wikipedia/commons/b/b7/Dalma_beach_2.png",
    "sir-bani-yas-island": "https://upload.wikimedia.org/wikipedia/commons/e/ed/Wildlife_sir_bani_has.jpg",
    "dates": "https://upload.wikimedia.org/wikipedia/commons/8/8a/Bowl_of_Dates.jpg",
    "palm-basket": "https://upload.wikimedia.org/wikipedia/commons/0/0b/Weaving_with_palm_leaves.jpg",
    "ceramics": "https://upload.wikimedia.org/wikipedia/commons/9/9a/Still_life_with_ceramic_cups.jpg",
}

def _rowval(row, key, default=None):
    try: return row[key] if key in row.keys() else default
    except (AttributeError, KeyError, TypeError):
        try: return row.get(key, default)
        except AttributeError: return default

def _demo_business_photo(name):
    n = (name or "").lower()
    if "palm" in n or "heritage" in n: return PHOTO["palm-basket"]
    if "oasis" in n or "pantry" in n: return PHOTO["dates"]
    if "sands" in n or "clay" in n: return PHOTO["ceramics"]
    return None

def bphoto(b): return _up_url("b", b["id"]) or (_demo_business_photo(b["name"]) if _rowval(b, "is_demo", 0) else None) or _static_img("b", b["name"])
def ephoto(e): return _up_url("e", e["id"])
def sphoto(s): return _up_url("s", s["id"]) or (_demo_business_photo(_rowval(s, "bname")) if _rowval(s, "is_demo", 0) else None)
def uphoto(u): return _up_url("u", u["id"])
def pphoto(p):
    own = _up_url("p", p["id"])
    if own: return own
    n = (p["name"] or "").lower()
    # Generic stock/Commons imagery is used only for records explicitly flagged as demo.
    if _rowval(p, "is_demo", 0):
        if any(k in n for k in ("date", "syrup", "sweet", "harvest")): return PHOTO["dates"]
        if any(k in n for k in ("basket", "woven", "palm")): return PHOTO["palm-basket"]
        if any(k in n for k in ("ceramic", "clay", "pottery", "bowl", "vase")): return PHOTO["ceramics"]
    return _static_img("p", p["name"])
def dphoto(d): return _up_url("d", d["id"]) or PHOTO.get(slug(d["name"])) or _static_img("d", d["name"])


@app.route("/media/<kind>/<int:oid>.webp")
def media(kind, oid):
    if kind not in ("b", "p", "d", "e", "s", "u"): abort(404)
    return send_from_directory(os.path.join(UP, kind), f"{oid}.webp", max_age=86400, mimetype="image/webp")


def purge_files_for_business(bid):
    for r in q("SELECT id FROM products WHERE business_id=?", (bid,)): rm_img("p", r["id"])
    for r in q("SELECT id FROM stories WHERE business_id=?", (bid,)): rm_img("s", r["id"])
    for r in q("SELECT id FROM updates WHERE business_id=?", (bid,)): rm_img("u", r["id"])
    rm_img("b", bid)


def purge_demo():
    """Remove only records flagged as demonstration data. Verified records are never touched."""
    for r in q("SELECT id FROM businesses WHERE is_demo=1"): purge_files_for_business(r["id"])
    for r in q("SELECT id FROM events WHERE is_demo=1"): rm_img("e", r["id"])
    for r in q("SELECT id FROM destinations WHERE is_demo=1"): rm_img("d", r["id"])
    demo_users = [r["id"] for r in q("SELECT id FROM users WHERE email LIKE '%@demo.local'")]
    db().execute("DELETE FROM businesses WHERE is_demo=1"); db().execute("DELETE FROM events WHERE is_demo=1"); db().execute("DELETE FROM destinations WHERE is_demo=1")
    for uid in demo_users: db().execute("DELETE FROM follows WHERE user_id=?", (uid,))
    db().execute("DELETE FROM users WHERE email LIKE '%@demo.local'"); db().commit()


CREDITS = [
    ("Homepage hero: Liwa dunes (illustrative regional image)", "Liwa Desert Safari Abu Dhabi", "https://unsplash.com/photos/uWuzDwbtVnc", "Unsplash License"),
    ("Liwa destination photograph", "JSPhotography2016", "https://commons.wikimedia.org/wiki/File:Liwa_Desert_Dune.jpg", "CC BY-SA 4.0; cropped for display"),
    ("Al Mirfa beach photograph", "Rizwan Ullah Wazir", "https://commons.wikimedia.org/wiki/File:Al_Marfa_Beach_Adnoc_pump_1_-_panoramio.jpg", "CC BY 3.0; cropped for display"),
    ("Dalma Island north-eastern beach photograph", "Salehdk999", "https://commons.wikimedia.org/wiki/File:Dalma_beach_2.png", "CC BY-SA 4.0; cropped for display"),
    ("Sir Bani Yas wildlife photograph", "GopikaSarath", "https://commons.wikimedia.org/wiki/File:Wildlife_sir_bani_has.jpg", "CC BY-SA 4.0; cropped for display"),
    ("Dates photograph used on simulated date products and demo business cards", "Lebron jay", "https://commons.wikimedia.org/wiki/File:Bowl_of_Dates.jpg", "CC BY-SA 4.0; illustrative image, not a verified product photograph"),
    ("Palm-leaf basket photograph used on simulated craft products and demo business cards", "Anittajoy", "https://commons.wikimedia.org/wiki/File:Weaving_with_palm_leaves.jpg", "CC BY-SA 4.0; illustrative craft image, not a verified Al Dhafra maker"),
    ("Ceramic still-life photograph used on simulated pottery products and demo business card", "Aleda12", "https://commons.wikimedia.org/wiki/File:Still_life_with_ceramic_cups.jpg", "CC BY-SA 4.0; illustrative image, not a verified Al Dhafra maker or product")
]

# Approximate centre points (decimal degrees) of the four headline destinations, from public geographic data.
COORDS = {"Liwa": (23.13, 53.77), "Al Mirfa": (24.10, 53.43), "Dalma Island": (24.50, 52.31), "Sir Bani Yas Island": (24.32, 52.60)}


def add_col(t, col, ddl):
    if col not in {r["name"] for r in q(f"PRAGMA table_info({t})")}: db().execute(f"ALTER TABLE {t} ADD COLUMN {col} {ddl}")


def migrate():
    """Safe, additive schema upgrades. Never drops or rewrites existing records."""
    for t, col, ddl in [("enquiries", "user_id", "INTEGER"), ("enquiries", "is_demo", "INTEGER DEFAULT 0"), ("users", "email_notify", "INTEGER DEFAULT 0"),
        ("destinations", "lat", "REAL"), ("destinations", "lng", "REAL"), ("destinations", "featured", "INTEGER DEFAULT 0"), ("destinations", "is_demo", "INTEGER DEFAULT 0"),
        ("businesses", "featured", "INTEGER DEFAULT 0"), ("products", "season", "TEXT DEFAULT ''"),
        ("events", "start_time", "TEXT"), ("events", "end_time", "TEXT"), ("events", "capacity", "INTEGER"), ("events", "organiser", "TEXT"), ("events", "is_demo", "INTEGER DEFAULT 0"),
        ("events", "featured", "INTEGER DEFAULT 0"), ("events", "lat", "REAL"), ("events", "lng", "REAL"),
        ("updates", "status", "TEXT DEFAULT 'approved'"), ("updates", "featured", "INTEGER DEFAULT 0")]: add_col(t, col, ddl)
    db().executescript("""CREATE INDEX IF NOT EXISTS ix_eu ON enquiries(user_id); CREATE INDEX IF NOT EXISTS ix_ust ON updates(status, published);
      CREATE INDEX IF NOT EXISTS ix_pav ON products(availability); CREATE INDEX IF NOT EXISTS ix_pse ON products(season); CREATE INDEX IF NOT EXISTS ix_evs ON events(status, start_date);
      CREATE INDEX IF NOT EXISTS ix_an ON analytics(business_id, kind, created); CREATE INDEX IF NOT EXISTS ix_anv ON analytics(business_id, vid);
      CREATE INDEX IF NOT EXISTS ix_nt ON notifications(user_id, is_read, created); CREATE INDEX IF NOT EXISTS ix_sv ON saves(user_id, kind);
      CREATE INDEX IF NOT EXISTS ix_st ON stories(status, featured); CREATE INDEX IF NOT EXISTS ix_rp ON reports(status, kind); CREATE INDEX IF NOT EXISTS ix_er ON event_regs(event_id, status);""")
    for old, new in LEGACY_AVAIL.items(): db().execute("UPDATE products SET availability=? WHERE availability=?", (new, old))
    if not q("SELECT 1 FROM categories", one=True):
        names = list(DEFAULT_CATS) + [r[0] for r in q("SELECT DISTINCT category FROM businesses WHERE category IS NOT NULL") if r[0] not in DEFAULT_CATS]
        for i, n in enumerate(names): db().execute("INSERT OR IGNORE INTO categories(name, sort) VALUES(?,?)", (n, i))
    if not q("SELECT 1 FROM settings WHERE k='qr_migrated'", one=True):  # carry old scan counts into the new analytics table
        db().execute("INSERT INTO analytics(business_id, kind, vid, created) SELECT business_id, 'qr', NULL, created FROM qr_scans")
        db().execute("INSERT INTO settings(k) VALUES('qr_migrated')")
    db().commit()


DEMO_BIZ = [
    ("Oasis Harvest", "Farms and Agriculture", "Liwa", "A demonstration date farm showcasing traditional date varieties, date-based products and seasonal agricultural produce.",
     [("Premium Date Selection", "Seasonal", "Winter"), ("Fresh Date Boxes", "Available", ""), ("Date Palm Seedlings", "Currently unavailable", "")],
     ("Demo post: premium date selection now in season", "Seasonal Availability", "2026-12-10 09:00"),
     ("A demonstration farm in the Liwa oasis", "How a fictional date farm might introduce itself to visitors.",
      "This is a simulated story created for the hackathon demonstration. Oasis Harvest is a fictional business and no real person is described here.\n\nA story page lets a real business explain how it started, what it grows or makes, and why its place in Al Dhafra matters.\n\nOwners write their own stories and photographs. Every story is reviewed by an administrator before it is published.")),
    ("Palm & Heritage", "Handicrafts", "Al Dhafra", "A fictional artisan studio displaying palm-leaf weaving, handmade baskets and traditional decorative crafts.",
     [("Woven Palm Basket", "Available", ""), ("Handwoven Table Mat", "Limited availability", ""), ("Traditional Palm Decoration", "Seasonal", "Autumn")],
     ("Demo post: new handwoven table mats", "New Products", "2026-12-09 10:00"),
     ("Palm-leaf weaving, shown as a demonstration", "A simulated profile of a fictional craft studio.",
      "This is a simulated story for demonstration purposes. Palm & Heritage does not exist.\n\nCrafts such as palm-leaf weaving are part of the heritage of the region. A real artisan could use this space to show the materials, tools and stages of their work.\n\nPhotographs and statements in real stories always come from the business owner.")),
    ("Desert Gold Pantry", "Food and Products", "Liwa", "A sample local-products business featuring dates, date syrup and traditional food-inspired products.",
     [("Date Syrup Bottle", "Available", ""), ("Traditional Date Sweets", "Seasonal", "Winter"), ("Date Gift Box", "Limited availability", "")],
     ("Demo post: gift boxes for the festival season", "Business Announcements", "2026-12-08 11:00"),
     ("A fictional pantry for demonstration", "What a food and gift business story could look like.",
      "This story is simulated and the business is fictional.\n\nA real pantry could explain its recipes, where its ingredients come from and how it packs gifts for festival visitors.\n\nBecause stories link back to the business profile, readers can follow the business and send an enquiry.")),
    ("Sands & Clay", "Handicrafts", "Al Mirfa", "A fictional craft business showcasing handmade pottery, ceramic d\u00e9cor and desert-inspired designs.",
     [("Handmade Ceramic Bowl", "Available", ""), ("Decorative Clay Vase", "Available", ""), ("Mini Pottery Set", "Currently unavailable", "")],
     ("Demo post: mini pottery set returning soon", "Business Announcements", "2026-12-07 12:00"), None)]
DEMO_QUESTIONS = ["Is this available this week?", "Can I collect it from your shop?", "Do you offer gift wrapping?", "What are your opening hours?", "Can you ship to Abu Dhabi?"]


def load_demo():
    """Create or top up clearly flagged demonstration records. Safe to run repeatedly; never edits verified records."""
    rnd = random.Random(2027); now = datetime.utcnow()
    owner = q("SELECT id FROM users WHERE email='owner@demo.local'", one=True)
    oid = owner["id"] if owner else x("INSERT INTO users(name,email,pw,role) VALUES('Demo Owner','owner@demo.local',?,'owner')",
                                      (hp(os.environ.get("DEMO_OWNER_PASSWORD") or secrets.token_urlsafe(32)),))
    vis = []
    for i in range(1, 13):
        e = f"visitor{i}@demo.local"; r = q("SELECT id FROM users WHERE email=?", (e,), one=True)
        vis.append(r["id"] if r else x("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'visitor')", (f"Demo Visitor {i}", e, hp(secrets.token_hex(12)))))
    ts = lambda d, h=None: (now - timedelta(days=d, hours=rnd.randint(0, 23) if h is None else h, minutes=rnd.randint(0, 59))).strftime("%Y-%m-%d %H:%M:%S")
    for k, (n, c, loc, d, prods, upd, story) in enumerate(DEMO_BIZ):
        b = q("SELECT * FROM businesses WHERE name=? AND is_demo=1", (n,), one=True)
        bid = b["id"] if b else x("INSERT INTO businesses(owner_id,name,description,category,location,status,is_demo) VALUES(?,?,?,?,?,'approved',1)", (oid if k == 0 else None, n, d, c, loc))
        if b and k == 0 and b["owner_id"] is None:
            x("UPDATE businesses SET owner_id=? WHERE id=?", (oid, bid))
        pids = []
        for pn, av, se in prods:
            p = q("SELECT id FROM products WHERE business_id=? AND name=?", (bid, pn), one=True)
            pids.append(p["id"] if p else x("INSERT INTO products(business_id,name,description,category,availability,is_seasonal,season) VALUES(?,?,?,?,?,?,?)",
                (bid, pn, "Demonstration product from a fictional business.", c, av, 1 if av == "Seasonal" else 0, se)))
        u = q("SELECT id FROM updates WHERE business_id=? AND title=?", (bid, upd[0]), one=True)
        uid = u["id"] if u else x("INSERT INTO updates(business_id,title,description,category,published,status) VALUES(?,?,?,?,?,'approved')",
            (bid, upd[0], "Demonstration post from a fictional business. Not a real announcement.", upd[1], upd[2]))
        if story and not q("SELECT 1 FROM stories WHERE business_id=? AND title=?", (bid, story[0]), one=True):
            x("INSERT INTO stories(business_id,title,summary,body,status,featured) VALUES(?,?,?,?,'approved',?)", (bid, story[0], story[1], story[2], 1 if k == 0 else 0))
        if not q("SELECT 1 FROM follows WHERE business_id=? AND user_id IN (%s)" % ",".join("?" * len(vis)), (bid, *vis), one=True):
            for v in rnd.sample(vis, rnd.randint(5, 10)): db().execute("INSERT OR IGNORE INTO follows(user_id,business_id,created) VALUES(?,?,?)", (v, bid, ts(rnd.randint(0, 88))))
        if not q("SELECT 1 FROM enquiries WHERE business_id=? AND is_demo=1", (bid,), one=True):
            for i in range(rnd.randint(3, 5)):
                db().execute("INSERT INTO enquiries(business_id,product_id,name,email,message,status,created,is_demo) VALUES(?,?,?,?,?,?,?,1)",
                    (bid, rnd.choice(pids), f"Demo Visitor {rnd.randint(1, 12)}", "demo@demo.local", rnd.choice(DEMO_QUESTIONS), rnd.choice(["New", "Responded", "Closed"]), ts(rnd.randint(0, 80))))
    for name, desc, loc, days, st, en, cap, org in [
        ("Demo: date harvest open day", "A simulated open day at a fictional date farm. Use it to try saving, registering and cancelling. It is not a real event.", "Liwa", 21, "09:00", "13:00", 25, "Oasis Harvest (demonstration business)"),
        ("Demo: pottery and palm-weaving workshop", "A simulated craft workshop. Registration is capped so you can see the full state. It is not a real event.", "Al Mirfa", 35, "16:00", "18:30", 3, "Sands & Clay (demonstration business)")]:
        if not q("SELECT 1 FROM events WHERE name=?", (name,), one=True):
            d0 = (date.today() + timedelta(days=days)).isoformat()
            x("INSERT INTO events(name,description,location,start_date,end_date,start_time,end_time,capacity,organiser,is_demo,status) VALUES(?,?,?,?,?,?,?,?,?,1,'published')", (name, desc, loc, d0, d0, st, en, cap, org))
    db().commit()


def seed():
    with app.app_context():
        db().executescript(SCHEMA); migrate()
        ae, ap = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
        if ae and ap and not q("SELECT 1 FROM users WHERE role='admin'", one=True):
            x("INSERT INTO users(name,email,pw,role) VALUES('Admin',?,?,'admin')", (ae.lower(), hp(ap)))
        done = lambda k: q("SELECT 1 FROM settings WHERE k=?", (k,), one=True)
        mark = lambda k: x("INSERT INTO settings(k) VALUES(?)", (k,))
        official_urls = {
            "Dalma Island": "https://visitabudhabi.ae/en/where-to-go/islands/dalma-island/?utm_source=chatgpt.com",
            "Liwa": "https://visitabudhabi.ae/en/things-to-do/itineraries/desert-traditions?utm_source=chatgpt.com",
            "Al Mirfa": "https://visitabudhabi.ae/en/where-to-go/marinas-waterfronts/al-mirfa?utm_source=chatgpt.com",
            "Sir Bani Yas Island": "https://visitabudhabi.ae/where-to-go/islands/sir-bani-yas-island?utm_source=chatgpt.com",
        }
        if not q("SELECT 1 FROM destinations", one=True):
            for n, d, c in [
                ("Liwa", "Explore the desert landscapes and oasis surroundings of Liwa, known for its dunes and distinctive desert environment.", DCATS[0]),
                ("Al Mirfa", "Discover Al Mirfa, a coastal destination known for its natural harbour, marine environment and water-based recreational opportunities.", DCATS[1]),
                ("Dalma Island", "Explore Dalma Island, one of the UAE's oldest inhabited islands, with a rich maritime history and cultural heritage.", DCATS[3]),
                ("Sir Bani Yas Island", "Discover Sir Bani Yas Island, known for its wildlife reserve and nature-based tourism experiences.", DCATS[2])]:
                x("INSERT INTO destinations(name,description,category,official_url) VALUES(?,?,?,?)", (n, d, c, official_urls[n]))
        for n, url in official_urls.items():
            x("UPDATE destinations SET official_url=? WHERE name=?", (url, n))
        if not done("dest_coords_v3"):
            for n, (la, lo) in COORDS.items(): db().execute("UPDATE destinations SET lat=?, lng=? WHERE name=? AND lat IS NULL", (la, lo, n))
            db().commit(); mark("dest_coords_v3")
        if not done("demo_v3"):
            if not done("demo_v2") or q("SELECT 1 FROM businesses WHERE is_demo=1", one=True): load_demo()
            mark("demo_v3")
            if not done("demo_v2"): mark("demo_v2")
        if not done("event_liwa2027"):
            x("INSERT INTO events(name,description,location,start_date,end_date,timings,official_url,source_url) VALUES(?,?,?,?,?,?,?,?)",
              ("Liwa International Festival 2027", "An annual winter festival featuring Emirati heritage, cultural experiences, motorsport competitions and family entertainment.", "Liwa Desert, Al Dhafra Region",
               "2026-12-11", "2027-01-02", "Liwa Village: Sunday to Thursday 4 PM to midnight, Friday and Saturday 4 PM to 2 AM (per the published Liwa Village schedule). Programme times vary by activity.",
               "https://liwainternationalfestival.ae", "https://www.mediaoffice.abudhabi/en/arts-culture/under-the-patronage-of-hamdan-bin-zayed-liwa-international-festival-2027-liwa-2027-to-take-place-in-al-dhafra-region/"))
            mark("event_liwa2027")


# ---------- security helpers ----------
def me():
    if "me" not in g: g.me = q("SELECT * FROM users WHERE id=?", (session.get("uid"),), one=True) if session.get("uid") else None
    return g.me


def is_saved(kind, ref):
    u = me()
    if not u: return False
    if "saved" not in g: g.saved = {(r["kind"], r["ref_id"]) for r in q("SELECT kind, ref_id FROM saves WHERE user_id=?", (u["id"],))}
    return (kind, ref) in g.saved


# ---------- analytics, notifications, email ----------
BOT = re.compile(r"bot|crawl|spider|slurp|preview|headless|curl|wget|python-requests|facebookexternalhit", re.I)


def visitor_id():
    """A random per-browser-session id, salted and hashed before it is stored. No personal data is kept."""
    if "vid" not in session: session["vid"] = secrets.token_hex(8)
    return hashlib.sha256((app.secret_key + session["vid"]).encode()).hexdigest()[:20]


def track(kind, bid, ref=None):
    """Record one analytics event. Server-side only, GET only. Skips bots, prefetches, the owner and admins,
    and ignores a repeat of the same event by the same visitor within 30 minutes, so refreshes do not inflate counts."""
    if request.method != "GET" or BOT.search(request.headers.get("User-Agent", "")) or "prefetch" in (request.headers.get("Purpose", "") + request.headers.get("Sec-Purpose", "")): return
    u = me()
    if u:
        owner = q("SELECT owner_id FROM businesses WHERE id=?", (bid,), one=True)
        if u["role"] == "admin" or (owner and owner["owner_id"] == u["id"]): return
    v = visitor_id()
    if q("SELECT 1 FROM analytics WHERE business_id=? AND kind=? AND vid=? AND COALESCE(ref_id,0)=COALESCE(?,0) AND created>=datetime('now','-30 minutes')", (bid, kind, v, ref), one=True): return
    x("INSERT INTO analytics(business_id,kind,ref_id,vid) VALUES(?,?,?,?)", (bid, kind, ref, v))


def email_enabled(): return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_FROM"))


def _send_mail(to, subject, body):
    try:
        host, port = os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")); m = EmailMessage()
        m["From"], m["To"], m["Subject"] = os.environ["SMTP_FROM"], to, subject; m.set_content(body)
        srv = smtplib.SMTP_SSL(host, port, timeout=10) if os.environ.get("SMTP_SSL") == "1" else smtplib.SMTP(host, port, timeout=10)
        if os.environ.get("SMTP_SSL") != "1" and os.environ.get("SMTP_TLS", "1") != "0": srv.starttls()
        if os.environ.get("SMTP_USER"): srv.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        srv.send_message(m); srv.quit()
    except Exception as e: print("[email] could not send:", e)


def notify(uid, kind, title, body="", url="", ukey=None):
    """Create an in-app notification (always). Also email it when the user opted in AND SMTP is configured."""
    if not uid: return False
    try: x("INSERT INTO notifications(user_id,kind,title,body,url,ukey) VALUES(?,?,?,?,?,?)", (uid, kind, title, body, url, ukey))
    except sqlite3.IntegrityError: return False
    if email_enabled():
        u = q("SELECT email, email_notify FROM users WHERE id=?", (uid,), one=True)
        if u and u["email_notify"] and not u["email"].endswith("@demo.local"):
            threading.Thread(target=_send_mail, args=(u["email"], title, f"{body}\n\n{public_base()}{url}\n\n{SITE}"), daemon=True).start()
    return True


def role(*rs):
    def d(f):
        @wraps(f)
        def w(*a, **k):
            u = me()
            if not u: return redirect(url_for("login", next=request.path))
            if rs and u["role"] not in rs: abort(403)
            return f(*a, **k)
        return w
    return d


HITS = {}
def limited(key, n=8, win=600):
    k = (key, request.remote_addr); t = time.time()
    HITS[k] = [s for s in HITS.get(k, []) if t - s < win] + [t]
    return len(HITS[k]) > n


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org https://upload.wikimedia.org; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and not secrets.compare_digest(request.form.get("_csrf", ""), session["csrf"]): abort(400)


@app.after_request
def headers(r):
    r.headers.setdefault("Content-Security-Policy", CSP)
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "DENY")
    r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if app.config["SESSION_COOKIE_SECURE"]: r.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.endpoint not in ("static", "media", "qr") and "Cache-Control" not in r.headers: r.headers["Cache-Control"] = "no-cache"
    return r


@app.context_processor
def ctx():
    u = me()
    pend = q("SELECT COUNT(*) FROM businesses WHERE status='pending'", one=True)[0] if u and u["role"] == "admin" else 0
    unread = q("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (u["id"],), one=True)[0] if u else 0
    return dict(user=u, SITE=SITE, pending_count=pend, unread=unread, email_on=email_enabled(), csrf=lambda: Markup(f'<input type="hidden" name="_csrf" value="{session["csrf"]}">'))


def need(f, *keys, mx=2000):
    for k in keys:
        if not f.get(k, "").strip(): return f"Please fill in {k.replace('_', ' ')}."
    if any(len(v) > mx for v in f.values()): return "One of the fields is too long."
    if "email" in f and not EMAIL.match(f["email"]): return "Enter a valid email address."


def form(title, fields, btn, vals=None, note=None, lede=None):
    return render_template("form.html", title=title, fields=fields, btn=btn, vals=vals or {}, note=note, lede=lede)


@app.template_filter("nice")
def nice(s):
    try:
        d = datetime.strptime((s or "")[:10], "%Y-%m-%d"); return f"{d.day} {d.strftime('%b %Y')}"
    except ValueError: return s or ""


app.template_filter("surl")(lambda u: safe_url(u) or "")
app.template_filter("tel")(lambda s: re.sub(r"[^\d+]", "", s or ""))
app.jinja_env.globals.update(ephoto=ephoto, sphoto=sphoto, uphoto=uphoto, is_saved=is_saved, has_up=lambda k, i: os.path.exists(upath(k, i)), bphoto=bphoto, pphoto=pphoto, dphoto=dphoto, avcls=lambda a: "av-" + slug(a))


# ---------- public ----------
PUB = "SELECT * FROM businesses WHERE status='approved'"


@app.route("/businesses")
def businesses():
    a, s = request.args, PUB; p = []
    if a.get("q"): s += " AND (name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 2
    if a.get("cat") in CATS: s += " AND category=?"; p.append(a["cat"])
    if a.get("loc"): s += " AND location LIKE ? ESCAPE '\\'"; p.append(like(a["loc"][:80]))
    s += " ORDER BY " + ("updated DESC" if a.get("sort") == "recent" else "name")
    return render_template("list.html", biz=q(s, p), CATS=CATS, a=a)


def take_enquiry(b, f, fixed_pid=None):
    """Validate and store an enquiry. Returns True when saved."""
    if f.get("website_hp"): return False  # honeypot
    if limited("enq"): bad("Too many enquiries. Try again in a few minutes."); return False
    err = need({k: f.get(k, "") for k in ("name", "email", "message")}, "name", "email", "message")
    if err: bad(err); return False
    pid = fixed_pid or f.get("product_id", type=int)
    if pid and not q("SELECT 1 FROM products WHERE id=? AND business_id=?", (pid, b["id"]), one=True): pid = None
    u = me()
    x("INSERT INTO enquiries(business_id,product_id,name,email,phone,message,user_id) VALUES(?,?,?,?,?,?,?)",
      (b["id"], pid, f["name"].strip()[:100], f["email"].strip().lower(), f.get("phone", "")[:30], f["message"].strip(), u["id"] if u else None))
    notify(b["owner_id"], "enquiry", f"New enquiry for {b['name']}", f["message"].strip()[:140], "/dash#enquiries")
    ok("Enquiry sent. The business will reply to your email."); return True


@app.route("/b/<int:bid>", methods=["GET", "POST"])
def biz(bid):
    b = q("SELECT * FROM businesses WHERE id=?", (bid,), one=True) or abort(404)
    u = me(); preview = bool(u and (u["role"] == "admin" or b["owner_id"] == u["id"]))
    if b["status"] != "approved" and not preview:
        if b["status"] == "pending" and request.method == "GET":
            return render_template("msg.html", t="Opening soon", m="This business has joined Al Dhafra Connect and its page is being set up. Please check back shortly.")
        abort(404)
    if request.method == "POST":
        if b["status"] != "approved": abort(404)
        take_enquiry(b, request.form)
        return redirect(url_for("biz", bid=bid) + "#enquire")
    track("view", bid)
    if request.args.get("src") == "qr": track("qr", bid)
    return render_template("biz.html", b=b, preview=preview and b["status"] != "approved",
        prods=q("SELECT p.*, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE p.business_id=? ORDER BY p.is_seasonal DESC, p.updated DESC", (bid,)),
        ups=q("SELECT * FROM updates WHERE business_id=? AND status='approved' ORDER BY published DESC", (bid,)),
        stories=q("SELECT * FROM stories WHERE business_id=? AND status='approved' ORDER BY created DESC", (bid,)),
        following=u and q("SELECT 1 FROM follows WHERE user_id=? AND business_id=?", (u["id"], bid), one=True),
        followers=q("SELECT COUNT(*) FROM follows WHERE business_id=?", (bid,), one=True)[0])


@app.post("/b/<int:bid>/follow")
@role()
def follow(bid):
    q(PUB + " AND id=?", (bid,), one=True) or abort(404); u = me()
    if q("SELECT 1 FROM follows WHERE user_id=? AND business_id=?", (u["id"], bid), one=True):
        x("DELETE FROM follows WHERE user_id=? AND business_id=?", (u["id"], bid)); ok("You unfollowed this business.")
    else:
        x("INSERT INTO follows(user_id,business_id) VALUES(?,?)", (u["id"], bid)); ok("Following. Their updates will appear on your dashboard.")
        b = q("SELECT owner_id, name FROM businesses WHERE id=?", (bid,), one=True); notify(b["owner_id"], "follower", f"New follower for {b['name']}", "A visitor followed your business.", "/dash#analytics")
    return redirect(url_for("biz", bid=bid))


@app.route("/products")
def products():
    a = request.args
    s = ("SELECT p.*, b.name bname, b.location bloc, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE b.status='approved'"); p = []
    if a.get("q"): s += " AND (p.name LIKE ? ESCAPE '\\' OR p.description LIKE ? ESCAPE '\\' OR b.name LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 3
    if a.get("cat") in CATS: s += " AND p.category=?"; p.append(a["cat"])
    if a.get("avail") in AVAIL: s += " AND p.availability=?"; p.append(a["avail"])
    if a.get("season"): s += " AND (p.is_seasonal=1 OR p.availability='Seasonal')"
    s += " ORDER BY " + {"recent": "p.updated DESC", "price": "p.price IS NULL, p.price"}.get(a.get("sort"), "p.name")
    return render_template("products.html", prods=q(s, p), CATS=CATS, AVAIL=AVAIL, a=a)


@app.route("/p/<int:pid>", methods=["GET", "POST"])
def product(pid):
    p = q("SELECT p.*, b.name bname, b.location bloc, b.is_demo, b.id bid, b.status bstatus FROM products p JOIN businesses b ON b.id=p.business_id WHERE p.id=?", (pid,), one=True) or abort(404)
    if p["bstatus"] != "approved": abort(404)
    b = q("SELECT * FROM businesses WHERE id=?", (p["bid"],), one=True)
    if request.method == "POST":
        take_enquiry(b, request.form, fixed_pid=pid); return redirect(url_for("product", pid=pid) + "#enquire")
    track("product_view", b["id"], pid)
    more = q("SELECT p.*, b.name bname, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE p.business_id=? AND p.id<>? ORDER BY p.updated DESC LIMIT 3", (b["id"], pid))
    return render_template("product.html", p=p, b=b, more=more)


@app.route("/discover")
def discover(): return render_template("dests.html", dests=q("SELECT * FROM destinations WHERE is_published=1 ORDER BY id"))


@app.route("/discover/<int:did>")
def dest(did):
    d = q("SELECT * FROM destinations WHERE id=? AND is_published=1", (did,), one=True) or abort(404)
    key = re.sub(r"\b(island|sir)\b", "", d["name"], flags=re.I).strip() or d["name"]
    return render_template("dest.html", d=d, biz=q(PUB + " AND location LIKE ? ESCAPE '\\'", (like(key),)),
                           others=q("SELECT * FROM destinations WHERE is_published=1 AND id<>? ORDER BY id", (did,)))


@app.route("/about")
def about(): return render_template("about.html")
@app.route("/privacy")
def privacy(): return render_template("privacy.html")
@app.route("/terms")
def terms(): return render_template("terms.html")
@app.route("/credits")
def credits(): return render_template("credits.html", items=CREDITS)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    f = request.form
    if request.method == "POST":
        if f.get("website_hp"): return redirect(url_for("contact"))
        if limited("contact", 4): bad("Too many messages. Try again later."); return redirect(url_for("contact"))
        err = need({k: f.get(k, "") for k in ("name", "email", "message")}, "name", "email", "message")
        if err: bad(err)
        else:
            x("INSERT INTO contact_msgs(name,email,message) VALUES(?,?,?)", (f["name"].strip()[:100], f["email"].strip().lower(), f["message"].strip()))
            ok("Message sent. We will reply to your email."); return redirect(url_for("contact"))
    u = me()
    return render_template("contact.html", vals=f if request.method == "POST" else ({"name": u["name"], "email": u["email"]} if u else {}))


# ---------- QR codes ----------
def public_base(): return (os.environ.get("SITE_URL") or request.host_url).rstrip("/")


def biz_link(bid): return f"{public_base()}/b/{bid}?src=qr"


def is_local_base():
    h = urlparse(public_base()).hostname or ""
    return h in ("localhost", "127.0.0.1", "::1") or h.startswith(("192.168.", "10.", "172.16.", "172.17.", "172.18.", "172.19.", "172.2", "172.30.", "172.31."))


@app.route("/qr/site.svg")
def qr_site():
    buf = io.BytesIO(); segno.make(public_base() + "/register-business", error="q").save(buf, kind="svg", scale=10, border=2, dark="#2b1d14", light="#ffffff")
    r = Response(buf.getvalue(), mimetype="image/svg+xml"); r.headers["Cache-Control"] = "private, max-age=300"; return r


@app.route("/qr/<int:bid>.<fmt>")
def qr(bid, fmt):
    b = q("SELECT * FROM businesses WHERE id=?", (bid,), one=True) or abort(404); u = me()
    if fmt not in ("svg", "png"): abort(404)
    if b["status"] != "approved" and not (u and (u["role"] == "admin" or b["owner_id"] == u["id"])): abort(404)
    code = segno.make(biz_link(bid), error="q", micro=False); buf = io.BytesIO()
    code.save(buf, kind=fmt, scale=10 if fmt == "svg" else 24, border=2, dark="#2b1d14", light="#ffffff")
    r = Response(buf.getvalue(), mimetype="image/svg+xml" if fmt == "svg" else "image/png")
    r.headers["Cache-Control"] = "private, max-age=300"
    if request.args.get("dl"): r.headers["Content-Disposition"] = f'attachment; filename="{slug(b["name"])}-qr.{fmt}"'
    return r


# ---------- auth ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if limited("login"): bad("Too many attempts. Wait 10 minutes."); return redirect(url_for("login"))
        u = q("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),), one=True)
        if u and cp(u["pw"], request.form.get("password", "")):
            session.clear(); session["uid"] = u["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for({"admin": "admin", "owner": "dash"}.get(u["role"], "mine")))
        bad("Email or password is incorrect.")
    return form("Log in", [("email", "Email", "email", 0), ("password", "Password", "password", 0)], "Log in",
                note=Markup('New here? <a href="/signup">Create a visitor account</a> or <a href="/register-business">register your business</a>.'))


@app.post("/logout")
def logout(): session.clear(); return redirect("/")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    f = request.form
    if request.method == "POST":
        err = need(dict(name=f.get("name", ""), email=f.get("email", ""), password=f.get("password", "")), "name", "email", "password", mx=200)
        if not err and len(f["password"]) < 8: err = "Password needs at least 8 characters."
        if not err and q("SELECT 1 FROM users WHERE email=?", (f["email"].strip().lower(),), one=True): err = "That email already has an account."
        if err: bad(err)
        else:
            session.clear(); session["uid"] = x("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'visitor')", (f["name"].strip(), f["email"].strip().lower(), hp(f["password"])))
            ok("Welcome. Follow businesses to see their updates here."); return redirect(url_for("mine"))
    return form("Create a visitor account", [("name", "Name", "text", 0), ("email", "Email", "email", 0), ("password", "Password (8+ characters)", "password", 0)], "Create account", f,
                note=Markup('Own a business? <a href="/register-business">Register it here</a> instead.'))


@app.route("/register-business", methods=["GET", "POST"])
def register():
    f = request.form; keys = ("business_name", "owner_name", "email", "phone", "category", "location", "description", "password")
    if request.method == "POST":
        if limited("reg", 5): abort(429)
        err = need({k: f.get(k, "") for k in keys}, *keys)
        site = safe_url(f.get("website", ""))
        if not err and f.get("category") not in CATS: err = "Choose a category."
        if not err and len(f["password"]) < 8: err = "Password needs at least 8 characters."
        if not err and site is None: err = "Enter a valid website address, or leave it empty."
        if not err and not f.get("terms"): err = "Accept the terms and confirm you own the images you upload."
        if not err and q("SELECT 1 FROM users WHERE email=?", (f["email"].strip().lower(),), one=True): err = "That email already has an account."
        if err: bad(err)
        else:
            em = f["email"].strip().lower()
            uid = x("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'owner')", (f["owner_name"].strip(), em, hp(f["password"])))
            x("INSERT INTO businesses(owner_id,name,description,category,location,contact_email,contact_phone,website) VALUES(?,?,?,?,?,?,?,?)",
              (uid, f["business_name"].strip(), f["description"].strip(), f["category"], f["location"].strip(), em, f["phone"].strip(), site))
            session.clear(); session["uid"] = uid
            ok("Your account is ready. Your QR code is below. Your public page opens once an admin approves it."); return redirect(url_for("dash") + "#qr")
    return form("Register your business", [("business_name", "Business name", "text", 0), ("owner_name", "Your name", "text", 0), ("email", "Email (this is your login)", "email", 0),
        ("phone", "Phone", "text", 0), ("category", "Category", "select", CATS), ("location", "Location (for example Liwa, Al Mirfa, Dalma)", "text", 0), ("description", "What does your business offer?", "textarea", 0),
        ("website", "Website or social link (optional)", "url", 0), ("password", "Password (8+ characters)", "password", 0),
        ("terms", "I accept the terms and own (or have permission for) any content I share", "check", 0)], "Create business account", f,
        lede="Create your account, get a personal QR code for your shop and start listing products. It takes about two minutes.")


# ---------- dashboards ----------
def mybiz(): return q("SELECT * FROM businesses WHERE owner_id=?", (me()["id"],), one=True) or abort(404)


def price_of(f):
    s = f.get("price", "").strip().replace(",", "")
    if not s: return None, None
    try:
        v = float(s)
        return (round(v, 2), None) if 0 <= v < 1_000_000 else (None, "Price must be between 0 and 1,000,000.")
    except ValueError: return None, "Price must be a number."


@app.route("/dash/qr")
@role("owner")
def dash_qr():
    b = mybiz()
    return render_template("qrsign.html", b=b, qr_link=biz_link(b["id"]), qr_local=is_local_base())


MSGS = {400: ("Please try again", "Your session expired or the form was incomplete. Reload the page and try once more."), 403: ("Not allowed", "Your account cannot open this page."),
        404: ("Page not found", "That page does not exist or has moved."), 405: ("Not allowed", "That action is not available here."),
        413: ("Image too large", "Uploads can be up to 6 MB. Choose a smaller image."), 429: ("Slow down", "Too many attempts. Wait a few minutes and try again."), 500: ("Something went wrong", "We hit an error on our side. Try again in a moment.")}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(413)
@app.errorhandler(429)
@app.errorhandler(500)
def err(e):
    c = getattr(e, "code", 500); t, m = MSGS.get(c, MSGS[500]); return render_template("msg.html", t=t, m=m, code=c), c


import features  # noqa: E402,F401  registers the remaining routes
seed()
if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")

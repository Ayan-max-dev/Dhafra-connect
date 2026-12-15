"""Public pages: home, map, seasonal highlights, events, community feed, stories, reports."""
import hashlib
from datetime import date, datetime, timedelta
from flask import request, redirect, url_for, abort, render_template, jsonify
from app import (app, q, x, db, ok, bad, me, role, need, limited, like, notify, track, slug, CATS, AVAIL, SEASONS, UCATS, DCATS,
                 bphoto, pphoto, dphoto, ephoto, sphoto, uphoto, safe_url, PHOTO)

TODAY = lambda: date.today().isoformat()


def current_season(d=None):
    m = (d or date.today()).month
    return "Winter" if m in (12, 1, 2) else "Spring" if m in (3, 4, 5) else "Summer" if m in (6, 7, 8, 9) else "Autumn"


def upcoming_events(limit=None, where="", args=()):
    s = "SELECT * FROM events WHERE status='published' AND (end_date IS NULL OR end_date='' OR end_date>=?) " + where + " ORDER BY start_date"
    if limit: s += f" LIMIT {int(limit)}"
    return q(s, (TODAY(), *args))


def event_counts(eid):
    r = q("SELECT SUM(status='going') g, SUM(status='interested') i FROM event_regs WHERE event_id=?", (eid,), one=True)
    return dict(going=r["g"] or 0, interested=r["i"] or 0)


# ---------- geography ----------
def area_dest(text, dests):
    """Match free text such as a business location to a destination that has coordinates."""
    t = (text or "").lower()
    for d in dests:
        toks = [w for w in d["name"].lower().split() if len(w) >= 4 and w not in ("island", "sir")]
        if d["name"].lower() in t or any(w in t for w in toks): return d
    return None


def jitter(key, span=0.03):
    h = hashlib.md5(str(key).encode()).digest()
    return ((h[0] / 255 - .5) * 2 * span, (h[1] / 255 - .5) * 2 * span)


def map_items():
    dests = q("SELECT * FROM destinations WHERE is_published=1 AND lat IS NOT NULL ORDER BY id"); out = []
    for d in dests:
        out.append(dict(id=f"d{d['id']}", type="destination", name=d["name"], desc=d["description"][:200], lat=d["lat"], lng=d["lng"], url=f"/discover/{d['id']}", img=dphoto(d),
                        cat=d["category"], demo=bool(d["is_demo"]), label="Destination. Position is the approximate centre of the area."))
    for b in q("SELECT * FROM businesses WHERE status='approved' ORDER BY id"):
        a = area_dest(b["location"], dests)
        if not a: continue
        dl, dn = jitter(f"b{b['id']}")
        out.append(dict(id=f"b{b['id']}", type="farm" if b["category"] == "Farms and Agriculture" else "business", name=b["name"], desc=b["description"][:200], lat=round(a["lat"] + dl, 4), lng=round(a["lng"] + dn, 4),
                        url=f"/b/{b['id']}", img=bphoto(b), cat=b["category"], demo=bool(b["is_demo"]),
                        label=("Demonstration business. " if b["is_demo"] else "") + f"Pin placed within the {a['name']} area. It is not the shop's address."))
    for e in upcoming_events():
        if e["lat"] is not None: la, lo, lab = e["lat"], e["lng"], "Event position entered by an administrator."
        else:
            a = area_dest(e["location"], dests)
            if not a: continue
            dl, dn = jitter(f"e{e['id']}", .02); la, lo, lab = round(a["lat"] + dl, 4), round(a["lng"] + dn, 4), f"Pin placed within the {a['name']} area. Not the exact venue."
        out.append(dict(id=f"e{e['id']}", type="event", name=e["name"], desc=e["description"][:200], lat=la, lng=lo, url=f"/events/{e['id']}", img=ephoto(e), cat="Event",
                        demo=bool(e["is_demo"]), label=("Demonstration event. " if e["is_demo"] else "") + lab))
    return out


@app.route("/map")
def map_page(): return render_template("map.html")


@app.route("/api/map")
def api_map(): return jsonify(map_items())


# ---------- home ----------
def atlas_data(dests):
    """Return real destination coordinates for the homepage Leaflet map."""
    pts = [d for d in dests if d["lat"] is not None and d["lng"] is not None]
    if len(pts) < 2: return None
    pins = []
    for d in pts:
        pins.append(dict(id=d["id"], name=d["name"], cat=d["category"], lat=d["lat"], lng=d["lng"], img=dphoto(d),
                         coord=f"{abs(d['lat']):.2f}° {'N' if d['lat'] >= 0 else 'S'}  {abs(d['lng']):.2f}° {'E' if d['lng'] >= 0 else 'W'}"))
    return dict(pins=pins)


@app.route("/")
def home():
    dests = q("SELECT * FROM destinations WHERE is_published=1 ORDER BY id")
    cs = current_season(); today = TODAY()
    seas = q("""SELECT p.*, b.name bname, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE b.status='approved' AND p.availability<>'Currently unavailable'
                AND (p.availability='Seasonal' OR p.is_seasonal=1 OR p.season=?) ORDER BY p.updated DESC LIMIT 10""", (cs,))
    if len(seas) < 4: seas = q("SELECT p.*, b.name bname, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE b.status='approved' AND p.availability<>'Currently unavailable' ORDER BY p.updated DESC LIMIT 10")
    return render_template("home.html", has_hero=True, dests=dests[:4], atlas=atlas_data(dests), season=cs, seas=seas,
        biz=q("SELECT * FROM businesses WHERE status='approved' ORDER BY featured DESC, updated DESC LIMIT 4"), events=upcoming_events(3),
        stories=q("SELECT s.*, b.name bname, b.is_demo FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status='approved' AND b.status='approved' ORDER BY s.featured DESC, s.created DESC LIMIT 2"), photo_assets=PHOTO,
        ups=q("SELECT u.*, b.name bname, b.is_demo FROM updates u JOIN businesses b ON b.id=u.business_id WHERE b.status='approved' AND u.status='approved' ORDER BY u.published DESC LIMIT 3"))


# ---------- seasonal discovery ----------
@app.route("/seasonal")
def seasonal():
    a = request.args; cs = current_season()
    base = "SELECT p.*, b.name bname, b.location bloc, b.category bcat, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE b.status='approved'"
    s, p = base, []
    if a.get("q"): s += " AND (p.name LIKE ? ESCAPE '\\' OR p.description LIKE ? ESCAPE '\\' OR b.name LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 3
    if a.get("cat") in CATS: s += " AND p.category=?"; p.append(a["cat"])
    if a.get("avail") in AVAIL: s += " AND p.availability=?"; p.append(a["avail"])
    if a.get("season") in SEASONS: s += " AND p.season=?"; p.append(a["season"])
    if a.get("loc"): s += " AND b.location LIKE ? ESCAPE '\\'"; p.append(like(a["loc"][:60]))
    if a.get("btype") in CATS: s += " AND b.category=?"; p.append(a["btype"])
    filtered = any(a.get(k) for k in ("q", "cat", "avail", "season", "loc", "btype"))
    ctx = dict(a=a, cs=cs, CATS=CATS, AVAIL=AVAIL, SEASONS=SEASONS, filtered=filtered, locs=[r[0] for r in q("SELECT DISTINCT location FROM businesses WHERE status='approved' AND location<>'' ORDER BY location")])
    if filtered:
        return render_template("seasonal.html", results=q(s + " ORDER BY p.updated DESC", p), **ctx)
    live = " AND p.availability<>'Currently unavailable'"
    return render_template("seasonal.html", results=None, **ctx,
        inseason=q(base + live + " AND (p.availability='Seasonal' OR p.is_seasonal=1 OR p.season=?) ORDER BY p.updated DESC LIMIT 8", (cs,)),
        fresh=q(base + " AND p.availability IN ('Available','Limited availability') AND p.updated>=datetime('now','-21 days') ORDER BY p.updated DESC LIMIT 8"),
        notes=q("SELECT u.*, b.name bname, b.is_demo FROM updates u JOIN businesses b ON b.id=u.business_id WHERE b.status='approved' AND u.status='approved' AND u.category IN ('Seasonal Availability','New Products','Special Offers') ORDER BY u.published DESC LIMIT 4"),
        acts=q("SELECT u.*, b.name bname, b.is_demo FROM updates u JOIN businesses b ON b.id=u.business_id WHERE b.status='approved' AND u.status='approved' AND u.category='Upcoming Activities' ORDER BY u.published DESC LIMIT 4"),
        events=upcoming_events(3), feat=q("SELECT * FROM businesses WHERE status='approved' ORDER BY featured DESC, updated DESC LIMIT 4"))


# ---------- events ----------
@app.route("/events")
def events():
    a = request.args; when = a.get("when", "upcoming"); today = TODAY()
    s, p = "SELECT * FROM events WHERE status='published'", []
    if when != "all": s += " AND (end_date IS NULL OR end_date='' OR end_date>=?)"; p.append(today)
    if a.get("q"): s += " AND (name LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 2
    ev = q(s + " ORDER BY start_date", p)
    return render_template("events.html", ev=ev, today=today, a=a, when=when, counts={e["id"]: event_counts(e["id"]) for e in ev})


@app.route("/events/<int:eid>")
def event(eid):
    e = q("SELECT * FROM events WHERE id=? AND status='published'", (eid,), one=True) or abort(404); u = me()
    reg = q("SELECT * FROM event_regs WHERE event_id=? AND user_id=?", (eid, u["id"]), one=True) if u else None
    c = event_counts(eid); full = bool(e["capacity"]) and c["going"] >= e["capacity"]
    return render_template("event.html", e=e, reg=reg, c=c, full=full, left=(e["capacity"] - c["going"]) if e["capacity"] else None,
                           ended=bool(e["end_date"]) and e["end_date"] < TODAY())


@app.post("/events/<int:eid>/rsvp")
def rsvp(eid):
    e = q("SELECT * FROM events WHERE id=? AND status='published'", (eid,), one=True) or abort(404); u = me()
    if not u: bad("Log in to register for events."); return redirect(url_for("login", next=f"/events/{eid}"))
    do = request.form.get("do")
    if e["end_date"] and e["end_date"] < TODAY(): bad("This event has ended."); return redirect(url_for("event", eid=eid))
    try: db().execute("BEGIN IMMEDIATE")
    except Exception: pass
    cur = q("SELECT * FROM event_regs WHERE event_id=? AND user_id=?", (eid, u["id"]), one=True)
    going = event_counts(eid)["going"]
    if do == "cancel":
        if cur: db().execute("DELETE FROM event_regs WHERE id=?", (cur["id"],)); db().commit(); ok("Your registration was cancelled.")
        else: db().commit(); bad("You are not registered for this event.")
    elif do in ("going", "interested"):
        if cur and cur["status"] == do: db().commit(); bad("You are already registered as " + ("going." if do == "going" else "interested."))
        elif do == "going" and e["capacity"] and going >= e["capacity"] and not (cur and cur["status"] == "going"): db().commit(); bad("Registration is full for this event. You can still register interest.")
        else:
            if cur: db().execute("UPDATE event_regs SET status=?, created=CURRENT_TIMESTAMP WHERE id=?", (do, cur["id"]))
            else: db().execute("INSERT INTO event_regs(event_id,user_id,status) VALUES(?,?,?)", (eid, u["id"], do))
            db().commit(); ok("You are registered as going." if do == "going" else "Interest saved.")
            notify(u["id"], "event", ("Registration confirmed: " if do == "going" else "Interest saved: ") + e["name"], f"{e['start_date']} {e['start_time'] or ''}".strip(), f"/events/{eid}")
    else: db().commit(); abort(400)
    return redirect(url_for("event", eid=eid))


# ---------- community feed ----------
def feed_query(a, user):
    s = ("SELECT u.*, b.name bname, b.id bid, b.is_demo FROM updates u JOIN businesses b ON b.id=u.business_id WHERE b.status='approved' AND u.status='approved'"); p = []
    if a.get("q"): s += " AND (u.title LIKE ? ESCAPE '\\' OR u.description LIKE ? ESCAPE '\\' OR b.name LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 3
    if a.get("cat") in UCATS: s += " AND u.category=?"; p.append(a["cat"])
    if a.get("mine") and user: s += " AND u.business_id IN (SELECT business_id FROM follows WHERE user_id=?)"; p.append(user["id"])
    return s, p


@app.route("/updates")
def updates():
    a = request.args; u = me(); s, p = feed_query(a, u); filtered = any(a.get(k) for k in ("q", "cat", "mine"))
    feed = q(s + " ORDER BY u.featured DESC, u.published DESC LIMIT 60", p)
    return render_template("updates.html", a=a, UCATS=UCATS, filtered=filtered, feed=feed, featured=[f for f in feed if f["featured"]][:2] if not filtered else [],
        events=upcoming_events(3), feat=q("SELECT * FROM businesses WHERE status='approved' ORDER BY featured DESC, updated DESC LIMIT 4"))


@app.route("/updates/<int:uid>")
def update_page(uid):
    r = q("SELECT u.*, b.name bname, b.id bid, b.is_demo, b.status bstatus, b.owner_id FROM updates u JOIN businesses b ON b.id=u.business_id WHERE u.id=?", (uid,), one=True) or abort(404)
    u = me(); mine = bool(u and (u["role"] == "admin" or r["owner_id"] == u["id"]))
    if (r["status"] != "approved" or r["bstatus"] != "approved") and not mine: abort(404)
    if r["status"] == "approved": track("update_view", r["bid"], uid)
    return render_template("update.html", r=r, mine=mine)


# ---------- stories ----------
@app.route("/stories")
def stories():
    return render_template("stories.html", items=q("SELECT s.*, b.name bname, b.location bloc, b.is_demo FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status='approved' AND b.status='approved' ORDER BY s.featured DESC, s.created DESC"))


@app.route("/stories/<int:sid>")
def story(sid):
    s = q("SELECT s.*, b.name bname, b.location bloc, b.is_demo, b.id bid, b.status bstatus, b.owner_id FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.id=?", (sid,), one=True) or abort(404)
    u = me(); mine = bool(u and (u["role"] == "admin" or s["owner_id"] == u["id"]))
    if (s["status"] != "approved" or s["bstatus"] != "approved") and not mine: abort(404)
    others = q("SELECT s.*, b.name bname FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status='approved' AND b.status='approved' AND s.id<>? ORDER BY s.created DESC LIMIT 2", (sid,))
    return render_template("story.html", s=s, mine=mine, others=others, cover=sphoto(s) or bphoto({"id": s["bid"], "name": s["bname"], "is_demo": s["is_demo"]}), paras=[p.strip() for p in (s["body"] or "").split("\n\n") if p.strip()])


# ---------- reports ----------
REASONS = ["Inaccurate or misleading", "Inappropriate content", "Spam", "Not a real business", "Other"]


def report_target(kind, ref):
    t = {"business": ("SELECT name t FROM businesses WHERE id=? AND status='approved'", "/b/%d"), "update": ("SELECT title t FROM updates WHERE id=? AND status='approved'", "/updates/%d"),
         "story": ("SELECT title t FROM stories WHERE id=? AND status='approved'", "/stories/%d"), "product": ("SELECT name t FROM products WHERE id=?", "/p/%d")}.get(kind)
    if not t: return None
    r = q(t[0], (ref,), one=True)
    return (r["t"], t[1] % ref) if r else None


@app.route("/report", methods=["GET", "POST"])
def report():
    f = request.values; kind = f.get("kind", ""); ref = f.get("ref", type=int) or 0; tgt = report_target(kind, ref) or abort(404)
    if request.method == "POST":
        if limited("report", 5): bad("Too many reports. Try again later."); return redirect(tgt[1])
        if f.get("reason") not in REASONS: bad("Choose a reason."); return redirect(url_for("report", kind=kind, ref=ref))
        u = me(); x("INSERT INTO reports(reporter_id,kind,ref_id,reason,detail) VALUES(?,?,?,?,?)", (u["id"] if u else None, kind, ref, f["reason"], f.get("detail", "")[:600]))
        ok("Thank you. An administrator will review your report."); return redirect(tgt[1])
    return render_template("report.html", kind=kind, ref=ref, title=tgt[0], back=tgt[1], REASONS=REASONS)


@app.template_filter("dday")
def dday(s):
    try: return str(int((s or "")[8:10]))
    except ValueError: return ""


@app.template_filter("dmon")
def dmon(s):
    try: return datetime.strptime((s or "")[:10], "%Y-%m-%d").strftime("%b")
    except ValueError: return ""


@app.template_filter("paras")
def paras(s): return [p.strip() for p in (s or "").split("\n\n") if p.strip()]


@app.template_filter("hm")
def hm(s): return s or ""

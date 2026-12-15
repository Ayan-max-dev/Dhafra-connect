"""Visitor features: saved places, trip planner, the 'My Al Dhafra' dashboard and notifications."""
from datetime import date, timedelta
from flask import request, redirect, url_for, abort, render_template, jsonify
from app import app, q, x, db, ok, bad, me, role, need, notify, bphoto, pphoto, dphoto, ephoto
from feat_public import map_items, TODAY


def safe_next(n, default="/"):
    return n if n and n.startswith("/") and not n.startswith("//") and "\\" not in n else default


def resolve(kind, ref):
    """Turn a (kind, id) pair into a display dict, or None when the target is gone or not public."""
    if kind == "destination":
        d = q("SELECT * FROM destinations WHERE id=? AND is_published=1", (ref,), one=True)
        return d and dict(kind=kind, ref=ref, title=d["name"], text=d["description"][:150], url=f"/discover/{ref}", img=dphoto(d), place="Al Dhafra", meta=d["category"], demo=bool(d["is_demo"]))
    if kind == "business":
        b = q("SELECT * FROM businesses WHERE id=? AND status='approved'", (ref,), one=True)
        return b and dict(kind=kind, ref=ref, title=b["name"], text=b["description"][:150], url=f"/b/{ref}", img=bphoto(b), place=b["location"], meta=b["category"], demo=bool(b["is_demo"]))
    if kind == "event":
        e = q("SELECT * FROM events WHERE id=? AND status='published'", (ref,), one=True)
        return e and dict(kind=kind, ref=ref, title=e["name"], text=e["description"][:150], url=f"/events/{ref}", img=ephoto(e), place=e["location"], meta=e["start_date"], demo=bool(e["is_demo"]))
    if kind == "product":
        p = q("SELECT p.*, b.name bname, b.is_demo FROM products p JOIN businesses b ON b.id=p.business_id WHERE p.id=? AND b.status='approved'", (ref,), one=True)
        return p and dict(kind=kind, ref=ref, title=p["name"], text=p["description"][:150], url=f"/p/{ref}", img=pphoto(p), place=p["bname"], meta=p["availability"], demo=bool(p["is_demo"]))


# ---------- saving ----------
@app.post("/save")
def save():
    f = request.form; kind = f.get("kind"); ref = f.get("ref", type=int); nxt = safe_next(f.get("next"))
    if kind not in ("destination", "business", "event", "product") or not ref: abort(400)
    u = me()
    if not u: bad("Log in or create an account to save places."); return redirect(url_for("login", next=nxt))
    cur = q("SELECT 1 FROM saves WHERE user_id=? AND kind=? AND ref_id=?", (u["id"], kind, ref), one=True)
    if cur: x("DELETE FROM saves WHERE user_id=? AND kind=? AND ref_id=?", (u["id"], kind, ref)); ok("Removed from your saved places.")
    elif not resolve(kind, ref): abort(404)
    else: x("INSERT OR IGNORE INTO saves(user_id,kind,ref_id) VALUES(?,?,?)", (u["id"], kind, ref)); ok("Saved to My Al Dhafra.")
    return redirect(nxt)


# ---------- trips ----------
def my_trip(tid): return q("SELECT * FROM trips WHERE id=? AND user_id=?", (tid, me()["id"]), one=True) or abort(404)


def trip_items(tid):
    out = []
    for r in q("SELECT * FROM trip_items WHERE trip_id=? ORDER BY position, id", (tid,)):
        d = resolve(r["kind"], r["ref_id"])
        out.append(dict(d or dict(kind=r["kind"], ref=r["ref_id"], title="No longer available", text="", url="", img=None, place="", meta="", demo=False), item=r["id"], gone=d is None))
    return out


@app.post("/trips/new")
@role()
def trip_new():
    name = request.form.get("name", "").strip()[:80]
    if not name: bad("Give your trip a name."); return redirect(url_for("mine", tab="trips"))
    if q("SELECT COUNT(*) FROM trips WHERE user_id=?", (me()["id"],), one=True)[0] >= 20: bad("You can keep up to 20 trips."); return redirect(url_for("mine", tab="trips"))
    tid = x("INSERT INTO trips(user_id,name) VALUES(?,?)", (me()["id"], name)); ok("Trip created. Add places to it."); return redirect(url_for("trip", tid=tid))


@app.route("/trips/<int:tid>")
@role()
def trip(tid):
    t = my_trip(tid); items = trip_items(tid); inn = {(i["kind"], i["ref"]) for i in items}
    saved = [r for r in (resolve(s["kind"], s["ref_id"]) for s in q("SELECT * FROM saves WHERE user_id=? AND kind IN ('destination','business','event') ORDER BY created DESC", (me()["id"],))) if r and (r["kind"], r["ref"]) not in inn]
    return render_template("trip.html", t=t, items=items, saved=saved)


@app.get("/api/trip/<int:tid>")
@role()
def api_trip(tid):
    my_trip(tid); idx = {i["id"]: i for i in map_items()}; out = []; n = 0
    for it in trip_items(tid):
        m = idx.get({"destination": "d", "business": "b", "event": "e"}[it["kind"]] + str(it["ref"]))
        if m: n += 1; out.append(dict(m, n=n, type=m["type"]))
    return jsonify(out)


@app.post("/trips/<int:tid>/<act>")
@role()
def trip_act(tid, act):
    t = my_trip(tid); f = request.form
    if act == "add":
        kind, ref = f.get("kind"), f.get("ref", type=int)
        if kind not in ("destination", "business", "event") or not ref or not resolve(kind, ref): abort(400)
        pos = (q("SELECT MAX(position) FROM trip_items WHERE trip_id=?", (tid,), one=True)[0] or 0) + 1
        c = db().execute("INSERT OR IGNORE INTO trip_items(trip_id,kind,ref_id,position) VALUES(?,?,?,?)", (tid, kind, ref, pos)); db().commit()
        ok("Added to your trip.") if c.rowcount else bad("That place is already in this trip.")
        return redirect(url_for("trip", tid=tid) if f.get("back") != "me" else url_for("mine", tab="saved"))
    if act == "remove": x("DELETE FROM trip_items WHERE id=? AND trip_id=?", (f.get("item", type=int), tid)); ok("Removed from the trip.")
    elif act == "move":
        ids = [r["id"] for r in q("SELECT id FROM trip_items WHERE trip_id=? ORDER BY position, id", (tid,))]; it = f.get("item", type=int)
        if it in ids:
            i = ids.index(it); j = i - 1 if f.get("dir") == "up" else i + 1
            if 0 <= j < len(ids): ids[i], ids[j] = ids[j], ids[i]
            for pos, iid in enumerate(ids): db().execute("UPDATE trip_items SET position=? WHERE id=?", (pos, iid))
            db().commit()
    elif act == "rename":
        name = f.get("name", "").strip()[:80]
        if name: x("UPDATE trips SET name=? WHERE id=?", (name, tid)); ok("Trip renamed.")
    elif act == "delete": x("DELETE FROM trips WHERE id=?", (tid,)); ok("Trip deleted."); return redirect(url_for("mine", tab="trips"))
    else: abort(404)
    return redirect(url_for("trip", tid=tid))


# ---------- notifications ----------
def ensure_reminders(uid):
    """Create 'starting soon' reminders for saved or registered events in the next three days. One per event."""
    today, soon = TODAY(), (date.today() + timedelta(days=3)).isoformat()
    for e in q("""SELECT DISTINCT e.* FROM events e WHERE e.status='published' AND e.start_date BETWEEN ? AND ? AND
                  (e.id IN (SELECT ref_id FROM saves WHERE user_id=? AND kind='event') OR e.id IN (SELECT event_id FROM event_regs WHERE user_id=?))""", (today, soon, uid, uid)):
        notify(uid, "reminder", f"Starting soon: {e['name']}", f"{e['start_date']} {e['start_time'] or ''}".strip() + (f", {e['location']}" if e["location"] else ""), f"/events/{e['id']}", ukey=f"rem{e['id']}:{e['start_date']}")


@app.get("/notifications")
@role()
def notifications(): return redirect(url_for("mine", tab="notifications"))


@app.get("/notifications/<int:nid>/go")
@role()
def notif_go(nid):
    n = q("SELECT * FROM notifications WHERE id=? AND user_id=?", (nid, me()["id"]), one=True) or abort(404)
    x("UPDATE notifications SET is_read=1 WHERE id=?", (nid,)); return redirect(safe_next(n["url"]))


@app.post("/notifications/<act>")
@role()
def notif_act(act):
    uid = me()["id"]; f = request.form
    if act == "read":
        if f.get("id", type=int): x("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (f.get("id", type=int), uid))
        else: x("UPDATE notifications SET is_read=1 WHERE user_id=?", (uid,)); ok("All notifications marked as read.")
    elif act == "clear": x("DELETE FROM notifications WHERE user_id=? AND is_read=1", (uid,)); ok("Cleared the notifications you had read.")
    elif act == "email":
        from app import email_enabled
        if not email_enabled(): bad("Email is not configured on this server, so only in-app notifications are available.")
        else: on = 1 if f.get("on") else 0; x("UPDATE users SET email_notify=? WHERE id=?", (on, uid)); ok("Email notifications turned " + ("on." if on else "off."))
    else: abort(404)
    return redirect(url_for("mine", tab="notifications"))


# ---------- My Al Dhafra ----------
@app.route("/me")
@role()
def mine():
    u = me()
    if u["role"] == "owner": return redirect(url_for("dash"))
    if u["role"] == "admin": return redirect(url_for("admin"))
    ensure_reminders(u["id"]); uid = u["id"]
    saved = [r for r in (resolve(s["kind"], s["ref_id"]) for s in q("SELECT * FROM saves WHERE user_id=? ORDER BY created DESC", (uid,))) if r]
    trips = q("SELECT t.*, (SELECT COUNT(*) FROM trip_items WHERE trip_id=t.id) n FROM trips t WHERE t.user_id=? ORDER BY t.created DESC", (uid,))
    regs = q("SELECT r.status rstatus, e.* FROM event_regs r JOIN events e ON e.id=r.event_id WHERE r.user_id=? AND e.status='published' ORDER BY e.start_date", (uid,))
    fol = q("SELECT b.* FROM follows f JOIN businesses b ON b.id=f.business_id WHERE f.user_id=? AND b.status='approved' ORDER BY f.created DESC", (uid,))
    return render_template("me.html", tab=request.args.get("tab", "overview"), saved=saved, trips=trips, regs=regs, fol=fol, today=TODAY(),
        saved_events=[s for s in saved if s["kind"] == "event"],
        feed=q("SELECT u.*, b.name bname, b.id bid FROM updates u JOIN follows f ON f.business_id=u.business_id JOIN businesses b ON b.id=u.business_id WHERE f.user_id=? AND b.status='approved' AND u.status='approved' ORDER BY u.published DESC LIMIT 15", (uid,)),
        newprods=q("SELECT p.*, b.name bname FROM products p JOIN follows f ON f.business_id=p.business_id JOIN businesses b ON b.id=p.business_id WHERE f.user_id=? AND b.status='approved' AND p.updated>=datetime('now','-30 days') AND p.availability<>'Currently unavailable' ORDER BY p.updated DESC LIMIT 8", (uid,)),
        enq=q("SELECT e.id, e.status, e.created, e.message, b.name bname, b.id bid, p.name pname FROM enquiries e JOIN businesses b ON b.id=e.business_id LEFT JOIN products p ON p.id=e.product_id WHERE e.user_id=? ORDER BY e.created DESC", (uid,)),
        notes=q("SELECT * FROM notifications WHERE user_id=? ORDER BY created DESC, id DESC LIMIT 60", (uid,)))

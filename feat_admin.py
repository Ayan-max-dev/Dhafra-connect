"""Administration: overview, moderation queue, events and registrations, destinations, categories, demo data, inbox."""
import re, io, csv, time
from flask import request, redirect, url_for, abort, render_template, Response
from app import (app, q, x, db, ok, bad, me, role, need, notify, like, slug, safe_url, valid_date, save_image, rm_img, purge_demo, load_demo,
                 purge_files_for_business, email_enabled, CATS, DCATS, UCATS)
from feat_public import REASONS, report_target

TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
back = lambda default: redirect(request.referrer if (request.referrer or "").startswith(request.host_url) else url_for(default))


@app.route("/admin", methods=["GET", "POST"])
@role("admin")
def admin():
    f = request.form
    if request.method == "POST":
        a, bid = f.get("act"), f.get("bid", type=int); b = q("SELECT * FROM businesses WHERE id=?", (bid,), one=True)
        if not b: abort(404)
        if a in ("approved", "rejected", "suspended", "pending"):
            x("UPDATE businesses SET status=? WHERE id=?", (a, bid)); ok(f"Business marked {a}.")
            if a in ("approved", "rejected") and b["status"] != a:
                notify(b["owner_id"], "business", f"{b['name']} was {a}", "Your public page and QR code are now live." if a == "approved" else "Contact us if you would like to know why.", "/dash")
        elif a == "delbiz": purge_files_for_business(bid); x("DELETE FROM businesses WHERE id=?", (bid,)); ok("Business removed.")
        elif a == "toggle_demo": x("UPDATE businesses SET is_demo=1-is_demo WHERE id=?", (bid,)); ok("Marked as " + ("demonstration data." if not b["is_demo"] else "a verified record."))
        elif a == "feature": x("UPDATE businesses SET featured=1-featured WHERE id=?", (bid,)); ok("Featured status changed.")
        elif a == "setcat" and f.get("category") in CATS: x("UPDATE businesses SET category=? WHERE id=?", (f["category"], bid)); ok("Category changed.")
        return back("admin")
    a = request.args
    s = "SELECT b.*, (SELECT COUNT(*) FROM products WHERE business_id=b.id) np, (SELECT COUNT(*) FROM analytics WHERE business_id=b.id AND kind='qr') scans FROM businesses b WHERE 1=1"; p = []
    if a.get("q"): s += " AND (name LIKE ? ESCAPE '\\' OR contact_email LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')"; p += [like(a["q"][:80])] * 3
    if a.get("status") in ("pending", "approved", "rejected", "suspended"): s += " AND status=?"; p.append(a["status"])
    if a.get("kind") == "demo": s += " AND is_demo=1"
    elif a.get("kind") == "real": s += " AND is_demo=0"
    s += " ORDER BY status='pending' DESC, created DESC"
    c = lambda sql, *args: q(sql, args, one=True)[0]
    st = dict(users=c("SELECT COUNT(*) FROM users WHERE role<>'admin' AND email NOT LIKE '%@demo.local'"), approved=c("SELECT COUNT(*) FROM businesses WHERE status='approved'"), pending=c("SELECT COUNT(*) FROM businesses WHERE status='pending'"),
              dests=c("SELECT COUNT(*) FROM destinations WHERE is_published=1"), events=c("SELECT COUNT(*) FROM events WHERE status='published'"), products=c("SELECT COUNT(*) FROM products"),
              enquiries=c("SELECT COUNT(*) FROM enquiries"), followers=c("SELECT COUNT(*) FROM follows"), regs=c("SELECT COUNT(*) FROM event_regs"),
              views7=c("SELECT COUNT(*) FROM analytics WHERE kind='view' AND is_sim=0 AND created>=datetime('now','-7 days')"), views7sim=c("SELECT COUNT(*) FROM analytics WHERE kind='view' AND is_sim=1 AND created>=datetime('now','-7 days')"),
              demo=c("SELECT COUNT(*) FROM businesses WHERE is_demo=1"), real=c("SELECT COUNT(*) FROM businesses WHERE is_demo=0"),
              queue=c("SELECT COUNT(*) FROM updates WHERE status='pending'") + c("SELECT COUNT(*) FROM stories WHERE status='pending'") + c("SELECT COUNT(*) FROM reports WHERE status='open'"))
    return render_template("admin.html", tab="biz", st=st, biz=q(s, p), a=a, CATS=CATS, email_on=email_enabled())


# ---------- moderation ----------
@app.route("/admin/moderation", methods=["GET", "POST"])
@role("admin")
def admin_mod():
    f = request.form
    if request.method == "POST":
        a, i = f.get("act"), f.get("id", type=int)
        if a in ("upd_approve", "upd_reject", "upd_remove", "upd_feature"):
            u = q("SELECT u.*, b.name bname, b.owner_id FROM updates u JOIN businesses b ON b.id=u.business_id WHERE u.id=?", (i,), one=True) or abort(404)
            if a == "upd_approve":
                x("UPDATE updates SET status='approved', published=CURRENT_TIMESTAMP WHERE id=?", (i,)); ok("Update approved and published.")
                notify(u["owner_id"], "update", "Your update was approved", u["title"], f"/updates/{i}")
                for fl in q("SELECT user_id FROM follows WHERE business_id=?", (u["business_id"],)): notify(fl["user_id"], "update", f"New from {u['bname']}", u["title"], f"/updates/{i}", ukey=f"upd{i}")
            elif a == "upd_reject": x("UPDATE updates SET status='rejected' WHERE id=?", (i,)); ok("Update rejected."); notify(u["owner_id"], "update", "Your update was not approved", u["title"], "/dash#updates")
            elif a == "upd_feature": x("UPDATE updates SET featured=1-featured WHERE id=?", (i,)); ok("Featured status changed.")
            else: x("DELETE FROM updates WHERE id=?", (i,)); rm_img("u", i); ok("Update removed.")
        elif a in ("sto_approve", "sto_reject", "sto_remove", "sto_feature"):
            s = q("SELECT s.*, b.name bname, b.owner_id FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.id=?", (i,), one=True) or abort(404)
            if a == "sto_approve": x("UPDATE stories SET status='approved' WHERE id=?", (i,)); ok("Story approved."); notify(s["owner_id"], "story", "Your story was approved", s["title"], f"/stories/{i}")
            elif a == "sto_reject": x("UPDATE stories SET status='rejected' WHERE id=?", (i,)); ok("Story rejected."); notify(s["owner_id"], "story", "Your story was not approved", s["title"], "/dash#stories")
            elif a == "sto_feature": x("UPDATE stories SET featured=1-featured WHERE id=?", (i,)); ok("Featured status changed.")
            else: x("DELETE FROM stories WHERE id=?", (i,)); rm_img("s", i); ok("Story removed.")
        elif a in ("rep_resolve", "rep_dismiss"): x("UPDATE reports SET status=? WHERE id=?", ("resolved" if a == "rep_resolve" else "dismissed", i)); ok("Report " + ("resolved." if a == "rep_resolve" else "dismissed."))
        elif a == "rep_suspend":
            r = q("SELECT * FROM reports WHERE id=?", (i,), one=True) or abort(404)
            if r["kind"] == "business": x("UPDATE businesses SET status='suspended' WHERE id=?", (r["ref_id"],)); x("UPDATE reports SET status='resolved' WHERE id=?", (i,)); ok("Business suspended and report resolved.")
        return back("admin_mod")
    reps = []
    for r in q("SELECT r.*, u.email remail FROM reports r LEFT JOIN users u ON u.id=r.reporter_id WHERE r.status='open' ORDER BY r.created DESC"):
        t = report_target(r["kind"], r["ref_id"]); reps.append(dict(r, title=t[0] if t else "(removed)", url=t[1] if t else ""))
    return render_template("admin_mod.html", tab="mod", reps=reps,
        pend_upd=q("SELECT u.*, b.name bname, b.is_demo FROM updates u JOIN businesses b ON b.id=u.business_id WHERE u.status='pending' ORDER BY u.published"),
        pend_sto=q("SELECT s.*, b.name bname FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status='pending' ORDER BY s.created"),
        done_upd=q("SELECT u.*, b.name bname FROM updates u JOIN businesses b ON b.id=u.business_id WHERE u.status<>'pending' ORDER BY u.published DESC LIMIT 15"),
        done_sto=q("SELECT s.*, b.name bname FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status<>'pending' ORDER BY s.created DESC LIMIT 10"))


# ---------- events ----------
def event_vals(f):
    v = {k: f.get(k, "").strip() for k in ("name", "description", "location", "start_date", "end_date", "start_time", "end_time", "timings", "organiser", "official_url", "source_url", "lat", "lng", "capacity")}
    v["status"] = "published" if f.get("status") == "published" else "draft"; v["is_demo"] = 1 if f.get("is_demo") else 0; v["featured"] = 1 if f.get("featured") else 0
    err = need({k: v[k] for k in ("name", "description")}, "name", "description")
    for k in ("start_date", "end_date"):
        if not err and v[k] and not valid_date(v[k]): err = "Dates must look like 2027-01-02."
    for k in ("start_time", "end_time"):
        if not err and v[k] and not TIME.match(v[k]): err = "Times must look like 09:30."
    if not err and v["start_date"] and v["end_date"] and v["end_date"] < v["start_date"]: err = "The end date is before the start date."
    for k in ("official_url", "source_url"):
        if not err:
            u = safe_url(v[k])
            if u is None: err = "Enter valid web addresses, or leave them empty."
            v[k] = u or ""
    try:
        v["capacity"] = int(v["capacity"]) if v["capacity"] else None
        if v["capacity"] is not None and not 1 <= v["capacity"] <= 100000: err = err or "Capacity must be between 1 and 100000."
        v["lat"] = float(v["lat"]) if v["lat"] else None; v["lng"] = float(v["lng"]) if v["lng"] else None
        if (v["lat"] is None) != (v["lng"] is None) or (v["lat"] is not None and not (-90 <= v["lat"] <= 90 and -180 <= v["lng"] <= 180)): err = err or "Enter both latitude and longitude as valid decimal degrees, or leave both empty."
    except ValueError: err = err or "Capacity, latitude and longitude must be numbers."
    return v, err


@app.route("/admin/events", methods=["GET", "POST"])
@role("admin")
def admin_events():
    f = request.form
    if request.method == "POST":
        a, eid = f.get("act"), f.get("eid", type=int)
        if a == "save":
            v, err = event_vals(f)
            if err: bad(err); return redirect(url_for("admin_events", edit=eid) if eid else url_for("admin_events"))
            cols = ("name", "description", "location", "start_date", "end_date", "start_time", "end_time", "timings", "organiser", "official_url", "source_url", "lat", "lng", "capacity", "status", "is_demo", "featured")
            if eid and q("SELECT 1 FROM events WHERE id=?", (eid,), one=True): x(f"UPDATE events SET {','.join(c + '=?' for c in cols)} WHERE id=?", tuple(v[c] for c in cols) + (eid,)); ok("Event updated.")
            else: eid = x(f"INSERT INTO events({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(v[c] for c in cols)); ok("Event created.")
            fs = request.files.get("image")
            if fs and fs.filename:
                ierr = save_image(fs, "e", eid, 1800)
                if ierr: bad("Photo not added: " + ierr)
            if f.get("remove_image"): rm_img("e", eid)
        elif a == "delete" and eid: x("DELETE FROM events WHERE id=?", (eid,)); rm_img("e", eid); ok("Event removed.")
        elif a == "toggle" and eid: x("UPDATE events SET status=CASE status WHEN 'published' THEN 'draft' ELSE 'published' END WHERE id=?", (eid,)); ok("Event visibility changed.")
        elif a == "toggle_demo" and eid: x("UPDATE events SET is_demo=1-is_demo WHERE id=?", (eid,)); ok("Demonstration flag changed.")
        elif a == "feature" and eid: x("UPDATE events SET featured=1-featured WHERE id=?", (eid,)); ok("Featured status changed.")
        return redirect(url_for("admin_events"))
    edit = request.args.get("edit", type=int)
    return render_template("admin_events.html", tab="events", ev=q("SELECT e.*, (SELECT COUNT(*) FROM event_regs WHERE event_id=e.id AND status='going') going, (SELECT COUNT(*) FROM event_regs WHERE event_id=e.id AND status='interested') interested FROM events e ORDER BY start_date DESC"),
                           e=q("SELECT * FROM events WHERE id=?", (edit,), one=True) if edit else None, today=time.strftime("%Y-%m-%d"))


def regs_for(eid, term=""):
    s = "SELECT r.*, u.name, u.email FROM event_regs r JOIN users u ON u.id=r.user_id WHERE r.event_id=?"; p = [eid]
    if term: s += " AND (u.name LIKE ? ESCAPE '\\' OR u.email LIKE ? ESCAPE '\\')"; p += [like(term[:80])] * 2
    return q(s + " ORDER BY r.created DESC", p)


@app.route("/admin/events/<int:eid>/registrations")
@role("admin")
def admin_regs(eid):
    e = q("SELECT * FROM events WHERE id=?", (eid,), one=True) or abort(404); t = request.args.get("q", "")
    return render_template("admin_regs.html", tab="events", e=e, regs=regs_for(eid, t), t=t)


@app.route("/admin/events/<int:eid>/registrations.csv")
@role("admin")
def admin_regs_csv(eid):
    e = q("SELECT * FROM events WHERE id=?", (eid,), one=True) or abort(404); buf = io.StringIO(); w = csv.writer(buf)
    safe = lambda v: ("'" + v) if isinstance(v, str) and v[:1] in "=+-@\t\r" else v  # stop spreadsheet formula injection
    w.writerow(["Name", "Email", "Status", "Registered (UTC)"])
    for r in regs_for(eid, request.args.get("q", "")): w.writerow([safe(r["name"]), safe(r["email"]), r["status"], r["created"]])
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="{slug(e["name"])}-registrations.csv"'})


# ---------- destinations ----------
@app.route("/admin/destinations", methods=["GET", "POST"])
@role("admin")
def admin_dests():
    f = request.form
    if request.method == "POST":
        a, did = f.get("act"), f.get("did", type=int)
        if a == "save":
            err = need({k: f.get(k, "") for k in ("name", "description")}, "name", "description", mx=1500); url = safe_url(f.get("official_url", "")); lat = lng = None
            if not err and url is None: err = "Enter a valid web address, or leave it empty."
            try:
                lat = float(f["lat"]) if f.get("lat") else None; lng = float(f["lng"]) if f.get("lng") else None
                if (lat is None) != (lng is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180)): err = err or "Enter both latitude and longitude as valid decimal degrees, or leave both empty."
            except ValueError: err = err or "Latitude and longitude must be numbers."
            if err: bad(err); return redirect(url_for("admin_dests", edit=did) if did else url_for("admin_dests"))
            cat = f.get("category") if f.get("category") in DCATS else DCATS[0]; dm = 1 if f.get("is_demo") else 0; ft = 1 if f.get("featured") else 0
            if did and q("SELECT 1 FROM destinations WHERE id=?", (did,), one=True): x("UPDATE destinations SET name=?,description=?,category=?,official_url=?,lat=?,lng=?,is_demo=?,featured=? WHERE id=?", (f["name"].strip(), f["description"].strip(), cat, url, lat, lng, dm, ft, did)); ok("Destination updated.")
            else: did = x("INSERT INTO destinations(name,description,category,official_url,lat,lng,is_demo,featured) VALUES(?,?,?,?,?,?,?,?)", (f["name"].strip(), f["description"].strip(), cat, url, lat, lng, dm, ft)); ok("Destination added.")
            fs = request.files.get("image")
            if fs and fs.filename:
                ierr = save_image(fs, "d", did, 2200)
                if ierr: bad("Photo not added: " + ierr)
        elif a == "togdest" and did: x("UPDATE destinations SET is_published=1-is_published WHERE id=?", (did,)); ok("Visibility changed.")
        elif a == "feature" and did: x("UPDATE destinations SET featured=1-featured WHERE id=?", (did,)); ok("Featured status changed.")
        elif a == "toggle_demo" and did: x("UPDATE destinations SET is_demo=1-is_demo WHERE id=?", (did,)); ok("Demonstration flag changed.")
        elif a == "delphoto" and did: rm_img("d", did); ok("Uploaded photo removed.")
        elif a == "delete" and did: x("DELETE FROM destinations WHERE id=?", (did,)); rm_img("d", did); ok("Destination removed.")
        return redirect(url_for("admin_dests"))
    edit = request.args.get("edit", type=int)
    return render_template("admin_dests.html", tab="dests", dests=q("SELECT * FROM destinations ORDER BY id"), d=q("SELECT * FROM destinations WHERE id=?", (edit,), one=True) if edit else None, DCATS=DCATS)


# ---------- categories ----------
@app.route("/admin/categories", methods=["GET", "POST"])
@role("admin")
def admin_cats():
    f = request.form
    if request.method == "POST":
        a, cid = f.get("act"), f.get("cid", type=int); name = f.get("name", "").strip()[:60]; row = q("SELECT * FROM categories WHERE id=?", (cid,), one=True) if cid else None
        if a == "add":
            if not name: bad("Enter a category name.")
            elif q("SELECT 1 FROM categories WHERE lower(name)=lower(?)", (name,), one=True): bad("That category already exists.")
            else: x("INSERT INTO categories(name, sort) VALUES(?, (SELECT COALESCE(MAX(sort),0)+1 FROM categories))", (name,)); ok("Category added.")
        elif a == "rename" and row:
            if not name: bad("Enter a category name.")
            elif q("SELECT 1 FROM categories WHERE lower(name)=lower(?) AND id<>?", (name, cid), one=True): bad("Another category already has that name.")
            else:
                x("UPDATE categories SET name=? WHERE id=?", (name, cid)); x("UPDATE businesses SET category=? WHERE category=?", (name, row["name"])); x("UPDATE products SET category=? WHERE category=?", (name, row["name"])); ok("Category renamed everywhere it was used.")
        elif a == "toggle" and row:
            if row["is_active"] and q("SELECT COUNT(*) FROM categories WHERE is_active=1", one=True)[0] <= 1: bad("Keep at least one active category.")
            else: x("UPDATE categories SET is_active=1-is_active WHERE id=?", (cid,)); ok("Category " + ("disabled. Existing businesses keep it, new ones cannot pick it." if row["is_active"] else "enabled."))
        elif a == "delete" and row:
            if q("SELECT 1 FROM businesses WHERE category=?", (row["name"],), one=True): bad("Businesses still use this category. Disable it instead, or move them first.")
            else: x("DELETE FROM categories WHERE id=?", (cid,)); ok("Category deleted.")
        return redirect(url_for("admin_cats"))
    return render_template("admin_cats.html", tab="cats", cats=q("SELECT c.*, (SELECT COUNT(*) FROM businesses WHERE category=c.name) n FROM categories c ORDER BY sort, id"))


# ---------- content, highlights and demo data ----------
@app.route("/admin/content", methods=["GET", "POST"])
@role("admin")
def admin_content():
    f = request.form
    if request.method == "POST":
        a = f.get("act")
        if a == "purgedemo": purge_demo(); ok("Demonstration records removed. Verified records were not touched.")
        elif a == "loaddemo": load_demo(); ok("Demonstration data loaded. Every demo record is labelled as simulated.")
        elif a == "feature_story": x("UPDATE stories SET featured=1-featured WHERE id=?", (f.get("id", type=int),)); ok("Featured status changed.")
        return redirect(url_for("admin_content"))
    c = lambda sql: q(sql, one=True)[0]
    counts = dict(biz_demo=c("SELECT COUNT(*) FROM businesses WHERE is_demo=1"), biz_real=c("SELECT COUNT(*) FROM businesses WHERE is_demo=0"), ev_demo=c("SELECT COUNT(*) FROM events WHERE is_demo=1"), ev_real=c("SELECT COUNT(*) FROM events WHERE is_demo=0"),
                  dest_demo=c("SELECT COUNT(*) FROM destinations WHERE is_demo=1"), dest_real=c("SELECT COUNT(*) FROM destinations WHERE is_demo=0"), sim_rows=c("SELECT COUNT(*) FROM analytics WHERE is_sim=1"), real_rows=c("SELECT COUNT(*) FROM analytics WHERE is_sim=0"))
    return render_template("admin_content.html", tab="content", counts=counts,
        fb=q("SELECT id, name, is_demo, featured FROM businesses WHERE status='approved' ORDER BY featured DESC, name"), fd=q("SELECT id, name, featured FROM destinations ORDER BY id"),
        fs=q("SELECT s.id, s.title, s.featured, b.name bname FROM stories s JOIN businesses b ON b.id=s.business_id WHERE s.status='approved' ORDER BY s.featured DESC, s.created DESC"),
        fe=q("SELECT id, name, featured, is_demo FROM events WHERE status='published' ORDER BY start_date"))


@app.route("/admin/inbox", methods=["GET", "POST"])
@role("admin")
def admin_inbox():
    if request.method == "POST":
        x("DELETE FROM contact_msgs WHERE id=?", (request.form.get("mid", type=int),)); ok("Message deleted."); return redirect(url_for("admin_inbox"))
    return render_template("admin_inbox.html", tab="inbox", msgs=q("SELECT * FROM contact_msgs ORDER BY created DESC LIMIT 100"))

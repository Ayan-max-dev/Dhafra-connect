"""Business owner dashboard: profile, products, updates, stories, enquiries, QR and analytics."""
import os, math
from datetime import date, timedelta
from markupsafe import Markup, escape
from flask import request, redirect, url_for, abort, render_template
from app import (app, q, x, db, ok, bad, me, role, need, notify, slug, safe_url, save_image, rm_img, upath, bphoto, pphoto, mybiz, price_of,
                 is_local_base, biz_link, CATS, AVAIL, SEASONS, UCATS)

RANGES = {"7": 7, "30": 30, "90": 90, "all": 0}


# ---------- charts (server-rendered SVG, no libraries) ----------
def chart_svg(points, kind, label, color="var(--brown)"):
    W, H, pl, pr, pt, pb = 600, 200, 34, 8, 14, 26
    vals = [v for _, v in points] or [0]; top = max(vals + [1])
    step = 10 ** max(0, int(math.log10(top))); top = int(math.ceil(top / step) * step) if top > 4 else max(4, top)
    n = max(len(points), 1); iw, ih = W - pl - pr, H - pt - pb
    Y = lambda v: pt + ih - v / top * ih
    g = "".join(f'<line x1="{pl}" x2="{W - pr}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" class="gl"/><text x="{pl - 6}" y="{Y(t) + 4:.1f}" text-anchor="end" class="gt">{t:g}</text>' for t in (0, top / 2, top))
    body = ""
    if kind == "bar":
        bw = iw / n
        body = "".join(f'<rect x="{pl + i * bw + bw * .18:.1f}" y="{Y(v):.1f}" width="{bw * .64:.1f}" height="{max(ih - (Y(v) - pt), 0):.1f}" rx="2" fill="{color}"><title>{escape(l)}: {v}</title></rect>' for i, (l, v) in enumerate(points))
    else:
        xs = [pl + (i * iw / max(n - 1, 1)) for i in range(n)]; pts = [f"{a:.1f},{Y(v):.1f}" for a, (_, v) in zip(xs, points)]
        if pts:
            body = f'<path d="M{pts[0]} L{" L".join(pts)} L{xs[-1]:.1f},{pt + ih} L{xs[0]:.1f},{pt + ih}Z" fill="{color}" opacity=".13"/><polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>'
            body += "".join(f'<circle cx="{a:.1f}" cy="{Y(v):.1f}" r="{3 if n < 20 else 8}" fill="{color}" opacity="{1 if n < 20 else 0}"><title>{escape(l)}: {v}</title></circle>' for a, (l, v) in zip(xs, points))
    idx = sorted({0, n // 2, n - 1}) if points else []
    xl = "".join(f'<text x="{(pl + (i + .5) * iw / n) if kind == "bar" else (pl + i * iw / max(n - 1, 1)):.1f}" y="{H - 6}" text-anchor="middle" class="gt">{escape(points[i][0])}</text>' for i in idx)
    empty = '<text x="50%" y="50%" text-anchor="middle" class="gt">No data yet</text>' if not any(vals) else ""
    return Markup(f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(label)}">{g}{body}{xl}{empty}</svg>')


def series(daymap, days, end=None):
    end = end or date.today()
    if days:
        start = end - timedelta(days=days - 1)
    elif daymap:
        start = min(date.fromisoformat(day) for day in daymap)
    else:
        return []
    n = (end - start).days + 1
    daily = [(start + timedelta(i), daymap.get((start + timedelta(i)).isoformat(), 0)) for i in range(n)]
    fmt = lambda d: f"{d.day} {d.strftime('%b')}"
    return [(fmt(d), v) for d, v in daily] if n <= 31 else [(fmt(daily[min(i + 6, n - 1)][0]), sum(v for _, v in daily[i:i + 7])) for i in range(0, n, 7)]


def cum_series(daymap, days, base, end=None):
    end = end or date.today()
    if days:
        start = end - timedelta(days=days - 1)
    elif daymap:
        start = min(date.fromisoformat(day) for day in daymap)
    else:
        return []
    n = (end - start).days + 1; run = base; out = []
    for i in range(n):
        d = start + timedelta(i); run += daymap.get(d.isoformat(), 0); out.append((d, run))
    fmt = lambda d: f"{d.day} {d.strftime('%b')}"
    return [(fmt(d), v) for d, v in out] if n <= 31 else [(fmt(out[min(i + 6, n - 1)][0]), out[min(i + 6, n - 1)][1]) for i in range(0, n, 7)]


def analytics_for(bid, rng):
    days = RANGES.get(rng, 30)
    today, asof = q("SELECT date('now'), datetime('now')", one=True)
    today = date.fromisoformat(today)
    start = today - timedelta(days=days - 1) if days else None
    bounds = "created<=?"
    bound_args = [asof]
    if start:
        bounds += " AND created>=?"
        bound_args.append(start.isoformat())
    cond = "business_id=? AND " + bounds
    a = [bid, *bound_args]
    acond = cond.replace("business_id", "a.business_id").replace("created", "a.created")
    one = lambda sql, extra=(): q(sql, (*a, *extra), one=True)[0] or 0
    def daily_counts(table, kind=None, simulated=False, exclude_demo=False):
        where = "business_id=? AND " + bounds
        args = [bid, *bound_args]
        if kind:
            where += " AND kind=?"
            args.append(kind)
        if simulated:
            where += " AND is_sim=0"
        if exclude_demo:
            where += " AND is_demo=0"
        return {r[0]: r[1] for r in q(f"SELECT date(created), COUNT(*) FROM {table} WHERE {where} GROUP BY 1", args)}

    follower_where = "f.business_id=? AND b.is_demo=0 AND " + bounds.replace("created", "f.created")
    follower_args = [bid, *bound_args]
    new_enquiry_where = "business_id=? AND is_demo=0 AND " + bounds
    new_enquiry_args = [bid, *bound_args]
    def recent_where(alias):
        return bounds.replace("created", (alias + "." if alias else "") + "created")
    def recent_args():
        return tuple(bound_args)

    view_counts = daily_counts("analytics", "view", simulated=True)
    qr_counts = daily_counts("analytics", "qr", simulated=True)
    enquiry_counts = daily_counts("enquiries", exclude_demo=True)
    follower_counts = {r[0]: r[1] for r in q(
        f"SELECT date(f.created), COUNT(*) FROM follows f JOIN businesses b ON b.id=f.business_id WHERE {follower_where} GROUP BY 1",
        follower_args)}
    out = dict(days=days, rng=rng if rng in RANGES else "30",
        views=one(f"SELECT COUNT(*) FROM analytics WHERE {cond} AND kind='view' AND is_sim=0"),
        visitors=one(f"SELECT COUNT(DISTINCT vid) FROM analytics WHERE {cond} AND kind='view' AND is_sim=0"),
        returning=one(f"SELECT COUNT(*) FROM (SELECT vid FROM analytics WHERE {cond} AND kind='view' AND is_sim=0 AND vid IS NOT NULL GROUP BY vid HAVING COUNT(*)>1)"),
        qr=one(f"SELECT COUNT(*) FROM analytics WHERE {cond} AND kind='qr' AND is_sim=0"),
        qr_visitors=one(f"SELECT COUNT(DISTINCT vid) FROM analytics WHERE {cond} AND kind='qr' AND is_sim=0"),
        qr_returning=one(f"SELECT COUNT(*) FROM (SELECT vid FROM analytics WHERE {cond} AND kind='qr' AND is_sim=0 AND vid IS NOT NULL GROUP BY vid HAVING COUNT(*)>1)"),
        followers=q("SELECT COUNT(*) FROM follows f JOIN businesses b ON b.id=f.business_id WHERE f.business_id=? AND b.is_demo=0", (bid,), one=True)[0],
        new_followers=q(f"SELECT COUNT(*) FROM follows f JOIN businesses b ON b.id=f.business_id WHERE {follower_where}", follower_args, one=True)[0],
        enquiries=q(f"SELECT COUNT(*) FROM enquiries WHERE {new_enquiry_where}", new_enquiry_args, one=True)[0],
        update_views=one(f"SELECT COUNT(*) FROM analytics WHERE {cond} AND kind='update_view' AND is_sim=0"),
        sim=one(f"SELECT COUNT(*) FROM analytics WHERE {cond} AND is_sim=1"),
        top_products=q(f"SELECT p.id, p.name, COUNT(*) n FROM analytics a JOIN products p ON p.id=a.ref_id AND p.business_id=a.business_id WHERE {acond} AND a.kind='product_view' AND a.is_sim=0 GROUP BY p.id ORDER BY n DESC LIMIT 5", tuple(a)),
        top_updates=q(f"SELECT u.id, u.title, COUNT(*) n FROM analytics a JOIN updates u ON u.id=a.ref_id AND u.business_id=a.business_id WHERE {acond} AND a.kind='update_view' AND a.is_sim=0 GROUP BY u.id ORDER BY n DESC LIMIT 5", tuple(a)))
    fol_base = 0
    if start:
        fol_base = q("SELECT COUNT(*) FROM follows f JOIN businesses b ON b.id=f.business_id WHERE f.business_id=? AND b.is_demo=0 AND f.created<?", (bid, start.isoformat()), one=True)[0]
    out["charts"] = dict(
        views=chart_svg(series(view_counts, days, today), "line", "Profile views over time"),
        qr=chart_svg(series(qr_counts, days, today), "bar", "QR scans over time", "var(--olive)"),
        followers=chart_svg(cum_series(follower_counts, days, fol_base, today), "line", "Followers over time", "var(--clay)"),
        enq=chart_svg(series(enquiry_counts, days, today), "bar", "Enquiries over time", "var(--brown)"))
    recent = [(r["created"], "Enquiry from " + (r["name"] or "visitor"), (r["message"] or "")[:90], "#enquiries") for r in q(
        f"SELECT * FROM enquiries WHERE business_id=? AND is_demo=0 AND {recent_where('')} ORDER BY created DESC LIMIT 6",
        (bid, *recent_args()))]
    recent += [(r["created"], "A visitor followed your business", "", "#analytics") for r in q(
        f"SELECT f.created FROM follows f JOIN businesses b ON b.id=f.business_id WHERE f.business_id=? AND b.is_demo=0 AND {recent_where('f')} ORDER BY f.created DESC LIMIT 5",
        (bid, *recent_args()))]
    recent += [(r["created"], "A visitor scanned your QR code", "", "#qr") for r in q(
        f"SELECT a.created FROM analytics a WHERE a.business_id=? AND a.kind='qr' AND a.is_sim=0 AND {recent_where('a')} ORDER BY a.created DESC LIMIT 5",
        (bid, *recent_args()))]
    out["recent"] = sorted(recent, reverse=True)[:8]
    return out


def notify_admins(title, body, url):
    for r in q("SELECT id FROM users WHERE role='admin'"): notify(r["id"], "admin", title, body, url)


def tell_followers(b, pid, p_name, avail, kind_title):
    for f in q("SELECT user_id FROM follows WHERE business_id=?", (b["id"],)):
        notify(f["user_id"], "product", f"{kind_title}: {p_name}", f"{b['name']} - {avail}", f"/p/{pid}", ukey=f"prod{pid}:{avail}:{date.today().isoformat()}")


@app.route("/dash", methods=["GET", "POST"])
@role("owner")
def dash():
    b = mybiz(); f = request.form; bid = b["id"]
    if request.method == "POST":
        a = f.get("act"); anchor = ""
        if b["status"] in ("rejected", "suspended"): bad(f"Your business is {b['status']}, so changes are turned off. Contact us for help."); return redirect(url_for("dash"))
        if a == "product":
            anchor = "#products"
            err = need({k: f.get(k, "") for k in ("name", "description")}, "name", "description", mx=1500)
            price, perr = price_of(f); err = err or perr
            av = f.get("availability") if f.get("availability") in AVAIL else "Available"; se = f.get("season") if f.get("season") in SEASONS else ""
            pid = f.get("pid", type=int); old = None
            if pid:
                old = q("SELECT * FROM products WHERE id=? AND business_id=?", (pid, bid), one=True) or abort(404)
            fs = request.files.get("image"); has_img = bool(fs and fs.filename)
            if err: bad(err)
            else:
                vals = (f["name"].strip()[:120], f["description"].strip(), f.get("category") if f.get("category") in CATS else b["category"], price, av, 1 if f.get("is_seasonal") or av == "Seasonal" else 0, se)
                if pid: x("UPDATE products SET name=?,description=?,category=?,price=?,availability=?,is_seasonal=?,season=?,updated=CURRENT_TIMESTAMP WHERE id=? AND business_id=?", vals + (pid, bid))
                else: pid = x("INSERT INTO products(name,description,category,price,availability,is_seasonal,season,business_id) VALUES(?,?,?,?,?,?,?,?)", vals + (bid,))
                if b["status"] == "approved":
                    if old is None: tell_followers(b, pid, vals[0], av, "New product")
                    elif old["availability"] != av and av != "Currently unavailable": tell_followers(b, pid, vals[0], av, "Availability update")
                if f.get("remove_image"): rm_img("p", pid)
                msg = "Product saved."
                if has_img:
                    ierr = save_image(fs, "p", pid, 1200)
                    if ierr: bad("Product saved, but the photo was not added: " + ierr); msg = None
                if msg: ok(msg)
        elif a == "avail":  # quick availability change from the product list
            anchor = "#products"; pid = f.get("pid", type=int); av = f.get("availability")
            old = q("SELECT * FROM products WHERE id=? AND business_id=?", (pid, bid), one=True)
            if old and av in AVAIL:
                x("UPDATE products SET availability=?, is_seasonal=CASE WHEN ?='Seasonal' THEN 1 ELSE is_seasonal END, updated=CURRENT_TIMESTAMP WHERE id=?", (av, av, pid)); ok("Availability updated.")
                if b["status"] == "approved" and old["availability"] != av and av != "Currently unavailable": tell_followers(b, pid, old["name"], av, "Availability update")
        elif a == "delprod":
            anchor = "#products"; pid = f.get("pid", type=int)
            if q("SELECT 1 FROM products WHERE id=? AND business_id=?", (pid, bid), one=True): x("DELETE FROM products WHERE id=? AND business_id=?", (pid, bid)); rm_img("p", pid); ok("Product deleted.")
        elif a == "update":
            anchor = "#updates"; err = need({k: f.get(k, "") for k in ("title", "description")}, "title", "description"); fs = request.files.get("image")
            if err: bad(err)
            else:
                uid = x("INSERT INTO updates(business_id,title,description,category,status) VALUES(?,?,?,?,'pending')", (bid, f["title"].strip()[:150], f["description"].strip(), f.get("category") if f.get("category") in UCATS else UCATS[2]))
                if fs and fs.filename:
                    ierr = save_image(fs, "u", uid, 1400)
                    if ierr: bad("Update saved, but the photo was not added: " + ierr)
                ok("Update submitted. It goes public once an administrator approves it.")
                notify_admins("Update awaiting review", f"{b['name']}: {f['title'].strip()[:80]}", "/admin/moderation")
        elif a == "delupd":
            anchor = "#updates"; uid = f.get("uid", type=int)
            if q("SELECT 1 FROM updates WHERE id=? AND business_id=?", (uid, bid), one=True): x("DELETE FROM updates WHERE id=? AND business_id=?", (uid, bid)); rm_img("u", uid); ok("Update deleted.")
        elif a == "story":
            anchor = "#stories"; err = need({k: f.get(k, "") for k in ("title", "summary", "body")}, "title", "summary", "body", mx=6000); fs = request.files.get("image"); sid = f.get("sid", type=int)
            if sid and not q("SELECT 1 FROM stories WHERE id=? AND business_id=?", (sid, bid), one=True): abort(404)
            if err: bad(err)
            else:
                if sid: x("UPDATE stories SET title=?,summary=?,body=?,status='pending',updated=CURRENT_TIMESTAMP WHERE id=? AND business_id=?", (f["title"].strip()[:150], f["summary"].strip()[:300], f["body"].strip(), sid, bid))
                else: sid = x("INSERT INTO stories(business_id,title,summary,body,status) VALUES(?,?,?,?,'pending')", (bid, f["title"].strip()[:150], f["summary"].strip()[:300], f["body"].strip()))
                if fs and fs.filename:
                    ierr = save_image(fs, "s", sid, 1800)
                    if ierr: bad("Story saved, but the photo was not added: " + ierr)
                ok("Story submitted for review. It appears in Stories of Al Dhafra once approved.")
                notify_admins("Story awaiting review", f"{b['name']}: {f['title'].strip()[:80]}", "/admin/moderation")
        elif a == "delstory":
            anchor = "#stories"; sid = f.get("sid", type=int)
            if q("SELECT 1 FROM stories WHERE id=? AND business_id=?", (sid, bid), one=True): x("DELETE FROM stories WHERE id=? AND business_id=?", (sid, bid)); rm_img("s", sid); ok("Story deleted.")
        elif a == "enq" and f.get("status") in ("New", "Responded", "Closed"):
            anchor = "#enquiries"; eid = f.get("eid", type=int); e = q("SELECT * FROM enquiries WHERE id=? AND business_id=?", (eid, bid), one=True)
            if e:
                x("UPDATE enquiries SET status=? WHERE id=?", (f["status"], eid)); ok("Enquiry marked " + f["status"].lower() + ".")
                if e["user_id"] and e["status"] != f["status"]: notify(e["user_id"], "enquiry", f"Your enquiry to {b['name']} is now {f['status'].lower()}", (e["message"] or "")[:100], "/me?tab=enquiries")
        elif a == "profile":
            anchor = "#profile"; site = safe_url(f.get("website", ""))
            if site is None: bad("Enter a valid website address, or leave it empty.")
            elif not f.get("name", "").strip(): bad("Business name cannot be empty.")
            else:
                x("UPDATE businesses SET name=?,description=?,category=?,location=?,contact_phone=?,website=?,show_contact=?,updated=CURRENT_TIMESTAMP WHERE id=?",
                  (f["name"].strip()[:120], f.get("description", "")[:2000], f.get("category") if f.get("category") in CATS else b["category"], f.get("location", "")[:100], f.get("contact_phone", "")[:30], site, 1 if f.get("show_contact") else 0, bid)); ok("Profile saved.")
        elif a == "cover":
            anchor = "#profile"; fs = request.files.get("image")
            if not fs or not fs.filename: bad("Choose an image first.")
            else:
                err = save_image(fs, "b", bid, 1800)
                bad(err) if err else ok("Cover photo updated.")
        elif a == "delcover": anchor = "#profile"; rm_img("b", bid); ok("Cover photo removed.")
        x("UPDATE businesses SET updated=CURRENT_TIMESTAMP WHERE id=?", (bid,))
        return redirect(url_for("dash") + anchor)
    c = lambda s: q(s, (bid,), one=True)[0]
    st = dict(products=c("SELECT COUNT(*) FROM products WHERE business_id=?"), available=c("SELECT COUNT(*) FROM products WHERE business_id=? AND availability IN ('Available','Limited availability','Seasonal')"),
              new_enquiries=c("SELECT COUNT(*) FROM enquiries WHERE business_id=? AND status='New' AND is_demo=0"), enquiries=c("SELECT COUNT(*) FROM enquiries WHERE business_id=? AND is_demo=0"),
              followers=c("SELECT COUNT(*) FROM follows f JOIN businesses b ON b.id=f.business_id WHERE f.business_id=? AND b.is_demo=0"),
              scans=c("SELECT COUNT(*) FROM analytics WHERE business_id=? AND kind='qr' AND is_sim=0"),
              scans30=c("SELECT COUNT(*) FROM analytics WHERE business_id=? AND kind='qr' AND is_sim=0 AND created>=datetime('now','-30 days')"))
    prods = q("SELECT * FROM products WHERE business_id=? ORDER BY updated DESC", (bid,))
    todo = [("Add a cover photo", os.path.exists(upath("b", bid)), "#profile"), ("Write a description of at least 60 characters", len(b["description"] or "") >= 60, "#profile"),
            ("List your first product", len(prods) > 0, "#products"), ("Show a phone number on your page", bool(b["show_contact"] and b["contact_phone"]), "#profile"),
            ("Publish your first update", c("SELECT COUNT(*) FROM updates WHERE business_id=?") > 0, "#updates"), ("Share your story", c("SELECT COUNT(*) FROM stories WHERE business_id=?") > 0, "#stories")]
    return render_template("dash.html", b=b, st=st, AVAIL=AVAIL, SEASONS=SEASONS, UCATS=UCATS, CATS=CATS, prods=prods, todo=todo, has_cover=os.path.exists(upath("b", bid)), qr_local=is_local_base(), qr_link=biz_link(bid),
        an=analytics_for(bid, request.args.get("range", "30")),
        ups=q("SELECT * FROM updates WHERE business_id=? ORDER BY published DESC", (bid,)), stories=q("SELECT * FROM stories WHERE business_id=? ORDER BY created DESC", (bid,)),
        enq=q("SELECT e.*, p.name pname FROM enquiries e LEFT JOIN products p ON p.id=e.product_id WHERE e.business_id=? ORDER BY e.status='New' DESC, e.created DESC", (bid,)))

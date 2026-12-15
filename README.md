# Al Dhafra Connect (V3)

Discover. Experience. Stay Connected. A Flask + SQLite community platform for visitors, residents and local businesses across Al Dhafra, built for the Tatweer Hackathon.

## Run on Windows
1. Install Python 3.10+ (tick **Add python.exe to PATH**).
2. Unzip, then double-click **run.bat**. It creates a virtual environment, installs the packages (Flask, Pillow, segno), creates or upgrades the database and opens http://127.0.0.1:5000.

Manual route (PowerShell):
```
cd dhafra-connect
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
$env:ADMIN_EMAIL="you@example.com"; $env:ADMIN_PASSWORD="pick-a-password"
py app.py
```
Running `py app.py` on its own fails with "No module named segno" unless the packages are installed first.

## Logins
| Role | Email | Password |
|---|---|---|
| Admin | `ADMIN_EMAIL` | `ADMIN_PASSWORD` |
| Demo business owner | owner@demo.local | Set `DEMO_OWNER_PASSWORD` before initial seeding if owner login is needed |
| Visitor | create one at /signup | |
| New business | create one at /register-business | |

Admin accounts are created only when both admin environment variables are set and no admin exists yet. Demo-owner passwords are generated randomly unless `DEMO_OWNER_PASSWORD` is set before initial seeding.

## Real versus simulated data (hackathon disclosure)
The hackathon allows simulations based on real locations, provided they are disclosed. The site does this on the About page (`/about#data`), in the footer, and with small labels on every simulated record.

| Real or public | Simulated (flagged `is_demo` / `is_sim`, labelled on screen) |
|---|---|
| Liwa, Al Mirfa, Dalma Island, Sir Bani Yas Island: names, descriptions, approximate area-centre coordinates | Demonstration businesses, owners, products, availability |
| Liwa International Festival listing, with its source links | Demonstration events (two, with capacity limits to show the "full" state) |
| Anything a real user or business creates while the site runs | Followers, enquiries, QR scans, profile views, update reads, analytics history, stories |

- Map pins for businesses and events sit **inside an area** and are not addresses. Only destinations use real coordinates, and those are area centres.
- Simulated analytics are stored separately (`analytics.is_sim = 1`) and excluded from business analytics totals.
- Admin > Content and demo data shows verified versus demo counts, loads demo data, and removes **only** records flagged as demo. Admins can flip any business, event or destination between demo and verified.
- No partnership, endorsement or official affiliation is claimed anywhere.

## What is in V3
**Priority 1**
- Interactive map (Leaflet + OpenStreetMap): destinations, farms, businesses, events; filters, search, list view, info panel, mobile layout.
- Travel planner: save destinations, businesses, events and products; trip collections with ordered itineraries and a trip map. Browsing needs no account; saving does.
- Seasonal highlights (`/seasonal`) with filters for category, availability, season, location and business type, and a homepage section.
- Business analytics: views, unique and returning visitors, QR scans (total, unique, repeat), followers and growth, enquiries, update reads, top products, recent interactions, four SVG charts, 7/30/90 day and all-time ranges.
- Event pages with save, register interest, RSVP, cancel, capacity and a "full" state, plus admin registration lists with search and CSV export.
- Community feed with topic filters, search, featured posts, read-more pages, "businesses I follow", and an admin moderation queue (new updates start as pending).

**Priority 2**
- Stories of Al Dhafra: owners submit, admins approve and feature; editorial story pages.
- Notifications (in-app, read/unread, mark read, clear read): followed updates, enquiry status changes, event confirmations and reminders, business approval, availability changes, new enquiries and followers.
- Visitor hub "My Al Dhafra" with overview, saved places, trips, events, following, enquiries, notifications.
- Admin: overview statistics, moderation (updates, stories, visitor reports), category management, event registrations, demo-data tools, featured content.

**Priority 3 (done)**: optional email notifications, homepage visual redesign, content reporting, security review. The homepage has an image-led editorial layout with four destination cards and a Leaflet/OpenStreetMap map using the four real, approximate destination area-centre coordinates.


## Tatweer Hackathon — Milestone 3 submission checklist
Milestone 3 is pass/fail. Before submitting, complete the following with real evidence:

- [ ] Add the GitHub repository URL for this track to the dashboard form.
- [ ] Record at least **two real people outside the team** who personally used the working core. A role is enough; do not publish their full names.
- [ ] For each tester, record what they tried, what happened, and one thing learned or changed as a result.
- [ ] Add a working link: deployed demo, short screen-recording video, or a repository page that clearly demonstrates the core.
- [ ] If showing demo businesses, products, events, engagement or analytics, keep the simulation notice visible and explain that the locations and destination coordinates are real/public while the demo records are simulated.

Use `docs/MILESTONE_3_TESTING.md` to record the two tests. **Do not mark a test as completed or invent feedback until the person has actually tried the app.** A syntax check is not a substitute for two external users testing the working core.

## Image sourcing
Destination and illustrative demo images include Wikimedia Commons photographs. Each source, creator and licence is listed on `/credits`. Demo-business and product images are illustrative only and do not claim to depict the fictional business, its owner or an actual item for sale. The site needs an internet connection to load these remote images and OpenStreetMap tiles.

## Email (optional)
Notifications always appear in the app. Email is sent **only** when all of the following are true: `SMTP_HOST` and `SMTP_FROM` are set, and the user ticked "Also email me my notifications". If SMTP is not configured the app says so and sends nothing. Credentials are never in the code.

| Variable | Purpose |
|---|---|
| `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Mail server |
| `SMTP_TLS` (1) / `SMTP_SSL` (0) | STARTTLS or implicit SSL |

## Settings (environment variables)
`SITE_URL` (public address used inside QR codes, **set this before printing**), `SECRET_KEY`, `SITE_NAME`, `DB_PATH`, `UPLOAD_DIR`, `HTTPS=1` (secure cookies and HSTS), `FLASK_DEBUG=1`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, optional `DEMO_OWNER_PASSWORD`, plus the SMTP variables above.

## Analytics: how counting works
Views are recorded on the server on page loads, never by browser scripts. A random per-session id is salted and hashed before storage. The same visitor is counted once per 30 minutes per page, so refreshes do not inflate totals. Owner and admin visits, bots and prefetches are skipped. Unique figures are estimates (one per browser session). No names, emails or IP addresses are stored in analytics.

## Database
`dhafra.db` is created on first run and upgraded in place by additive migrations. Existing users, businesses, products, updates and enquiries are kept (tested against a V2 database). Old availability labels are mapped ("Temporarily Unavailable" and "Out of Stock" become "Currently unavailable"). Old QR scan counts are carried into the new analytics table. Visitor enquiry histories only show enquiries linked to an account.

## Security notes
CSRF on every form, POST-only logout, strict Content-Security-Policy, rate limits, hashed passwords, uploads re-encoded to WebP with metadata stripped, ownership checks on every business action, admin routes gated by role, `http/https`-only links, CSV export protected against spreadsheet formula injection. Privacy and Terms pages are plain-language drafts that need legal review before launch.

## Images
The homepage and destination pages use Wikimedia Commons photographs for Liwa, Al Mirfa, Dalma Island and Sir Bani Yas Island. Simulated product and business cards use separate illustrative photographs of dates, palm-leaf weaving and ceramics; these do not claim to depict a real seller or a verified product. The source, creator and licence for each displayed remote image are listed on `/credits` and in `docs/image-register.csv`. Images are loaded from Wikimedia Commons, so an internet connection is required.

## Not done
Password reset and email verification (they need working email), business-uploaded galleries, route optimisation (by design), reviews, and checking real device screens (the layouts were checked in code and with automated tests, not on physical phones).

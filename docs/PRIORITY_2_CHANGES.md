# Priority 2 polish — 14 December 2026

## Completed

- Rebuilt the homepage as a shorter, image-led editorial landing page.
- Removed the old multi-panel scroll journey from the homepage. The hero now occupies a defined viewport height and the page continues in normal document flow, addressing the oversized blank/pinned-scroll feeling.
- Added a four-card destination gallery using the existing Wikimedia Commons destination photographs.
- Kept the Leaflet/OpenStreetMap regional map and made it part of a clearer homepage sequence.
- Added useful image-led fallback panels for seasonal discovery when there are no products, and a business-registration feature when there are no approved businesses. These panels are clearly described as illustrative; they do not invent sellers or products.
- Empty events, stories and community sections remain hidden until there is published content rather than showing large empty spaces.
- Added responsive layouts for the hero, destination cards, image panels and final call-to-action.
- Removed the old unverified Unsplash hero attribution from the public credits and image register. The homepage hero now uses the Liwa Commons destination image when the destination is available.
- Corrected the README's outdated statement that destination photos were unverified, low-resolution owner-supplied images.

## Image disclosure

Wikimedia Commons photographs are remotely loaded. The creator, source page and licence are listed on `/credits` and in `image-register.csv`. The dates, palm weaving and ceramics images are illustrative only; they do not represent verified products, businesses or makers in Al Dhafra.

## Checks performed

- All Python files passed AST syntax parsing.
- All 42 Jinja templates compiled.
- The homepage template rendered with representative destination data and empty product/business/event/story/update lists.
- `atlas-map.js` and `main.js` passed Node syntax checks.

## Not claimed as tested

The Flask server could not be launched in the editing environment because Flask and the other project requirements were not installed and network access was unavailable for installing them. Therefore, the updated site still needs a local run and browser review, including a real phone/tablet check. Do not report the homepage or map as physically device-tested until that has happened.

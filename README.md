# Osteria Sfida · December 6 dinner campaign

**Live page:** https://lossvegasshow.github.io/Sfida-event-campaign/
**Share link:** https://tinyurl.com/OsteriaSfida (redirects to the live page)

Landing page and campaign assets for the Sardinian tasting dinner at Osteria Sfida on Sunday, December 6.

- `index.html`: standalone landing page (static; host on Netlify, Vercel, GitHub Pages or similar)
- `assets/`: chef portrait, menu card, logo (white and ink), social share image
- `campaign/`: OpenTable listing copy, Instagram auto-reply flows, ads and posting schedule, launch checklist
- `.github/workflows/pages.yml`: publishes the page to GitHub Pages on every push to `main`

Bookings happen on the page through Stripe, via the small server in `server/` (Flask, deployed on Render with `render.yaml`). Until that server is live with Stripe live keys, the booking box falls back to the OpenTable experience. Setup steps: `campaign/booking-setup.md`.

Server tests: `cd server && pip install -r requirements.txt pytest && python -m pytest`

Before launch: confirm the details highlighted in yellow on the page (deposit terms, seating times, how the balance is paid, what the wine pairing includes, Instagram DM keyword), then remove the draft banner.

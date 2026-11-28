# Launch checklist: Sunday, December 6 dinner

**The day-by-day sales plan is `sprint-plan.md`; graphics are in `kit/`.**

## Gianni: confirm today
- [x] Seating times for the two buttons
- [x] Deposit: $40 per guest, credited to the bill, non-refundable; seats are transferable
- [ ] Confirm the OpenTable experience also charges $40 per guest (if it can only charge per booking, reword `opentable-listing.md` to match)
- [x] Is the rest of the bill paid on the night?
- [x] What the wine pairing includes (seven wines, one per course)
- [x] Venue: SUSU, 652 W. Randolph St., Chicago, IL 60661 (one-night collaboration; added to the page)
- [x] Google Analytics on (G-BK6J44WYDW, account "Osteria Sfida")
- [ ] In GA4, mark `purchase` as a key event after the first real booking
- [ ] Photos of SUSU (room and kitchen) from the owners, with their OK to use them on the page and in ads
- [x] Total seats, and whether to show how many are left
- [ ] Can the OpenTable experience be prepaid at $120 / $170? (see opentable-listing.md, Option A)

## Build (Claude)
- [x] Landing page draft (`index.html`)
- [x] Sales rewrite around the Rezdôra training, Sardinian roots and the move to Chicago (`campaign/messaging.md`)
- [x] Fill in the confirmed details and remove the draft banner
- [x] Collab video launch plan (`campaign/collab-video-launch.md`)
- [ ] Add the Meta Pixel and Google Analytics
- [x] Deploy publicly (GitHub Pages)
- [x] On-page Stripe booking with seat limits (`server/`, guide in `campaign/booking-setup.md`)
- [ ] Gianni: Stripe account + Render deploy, test with `?test=1`, then switch to live keys
- [ ] Close or zero out the OpenTable experience once on-page booking is live
- [ ] Add new photos and video as they come in

## Gianni: set up
- [ ] Update the OpenTable listing (opentable-listing.md)
- [ ] Put tinyurl.com/OsteriaSfida in the Instagram bio
- [ ] Send the press pitch and network messages (`campaign/press-and-outreach.md`)
- [ ] Ask Stefano to share
- [ ] Connect ManyChat and build the flows (instagram-dm-flows.md)
- [ ] Launch Meta ads (ads-and-posts.md)
- [ ] Follow the posting schedule

## After the dinner
- [ ] Thank-you DM to guests, plus an invitation to join the list for the next dinner
- [ ] Review: page visits → OpenTable clicks → bookings; DM leads; ad cost per booking

# Conversion research: closing seats for December 6

Written Nov 28, eight days out. The goal: turn visitors to the booking page into paid deposits, and raise spend per guest, without inventing anything.

## What the evidence says
- **Honest scarcity works; fake urgency doesn't.** The one rigorous study (Luguri & Strahilevitz, *Journal of Legal Analysis*, 2021) found generic countdown timers had no significant effect on purchases. Practitioner reports say a fake or resetting timer can lower conversion and trust. Most "+X% from scarcity" figures online have no traceable source. What's left: show **real** constraints (actual seats left, a real date) and never fake ones.
- **Pairing suggestions sell wine.** Research on food and wine pairing suggestions finds they reduce the risk diners feel about ordering wine, and raise wine sales. The page already defaults each guest to the pairing ("Chef's recommendation"), which is the right setup. Keep it.
- **A deposit on a fixed-price menu is accepted** when the policy is clear and visible. Ticketing platforms recommend prepayment for tasting menus and one-off events in particular. Ours states the $40-per-guest, non-refundable, credited-to-the-bill terms next to the button, in the FAQ and in checkout.
- **Most traffic will arrive inside Instagram's browser.** There, saved logins and some one-tap wallets (Apple Pay) often don't work, and the page can render differently. The checkout has to be short and work with a typed card. It does: one screen, a live total and one button.

## Changes made to the page (Nov 28)
1. **Live seat counts, honest by design.** The page reads real availability from the booking server. When a seating has 15 or fewer seats left, or sells out, the hero, the closing section and the phone's sticky bar say so ("Only 12 seats left at 5:00 PM"). Until then nothing is shown. The count includes OpenTable bookings (via `TAKEN_`).
2. **Real social proof.** Once 30 or more guests have booked, the page says "N guests already booked". The number comes from the server and is never typed in by hand.
3. **Gift and group FAQs.** "Can I book for someone else, or as a gift?" (yes: put their name on the booking; it's December). "We're a group of more than 12" (book up to 12, or DM for bigger groups).

### Urgency push (Nov 28, later)
Gianni asked for more urgency. Fake scarcity was ruled out: invented seat counts or deadlines are deceptive advertising under FTC rules and the Illinois Consumer Fraud Act, and guests can check. Instead, every urgency signal now comes from real data:
- **Exact seats left, always shown** ("57 of 100 seats left"; each seating shows its own count) once the server answers.
- **Guests booked in the last 24 hours**, from paid bookings (shown when 2 or more).
- **Live countdown to the real booking deadline** (Sunday, Dec 6 at 3 PM, the server's `SALES_CLOSE`). The phone bar switches to it in the last 48 hours.
- **Copy:** "One night. 100 seats. Then this menu is gone." and the deadline in the booking intro.

## Decisions for Gianni (each one can lift bookings)
- **Let guests transfer seats.** "Can't make it? Send a friend in your place." This takes the sting out of a non-refundable deposit without giving any money back. Say yes and I'll add it to the FAQ and the checkout text.
- **One real quote or endorsement.** Social proof is the biggest gap on the page. In order of strength: Stefano sharing the page or saying one line about you; a line from someone who has eaten your food; a press mention. Real ones only.
- **Photos.** A plate or two of the actual dishes, and SUSU's room or kitchen (with the owners' OK). Food photos sell tasting dinners better than any copy.
- **Apple Pay.** Finish the Stripe domain registration (see the chat steps). It mainly helps people who open the page in Safari.
- **Payment methods.** Switch off Affirm, Klarna and Cash App Pay in Stripe; on a $40–$80 deposit they only add clutter.

## How we'll know it's working (GA4, account "Osteria Sfida")
- **Funnel:** page views → `reserve_click` → `begin_checkout` → `purchase`. If many people click Reserve but few begin checkout, the booking box is the problem. If many begin checkout but few pay, checkout or price is the problem.
- **Which sections sell:** `reserve_click` records where on the page the click came from (hero, letter, menu, sticky bar and so on).
- **Spend per guest:** pairing vs tasting share on the guest list dashboard. A healthy target is more than half of guests on the pairing.

## Sources
- [Megan Kachigan, honest urgency and scarcity (summarizes Luguri & Strahilevitz 2021)](https://www.megankachigan.com/are-honest-urgency-and-scarcity-techniques-worth-it-for-higher-conversion-rates/)
- [Lean Experiments: urgency timers at checkout](https://leanexperiments.substack.com/p/stop-adding-urgency-timers-to-your)
- [Wine Business Journal: The Puzzle of Wine Price in Restaurants (pairing suggestions, decoy pricing)](https://wbj.scholasticahq.com/article/74106-the-puzzle-of-wine-price-in-restaurants)
- [SevenRooms: restaurant reservation deposits](https://sevenrooms.com/blog/restaurant-reservation-deposits/)
- [Superb: prepaid restaurant tickets](https://www.superbexperience.com/experience-matters/6-reasons-to-sell-prepaid-restaurants-tickets-online)
- [Bouncy: why Instagram links lose sales](https://blog.bouncy.ai/blog/instagram-links-lose-sales/)
- [Funnelish: checkout conversion benchmarks](https://funnelish.com/blog/checkout-conversion-rate-benchmarks)

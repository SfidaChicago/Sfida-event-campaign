# On-page booking: setup and go-live

The landing page takes reservations directly. Guests pick a seating and a menu for each guest, then pay a **$40 deposit per guest** through Stripe, right on the page. The rest of the bill, minus the deposit, plus gratuity, is paid at the restaurant after the meal. A small server (`server/`) creates the checkout, counts seats per seating and stops at 50 each. Stripe keeps all the records, so there's no separate database.

**How the page behaves**
- The server isn't running yet → the booking box shows a "Reserve on OpenTable" button (sales keep working).
- The server is running with Stripe **test** keys → the public still sees OpenTable. You see the new checkout by adding `?test=1` to the link.
- The server is running with Stripe **live** keys → everyone gets the on-page checkout.

## 1. Stripe (about 15 minutes)
1. Create an account at stripe.com and complete the business details so you can receive payouts.
2. Turn on email receipts: **Settings → Customer emails → Successful payments**.
3. Get your **test** keys: **Developers → API keys** (with "Test mode" switched on). You need the *Publishable key* (`pk_test_…`) and *Secret key* (`sk_test_…`).

## 2. Render (about 10 minutes, $7/month)
1. Log in to render.com (the same account as the startuptrading server is fine).
2. **New → Blueprint**, connect the `sfidachicago/Sfida-event-campaign` repo, and Render reads `render.yaml`.
3. When asked, paste `STRIPE_SECRET_KEY` and `STRIPE_PUBLISHABLE_KEY` (the test ones first).
4. Set `TAKEN_1700` and `TAKEN_1930` to the number of guests already booked on OpenTable at 5:00 and 7:30.
5. Deploy. The address should be `https://sfida-booking.onrender.com`. If Render gives a different one, tell Claude so the page can be pointed at it (it's the `sfida-api` line at the top of `index.html`).
6. Check it: open `https://sfida-booking.onrender.com/healthz`, which should say `{"ok": true}`.

The plan is "Starter" on purpose. Free Render servers fall asleep and take about a minute to wake up, and a buyer won't wait that long.

## 3. Test it yourself
1. Open https://sfidachicago.github.io/Sfida-event-campaign/?test=1#booking
2. Pick a seating and guests, then press **Pay $80 deposit** (for 2 guests; the amount is $40 × guests).
3. Pay with Stripe's test card: `4242 4242 4242 4242`, any future date, any 3-digit code, any ZIP.
4. You should land on "You're booked", showing the deposit paid ($40 per guest) and the balance due after the meal, and receive a test receipt by email.
5. Check the seat count dropped, and look at the booking in your admin export (below).

## 4. Go live
1. In Stripe, switch off Test mode and copy the **live** keys (`pk_live_…`, `sk_live_…`).
2. In Render → sfida-booking → **Environment**, replace both keys and save (it redeploys itself).
3. The page switches everyone to on-page checkout automatically.
4. **Stop OpenTable selling the same seats.** Close the experience on OpenTable, or set its availability to zero. Then set `TAKEN_1700` / `TAKEN_1930` to the final OpenTable numbers.

## Guest list dashboard (for the team)
**https://sfida-booking.onrender.com/admin**

The page asks for the team password, which is `ADMIN_KEY` in Render → **Environment**. Each device remembers it until someone presses **Sign out**. To send a teammate a link that opens straight in, use `https://sfida-booking.onrender.com/admin#key=YOUR_ADMIN_KEY`. The part after `#` is never sent to the server or saved in its logs, but anyone holding the link can see guests' contact details, so share it only with the team.

What it shows, refreshed every 2 minutes:
- **Totals:** seats filled out of 100 (online plus OpenTable), online bookings, wine pairings vs tasting, deposits collected, and the balance due on the night before gratuity.
- **Each seating:** seats left, split into paid online, OpenTable (`TAKEN_` setting), people paying right now (held up to 31 minutes) and free seats, plus the wine pairing and tasting counts the kitchen orders from.
- **Allergies and dietary notes** for the kitchen.
- **Every booking:** name, party size, menus, dietary note, phone, email, deposit, amount due after the meal and when it was booked. Filter by seating, or search.
- **Spreadsheet** downloads the full list as CSV. **Print door list** prints it per seating with a tick box for arrivals.

Only online bookings appear with names; OpenTable guests stay in OpenTable.

The raw data is still at `https://sfida-booking.onrender.com/api/admin/bookings?key=YOUR_ADMIN_KEY` (add `&format=csv` for a spreadsheet).

### Cancelling a booking
A refund in Stripe does not free the seats on its own. After refunding, copy the booking reference (tap the `#…` code under the guest's name on the dashboard), then add the full ID to `CANCELLED_BOOKINGS` in Render → **Environment** (comma-separated if there are several) and save. The seats go back on sale and the booking drops off the list.

## Good to know
- **Seat holds:** when someone opens checkout, their seats are held for about 30 minutes. If they press "Change booking", the seats are released straight away. If they just leave, the seats come back when the hold expires.
- **Party size:** up to 12 guests per booking (`MAX_PARTY`).
- **Sales close** at 3:00 PM Chicago time on December 6 (`SALES_CLOSE`).
- **Refunds:** the deposit is non-refundable, but you can make an exception in the Stripe Dashboard. A refunded booking still counts as a taken seat, so to free it, lower `TAKEN_xxxx` by that many guests.
- **Deposit amount** is `DEPOSIT_CENTS` (default 4000 = $40 per guest).
- **Policy text** shown at checkout is `POLICY_TEXT` (default: deposit non-refundable and credited to the bill; the rest plus gratuity paid after the meal).

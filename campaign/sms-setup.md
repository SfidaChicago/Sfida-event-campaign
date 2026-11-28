# Text messages: setup (do it Monday morning at the latest)

The booking server sends the texts automatically. What's missing is a phone number that carriers have approved for business texting. That takes **about 3–5 business days**, and the number can't send anything until it's approved. Submit Monday, Nov 30, and approval should land around Thursday, Dec 3 or Friday, Dec 4: in time for the last call, Sunday's "closes at 3 PM" text and the reminder to everyone who booked. It isn't guaranteed, which is why everything else in the campaign doesn't depend on it.

## What it does once it's on
- **Who gets texts:** only people who signed up in the "Not ready to book yet?" box on the page, or texted **SFIDA** to the number. Automated marketing texts legally need each person's prior written consent (TCPA), so the contacts partners type into the team list are **not** texted automatically. Partners keep using the one-tap Text button from their own phones.
- **What gets sent** (Chicago time, never after 8 PM, and never to anyone who has booked: they're matched by phone number against the Stripe bookings):
  - **A confirmation** straight after signing up
  - **A follow-up**, Dec 1–3, once they've been signed up for 2+ days
  - **The last call**, Friday, Dec 4 from noon
  - **"Booking closes at 3 PM today"**, Sunday, Dec 6, 10 AM–1 PM
  - **A reminder to everyone who booked**, Saturday, Dec 5 from noon: seating and party size, plus "seats are transferable"
- **STOP** works instantly. Replies show up in the team dashboard under **Text messages**, and by email if email is set up.

## Cost
About $2.15/month for the number and about 1–2 cents per text. For a few hundred texts, under $15 in total.

## Steps

### 1. Twilio account (10 minutes, today)
1. Sign up at **twilio.com** and verify your email and phone.
2. **Upgrade the account** (Admin → Account billing → Upgrade) and add $20. Trial accounts can only text verified numbers.
3. **Phone Numbers → Buy a number** → Country: United States → Type: **Toll-free**, with SMS ticked → Buy.

### 2. Toll-free verification (15 minutes; submit as early as possible)
**Phone Numbers → Regulatory Compliance → Toll-Free Verifications → Create** (or open the number → "Verify this number"). Use these answers:

| Field | Answer |
|---|---|
| Business name | Osteria Sfida (or your registered business name, if you have one) |
| Business type | Sole proprietor, unless you have an LLC, in which case enter its EIN |
| Website | `https://sfidachicago.github.io/Sfida-event-campaign/` |
| Business address | Your business mailing address |
| Contact | Your name, email and phone |
| Estimated monthly volume | 1,000 |
| Use case category | Events (or Marketing) |
| Privacy policy URL | `https://sfidachicago.github.io/Sfida-event-campaign/privacy.html` |
| Terms and conditions URL | `https://sfidachicago.github.io/Sfida-event-campaign/sms-terms.html` |
| Opt-in type | **Web form** (and Via text, if offered as a second option) |
| Opt-in image URL | `https://sfidachicago.github.io/Sfida-event-campaign/assets/sms-optin.png` |

**Use case description:**
> Osteria Sfida is a one-night tasting dinner by Chef Gianni Secchi on December 6, 2026 at SUSU, 652 W. Randolph St., Chicago. We text people who opted in on our website or by texting the keyword SFIDA: a confirmation, a reminder that seats are going, a last call before booking closes, and a reservation reminder to guests who booked. Up to 4 messages per subscriber, between Nov 28 and Dec 6, 2026.

**How people opt in:**
> Users enter their mobile number in the "Not ready to book yet?" form on https://sfidachicago.github.io/Sfida-event-campaign/#remind and must tick an unticked checkbox reading: "Yes, text me about Chef Gianni Secchi's Dec 6 dinner at SUSU: up to 4 messages. Msg & data rates may apply. Reply STOP to opt out, HELP for help. Consent isn't a condition of purchase." with links to our privacy policy and text terms. Users can also text the keyword SFIDA to our number. Every subscriber immediately receives a confirmation message with program name, frequency, rates, HELP and STOP. Consent time, wording and source are stored.

**Sample message:**
> Osteria Sfida: seats for Sunday Dec 6 at SUSU are going. Seven Sardinian courses by Chef Gianni Secchi, 5:00 or 7:30 PM. $40 a guest holds your seat: https://sfidachicago.github.io/Sfida-event-campaign/?utm_source=sms Reply STOP to opt out

Don't put the tinyurl link in the sample or the messages. Carriers reject link shorteners.

### 3. Connect the number to the server (5 minutes)
1. In Twilio, open the number → **Messaging configuration** → "A message comes in": **Webhook**, `https://sfida-booking.onrender.com/sms/inbound`, **HTTP POST** → Save.
2. In Render → **sfida-booking → Environment**, add:
   - `TWILIO_ACCOUNT_SID`: from the Twilio console home page (starts with `AC`)
   - `TWILIO_AUTH_TOKEN`: from the same page (keep it secret; paste it only into Render)
   - `TWILIO_FROM`: the toll-free number, as `+18335550100`
3. Save. Render redeploys. The page now also shows "Or text SFIDA to (833) …" under the sign-up box.

### 4. When Twilio approves the number
1. Open the team dashboard → **Text messages** → **Send test text** to your own phone.
2. Tick **Send automatic texts**. Anyone who signed up while you waited gets their confirmation straight away; everything else follows the schedule.
3. Add "Text **SFIDA** to (833) …" to your stories, the table cards and the last-call graphics.

Until then, sign-ups are saved and nothing is sent.

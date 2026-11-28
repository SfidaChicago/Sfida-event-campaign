# Text messages: setup (do it Monday morning at the latest)

The booking server sends the texts automatically through Telnyx (Twilio also works: set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM` instead, with the webhook `/sms/inbound`). What's missing is a phone number that carriers have approved for business texting. That takes **about 3–5 business days**, and the number can't send anything until it's approved. Submit Monday, Nov 30, and approval should land around Thursday, Dec 3 or Friday, Dec 4: in time for the last call, Sunday's "closes at 3 PM" text and the reminder to everyone who booked. It isn't guaranteed, which is why everything else in the campaign doesn't depend on it.

## Fastest route: a local number registered as a sole proprietor (try this first)
Telnyx's documentation says sole-proprietor 10DLC campaigns are typically approved automatically and active immediately. If Telnyx sends the brand to a manual identity check, that can add time. It gives you a Chicago 312/773 number instead of a toll-free one. Limits: one number, and modest daily volume, plenty for a few hundred texts. It's for people **without** an EIN. If you have an LLC with an EIN, register a standard brand instead (approval usually takes days).

1. **Messaging → 10DLC → Brands → Create brand** → entity type **Sole Proprietor**. Enter your legal name, home or business address, email and **your own mobile number**: Telnyx texts it a code to confirm it's you. Enter the code.
2. **10DLC → Campaigns → Create campaign** for that brand. Use these answers (the same ones as the toll-free form below):
   - **Description:** the "Use case description" below.
   - **Message flow / opt-in:** the "How people opt in" text below, including the website link and the opt-in image link `https://sfidachicago.github.io/Sfida-event-campaign/assets/sms-optin.png`.
   - **Sample messages:** the sample below, plus: `Osteria Sfida: last call for Sunday's dinner at SUSU. Booking closes Sunday at 3 PM, or sooner if the seats go. https://sfidachicago.github.io/Sfida-event-campaign/?utm_source=sms Reply STOP to opt out`
   - **Opt-in keyword:** SFIDA. **Opt-out:** STOP. **Help:** HELP.
   - **Help message:** `Osteria Sfida: texts about Chef Gianni Secchi's Dec 6 dinner at SUSU. Questions? DM @giannisecchi1 on Instagram. Reply STOP to opt out.`
   - **Opt-in confirmation message:** `Osteria Sfida: you're in for texts about Chef Gianni Secchi's Dec 6 dinner at SUSU. Up to 4 msgs. Msg & data rates may apply. Reply HELP for help, STOP to opt out.`
   - Tick **embedded links** (yes); age-gated (no); direct lending (no).
   - **Privacy policy:** `https://sfidachicago.github.io/Sfida-event-campaign/privacy.html` · **Terms:** `https://sfidachicago.github.io/Sfida-event-campaign/sms-terms.html`
3. **Numbers → Search & Buy Numbers** → United States → **Local**, area code 312 or 773, with SMS → buy one.
4. Assign the number to the **campaign** (10DLC → Campaigns → your campaign → assign number) and to the **Sfida dinner** messaging profile.
5. In Render, set `TELNYX_FROM` to this local number (for example `+13125550142`), along with `TELNYX_API_KEY` and `TELNYX_PUBLIC_KEY` (see "Keys for the server" below).
6. As soon as the campaign shows **Active** and the number is assigned: in the team dashboard, open **Text messages**, send a test, then tick **Send automatic texts**.

You don't also need a toll-free number. Skip "Account and number" step 3 and the toll-free verification, unless the sole-proprietor campaign gets stuck in review; then submit the toll-free one as a backup.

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
About $1/month for a toll-free number and well under a cent per text with Telnyx. For a few hundred texts, a few dollars in total.

## Steps (Telnyx)

### 1. Account and number
1. Sign up at **telnyx.com** and add a payment method. Telnyx may ask you to verify your identity before you can buy numbers; do that first.
2. **Messaging → Programmable Messaging → Create Messaging Profile.** Go through the six steps:
   - **1. Details:** Name `Sfida dinner`.
   - **2. Allowed destinations:** United States (add Canada if you like).
   - **3. Inbound:**
     - **Webhook URL:** `https://sfida-booking.onrender.com/sms/telnyx`
     - Leave **Webhook Failover URL** and both **MM7** fields empty.
   - **4. Outbound:** leave the defaults.
   - **5. Senders:** skip for now (you'll add the number in step 3 below).
   - **6. Keywords:** keep the default STOP/HELP handling on. Don't add SFIDA as a keyword here: the server replies to it itself.
   - Save.
3. **Numbers → Search & Buy Numbers** → United States → **Toll-free**, with SMS → buy one. Then open the number (or go back to the profile's **Senders** step) and assign it to the **Sfida dinner** messaging profile.

### 2. Keys for the server
1. **Account settings → Keys & Credentials → API Keys → Create API Key**: copy it. It's shown once, so keep it somewhere safe.
2. On the same page, open **Public Key** and copy it. The server uses it to check that incoming texts really come from Telnyx.
3. In Render → **sfida-booking → Environment**, add:
   - `TELNYX_API_KEY`: the API key
   - `TELNYX_PUBLIC_KEY`: the public key
   - `TELNYX_FROM`: your toll-free number, as `+18885550142`
4. Save. Render redeploys, and the page now shows "Or text SFIDA to (888) …" under the sign-up box. Paste keys only into Render, never into a chat.

### 3. Toll-free verification (15 minutes; submit as early as possible)
**Messaging → Toll-Free Compliance → create a verification request** for your number. Use these answers:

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

### 4. When the number is approved (Telnyx emails you)
1. Open the team dashboard → **Text messages** → **Send test text** to your own phone.
2. Tick **Send automatic texts**. Anyone who signed up while you waited gets their confirmation straight away; everything else follows the schedule.
3. Add "Text **SFIDA** to (833) …" to your stories, the table cards and the last-call graphics.

Until then, sign-ups are saved and nothing is sent.

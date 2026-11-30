# SUSU guest list: email campaign (runs from the team dashboard)

Everything runs from **`/team` → "Email campaign · SUSU guest list"**: the guest list, the three emails, the schedule and the results. The server sends on its own, from **SUSU's email account**, and skips anyone who has booked or unsubscribed.

## One-time setup (about 15 minutes)

### 1. Connect SUSU's email account (SUSU does this, or does it with you)
The emails must come from SUSU, because that's who the guests signed up to hear from. Pick whichever matches SUSU's email:

**A. SUSU uses Google (Gmail or Google Workspace), the simplest**
1. Sign in to SUSU's Google account → **myaccount.google.com → Security** → turn on **2-Step Verification**.
2. Same page → **App passwords** → name it `Sfida` → copy the 16-letter password.
3. In Render → **sfida-booking → Environment**, add:
   - `CAMPAIGN_SMTP_HOST` = `smtp.gmail.com`
   - `CAMPAIGN_SMTP_PORT` = `587`
   - `CAMPAIGN_SMTP_USER` = SUSU's email address
   - `CAMPAIGN_SMTP_PASS` = the 16-letter app password (no spaces)
   - `CAMPAIGN_FROM` = `SUSU <SUSU's email address>`
   - `CAMPAIGN_REPLY_TO` = the address replies should go to (optional)
   - `CAMPAIGN_DAILY_CAP` = **`1500`** if it's a Google Workspace address (Google allows 2,000 a day), or leave it out for a plain @gmail.com (the default, 450, stays under its 500-a-day limit)

**B. SUSU uses Microsoft 365 / Outlook:** the same settings with `CAMPAIGN_SMTP_HOST` = `smtp.office365.com`, port `587`, and `CAMPAIGN_DAILY_CAP` = `1000`.

**C. No company email, or you'd rather use a service built for newsletters (Brevo):** create a Brevo account in SUSU's name and verify SUSU's sender address. Then go to **SMTP & API → SMTP** and use host `smtp-relay.brevo.com`, port `587`, the login shown there as `CAMPAIGN_SMTP_USER`, and the SMTP key as `CAMPAIGN_SMTP_PASS`. Set the daily cap to what your Brevo plan allows (the free plan is 300 a day).

Save, and Render redeploys in a few minutes. The yellow "not connected" note on the panel disappears.

### 2. Upload the guest list
In the panel, **Choose File** → the OpenTable export (`SuSuEmailList.xlsx`) exactly as it is → **Upload guest list**. It keeps only guests opted in to marketing and splits them into Regulars & VIPs, Dined once and Not dined yet. Uploading again later updates the list without creating duplicates.

### 3. Check and test
Open **1 · Invitation → Edit, preview, test**:
- **Preview** shows the email exactly as guests will see it.
- **Send test** to your own email. Check the photos load and the button opens the booking page.

### 4. Turn it on
Tick **Automatic sending on**. Each email then goes out at its scheduled time, at a steady pace (20 a minute), up to the daily cap, and resumes the next day if the cap is reached. **Send now** starts an email straight away; **Pause** stops it.

## Staying out of spam (important when sending from a Gmail account)
- **Style: "Plain personal letter"** (the default) is a short text email with one link. Gmail treats it as a person writing, so it reaches the inbox. "Designed, with photos" looks like a newsletter and, sent from @gmail.com, often lands in Promotions or spam.
- **No tracking by default:** links go straight to the booking page (bookings are still credited to the email through `?ref=susu-email`), with no click redirect and no open-tracking image. Set `CAMPAIGN_TRACKING=1` in Render only if you move to a proper sending service.
- **A slow pace:** 8 emails a minute by default (`CAMPAIGN_PER_MINUTE`), under the daily cap.
- **Subjects that sound like a person,** not an ad. For example `Our friend Chef Gianni is cooking at SUSU on Dec 6` beats `One night only!`
- **Ask a few regulars to reply** ("Which seating are you thinking?"). Replies are the strongest signal to Gmail that the sender is wanted.
- **Anyone who finds it in spam** should click **"Report not spam"**. Ask staff and friends on the list to check.

## The plan already set up in the panel
| Email | When (Chicago) | Who | Notes |
|---|---|---|---|
| 1 · Invitation | Mon Nov 30, 5:30 PM | Everyone | Dish photo, SUSU's note, Rezdôra credentials, the two pastas |
| 2 · Reminder | Thu Dec 3, 6:00 PM | Everyone who hasn't booked | "The chef's name on the menu": the Brunelli and Zia Anna stories |
| 3 · Last call | Sat Dec 5, 10:00 AM | Everyone who hasn't booked | "Tomorrow night at SUSU" |

Change any time, subject, wording or audience in **Edit, preview, test**, then **Save**. People who booked (matched by email against the Stripe bookings) are skipped automatically, so nobody gets a "last call" after booking.

## Results
Each email shows **Sent · Opened · Clicked · Booked**. "Booked" counts guests on the list who've booked, by email. The top row also shows **Seats via email link** (bookings through the email's button, `?ref=susu-email`). Opens are approximate (Apple Mail hides them); clicks and bookings are exact.

## Also worth doing by hand
- **Regulars & VIPs (63):** a short personal note from the owners on Monday morning works even better than the email. They stay on the list for the emails too, unless you untick "Regulars & VIPs" on the invitation.
- **The 35 guests with upcoming reservations:** staff mention the dinner at the table and leave the table card (`campaign/kit/susu-table-card.pdf`).

## Rules this follows (and why)
- **Sent from SUSU, with SUSU's address in every footer and an unsubscribe link.** This is what CAN-SPAM requires and what the guests' opt-in covers. Unsubscribing is one click, and the email also carries the List-Unsubscribe header that Gmail and Apple Mail show as an "Unsubscribe" button.
- **Email only:** the opt-in doesn't cover text messages.
- **A steady pace under the daily cap,** so SUSU's mailbox isn't flagged for bulk sending.
- **Guest files stay out of GitHub:** this repository is public, and guest data lives only in the server's private database.

---

## Reference: the original plan


**The list:** 1,048 SUSU guests from OpenTable Guest Center, **all opted in to marketing from SUSU**. Segment files (they contain guests' details, so they're **not** stored in this repository; keep them private):

| File | Guests | Who |
|---|---|---|
| `vip_regulars.csv` | 63 | 2+ visits, or tagged VIP / investor / blogger / friend of the owners or staff |
| `visited_once.csv` | 633 | Dined once |
| `never_visited.csv` | 352 | Reserved or signed up but no completed visit |
| `upcoming_reservations.csv` | 35 | Have a reservation coming up (overlaps with the groups above) |
| `all_susu_guests.csv` | 1,048 | Everyone, with a Segment column |

## The rules that make this work
1. **It must come from SUSU.** Guests agreed to hear from SUSU, not from Gianni or Osteria Sfida. Send from SUSU's email tool, with SUSU's name as the sender and SUSU's unsubscribe link. That's what the law (CAN-SPAM) and the opt-in cover. It's also what gets opened: people open email from a restaurant they've eaten at.
2. **Never send it from a personal Gmail or BCC.** 1,000 recipients from a personal inbox lands in spam, hits Gmail's daily sending limits, and can get the account flagged.
3. **Don't text these numbers.** The opt-in is for email marketing, not texts.

## Which tool sends it
- **First choice: OpenTable's own email marketing, if SUSU's plan includes it** (Guest Center → Marketing). The list is already there, and it sends as SUSU.
- **Otherwise:** import `all_susu_guests.csv` into whatever SUSU already uses (Mailchimp, Brevo, Toast, SevenRooms…). Free plans are often capped at a few hundred contacts, so 1,048 may need a paid month. Map: First Name → first name, Email → email, Segment → a tag.
- **Email design:** `campaign/email/susu-invite.html` (paste in as custom HTML). Replace `{{FIRST_NAME}}` with the tool's first-name merge tag (Mailchimp `*|FNAME|*`) and `{{UNSUBSCRIBE}}` with its unsubscribe tag (Mailchimp `*|UNSUB|*`). The images load from the website, so nothing needs uploading.
- **Tracking:** the button links to `…/?ref=susu-email…`, so bookings from the email show as **"susu email"** in `/admin` → Where bookings came from, separate from SUSU's Instagram (`?ref=susu`).

## The sequence

### 1. VIPs and regulars: personal notes (Monday morning, before the big send)
63 guests. The owners send these **one by one** from their own email. Short, personal and from a person, these get far more replies than a newsletter.
> Hi [name], this one's just for a few of our regulars before we send it to everyone. On Sunday, Dec 6, we're handing our kitchen to our friend Chef Gianni Secchi (trained at Rezdôra in New York with his brother Stefano) for one night: seven Sardinian courses, 100 seats. We'd love to have you there. Details and booking: https://sfidachicago.github.io/Sfida-event-campaign/?ref=susu-email . Hope to see you, [owner name]

### 2. Main invitation: Monday, Nov 30, 10–11 AM Chicago time
To `visited_once` + `never_visited` (985). Use the HTML email.
- **Sender name:** `SUSU`. **Reply-to:** the owners' address.
- **Subject (A/B test it if the tool allows; otherwise use the first):**
  - A: `One night only: Chef Gianni Secchi takes over our kitchen`
  - B: `Our kitchen, one night, seven courses from Sardinia`
- **Preview text:** `Sunday, Dec 6. Two seatings, 100 seats.`

### 3. Reminder: Thursday, Dec 3, 6 PM
To **everyone from send 2 who hasn't booked**. Use a **new subject** for people who didn't open.
- **Subject:** `The chef's name on the menu (and why it's there)`
- **Body** (short; reuse the template and replace the main paragraph):
> Hi {{FIRST_NAME}}, quick note about Sunday's dinner with Chef Gianni Secchi. One of his pastas is named after the chef he cooked under in Sardinia, Simone Brunelli: a lobster flavor Gianni chased for ten years before finding it again in his brother's kitchen at Rezdôra. The other is porcini and pecorino sardo, with orange zest the way his Zia Anna made it. Booking closes Sunday at 3 PM. [Reserve your seat]

### 4. Last call: Saturday, Dec 5, 10 AM
To everyone who still hasn't booked.
- **Subject:** `Tomorrow night at SUSU`
- **Body:**
> Hi {{FIRST_NAME}}, it's tomorrow: seven courses from Sardinia by Chef Gianni Secchi, 5:00 or 7:30 PM. Booking closes Sunday at 3 PM. [Reserve your seat]

Use the real seat count only if it's low ("only 14 seats left at 7:30"): check `/admin` that morning.

### Leaving out people who already booked (before sends 3 and 4)
`/admin` → **Spreadsheet** downloads everyone who booked, with their email. In the email tool, upload that list as a segment to **exclude** (or tag them "booked"), so bookers don't get "last call" emails.

## The 35 guests with an upcoming reservation
- **Staff mention it at the table:** *"Have you heard about Sunday the 6th? Our friend Chef Gianni Secchi is taking over the kitchen for one night."* Then leave the table card (`campaign/kit/susu-table-card.pdf`).
- **They're on the email too.** Being invited both ways is fine.

## What good looks like
For a restaurant's own guests, a one-off event email typically gets opened by roughly a third or more of recipients, and a few percent click through. With 985 recipients plus the personal notes, **10–25 seats from this list** is a realistic target. Check `/admin` → "susu email" after each send.

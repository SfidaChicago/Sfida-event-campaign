# SUSU guest list: email plan for the Dec 6 dinner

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

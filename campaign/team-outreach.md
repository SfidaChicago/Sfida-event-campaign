# Team outreach list

**https://sfida-booking.onrender.com/team**

One shared list for Gianni and every partner to invite people to the Dec 6 dinner. Each person on the list is checked against the paid Stripe bookings, so anyone who books shows as **Booked** and drops off everyone's follow-up list without anyone touching it.

## How it works
- **No sign-in: everyone opens it from a private link.** The device remembers it afterwards, so `/team` opens straight away.
  - **Gianni:** `https://sfida-booking.onrender.com/team#key=` followed by your `ADMIN_KEY`. Or simply open `/team` on a phone or computer where the guest list has already opened. Once inside, **Copy my link** copies your exact link to keep or bookmark.
  - **Each partner:** a short link like `https://sfida-booking.onrender.com/team/mG4sFuyNyVVN`, created under **Partners and their access codes**. They see and message only the people they added. Removing a partner turns their link off. If two people add the same person, the second gets a warning saying who already has them.
- **Add people** one at a time, or paste a whole list (one per line: `Name, phone, email, @instagram`).
- **Message today** shows who to contact today: new people first, then anyone whose follow-up date has come and who still hasn't booked. Table captains come first.
- **One tap to send:** **Text**, **WhatsApp**, **Email** and **Instagram DM** open the partner's own phone with the message already written and personalized: first name, plus a booking link that tracks which partner sent it. Tapping marks them as messaged and schedules a follow-up in 2 days. **Mark messaged** does the same if you reached them another way.
- **The wording changes by stage:** a first invite (Gianni's version, the partner version, or the table-captain ask), then a follow-up, then a last call from Friday, Dec 4. Gianni can edit all of it under **Message wording**.
- **Message from:** every contact belongs to a sender, which decides whose list they're on and which wording they get. When Gianni adds someone (or pastes a list), he picks **Message from**: himself or a partner, such as SUSU. Any contact can be moved later from its details. Partners' contacts are always from them.
- **Wording per sender:** under **Message wording**, Gianni picks a sender (himself or any partner) and edits their four messages: first message, table-captain ask, follow-up and last call. Each partner sees **Your message wording** and can edit their own, so SUSU can write in its own voice ("all of us at SUSU…"). Leave a box empty to go back to the standard wording. Placeholders: `{first}`, `{link}`, `{sender}`.
- **Download:** **Download list** gives a spreadsheet (CSV: contact details, who it's from, status, booked or not, seating, follow-up date, notes). **Save to phone contacts** gives a .vcf file you can open on a phone or import into Google/iCloud Contacts. Partners download only their own; Gianni downloads everyone's, or one person's when the "Everyone's contacts" filter is set.
- **Status, follow-up date and details** under each name: Maybe, Said yes (not booked yet), Can't make it, a custom follow-up date, a note, or remove them.

### Why texts aren't sent automatically
Automated texts in the US need carrier registration (A2P 10DLC, typically 1–3 weeks) and prior consent from each recipient under the TCPA. A pre-written text that the partner sends from their own phone needs neither, and a message from someone they know gets far more replies.

## Automatic emails and the 9 AM reminder (needs email set up, below)
Every morning at 9 AM Chicago time:
1. **A reminder to each partner** (to the email on their partner entry) and to Gianni, listing who to message today. People who booked are left out.
2. **If automatic emails are on** (switch under **Automatic emails and reminders**): people marked "OK to send automatic email follow-ups", who were messaged at least 2 days ago and still haven't booked, get one email from Gianni's address. Each person gets two at most; from Friday it becomes a last call. If a partner added them, the email opens with "[Partner] passed me your name". Every email carries the restaurant's address and an unsubscribe link (CAN-SPAM). Only tick the box for people who know you or the partner.

**Run today's emails now** sends them immediately (useful for a first test).

## One-time setup in Render (Gianni)

### 1. Persistent disk (required before anyone adds names)
The list is saved on a small disk. Without it, names are wiped on every deploy. The page shows a red warning until the disk is in place.
1. Render → **sfida-booking** → **Disks**. If you see `outreach-data` mounted at `/var/data`, you're done. The Blueprint adds it on its own once you approve the sync.
2. If it isn't there: **Add disk** → Name `outreach-data`, Mount path `/var/data`, Size `1 GB` → Save. About $0.25 a month. Render redeploys, so booking pauses for a few seconds.
3. **Environment**: check that `OUTREACH_DB` = `/var/data/outreach.db` exists, and add it if not.

### 2. Email (optional, for the 9 AM reminders and automatic follow-ups)
Uses Gianni's Gmail:
1. Turn on **2-Step Verification** for the Google account (myaccount.google.com → Security).
2. Create an **App password**: myaccount.google.com → Security → 2-Step Verification → **App passwords** → name it `Sfida` → copy the 16-character password.
3. In Render → **Environment** add:
   - `SMTP_USER` = your Gmail address
   - `SMTP_PASS` = the app password (no spaces)
   - `SMTP_FROM` = `Gianni Secchi <your Gmail address>`
   - optional `DIGEST_TO` = where Gianni's own daily reminder goes (defaults to the Gmail)
4. Save (Render redeploys). On the team page, the email section now shows the on/off switch.

Gmail sends up to about 500 emails a day from a personal account, far more than this list needs.

### 3. Add partners
On the team page → **Partners and their access codes** → add, for example, "SUSU" with the owners' email → **Copy link** → send it to them privately (text or DM). The link opens their list straight away.

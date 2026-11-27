# Instagram auto-reply flows (ManyChat)

Goal: anyone who shows interest gets the booking link within seconds and is added to your list for future dinners.

**Setup:** create a ManyChat account, connect @giannisecchi1, then build the flows below. On the free plan you can use the keyword trigger and comment trigger. Collecting emails and phone numbers into a list needs ManyChat Pro (about $15/month).

## Triggers
- A DM containing **SFIDA**
- A comment containing **SFIDA** on the promo reel or any dinner post (auto-reply publicly: "Sent you the details 🍷", then DM)
- A reply to your story containing **SFIDA**

## Flow 1: Booking link (fires on any trigger)

> Ciao! Thanks for your interest. On **Sunday, December 6** I'm cooking seven courses from Sardinia, where my family is from, made with what I learned in my brother Stefano's kitchen at Michelin-starred Rezdôra. 🇮🇹
>
> 5:00 or 7:30 PM, 50 seats each. $120, or $170 with wine pairing.
>
> Everything you need, including how booking works step by step, is here:
> [Button: See the menu & reserve] → tinyurl.com/OsteriaSfida

Then wait 2 seconds:

> Quick questions people ask:
> [Button: Why two seatings?] [Button: What's the $40 deposit?] [Button: Allergies]

**Why two seatings?**
> They're two seatings of the same dinner: 5:00 PM and 7:30 PM, with 50 seats at each. Both get the full menu, so pick whichever time works for you.

**What's the $40 deposit?**
> It's $40 per booking, not per guest. It holds your table, comes off your bill on the night, and is non-refundable. After that you choose $120 or $170 with wine, so we can order exactly what's needed.

**Allergies**
> Tell me what you need here and Chef Gianni will reply personally. → (hand off to a human)

## Flow 2: Join the list (sent right after Flow 1)

> Want first access to future dinners before they're announced publicly? Drop your email and you're on the list.
> [Collect email → tag: sfida_list]

## Flow 3: Follow-up (24 hours later, only if they haven't clicked Reserve)

> Seats for Sunday, December 6 are going. Here's the link again whenever you're ready: [Button: Reserve your seat]
>
> Any question at all, just reply here.

## Flow 4: Last call (Friday, December 4, to everyone tagged as interested who hasn't booked)

> Last call for Sunday's Sardinian dinner at Osteria Sfida. [X] seats left. [Button: Reserve]

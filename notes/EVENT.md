# The Sphere Wellness Carnival — event page

A one-off page for the evening on Sunday 20 December 2026, living at **`/carnival/`** on the existing
site. No subdomain, no server, no second host.

## Where everything lives

| What | File |
|---|---|
| Every fact and switch (date, venue, price, payment, refund text) | `data/event.json` |
| Page layout and copy (copy is word for word from `preview.html`) | `scripts/build_event.py` |
| Page styles and behaviour | `templates/event/event.css`, `templates/event/event.js` |
| Homepage entry popup layout, styles and behaviour | `scripts/premium.py`, `templates/premium.css`, `templates/motion.js` |
| Generated output | `dist/carnival/` |

`python3 scripts/build_site.py` builds it with the rest of the site. The homepage gets an entry
popup and a seasonal Carnival navigation link on desktop and mobile. Both expire after December
using `promotion_until`, even if nobody rebuilds. The permanent homepage has no event section.

## Page layout (4 October 2026)

Follows the pattern ticketed event pages share (Luma, Eventbrite, District): the first screen carries the
date, time, venue, who it is for, the price and the booking button in one card, so a visitor can book
without scrolling. Then the preview's section links (Experience, Schedule, Tickets, FAQs), the
introduction, the experiences as icon cards, the hour-by-hour timeline, *Who is it for* (moved before
the price to answer doubts first), the ticket, questions and the closing invitation. Item titles are in
plain type for quick scanning; the script face is kept for headline accents. The booking bar appears
once the opening card scrolls away and, on wide screens, also carries the section links.

## Programme and artists (24 November 2026)

From the club's December poster: the evening runs **2:30 PM – 10:00 PM** and the programme is Inauguration &
Foundation, Yoga & Breathwork, Sound Healing, Wellness Speech, Tribal Fusion Dance, Cacao Ceremony, Ecstatic Dance,
Dinner (no per-item times, so none are shown). Fire Ceremony, DJ party and the nutrition talk are gone.

Two artists, `PERFORMERS` in `scripts/build_event.py`: **Alena Gukina** (tribal fusion dance with fire, performance and
workshop) and **Deepa** (cacao ceremony, then ecstatic dance). Their descriptions (the club's wording, 26 November 2026)
are in `bio`, one string per paragraph. The section has a plain dark background (no glow) and each caption sits under
its photograph rather than over a dark fade (27 November 2026, at the client's request). Their photographs (from the club, 24 November 2026) are `dist/assets/artists/alena-gukina.jpg` and `deepa.jpg`
(1200 × 1500, plus `-600` copies for phones); originals `Alena.jpeg` and `Fire Rani.HEIC` in the project folder. For mouse users the page has a glowing circular cursor with a short fading trail (end of `templates/event/event.js`; styles at the end of `event.css`).
See `research_notes/Carnival artists page/references.md`.

## Booking modes

The page picks its mode from `data/event.json`:

| Setting | What visitors see |
|---|---|
| nothing set (now) | The ticket card shows the preview's own line, "Payment and ticketing link will be available at checkout." No button |
| `razorpay_button_id` | **Recommended.** Razorpay's checkout opens on top of the Sphere page |
| `payment_url` | Every Book button goes to a hosted Razorpay Payment Page |
| `payment_url` + `booking_api: "preview"` / `"on"` | Book buttons open a ticket-count dialog; our server creates that booking's own Razorpay link so the sale can be reported to Meta. `preview` runs only at `/carnival/?booking=preview`. See `notes/BOOKINGS.md` |
| `payment_url` + `booking_api: "page"` (**now**, 26 November 2026) | Book buttons open the ticket-count dialog; Continue goes to the club's Razorpay Payment Page (`payment_page.url`) with that count filled in (`?ticket_cost=N`), where Razorpay asks for name, email and phone. No server involved and no Meta consent box. Sales are reported to Meta by our server from Razorpay's payment notice, once `meta_sharing` is on (see below) |
| after 10 PM on the 20th | Automatic: every booking button and the booking bar disappear |

## Payment Page mode (26 November 2026)

At the client's request the dialog now sends guests to `https://pages.razorpay.com/metasphere` instead of a
per-booking link. Notes:

- Use the `pages.razorpay.com` address: the `rzp.io/rzp/metasphere` short link drops `?ticket_cost=N`.
- `ticket_cost` is Razorpay's name for the page's "Ticket Cost" item. If the item is renamed, update
  `payment_page.quantity_param` or guests arrive with 1 ticket.
- **Meta:** the server reports Payment Page sales from Razorpay's payment notice, with hashed email, phone
  and name, once `payment_page.meta_sharing` is switched on. See `notes/BOOKINGS.md`, "Payment Page sales".
- **Return to the site:** set in Razorpay (Payment Page → Settings → after payment, redirect to
  `https://spherewellness.in/carnival/booked/`). That page shows a plain thank-you for these guests and
  sends nothing to Meta, because a redirect alone does not prove payment.
- `booking_api: "on"` brings back the per-booking flow unchanged.

## When the client sends the payment link

One command, run from the project folder, then deploy `dist/` as usual:

```bash
python3 scripts/set_payment.py "PASTE-THE-LINK-HERE"
```

It accepts whatever Razorpay (or another provider) gives them:

- **A payment link or Payment Page URL** (`https://rzp.io/...`, `https://pages.razorpay.com/...`, or any
  `https://` link): every booking button on the page (header, hero, ticket card, closing section and
  the follow-along bar) goes straight to it.
- **A Razorpay Payment Button** (the embed code, or just its `pl_...` id): Razorpay's own button
  appears in the ticket card and checkout opens on top of the page.

It refuses anything that is not a secure `https://` link, and prints how many buttons it connected.
`python3 scripts/set_payment.py --off` goes back to "Payment and ticketing link will be available at
checkout." The link is stored in `data/event.json` (`payment_url` / `razorpay_button_id`).

## One-time Razorpay setup (the club does this in the dashboard; no code)

1. **Open a Razorpay account and finish KYC now.** Activation needs business documents and can take
   several working days; live payments cannot start before it clears.
2. In **Account & Settings → Branding**, upload the circle logo and set the brand colour to
   `#834C4D` (Deep Terracotta), so checkout matches the site.
3. **Payment Button → Create → Quick Pay / custom.** Set:
   - Button label: `Book your place`, theme **Brand Color**.
   - Amount field: **Item with Quantity**, name `Entry ticket`, price ₹2,899, stock **limited** to
     the venue capacity. Stock is what stops overselling.
   - Customer details: name, email, phone (label it *WhatsApp*). Add a field for guest names if
     couples book two tickets.
   - Receipts on. After payment: show Razorpay's own success message (the site has no
     confirmation page, because the preview has no copy for one).
4. Run `python3 scripts/set_payment.py` with the button's embed code or `pl_…` id (see above), then deploy.
5. Make one real ₹1 test (temporarily change the price), refund it from the dashboard, then set the
   price back. When stock runs out, Razorpay deactivates the button on its own.

The **attendee list** for the door is the button's payments in the Razorpay dashboard, exportable
as a spreadsheet.

**Gateway fee:** the page no longer says "+ applicable fee" (removed 13 October 2026 at the club's request), so
the ticket shows the price alone. Whether Razorpay's fee comes out of the ticket price or is added for the
customer is decided by the account's convenience-fee setting; ask Razorpay support. `price_note` in
`data/event.json` can carry a short line again if the club wants one.

## Content rule

Every visible word on the page comes from `preview.html`. Anything new — refund wording, a couple
price, a confirmation message — should come from the club before it goes on the page.

## Still to confirm with the club

- **Audience:** women only (confirmed 13 October 2026), so there is no couple price.
- **Refunds and transfers:** put the policy in `refund_policy`; it then appears as a question in the
  FAQ. It is deliberately not shown until it exists.
- **Capacity**, for the Razorpay stock limit.

## Independent Carnival hero montage

The essentials below the film now have a larger sage panel, visible WHEN/WHERE/WHO labels,
and a contrasting terracotta ticket block with a prominent price and reservation link. On phones
the facts and ticket block stack. The reservation link still leads to the booking-soon section until
the client supplies a checkout URL.

Carnival uses its own desktop and phone montages of past Sphere gatherings. Its clip selection
is separate from the homepage, recorded in `data/montage-carnival.json`. These are previews of
the club experience, not footage of the upcoming event.

1. Keep supplied clips in `media/home/raw/` (git-ignored). Select reviewed intervals in the manifest.
2. Run `python3 scripts/build_montage.py carnival`, then `python3 scripts/build_site.py`.
3. Run `python3 scripts/check_montages.py` alongside the content and SEO checks.

Reviewed clips have longer holds and slightly slower playback, with one-second crossfades
between shots and across the loop boundary. Output is in `dist/assets/montage-carnival/`:
1600 × 900 desktop and 720 × 1280 phone, each with MP4, WebM and a matching first-frame poster.
Intervals that exceed their original footage are rejected rather than frozen at the end.

On the page the video starts muted and silent, has a Pause button, rests when scrolled out of view,
and does not play at all for visitors whose phones ask for reduced motion or data saving. They see
the first frame as a still. URLs include content hashes so returning visitors receive updated cuts.

**Footage to ask the club for:** vertical phone clips, held still for 5 seconds or more, of previous
gatherings — breathwork, sound bowls, food, people talking or dancing. Centre the subject, because
landscape clips are cropped at the sides. **Anyone recognisable must have agreed to appear on a
public web page.**

## After the event

The current carnival design uses its independent responsive montage with a short cinematic opening,
then a fact row, three editorial photos, the evening schedule, tickets and FAQs. Reveals respect
reduced-motion preferences. The filled header action remains visible on phones. Until the client
supplies a payment link, ticket actions lead to the ticket section with a booking-soon notice.

The seasonal homepage entry popup expires automatically on 1 January 2027 at midnight India time,
using `promotion_until` in `data/event.json`. It appears once per tab session, links to the event
landing page and can be dismissed. A seasonal Carnival link is present in desktop and mobile
navigation, expires at the same time, and points to `/carnival/`. No permanent homepage event
section is present.

**Retired on 22 December 2026.** `"retired": true` in `data/event.json`, then `python3 scripts/build_site.py`,
then deploy. Keep `data/event.json`: the booking server reads it to recognise carnival payments.
`/carnival/`, `/carnival/booked/` and `/terms/` become a redirect to the homepage so links
shared on WhatsApp and Instagram still land somewhere; the homepage mentions and sitemap entry are
gone. `templates/event/` can stay as the starting point for the next event.

## Sources

- [Razorpay Payment Button FAQs](https://razorpay.com/docs/payments/payment-button/faqs/) — brand colour theme, item with quantity, stock, settlement.
- [Create a Razorpay Payment Page](https://razorpay.com/docs/payments/payment-pages/create/) — stock, min/max quantity, expiry, redirect after payment.
- [Customise Payment Pages](https://razorpay.com/docs/payments/payment-pages/customise/) — pre-filled fields.

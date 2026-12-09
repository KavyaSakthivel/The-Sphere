// One-off catch-up for Payment Page sales the server never heard about, or recorded but never sent to Meta
// (until 10 December 2026 the thank-you page could not send them either). Run with
// `npm run bookings -- backfill-page` on the host where the environment variables are set.
//
// It asks Razorpay's API, authenticated with our own key, for every payment of the last few days. That answer
// is as trustworthy as a signed webhook, so each payment goes through exactly the webhook's own checks
// (handleEvent → handlePagePayment): only payments for the club's Payment Page, captured, in INR, a whole
// number of tickets. Then the usual Meta delivery runs, which sends only guests who answered Yes, uses the
// same event id as always (so Meta keeps one Purchase per sale), and marks anything older than Meta's seven
// days as expired. Nothing new is decided here.
//
// `preview` (the default) runs all of that against a throwaway in-memory store and a Meta stand-in, and
// changes nothing. Output lists payment ids, dates and outcomes, never names, emails or phone numbers.
const { META_WINDOW_MS } = require('./store');

// Meta needs time to accept the event, so stop an hour short of its seven-day limit.
const LOOKBACK_MS = META_WINDOW_MS - 3600 * 1000;

async function backfillPagePayments({ razorpay, api, store, now = Date.now(), log = () => {} }) {
  const from = (now - LOOKBACK_MS) / 1000, to = now / 1000;
  const payments = (await razorpay.listPayments({ from, to })).filter(p => p && p.status === 'captured');
  const rows = [];
  for (const payment of payments) {
    const row = { payment: payment.id, paidAt: new Date(Number(payment.created_at) * 1000).toISOString() };
    const existing = store ? await store.getBooking(`PP-${payment.id}`) : null;
    if (existing && existing.metaStatus === 'sent') { rows.push({ ...row, outcome: 'already_sent' }); continue; }
    let order = null;
    if (payment.order_id) {
      try { order = await razorpay.fetchOrder(payment.order_id); } catch (err) { log('warn', 'backfill_order_unavailable', { payment: payment.id, error: err.message }); }
    }
    const result = await api.handleEvent({ event: 'payment.captured', payload: { payment: { entity: payment }, ...(order ? { order: { entity: order } } : {}) } });
    row.outcome = result.outcome;
    if (result.bookingId) row.meta = await api.deliver(result.bookingId);
    rows.push(row);
  }
  const count = key => rows.reduce((n, r) => ((n[r[key] || '-'] = (n[r[key] || '-'] || 0) + 1), n), {});
  return { since: new Date(from * 1000).toISOString(), captured: payments.length, outcomes: count('outcome'), meta: count('meta'), rows };
}

module.exports = { backfillPagePayments, LOOKBACK_MS };

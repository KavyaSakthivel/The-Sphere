// The booking API, mounted by server.js under /api/.
//
//   POST /api/bookings                 the carnival page asks for a payment link for n tickets
//   POST /api/webhooks/razorpay        Razorpay reports a paid, expired or cancelled link, or a payment on the
//                                      club's Payment Page (payment.captured / order.paid)
//   GET  /api/health                   is the API up (no configuration details are exposed)
//
// A Purchase reaches Meta only after Razorpay's signed webhook says the link is paid and the amount,
// currency and booking all match what this server created. Website bookings are the only ones
// reported: links made in the Razorpay dashboard or QR payments are recognised and ignored. Sales on the club's
// own Payment Page (data/event.json payment_page) are reported too, from Razorpay's signed payment notice.
const crypto = require('crypto');
const { problems } = require('./config');
const { verifyWebhookSignature, isUncertain } = require('./razorpay');
const { purchaseEvent, hashEmail, hashPhone, hashName } = require('./meta');
const { META_MAX_ATTEMPTS, META_WINDOW_MS } = require('./store');
const PAYMENT_ID = /^pay_[A-Za-z0-9]{6,40}$/;

const BOOKING_BODY_LIMIT = 4 * 1024;
const WEBHOOK_BODY_LIMIT = 1024 * 1024;
const SENDING_STALE_MS = 2 * 60 * 1000;
// Wait before retry n (1-based) after a failed Meta delivery.
const RETRY_DELAYS_MS = [0, 60e3, 5 * 60e3, 15 * 60e3, 30 * 60e3, 60 * 60e3, 2 * 3600e3, 4 * 3600e3];

class HttpError extends Error { constructor(status, code, message) { super(message || code); this.status = status; this.code = code; } }

function readBody(req, limit) {
  return new Promise((resolve, reject) => {
    const chunks = []; let size = 0;
    req.on('data', chunk => {
      size += chunk.length;
      if (size > limit) { reject(new HttpError(413, 'too_large')); req.destroy(); return; }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function sendJson(res, status, body, extra = {}) {
  const text = JSON.stringify(body);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Content-Length': Buffer.byteLength(text), ...extra,
  });
  res.end(text);
}

function parseCookies(header) {
  const out = {};
  for (const part of String(header || '').split(';')) {
    const i = part.indexOf('=');
    if (i > 0) { try { out[part.slice(0, i).trim()] = decodeURIComponent(part.slice(i + 1).trim()); } catch { /* skip malformed */ } }
  }
  return out;
}

function clientIp(req, trustProxy) {
  const forwarded = trustProxy && String(req.headers['x-forwarded-for'] || '').split(',')[0].trim();
  const ip = forwarded || req.socket.remoteAddress || '';
  return ip.replace(/^::ffff:/, '').slice(0, 64) || null;
}

// Booking ids: readable, unguessable, and valid as a Razorpay reference_id (at most 40 characters).
const ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';
function bookingId(now) {
  const bytes = crypto.randomBytes(10);
  let s = '';
  for (const b of bytes) s += ALPHABET[b % ALPHABET.length];
  return `SPH-${new Date(now).toISOString().slice(2, 10).replace(/-/g, '')}-${s}`;
}

const FBP = /^fb\.[0-2]\.\d{10,13}\.\d{1,30}$/;
const FBC = /^fb\.[0-2]\.\d{10,13}\.[\w-]{1,480}$/;
const FBCLID = /^[\w-]{1,480}$/;
// The page's retry key (a random UUID): every attempt at one selection carries the same key.
const REQUEST_KEY = /^[A-Za-z0-9_-]{16,64}$/;
// A booking found again by its retry key is handed back only while its link has this long left to run.
const REUSE_MARGIN_MS = 2 * 60e3;

// Fixed-window limits: per address, and for the whole site so a botnet cannot mint links without end.
function rateLimiter({ perIp = 10, global = 300, windowMs = 10 * 60e3 } = {}) {
  let windowStart = 0, total = 0, counts = new Map();
  return (ip, now) => {
    if (now - windowStart > windowMs) { windowStart = now; total = 0; counts = new Map(); }
    const n = (counts.get(ip) || 0) + 1;
    counts.set(ip, n); total += 1;
    return n <= perIp && total <= global;
  };
}

const BOOKING_ID = /^SPH-\d{6}-[2-9A-Z]{10}$/;
const LINK_ID = /^plink_[A-Za-z0-9]{6,40}$/;

function createApi({ config, store, razorpay, meta, now = () => Date.now(), log = defaultLog, limiter = rateLimiter(),
  confirmLimiter = rateLimiter({ perIp: 120, global: 3000 }) }) {
  const issues = problems(config);
  const bookingsOpen = config.bookingsEnabled && issues.blocking.length === 0;
  const event = config.event;

  // ------------------------------------------------------------ POST /api/bookings
  async function createBooking(req, res) {
    const t = now();
    if (!bookingsOpen) throw new HttpError(503, 'bookings_unavailable');
    if (t > event.end) throw new HttpError(410, 'event_over');

    // Only the site's own pages may ask for links: browsers always send Origin on a POST fetch.
    const origin = req.headers.origin;
    if (!origin || !config.allowedOrigins.includes(origin)) throw new HttpError(403, 'origin_not_allowed');
    if (!/^application\/json\b/i.test(req.headers['content-type'] || '')) throw new HttpError(415, 'json_required');

    const ip = clientIp(req, config.trustProxy);
    if (!limiter(ip || 'unknown', t)) throw new HttpError(429, 'too_many_requests');

    let input;
    try { input = JSON.parse((await readBody(req, BOOKING_BODY_LIMIT)).toString('utf8')); } catch (e) { if (e instanceof HttpError) throw e; throw new HttpError(400, 'invalid_json'); }
    const quantity = input?.quantity;
    if (typeof quantity !== 'number' || !Number.isInteger(quantity) || quantity < 1 || quantity > event.maxPerBooking) throw new HttpError(400, 'invalid_quantity');
    const consent = input.consent === true;
    let requestKey = null;
    if (input.requestKey != null) {
      if (typeof input.requestKey !== 'string' || !REQUEST_KEY.test(input.requestKey)) throw new HttpError(400, 'invalid_request_key');
      requestKey = input.requestKey;
      // A repeat of a request already made (its answer was lost, or the guest pressed again): same booking.
      const existing = await store.getBookingByRequestKey(requestKey);
      if (existing) return resumeBooking(res, existing, { quantity, consent });
    }

    if (event.websiteTicketLimit != null) {
      const taken = await store.countActiveTickets(event.slug, t);
      if (taken + quantity > event.websiteTicketLimit) throw new HttpError(409, 'sold_out');
    }

    // Meta's browser identifiers, read from the first-party cookies the pixel sets. Kept only with consent.
    let fbp = null, fbc = null;
    if (consent) {
      const cookies = parseCookies(req.headers.cookie);
      if (FBP.test(cookies._fbp || '')) fbp = cookies._fbp;
      if (FBC.test(cookies._fbc || '')) fbc = cookies._fbc;
      else if (typeof input.fbclid === 'string' && FBCLID.test(input.fbclid)) fbc = `fb.1.${t}.${input.fbclid}`;
    }

    // The price always comes from data/event.json on the server, never from the browser.
    const expiresAt = t + config.bookingTtlMinutes * 60e3;
    let booking;
    try {
      booking = await store.insertBooking({
        id: bookingId(t), eventSlug: event.slug, quantity, unitPricePaise: event.unitPricePaise,
        amountPaise: event.unitPricePaise * quantity, consent, fbp, fbc,
        clientIp: consent ? ip : null, userAgent: String(req.headers['user-agent'] || '').slice(0, 512) || null,
        createdAt: t, expiresAt, requestKey,
      });
    } catch (err) {
      // The same key arrived twice at once and the other request won: answer with its booking.
      if (err.code === 'DUPLICATE_REQUEST_KEY') return resumeBooking(res, await store.getBookingByRequestKey(requestKey), { quantity, consent });
      throw err;
    }

    const link = await obtainLink(booking, { expiresAt, lookFirst: false });
    log('info', 'booking_created', { booking: booking.id, quantity, consent, link: link.id });
    sendBooking(res, 201, booking, link.short_url);
  }

  function sendBooking(res, status, booking, url) {
    sendJson(res, status, { bookingId: booking.id, url, amount: booking.amountPaise / 100, currency: 'INR' });
  }

  // A request carrying a retry key that already has a booking. The original selection stands: a different
  // ticket count or consent answer is a new booking with a new key, never a change to this one, so consent
  // given or withheld is never carried over to something the guest did not agree to.
  async function resumeBooking(res, booking, { quantity, consent }) {
    if (booking.quantity !== quantity || booking.consent !== consent) throw new HttpError(409, 'request_key_mismatch');
    // Paid, closed, failed or about to expire: the page starts again with a new key.
    if (booking.status !== 'created' || booking.expiresAt - now() < REUSE_MARGIN_MS) throw new HttpError(409, 'request_key_used');
    if (booking.paymentLinkId) {
      log('info', 'booking_repeated', { booking: booking.id, link: booking.paymentLinkId });
      sendBooking(res, 200, booking, booking.paymentLinkUrl);
      return;
    }
    // No link recorded: an earlier attempt lost Razorpay's answer, or a request with this key is still waiting for it.
    const link = await obtainLink(booking, { expiresAt: now() + config.bookingTtlMinutes * 60e3, lookFirst: true });
    log('info', 'booking_recovered', { booking: booking.id, link: link.id });
    sendBooking(res, 200, booking, link.short_url);
  }

  // Razorpay accepts each reference_id (our booking id) once and can be asked for the link by it, so a link
  // whose creation answer was lost is found again rather than made twice.
  async function findLink(booking) {
    const found = await razorpay.findPaymentLinksByReference(booking.id);
    return found.find(l => l.reference_id === booking.id && l.notes?.source === 'website' && l.status === 'created' &&
      Number(l.amount) === booking.amountPaise && l.currency === 'INR' && l.short_url) || null;
  }

  async function adopt(booking, link) {
    const expiresAt = Number(link.expire_by) ? Number(link.expire_by) * 1000 : null;
    if (await store.attachPaymentLink(booking.id, link.id, link.short_url, expiresAt)) return link;
    // Another request attached a different link first (Razorpay's one-link-per-reference rule makes this
    // unexpected); the booking keeps that one.
    const current = await store.getBooking(booking.id);
    return { id: current.paymentLinkId, short_url: current.paymentLinkUrl };
  }

  async function obtainLink(booking, { expiresAt, lookFirst }) {
    const keyed = !!booking.requestKey;
    const unsure = err => {
      // The link may or may not exist. With a retry key the booking stays open, and the page's next attempt
      // finds the link by reference or creates it. Without one, nothing can come back for it.
      log('error', 'payment_link_uncertain', { booking: booking.id, error: err.message, recoverable: keyed });
      return (keyed ? Promise.resolve() : store.markFailed(booking.id)).then(() => { throw new HttpError(502, 'payment_link_failed'); });
    };
    const failed = async err => {
      await store.markFailed(booking.id);
      log('error', 'payment_link_failed', { booking: booking.id, error: err.message });
      throw new HttpError(502, 'payment_link_failed');
    };

    if (lookFirst) {
      let found;
      try { found = await findLink(booking); } catch (err) { return unsure(err); }
      if (found) return adopt(booking, found);
    }
    let link;
    try {
      link = await razorpay.createPaymentLink({ booking, event, expiresAt });
    } catch (err) {
      if (isUncertain(err)) return unsure(err);
      // Razorpay refuses a reference it has already used: another request for this booking got there first.
      // Any other refusal leaves nothing to find, and the booking fails as before.
      let found = null;
      try { found = await findLink(booking); } catch (lookupErr) { return unsure(lookupErr); }
      if (found) return adopt(booking, found);
      return failed(err);
    }
    return adopt(booking, { ...link, expire_by: link.expire_by || Math.floor(expiresAt / 1000) });
  }

  // ------------------------------------------------------------ GET /api/bookings/confirmation
  // The confirmation page asks whether the booking it was sent back for is paid, and whether the guest
  // agreed to share it with Meta, so it knows whether to send the browser Purchase. Read-only: arriving on
  // the page proves nothing, so only the signed webhook ever marks a booking paid. Both ids must match the
  // stored booking, and both are unguessable.
  //
  // A guest returning from the club's Payment Page brings only Razorpay's payment id (?payment=pay_...). Her
  // booking is PP-<payment id>, created by the signed payment.captured / order.paid webhook, never by this
  // request. Until that webhook has arrived the answer is 'pending', so the page keeps asking for a while.
  async function confirmation(req, res) {
    const q = new URL(req.url, 'http://x').searchParams;
    const payment = q.get('payment') || '';
    const id = payment ? `PP-${payment}` : q.get('booking') || '', link = q.get('link') || '';
    if (payment ? !PAYMENT_ID.test(payment) : !BOOKING_ID.test(id) || !LINK_ID.test(link)) throw new HttpError(400, 'invalid_request');
    if (!confirmLimiter(clientIp(req, config.trustProxy) || 'unknown', now())) throw new HttpError(429, 'too_many_requests');
    const booking = await store.getBooking(id);
    if (payment && !booking) return sendJson(res, 200, { status: 'pending' });
    if (!booking || (!payment && booking.paymentLinkId !== link)) throw new HttpError(404, 'not_found');
    const status = booking.status === 'paid' ? 'paid' : ['created', 'review'].includes(booking.status) ? 'pending' : 'closed';
    sendJson(res, 200, status === 'paid'
      ? { status, bookingId: booking.id, quantity: booking.quantity, value: booking.amountPaise / 100, unitPrice: booking.unitPricePaise / 100,
        currency: 'INR', consent: !!booking.consent, itemId: event.itemId, eventId: `purchase.${booking.id}`,
        // In Meta test mode the server's Purchase goes to Test Events; the browser pixel has no such switch,
        // so the page sends nothing rather than put a test sale in the client's real reports.
        metaTest: !!config.meta.testEventCode }
      : { status });
  }

  // ------------------------------------------------------------ POST /api/webhooks/razorpay
  async function webhook(req, res) {
    const raw = await readBody(req, WEBHOOK_BODY_LIMIT);
    const secrets = config.razorpay.webhookSecrets || [config.razorpay.webhookSecret];
    if (!secrets.some(secret => verifyWebhookSignature(raw, req.headers['x-razorpay-signature'], secret))) {
      log('warn', 'webhook_bad_signature', { ip: clientIp(req, config.trustProxy) });
      throw new HttpError(400, 'invalid_signature');
    }
    let body;
    try { body = JSON.parse(raw.toString('utf8')); } catch { throw new HttpError(400, 'invalid_json'); }
    const eventId = String(req.headers['x-razorpay-event-id'] || '').slice(0, 64) ||
      crypto.createHash('sha256').update(raw).digest('hex').slice(0, 64);

    const seen = await store.recordWebhookEvent(eventId, String(body.event || '').slice(0, 64), now());
    if (seen && seen !== 'processing' && seen !== 'error') { sendJson(res, 200, { ok: true, duplicate: true }); return; }

    let result;
    try {
      result = await handleEvent(body);
    } catch (err) {
      await store.finishWebhookEvent(eventId, 'error');
      throw err; // 500: Razorpay retries, and every step below is safe to repeat
    }
    await store.finishWebhookEvent(eventId, result.outcome);
    sendJson(res, 200, { ok: true, outcome: result.outcome });
    if (result.bookingId) setImmediate(() => deliver(result.bookingId).catch(err => log('error', 'meta_deliver_crash', { error: err.message })));
  }

  async function handleEvent(body) {
    const type = body.event;
    const linkEntity = body.payload?.payment_link?.entity;
    const page = event?.paymentPage;
    if (page && (type === 'payment.captured' || type === 'order.paid' || (type === 'payment_link.paid' && linkEntity?.id === page.id))) {
      return handlePagePayment(body, page);
    }
    if (!linkEntity?.id) return { outcome: 'ignored' };
    const booking = await store.getBookingByLink(linkEntity.id);
    // Links created in the dashboard (for WhatsApp) also fire these events; only ours are website sales.
    if (!booking || linkEntity.notes?.source !== 'website' || linkEntity.reference_id !== booking.id) {
      return { outcome: 'not_website_booking' };
    }

    if (type === 'payment_link.expired' || type === 'payment_link.cancelled') {
      await store.markClosed(linkEntity.id, type === 'payment_link.expired' ? 'expired' : 'cancelled');
      log('info', 'booking_closed', { booking: booking.id, event: type });
      return { outcome: 'closed' };
    }
    if (type !== 'payment_link.paid') return { outcome: 'ignored' };

    const payment = body.payload?.payment?.entity || {};
    // Reconcile what Razorpay says was paid with what this server asked for.
    const mismatch = [
      linkEntity.status !== 'paid' && 'link status',
      payment.status !== 'captured' && 'payment status',
      (linkEntity.currency !== 'INR' || payment.currency !== 'INR') && 'currency',
      Number(linkEntity.amount) !== booking.amountPaise && 'link amount',
      Number(linkEntity.amount_paid) !== booking.amountPaise && 'amount paid',
      !(Number(payment.amount) >= booking.amountPaise) && 'payment amount',
    ].filter(Boolean);

    const paid = {
      status: mismatch.length ? 'review' : 'paid',
      paymentId: payment.id || null,
      paidAt: now(),
      paymentTime: Number(payment.created_at) || Math.floor(now() / 1000),
      emHash: hashEmail(payment.email),
      phHash: hashPhone(payment.contact),
      metaStatus: mismatch.length ? 'skipped' : 'pending',
      metaLastError: mismatch.length ? `not sent: ${mismatch.join(', ')} did not match` : null,
    };
    const changed = await store.markPaid(booking.id, paid);
    if (mismatch.length) {
      log('error', 'payment_mismatch', { booking: booking.id, payment: payment.id, mismatch });
      return { outcome: 'review' };
    }
    if (changed) log('info', 'booking_paid', { booking: booking.id, payment: payment.id, quantity: booking.quantity, amount: booking.amountPaise / 100 });
    return { outcome: changed ? 'paid' : 'already_paid', bookingId: booking.id };
  }

  // ------------------------------------------------------------ Payment Page sales
  // The club's Razorpay Payment Page collects name, email and phone itself; nothing about the guest passes
  // through our site. Razorpay's signed payment.captured / order.paid notice is the proof of payment, and it
  // carries what the guest typed. Each payment becomes a paid booking (id PP-<payment id>), so the Meta
  // delivery, retries and one-Purchase-per-sale guarantees below apply unchanged.
  //
  // Razorpay does not document how these notices name the Payment Page, so a payment counts only if its
  // payment or order entity (or their notes) contains the page id. Every other captured payment (membership,
  // WhatsApp links, QR) is ignored. Unmatched payments log the field names present, never values, so the
  // first live sale shows where Razorpay puts the page id if it is somewhere else.
  async function handlePagePayment(body, page) {
    const payment = body.payload?.payment?.entity || {};
    const order = body.payload?.order?.entity || {};
    const link = body.payload?.payment_link?.entity || {};
    if (!PAYMENT_ID.test(payment.id || '')) return { outcome: 'ignored' };
    if (!mentions([payment, order, link], page.id)) {
      log('info', 'payment_not_page', { payment: payment.id, event: body.event, fields: fieldNames({ payment, order }) });
      return { outcome: 'not_payment_page' };
    }

    const id = `PP-${payment.id}`;
    if (await store.getBooking(id)) return { outcome: 'already_paid', bookingId: id };

    // Tickets from the order total when Razorpay sends it, else from the payment. If the account passes
    // Razorpay's convenience fee to guests, the payment is a little over the ticket total: up to 5% over is
    // accepted, and Meta is told the ticket total, not the fee.
    const paidPaise = Number(order.amount) > 0 ? Number(order.amount) : Number(payment.amount);
    const quantity = Math.floor(paidPaise / event.unitPricePaise);
    const amount = quantity * event.unitPricePaise;
    const mismatch = [
      payment.status !== 'captured' && 'payment status',
      payment.currency !== 'INR' && 'currency',
      !(quantity >= 1 && quantity <= 100 && paidPaise - amount <= amount * 0.05) && 'amount is not a whole number of tickets',
      !(Number(payment.amount) >= amount) && 'payment amount',
    ].filter(Boolean);
    if (mismatch.length) {
      log('error', 'payment_page_mismatch', { payment: payment.id, mismatch });
      return { outcome: 'review' };
    }

    const notes = { ...plainNotes(order.notes), ...plainNotes(payment.notes) };
    const answer = page.consentField ? noteFor(notes, page.consentField) : undefined;
    const consent = page.consentField ? ticked(answer) : page.metaSharing === 'notice';
    const t = now();
    try {
      await store.insertBooking({
        id, eventSlug: event.slug, quantity, unitPricePaise: event.unitPricePaise, amountPaise: amount,
        consent, createdAt: t, expiresAt: t,
      });
    } catch (err) {
      if (err.code === 'DUPLICATE_BOOKING') return { outcome: 'already_paid', bookingId: id };
      throw err;
    }
    const name = notes.name || notes.full_name || payment.card?.name || '';
    const ids = { emHash: hashEmail(payment.email || notes.email), phHash: hashPhone(payment.contact || notes.phone), ...hashName(name) };
    const changed = await store.markPaid(id, {
      status: 'paid', paymentId: payment.id, paidAt: t,
      paymentTime: Number(payment.created_at) || Math.floor(t / 1000),
      ...ids, metaStatus: 'pending', metaLastError: null,
    });
    // Which details Razorpay's notice carried (found or not, never the values), to check the first live sales.
    if (changed) log('info', 'booking_paid', { booking: id, payment: payment.id, source: 'payment_page', quantity, amount: amount / 100, consent,
      found: { email: !!ids.emHash, phone: !!ids.phHash, firstName: !!ids.fnHash, surname: !!ids.lnHash,
        consentAnswer: page.consentField ? answer !== undefined : null } });
    return { outcome: changed ? 'paid' : 'already_paid', bookingId: id };
  }

  // ------------------------------------------------------------ Meta delivery
  async function deliver(id) {
    if (!meta.configured()) return 'waiting_for_meta_config';
    const t = now();
    const booking = await store.claimMeta(id, t, SENDING_STALE_MS);
    if (!booking) return 'not_claimed';
    // Without consent we hold nothing Meta can match on, and it refuses such events, so none is sent.
    if (!booking.consent) {
      await store.finishMeta(id, { status: 'skipped', error: 'not sent: the guest did not agree to sharing with Meta' });
      log('info', 'meta_purchase_skipped', { booking: id, reason: 'no_consent' });
      return 'skipped';
    }
    if (booking.paymentTime && booking.paymentTime * 1000 < t - META_WINDOW_MS) {
      await store.finishMeta(id, { status: 'expired', error: 'older than Meta accepts (7 days)' });
      log('error', 'meta_expired', { booking: id });
      return 'expired';
    }
    try {
      const result = await meta.send([purchaseEvent(booking, event)]);
      await store.finishMeta(id, { status: 'sent', fbtraceId: result.fbtraceId });
      log('info', 'meta_purchase_sent', { booking: id, eventsReceived: result.eventsReceived, fbtrace: result.fbtraceId, test: !!config.meta.testEventCode });
      return 'sent';
    } catch (err) {
      const last = booking.metaAttempts >= META_MAX_ATTEMPTS;
      await store.finishMeta(id, { status: last ? 'abandoned' : 'failed', error: err.message, fbtraceId: err.fbtraceId });
      log('error', 'meta_purchase_failed', { booking: id, attempt: booking.metaAttempts, permanent: !!err.permanent, error: err.message, fbtrace: err.fbtraceId });
      return 'failed';
    }
  }

  // Retries anything not yet delivered (Meta down, token not yet set, a crash mid-send), with backoff.
  async function sweep({ ignoreBackoff = false } = {}) {
    const t = now();
    const due = await store.listMetaDue(t, SENDING_STALE_MS, 50);
    let sent = 0;
    for (const id of due) {
      const b = await store.getBooking(id);
      if (!ignoreBackoff && b.metaStatus === 'failed' && b.metaLastAttemptAt + (RETRY_DELAYS_MS[b.metaAttempts] ?? RETRY_DELAYS_MS.at(-1)) > t) continue;
      if ((await deliver(id)) === 'sent') sent += 1;
    }
    // Anything Meta can no longer accept: mark it, which also deletes the identifiers kept for it.
    for (const u of await store.listUnfinishedMeta(t)) {
      if (u.paymentTime && u.paymentTime * 1000 < t - META_WINDOW_MS) await store.finishMeta(u.id, { status: 'expired', error: 'older than Meta accepts (7 days)' });
    }
    return { due: due.length, sent };
  }

  // ------------------------------------------------------------ routing
  const routes = {
    'POST /api/bookings': createBooking,
    'POST /api/webhooks/razorpay': webhook,
    'GET /api/bookings/confirmation': confirmation,
    'GET /api/health': (req, res) => sendJson(res, 200, { ok: true, bookings: bookingsOpen ? 'open' : 'closed' }),
    'HEAD /api/health': (req, res) => sendJson(res, 200, {}),
  };

  async function handle(req, res, pathname) {
    const route = routes[`${req.method} ${pathname.replace(/\/+$/, '')}`];
    try {
      if (!route) {
        const known = Object.keys(routes).some(k => k.endsWith(' ' + pathname.replace(/\/+$/, '')));
        throw new HttpError(known ? 405 : 404, known ? 'method_not_allowed' : 'not_found');
      }
      await route(req, res);
    } catch (err) {
      const status = err instanceof HttpError ? err.status : 500;
      if (status === 500) log('error', 'api_error', { path: pathname, error: err.message });
      if (!res.headersSent) sendJson(res, status, { error: err instanceof HttpError ? err.code : 'server_error' });
    }
  }

  return { handle, deliver, sweep, handleEvent, bookingsOpen, issues };
}

// Whether any value in these entities (two levels deep, including notes) is exactly this id.
function mentions(entities, id) {
  const seen = (v, depth) => v === id || (depth > 0 && v && typeof v === 'object' && Object.values(v).some(x => seen(x, depth - 1)));
  return entities.some(e => seen(e, 2));
}
// The shape of a payload, for the log: field names only, never values.
function fieldNames(entities) {
  const out = {};
  for (const [name, e] of Object.entries(entities)) {
    out[name] = Object.keys(e || {}).slice(0, 60);
    const notes = plainNotes(e?.notes);
    if (Object.keys(notes).length) out[name + '.notes'] = Object.keys(notes).slice(0, 30);
  }
  return out;
}
// Razorpay sends notes as an object, or as an empty array when there are none.
const plainNotes = n => (n && typeof n === 'object' && !Array.isArray(n) ? n : {});
// A note by field name, ignoring case, spaces and punctuation: the Razorpay field's name is long
// ("spread_the_calm._we'd_love_to_share…") and a notice may carry it tidied up.
const squash = k => String(k).toLowerCase().replace(/[^a-z0-9]/g, '');
const noteFor = (notes, field) => {
  if (Object.prototype.hasOwnProperty.call(notes, field)) return notes[field];
  const want = squash(field);
  const key = Object.keys(notes).find(k => squash(k) === want);
  return key === undefined ? undefined : notes[key];
};
// The consent field on the Razorpay page (a Yes/No dropdown): only a clear yes counts. Blank, "No" or
// anything unexpected means the guest did not agree.
const ticked = v => v != null && /^(yes\b.*|true|on|1|checked)$/i.test(String(v).trim());

// One JSON line per event: easy to read in Hostinger's logs. Callers never pass secrets or raw personal data.
function defaultLog(level, msg, fields = {}) {
  const line = JSON.stringify({ t: new Date().toISOString(), level, msg, ...fields });
  (level === 'error' || level === 'warn' ? console.error : console.log)(line);
}

module.exports = { createApi, rateLimiter, parseCookies, bookingId, HttpError, defaultLog };

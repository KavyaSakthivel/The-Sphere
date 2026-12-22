"""Build the one-off event page from data/event.json, and retire it cleanly once that file says "retired": true.

All visible copy is the client's own, taken word for word from preview.html and, for the 2026 agenda, from
TheSphere_All Page new.pdf (the updated carnival information). Do not add facts here
that the client has not supplied.

Everything the event adds lives in dist/<slug>/ plus a few marked hooks on the home page, so removing
the event is: set "retired": true in data/event.json, run build_site.py, deploy. The old URLs then redirect home.
Keep the file itself: the booking server reads it to recognise the event's payments.
"""
from pathlib import Path
from html import escape
from datetime import datetime
import json, re, shutil
from seo import CONFIG, url, org

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'data/event.json'
TEMPLATES = ROOT/'templates/event'
MONTAGE = TEMPLATES/'montage'



def load():
 if not SOURCE.exists():
  return None
 ev = json.loads(SOURCE.read_text())
 if ev.get('retired'):
  return None
 ev['start_at'] = datetime.fromisoformat(ev['start'])
 ev['end_at'] = datetime.fromisoformat(ev['end'])
 ev['path'] = '/'+ev['slug']+'/'
 # An embedded Razorpay button first; then a hosted payment link; otherwise payment is not connected yet.
 if ev.get('razorpay_button_id'): ev['mode'] = 'button'
 elif ev.get('payment_url'): ev['mode'] = 'link'
 else: ev['mode'] = 'soon'
 ev['booking'] = booking_mode(ev)
 return ev


def booking_mode(ev):
 """Whether the page books through our own API (backend/), which creates one Razorpay link per booking so
 website sales can be reported to Meta. 'preview' shows it only at /<slug>/?booking=preview, for testing.
 It needs the shared payment_url as well: every button keeps that link, so without JavaScript, or if the
 API is down, guests still reach Razorpay."""
 mode = ev.get('booking_api', 'off')
 # 'page': the dialog sends guests to the club's Razorpay Payment Page with the ticket count filled in
 # (data/event.json payment_page). No server involved; Razorpay collects name, email and phone.
 if mode == 'page':
  page = ev.get('payment_page') or {}
  ok = str(page.get('url', '')).startswith('https://') and page.get('quantity_param')
  if ev['mode'] == 'link' and ok:
   return 'page'
  print('booking_api is "page" but payment_page.url or quantity_param is missing: buttons go straight to payment_url.')
  return 'off'
 if mode not in ('preview', 'on') or ev['mode'] != 'link':
  return 'off'
 if mode == 'on' and ev.get('booking_dialog', {}).get('draft', True):
  print('booking_api is "on" but booking_dialog is still marked draft: the client has not approved its wording, so it stays in preview.')
  return 'preview'
 return mode


def a(v): return escape(str(v), quote=True)
def rupees(n): return '₹'+f'{n:,}'
def time_of(d): return d.strftime('%-I:%M %p')
def full_date(d): return d.strftime('%-d %B %Y')
def hours(ev): return f"{time_of(ev['start_at'])} – {time_of(ev['end_at'])}"
def where(ev): return f"{ev['venue']}, {ev['city']}"
def book_href(ev): return ev['payment_url'] if ev['mode'] == 'link' else '#tickets'
# A hosted payment link opens in a new tab, so the guest keeps The Sphere's page open behind it.
def new_tab(ev): return ' target="_blank" rel="noopener noreferrer"' if ev['mode'] == 'link' else ''
def arrow(): return '<span aria-hidden="true">&#8599;</span>'


# ---------------------------------------------------------------- home page hooks

def feature_home(html, ev):
 """Point the home page at the event. Each hook removes itself in the browser once the event ends."""
 if not ev or not ev.get('show_on_home'):
  return html
 until = a(ev['end'])
 d = ev['start_at']
 chip = (f'<a class="hero-event" href="{ev["path"]}" data-event-until="{until}">'
  f'<span class="hero-event-date">{d.strftime("%-d %b").upper()}<span class="hero-event-long">{d.strftime("%B")[3:].upper()} {d.year}</span></span>'
  f'<span class="hero-event-name">{escape(ev["name"]).replace("The Sphere ", "<span class=hero-event-long>The Sphere </span>", 1)}</span>'
  f'<span class="hero-event-cta">Get Your Ticket {arrow()}</span></a>')
 html = html.replace('<div class="hero-prelude">', chip+'<div class="hero-prelude">', 1)
 link = f'<a href="{ev["path"]}" data-event-until="{until}">Wellness Carnival</a>'
 # On wide screens the event sits on the right, beside the invitation, so the header stays balanced.
 html = re.sub(r'<a class="header-invite"[^>]*>.*?</a>', lambda m: f'<div class="header-actions"><a class="header-event" href="{ev["path"]}" data-event-until="{until}">Wellness Carnival</a>{m[0]}</div>', html, count=1, flags=re.S)
 html = re.sub(r'(<nav id="mobile-nav"[^>]*>)', lambda m: m[1]+link, html, count=1)
 feature = (f'<a class="event-feature" href="{ev["path"]}" data-event-until="{until}">'
  f'<span class="event-feature-date">{full_date(d).upper()}<br>{hours(ev)}</span>'
  f'<span class="event-feature-body"><span class="event-feature-kicker">{escape(ev["audience"]).upper()}</span>'
  f'<span class="event-feature-title">{escape(ev["name"])}</span>'
  f'<span class="event-feature-meta">{escape(ev["tagline"])} {escape(where(ev))}</span></span>'
  f'<span class="event-feature-cta">Reserve Your Spot {arrow()}</span></a>')
 return html.replace('<div class="gatherings-body">', feature+'<div class="gatherings-body">', 1)


# ---------------------------------------------------------------- page content (verbatim from preview.html)

# Simple line icons stand in for the preview's emoji (📅 📍 ⏰ ✨ 🌿 🧘 🔔 🥗 🎶 🤍). They carry no words of their own.
ICON_PATHS = {
 'calendar': '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
 'clock': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
 'pin': '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21z"/><circle cx="12" cy="10" r="2.3"/>',
 'people': '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="16.5" cy="9.5" r="2.4"/><path d="M15.5 14.2c2.6-.3 4.5 1.4 5 4.3"/>',
 'leaf': '<path d="M5 19c0-8 5-13 14-14 0 9-5 14-13 14z"/><path d="M5 19l7-7"/>',
 'breath': '<path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7"/>',
 'bell': '<path d="M5 15h14l-1.5-2V10a5.5 5.5 0 0 0-11 0v3z"/><path d="M10 18.5a2 2 0 0 0 4 0"/>',
 'bowl': '<path d="M3.5 11h17a8.5 8.5 0 0 1-17 0z"/><path d="M9 7c0-1.5 1-1.5 1-3M13 7c0-1.5 1-1.5 1-3"/>',
 'music': '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
 'flame': '<path d="M12 21c-3.6 0-6-2.4-6-5.6 0-3.4 2.6-5 3.4-8.2 1.9 1.3 3.2 3 3.4 5 1-.7 1.6-1.8 1.7-3.2 2.4 2 3.5 4.2 3.5 6.4 0 3.2-2.4 5.6-6 5.6z"/>',
 'heart': '<path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 7.5 2.5C19.5 15.4 12 20 12 20z"/>',
 'lotus': '<path d="M12 18c-2.6-1.8-3.6-4.4-3-7.6 1.6.7 2.6 1.9 3 3.2.4-1.3 1.4-2.5 3-3.2.6 3.2-.4 5.8-3 7.6z"/><path d="M12 18c-3.4.2-6.4-1.3-8-4.4 2-.5 3.7-.2 5 .7M12 18c3.4.2 6.4-1.3 8-4.4-2-.5-3.7-.2-5 .7M12 13.6V6.5c1.2 1.2 1.8 2.6 1.8 4"/>',
 'yoga': '<circle cx="12" cy="5" r="2"/><path d="M12 8v6M6.5 10.5 12 9l5.5 1.5M8 20l4-6 4 6M5 20h14"/>',
 'wave': '<path d="M4 10v4M7.5 7v10M11 4.5v15M14.5 7v10M18 9.5v5M21 11v2"/>',
 'mic': '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/>',
 'dance': '<circle cx="12" cy="4.5" r="1.8"/><path d="M5 7.5l7 2.5 7-2.5M12 10v4l-4 7M12 14l4 7"/>',
 'cacao': '<path d="M12 3c4 2.5 5.5 6 5.5 9S16 19.5 12 21c-4-1.5-5.5-6-5.5-9S8 5.5 12 3z"/><path d="M12 3v18M8.4 7.5c1.2.8 2.4 1.2 3.6 1.2s2.4-.4 3.6-1.2M7.2 12c1.6.9 3.2 1.3 4.8 1.3s3.2-.4 4.8-1.3M8.2 16.5c1.2.7 2.5 1 3.8 1s2.6-.3 3.8-1"/>',
 'cloche': '<path d="M3.5 17h17M5 17a7 7 0 0 1 14 0M12 8.5V7M10.5 7h3M3 20h18"/>',
 'instagram': '<rect x="3.5" y="3.5" width="17" height="17" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17" cy="7" r=".6"/>',
}
def icon(name): return f'<svg class="event-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{ICON_PATHS[name]}</svg>'

# Illustrated programme icons (24 Nov 2026, at the club's request): fine terracotta line drawings with a gold accent
# on a soft organic shape. Drawn for The Sphere, so there is no licensing question. 64 x 64 units; colours in event.css.
BLOB = '<path class="ill-bg" d="M33 4C46 3 59 12 60 27C61 42 52 58 35 60C19 62 5 52 4 35C3 19 18 5 33 4Z"/>'
ILLUSTRATIONS = {
 'lotus': '<circle class="ill-gold" cx="32" cy="11" r="2.2"/><path class="ill-line" d="M32 5.5V3M27.5 9.5l-1.8-1.6M36.5 9.5l1.8-1.6"/>'
  '<path class="ill-line" d="M32 18C37 25 37 34 32 42C27 34 27 25 32 18Z"/>'
  '<path class="ill-line" d="M32 42C24 40 19 33 19 25C25 27 29 32 32 42ZM32 42C40 40 45 33 45 25C39 27 35 32 32 42Z"/>'
  '<path class="ill-line" d="M32 43C22 44 14 40 10 33C17 32 25 35 32 43ZM32 43C42 44 50 40 54 33C47 32 39 35 32 43Z"/>'
  '<path class="ill-line" d="M15 49H49M21 53H43"/>',
 'yoga': '<circle class="ill-line" cx="32" cy="16" r="4"/><path class="ill-line" d="M28 24Q32 22 36 24L37.5 35Q32 37.5 26.5 35Z"/>'
  '<path class="ill-line" d="M28 25C23 29 21 34 22.5 39M36 25C41 29 43 34 41.5 39"/>'
  '<path class="ill-line" d="M15 43C22 37 42 37 49 43C42 47.5 22 47.5 15 43Z"/>'
  '<path class="ill-gold-line" d="M45 13c3-2.5 7-.5 5 3M48 20c3-1.5 6 .5 4 3M14 15c-3-2.5-7-.5-5 3"/>',
 'bowl': '<path class="ill-gold-line" d="M24 25c2-3 2-6 0-9M32 23c2-3.5 2-7 0-10.5M40 25c2-3 2-6 0-9"/>'
  '<path class="ill-gold" d="M16 34H48C48 44 41 50 32 50C23 50 16 44 16 34Z"/>'
  '<path class="ill-line" d="M16 34H48C48 44 41 50 32 50C23 50 16 44 16 34Z"/><ellipse class="ill-line" cx="32" cy="34" rx="16" ry="3"/>'
  '<path class="ill-line" d="M21 54H43M46 27L55 19"/><circle class="ill-line" cx="56" cy="18" r="2"/>',
 'speech': '<path class="ill-line" d="M12 14H36Q40 14 40 18V30Q40 34 36 34H22L16 40V34H12Q8 34 8 30V18Q8 14 12 14Z"/>'
  '<path class="ill-line" d="M14 21H32M14 27H26"/>'
  '<path class="ill-line ill-fill" d="M28 28H52Q56 28 56 32V44Q56 48 52 48H50V54L44 48H32Q28 48 28 44V32Q28 28 32 28Z"/>'
  '<path class="ill-gold" d="M42 35C40.5 32.5 36.5 33.5 36.5 36.3C36.5 39 42 42 42 42C42 42 47.5 39 47.5 36.3C47.5 33.5 43.5 32.5 42 35Z"/>',
 'tribal': '<path class="ill-gold" d="M19 11C16 9 17 4.5 19.5 2.5C19.5 4.5 22.5 5.5 21.5 8.5C21.2 10 20.3 11 19 11ZM44.5 11C42 10 42.5 6 44.5 3.5C45 5.5 47.5 6.5 46.8 9C46.3 10.5 45.5 11 44.5 11Z"/>'
  '<circle class="ill-line" cx="32" cy="17" r="3.5"/><path class="ill-line" d="M31 24C26 21 22.5 17 20 12M33 24C38 21 41.5 17 44 12"/>'
  '<path class="ill-line" d="M32 21C30 27 33.5 31 31 36"/><path class="ill-line" d="M23 53C25.5 45 28 39.5 31 36C34 39.5 38 45 41 53Z"/>'
  '<path class="ill-gold-line" d="M26.5 38.5L28 41M31 38v3M35.5 38.5L34 41M25 53v3M29 53v3M33 53v3M37 53v3"/>',
 'cacao': '<path class="ill-gold" d="M25 24C23.5 21 19.5 22 19.5 25C19.5 28 25 31 25 31C25 31 30.5 28 30.5 25C30.5 22 26.5 21 25 24Z"/>'
  '<path class="ill-line" d="M13 35H37V41C37 47.5 32 51 25 51C18 51 13 47.5 13 41Z"/><path class="ill-line" d="M37 37.5C42 37.5 42 44.5 37 44.5M9 54H41"/>'
  '<g transform="rotate(18 51 29)"><path class="ill-gold" d="M51 13C58.5 17 59.5 36 51 45C42.5 36 43.5 17 51 13Z" opacity=".35"/><path class="ill-line" d="M51 13C58.5 17 59.5 36 51 45C42.5 36 43.5 17 51 13ZM51 13C49 23 49 35 51 45M51 13C53 23 53 35 51 45M47 20.5Q51 22.5 55 20.5M45.6 29Q51 31.5 56.4 29M46.6 37.5Q51 39.5 55.4 37.5"/></g>',
 'ecstatic': '<circle class="ill-line" cx="37" cy="12.5" r="3.5"/><path class="ill-line" d="M36 17L32 31M35 20C41 18 45.5 14 48.5 9M34 21C28 20 23 22 19 19"/>'
  '<path class="ill-line" d="M32 31C36 37 40 41 45 44M32 31C29 38 25 42 19 46"/>'
  '<path class="ill-gold-line" d="M10 32C14 23 23 25 21 31C19 37 28 41 35 37C40 34 45 38 47 33"/>'
  '<path class="ill-gold" d="M52 22l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1zM13 9l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
 'dinner': '<path class="ill-gold-line" d="M26 9c-2 3 2 5 0 8M32 7c-2 3 2 5 0 8M38 9c-2 3 2 5 0 8"/>'
  '<circle class="ill-line" cx="32" cy="38" r="16"/><circle class="ill-line" cx="32" cy="38" r="12"/>'
  '<circle class="ill-gold" cx="27" cy="34.5" r="3.5"/><circle class="ill-line" cx="27" cy="34.5" r="3.5"/>'
  '<circle class="ill-line" cx="37" cy="34.5" r="3.5"/><circle class="ill-line" cx="32" cy="43" r="3.5"/>',
}
def illustration(name): return f'<svg class="cv-ill" viewBox="0 0 64 64" aria-hidden="true" focusable="false">{BLOB}{ILLUSTRATIONS[name]}</svg>'

# The updated carnival information (TheSphere_All Page new.pdf), word for word.
ABOUT = ('More than<br>a community.',
 'The Sphere is a women\u2019s wellness community created to bring together experiences that nurture the mind, body and soul.',
 'Through thoughtfully curated gatherings, wellness practices and meaningful connections, Sphere creates spaces for women to pause, reconnect and celebrate life.',
 'Calmness crafted for The Modern Woman.')
CARNIVAL = ('Where wellness<br>meets celebration.',
 'Ancient rituals. Mindful practices. Music &amp; community. All in one evening.',
 'The Sphere Wellness Carnival brings together ancient rituals, mindful practices, expert conversations, nourishment and music \u2013 all in one immersive evening. A journey that moves from connection and reflection to energy and celebration.')
ARC = [('Come to pause.', 'STILLNESS'), ('Stay to connect.', 'COMMUNITY'), ('Leave with a little more lightness.', 'RENEWAL')]
# The programme on the club's December 2026 poster.
CHIPS = ['YOGA &amp; BREATHWORK', 'SOUND HEALING', 'TRIBAL FUSION DANCE', 'CACAO CEREMONY', 'ECSTATIC DANCE', 'DINNER']
# The artists, in programme order. Alena and Deepa as the club's team described them in chat (24 November 2026);
# Sakina's description and portrait sent by the club on 8 December 2026 (her portrait is Sakena.jpeg, cropped to 4:5). Their own descriptions and
# photographs (supplied by the client, 24 Nov 2026) are dist/assets/artists/<id>.jpg (1200 x 1500, 4:5) and <id>-600.jpg;
# a missing photo falls back to the motif. 'bio' is the club's own description, one string per paragraph, word for word (sent by the club, 26 November 2026). Never use pictures taken from Instagram without permission.
# 'sessions' reuse the poster's own lines for those programme items.
PERFORMERS = [
 {'id': 'sakina', 'name': 'Sakina', 'craft': 'Yoga &amp; breathwork', 'motif': 'yoga',
  'instagram': 'saksyoga',
  'bio': ('Sakina, known as @saksyoga, is a yoga and fitness instructor whose practice encompasses Hatha, Ashtanga, Yin Yoga, Pilates, Face Yoga, Meditation, and Prenatal & Postnatal Yoga.', 'With a holistic approach to well-being, she blends mindful movement and conscious breathing to nurture strength, flexibility and inner harmony.', 'At The Sphere Women\u2019s Wellness Carnival, Sakina will guide an immersive Yoga & Breathwork session, inviting women to release tension, restore balance and reconnect with themselves.'),
  'alt': 'Sakina standing in a red sleeveless dress beside a stone column',
  'sessions': [('Yoga &amp; Breathwork', 'A mindful practice to ground, energize and center.')]},
 {'id': 'alena-gukina', 'name': 'Alena Gukina', 'craft': 'Tribal fusion dance with fire', 'motif': 'flame',
  'instagram': 'lena_gukina',
  'bio': ('Alena Gukina is a tribal fusion dancer and fire performer who brings together expressive movement, captivating rhythms and the mesmerising art of fire. Her performances celebrate feminine energy, strength, freedom and artistic expression, creating a powerful visual and sensory experience.', 'At The Sphere Wellness Carnival, Lena will take the audience on a captivating journey through tribal fusion dance and fire artistry, celebrating the beauty of movement, the power of self-expression and the untamed spirit within every woman.'),
  'alt': 'Alena Gukina dancing with fire beside a river at dusk, wearing a crown of flowers',
  'sessions': [('Performance', 'Tribal fusion dance with fire.'), ('Tribal Fusion Dance workshop', 'A guided expression workshop.')]},
 {'id': 'deepa', 'name': 'Deepa', 'craft': 'Cacao ceremony &amp; ecstatic dance', 'motif': 'cacao',
  'instagram': 'fireranii',
  'bio': ('Deepa, popularly known as Fire Rani, is a DJ and facilitator who brings together music, mindful rituals and free-flowing movement to create immersive experiences of connection and self-expression. Through cacao ceremonies and ecstatic dance, she creates a welcoming space for individuals to explore their emotions, embrace their authentic selves and experience the freedom of movement without judgement.', 'At The Sphere Wellness Carnival, Fire Rani will guide women through a heart-centred cacao ceremony and an uplifting ecstatic dance experience, inviting them to reconnect with themselves, embrace the present moment and discover the joy of moving freely to music.'),
  'alt': 'Deepa beside a river, holding a DJ controller with one arm raised',
  'sessions': [('Cacao Ceremony', 'A heart-opening ritual with cacao.'), ('Ecstatic Dance', 'A free-flowing celebration of movement.')]},
]
# The poster's closing line.
ARTISTS_LINE = 'Come for the experiences. Stay for the energy.'
JOIN = ('One Evening.<br>Many Experiences.<br>One Community.',
 'The Sphere Wellness Carnival brings together a curated community of women, creators, entrepreneurs, wellness enthusiasts and conscious brands.',
 'We invite influencers, collaborators, wellness brands, marketing partners and sponsors to be part of an experience designed to create genuine connection and lasting memories.',
 'Let\u2019s create something meaningful together.')
FAQS = [
 ('What is The Sphere Wellness Carnival?', 'The Sphere Wellness Carnival brings together ancient rituals, mindful practices, expert conversations, nourishment and music \u2013 all in one immersive evening. A journey that moves from connection and reflection to energy and celebration.'),
 ('When and where is the event?', None),
 ('Do I need prior wellness experience?', 'No. The experience is designed to be accessible to participants.'),
 ('Is alcohol served?', 'No. An alcohol-free celebration bringing everyone together through music and good energy.'),
 ('Can I attend alone?', 'Yes. The event is designed to encourage community and meaningful connections.'),
 ('Is dinner included?', 'Dinner is part of the event schedule.'),
]
# Details from the club's Razorpay payment page (13 October 2026), word for word.
TICKET_LINE = 'An evening of conscious celebration.'
TICKET_ABOUT = 'A festival of wellness, music and connection. The Sphere Wellness Carnival brings together the calm of wellness and the spirit of an open-air festival. Step into a space where breathwork, sound, food, fire and play come together, because true celebration feels better when it\u2019s mindful.'
HOSTED_BY = 'Hosted by The Sphere, founded by Sumi Rengaraj.'
CONTACT_EMAIL, CONTACT_PHONE, CONTACT_PHONE_SHOWN = 'thespherewomen@gmail.com', '+919843133380', '+91 98431 33380'
OWNER = 'THE SPHERE WELLNESS FOUNDATION'
# The programme, in order and word for word from the club's December 2026 poster ("Your evening, your
# experience"). The poster gives no time for each item, so none is shown. The poster's "Led by the instructor"
# names the instructor the club has since confirmed. The last field links an item to its artist.
PROGRAMME = [
 ('lotus', 'Inauguration &amp; Foundation', 'Opening the space with a shared intention.', None),
 ('yoga', 'Yoga &amp; Breathwork', 'A mindful practice to ground, energize and center.', 'sakina'),
 ('bowl', 'Sound Healing', 'A restorative journey through sound.', None),
 ('speech', 'Wellness Speech', 'A conversation on mental wellbeing.', None),
 ('tribal', 'Tribal Fusion Dance', 'A guided expression workshop.', 'alena-gukina'),
 ('cacao', 'Cacao Ceremony', 'A heart-opening ritual with cacao.', 'deepa'),
 ('ecstatic', 'Ecstatic Dance', 'A free-flowing celebration of movement.', 'deepa'),
 ('dinner', 'Dinner', 'To nourish, reflect and close the day together.', None),
]
# Terms & Conditions: the club's own wording. Section 1 states the event details from data/event.json so the
# page can never disagree with the rest of the site.
TERMS = [
 ('Event details', None),
 ('Entry and eligibility', 'Private, ticketed event for registered guests only. Open to women only. One ticket admits one person and is non-transferable. Please carry your payment receipt for check-in. The organisers may ask for a valid photo ID.'),
 ('Alcohol-free event', 'This is a 100% alcohol-free event. Alcohol, tobacco and other intoxicants are not permitted. The organisers may refuse entry to, or ask to leave, any guest who breaks this rule.'),
 ('Health and wellbeing', 'Activities such as breathwork, sound healing and the fire ceremony are optional and taken at your own discretion and risk. If you have a medical condition, are pregnant or have any health concerns, please consult your doctor first. Wellness experiences are not medical treatment.'),
 ('Schedule and activities', 'The programme, timings, facilitators and activities may change for operational or safety reasons. The organisers will make reasonable efforts to inform guests of major changes.'),
 ('Photography and media', 'The event may be photographed or filmed for documentation and promotion by The Sphere. By attending, you agree that your image may appear in this material. If you prefer not to be photographed, please tell the team at check-in.'),
 ('Conduct', 'Guests are expected to respect others, the venue and its staff. The organisers may ask anyone who behaves disruptively or unsafely to leave without a refund.'),
 ('Belongings', 'The organisers and the venue are not responsible for loss of or damage to personal belongings.'),
 ('Privacy', 'Details shared while booking (name, email, phone) are used for event registration, entry and event-related communication. If you choose to share your booking with Meta, your name, email and phone are also shared with Meta in an encoded (hashed) form, so we can measure and improve our adverts.'),
 ('Contact', None),
]
TERMS_CONSENT = f'You agree to share information entered on this page with {OWNER} (owner of this page) and Razorpay, adhering to applicable laws.'
# The preview's own header links, reused as a jump row so a reader can go straight to what they need.
SECTIONS = [('artists', 'Artists'), ('experience', 'Programme'), ('tickets', 'Tickets'), ('faq', 'FAQs')]


def faqs(ev):
 when = f"{full_date(ev['start_at'])}, from {hours(ev).replace(' – ', ' to ')} at {where(ev)}."
 items = [(q, escape(when if ans is None else ans)) for q, ans in FAQS]
 # Shown only once the club has supplied its own policy wording.
 if ev.get('refund_policy'):
  items.append(('Can I cancel or transfer my ticket?', escape(ev['refund_policy'])))
 return ''.join(f'<details{" open" if i == 0 else ""}><summary>{q} <span aria-hidden="true">+</span></summary><p>{ans}</p></details>'
  for i, (q, ans) in enumerate(items))


def ticket_action(ev):
 if ev['mode'] == 'button':
  # Razorpay renders its own button here; checkout opens over this page, with no server of ours involved.
  return (f'<form class="event-rzp"><script src="https://checkout.razorpay.com/v1/payment-button.js" '
   f'data-payment_button_id="{a(ev["razorpay_button_id"])}" async></script></form>')
 if ev['mode'] == 'link':
  return f'<a class="cv-button" href="{a(ev["payment_url"])}"{new_tab(ev)}>Reserve Your Spot {arrow()}</a>'
 # Payment not connected yet: the client's own placeholder line, and no button that goes nowhere.
 return '<p class="cv-ticket-small">Ticket booking will open soon.</p>'


def has_montage(): return (MONTAGE/'hero.mp4').exists()


def hero_visual(ev):
 if (ROOT/'dist/assets/montage-carnival/wide.mp4').exists():
  return ('<picture><source media="(max-width:700px)" srcset="/assets/montage-carnival/tall-poster.jpg"><img src="/assets/montage-carnival/wide-poster.jpg" alt="" fetchpriority="high" width="1600" height="900"></picture>'
   '<video class="event-hero-video" muted loop playsinline preload="none" aria-hidden="true" data-montage '
   'data-wide-webm="/assets/montage-carnival/wide.webm" data-wide-mp4="/assets/montage-carnival/wide.mp4" '
   'data-tall-webm="/assets/montage-carnival/tall.webm" data-tall-mp4="/assets/montage-carnival/tall.mp4"></video>'
   '<button class="event-video-toggle montage-toggle" type="button" hidden aria-label="Pause background film">Pause</button>')
 if not has_montage():
  return ('<img src="/assets/sphere-bowls-1200.webp" srcset="/assets/sphere-bowls-640.webp 640w, /assets/sphere-bowls-1200.webp 1200w" '
   'sizes="(max-width: 900px) 88vw, 40vw" alt="Singing bowls, a cushion and mats laid out before a Sphere session" fetchpriority="high" width="1200" height="1800">')
 # The club's own montage (scripts/build_montage.py). The poster is its first frame, so the swap is invisible;
 # site.js only starts the video when motion and data use are welcome. It adds nothing to the page's words.
 base = ev['path']
 return (f'<img src="{base}hero-poster.jpg" alt="" fetchpriority="high" width="720" height="900">'
  f'<video class="event-hero-video" muted loop playsinline preload="none" aria-hidden="true" data-montage '
  f'data-webm="{base}hero.webm" data-mp4="{base}hero.mp4"></video>'
  '<button class="event-video-toggle montage-toggle" type="button" hidden>Pause</button>')


def date_chip(ev):
 d = ev['start_at']
 return (f'<p class="event-date-chip" aria-hidden="true"><span>{d.strftime("%B").upper()}</span>'
  f'<strong>{d.day}</strong><em>{d.year}</em></p>')


def jump_links(): return ''.join(f'<a href="#{i}">{t}</a>' for i, t in SECTIONS)


def mobile_links():
 icons = ['flame', 'clock', 'calendar', 'heart']
 return ''.join(f'<a href="#{section}" tabindex="-1">{icon(symbol)}<span>{label}</span></a>'
  for (section, label), symbol in zip(SECTIONS, icons))


def artist_photo(person):
 path = ROOT/'dist/assets/artists'/f"{person['id']}.jpg"
 return f"/assets/artists/{person['id']}.jpg" if path.exists() else ''


def artist_names():
 names = [p['name'] for p in PERFORMERS]
 return ' &amp; '.join(names) if len(names) < 3 else ', '.join(names[:-1])+' &amp; '+names[-1]


def artists(ev):
 """The artists, near the top of the page. Until the club sends approved portraits, each card carries a
 quiet motif (an ember glow for the fire dance, a warm cacao tone) instead of a photograph."""
 book, cards = book_href(ev), []
 for n, person in enumerate(PERFORMERS, 1):
  photo = artist_photo(person)
  small = photo.replace('.jpg', '-600.jpg')
  media = (f'<img src="{photo}" srcset="{small} 600w, {photo} 1200w" sizes="(max-width: 800px) 88vw, (max-width: 1100px) 44vw, 29vw" '
   f'alt="{a(person.get("alt") or person["name"])}" width="1200" height="1500" loading="lazy" decoding="async">' if photo
   else f'<span class="cv-artist-motif" aria-hidden="true">{icon(person["motif"])}</span>')
  sessions = ''.join(f'<li><h4>{t}</h4><p>{d}</p></li>' for t, d in person['sessions'])
  bio = ''.join(f'<p class="cv-artist-bio">{escape(para)}</p>' for para in person.get('bio') or ())
  handle = person['instagram']
  cards.append(f'''<article class="cv-artist cv-artist-{person['motif']}" id="artist-{person['id']}" aria-labelledby="artist-{person['id']}-name">
  <figure class="cv-artist-media{' has-photo' if photo else ''}">{media}
   <figcaption><span class="cv-artist-no">0{n}</span><span class="cv-artist-craft">{person['craft']}</span></figcaption>
  </figure>
  <div class="cv-artist-body">
   <h3 id="artist-{person['id']}-name">{escape(person['name'])}</h3>
   {bio}<ul class="cv-artist-sessions">{sessions}</ul>
   <a class="cv-artist-ig" href="https://www.instagram.com/{a(handle)}/" target="_blank" rel="noopener noreferrer">{icon('instagram')}<span>@{escape(handle)}</span><span class="visually-hidden"> on Instagram (opens in a new tab)</span></a>
  </div>
 </article>''')
 cta = (f'<a class="cv-button" href="#tickets">View tickets <span aria-hidden="true">↓</span></a>' if ev['mode'] == 'soon'
  else f'<a class="cv-button" href="{a(book)}"{new_tab(ev)}>Reserve your spot {arrow()}</a>')
 return f'''<section id="artists" class="cv-artists" aria-labelledby="artists-title">
 <div class="cv-artists-head">
  <div><p class="eyebrow">THE ARTISTS</p>
  <h2 id="artists-title">Meet the artists<br>of the evening.</h2></div>
  <p class="cv-artists-line">{ARTISTS_LINE}</p>
 </div>
 <div class="cv-artists-grid">{''.join(cards)}</div>
 <p class="cv-artists-cta" data-book>{cta}</p>
</section>'''


def page(ev):
 """The carnival page. Every visible line comes from the client's preview; the layout puts the
 answers a guest looks for first (when, where, who, what it includes, what it costs) in plain view."""
 book = book_href(ev)
 price = rupees(ev['price_inr'])
 # The fee note is optional: it stays out of the page entirely when price_note is empty.
 note = escape(ev.get('price_note', ''))
 note_span = f'<span>{note}</span>' if note else ''
 note_line = f'<p class="cv-price-note">{note}</p>' if note else ''
 ticket_note = f'<p class="cv-ticket-note">{escape(ev["ticket_note"])}</p>' if ev.get('ticket_note') else ''
 date, time, place = full_date(ev['start_at']), hours(ev), escape(where(ev))
 audience = escape(ev['audience'])
 names = {p['id']: p['name'] for p in PERFORMERS}
 def led(who): return f'<a class="cv-led" href="#artist-{who}">Led by {escape(names[who])}</a>' if who else ''
 timed = ''.join(f'<li{" class=cv-featured" if who else ""}><span class="cv-step">{illustration(i)}</span><div><h3>{t}</h3><p>{d}</p>{led(who)}</div></li>'
  for i, t, d, who in PROGRAMME)
 arc = ''.join(f'<li><h3>{t}</h3><p>{k}</p></li>' for t, k in ARC)
 chips = ''.join(f'<li>{c}</li>' for c in CHIPS)
 glance_cta = (f'<a class="cv-glance-cta" href="#tickets">View tickets <span aria-hidden="true">↓</span></a>' if ev['mode'] == 'soon'
  else f'<a class="cv-glance-cta" href="{a(book)}"{new_tab(ev)} data-book>Reserve your spot {arrow()}</a>')
 return f"""<main id="main" class="event carnival" data-event-end="{a(ev['end'])}">
<section class="event-hero event-cinematic" aria-labelledby="event-title">
 <figure class="event-hero-visual">{hero_visual(ev)}</figure>
 <div class="event-hero-copy">
  <p class="eyebrow">{escape(ev['name']).upper()}</p>
  <h1 id="event-title"><span>Pause.</span> <span>Connect.</span><br><span>Celebrate.</span></h1>
  <p class="event-featuring"><a href="#artists"><span>Featuring</span> {artist_names()}</a></p>
  <p class="event-tagline">{date} &nbsp;·&nbsp; Coimbatore<span class="cv-sep"> &nbsp;·&nbsp; </span><span class="cv-hero-time">{time}</span></p>
  <p data-book><a class="cv-button cv-button-light" href="{a(book)}"{new_tab(ev)}>Reserve your spot {arrow()}</a></p>
 </div>
 <a class="event-scroll-cue" href="#event-details" aria-label="Explore the carnival">SCROLL TO DISCOVER <span aria-hidden="true">↓</span></a>
</section>

<section id="event-details" class="cv-glance" aria-label="Your evening, at a glance">
 <dl>
  <div>{icon('calendar')}<dt>WHEN</dt><dd><strong>{date}</strong><span>Sunday &nbsp;&middot;&nbsp; {time}</span></dd></div>
  <div>{icon('pin')}<dt>WHERE</dt><dd><strong>{place}</strong></dd></div>
  <div>{icon('people')}<dt>WHO</dt><dd><strong>{audience}</strong></dd></div>
  <div class="cv-glance-price"><dt>ENTRY TICKET</dt><dd><strong>{price}</strong>{note_span}</dd></div>
 </dl>
 {glance_cta}
</section>

<nav class="cv-jump" aria-label="On this page">{jump_links()}</nav>

{artists(ev)}

<section class="cv-intro" aria-labelledby="intro-title">
 <div class="cv-intro-copy">
  <p class="eyebrow">THE WELLNESS CARNIVAL</p>
  <h2 id="intro-title">{CARNIVAL[0]}</h2>
  <p class="cv-rhythm">{CARNIVAL[1]}</p>
  <p class="cv-lead">{CARNIVAL[2]}</p>
  <ul class="cv-arc">{arc}</ul>
 </div>
 <aside class="cv-who" aria-labelledby="who-title">
  <p class="eyebrow">ABOUT THE SPHERE</p>
  <h2 id="who-title">{ABOUT[0]}</h2>
  <p>{ABOUT[1]}</p>
  <p>{ABOUT[2]}</p>
  <p class="cv-tagline">{ABOUT[3]}</p>
  <ul class="cv-pillars">{chips}</ul>
 </aside>
</section>

<section id="experience" class="cv-schedule" aria-labelledby="experience-title">
 <div class="cv-schedule-side">
  <p class="eyebrow">YOUR EVENING, YOUR EXPERIENCE</p><h2 id="experience-title">An evening to<br>experience.</h2>
  <p class="cv-sub">Where every hour holds something sacred.</p>
  <ul class="cv-facts">
   <li>{icon('calendar')}{date}</li>
   <li>{icon('clock')}Sunday &nbsp;&middot;&nbsp; {time}</li>
   <li>{icon('pin')}{place}</li>
  </ul>
 </div>
 <ol class="cv-timeline cv-programme">{timed}</ol>
</section>

<section class="cv-interlude" aria-label="Together at The Sphere"><img src="/assets/sphere-circle-calm-1920.webp" srcset="/assets/sphere-circle-calm-1200.webp 1200w, /assets/sphere-circle-calm-1920.webp 1920w" sizes="100vw" alt="Women seated in meditation in a circle around a facilitator and singing bowls at The Sphere" width="1920" height="1280" loading="lazy" decoding="async"><div><p class="eyebrow">A LITTLE LESS RUSH. A LITTLE MORE YOU.</p><p>Come as you are.<br>Leave a little lighter.</p></div></section>

<section class="cv-join" aria-labelledby="join-title">
 <div><p class="eyebrow">PARTNER WITH US</p><h2 id="join-title">{JOIN[0]}</h2></div>
 <div class="cv-join-copy"><p>{JOIN[1]}</p><p>{JOIN[2]}</p><p class="cv-quote">{JOIN[3]}</p></div>
</section>

<section id="tickets" class="cv-tickets" aria-labelledby="tickets-title">
 <div class="cv-tickets-copy">
  <p class="eyebrow">TICKETS</p>
  <h2 id="tickets-title">Choose your moment<br>to join us.</h2>
  <p class="cv-ticket-line">{TICKET_LINE}</p>
  <p>{TICKET_ABOUT}</p>
  <p class="cv-welcome">{icon('people')}{audience}</p>
  <p class="cv-hosted">{HOSTED_BY}</p>
  <p class="cv-contact"><a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a> &nbsp;&middot;&nbsp; <a href="tel:{CONTACT_PHONE}">{CONTACT_PHONE_SHOWN}</a> &nbsp;&middot;&nbsp; <a href="/terms/">Terms &amp; Conditions</a></p>
 </div>
 <div class="cv-ticket">
  <div class="cv-ticket-top">
   <p class="eyebrow">ENTRY TICKET</p>
   <p class="cv-price">{price}</p>
   {note_line}{ticket_note}
  </div>
  <ul class="cv-facts">
   <li>{icon('calendar')}{date}</li>
   <li>{icon('clock')}{time}</li>
   <li>{icon('pin')}{place}</li>
  </ul>
  <div class="cv-ticket-action">{ticket_action(ev)}</div>
 </div>
</section>

<section id="faq" class="cv-faq" aria-labelledby="faq-title">
 <div class="cv-faq-side"><p class="eyebrow">GOOD TO KNOW</p><h2 id="faq-title">Frequently asked<br>questions.</h2></div>
 <div class="cv-questions">{faqs(ev)}</div>
</section>

<section class="cv-close">
 <p class="eyebrow">{escape(ev['name']).upper()}</p>
 <h2>Your next chapter can begin<br>with a pause.</h2>
 <p>Come slow down. Come connect. Come celebrate.</p>
 <p class="cv-close-meta">{date} &nbsp;&bull;&nbsp; {place} &nbsp;&bull;&nbsp; {time}</p>
 <p data-book><a class="cv-button" href="{a(book)}"{new_tab(ev)}>Reserve Your Spot {arrow()}</a></p>
</section>
</main>
<div class="event-bar" data-event-bar>
 <a class="cv-button" href="{a(book) if ev['mode'] != 'soon' else '#tickets'}"{new_tab(ev)}><span>Reserve Your Spot</span> <strong>{price}</strong> <span aria-hidden="true">{'↓' if ev['mode'] == 'soon' else '&#8599;'}</span></a>
</div>"""


# ---------------------------------------------------------------- booking through our own API

def booking_dialog(ev):
 """Ticket count and the optional Meta consent, then on to that booking's own Razorpay link.
 All of its wording lives in data/event.json (booking_dialog), for the client to approve."""
 c = ev['booking_dialog']
 price = rupees(ev['price_inr'])
 on_page = ev['booking'] == 'page'
 # On the Payment Page nothing carries a Meta consent answer through to Razorpay, so the box is left out.
 consent = '' if on_page else f'<label class="booking-consent"><input type="checkbox" data-booking-consent> <span>{escape(c["consent_label"])}</span></label>'
 page_attrs = (f' data-page="{a(ev["payment_page"]["url"])}" data-page-qty="{a(ev["payment_page"]["quantity_param"])}"'
               if on_page else '')
 return f'''<dialog id="booking-dialog" class="booking-dialog" aria-labelledby="booking-title" data-booking-dialog
 data-mode="{ev['booking']}" data-price="{a(ev['price_inr'])}" data-max="{a(ev.get('max_tickets_per_booking', 10))}" data-fallback="{a(ev['payment_url'])}"{page_attrs}>
<form class="booking-form" novalidate>
 <button type="button" class="dialog-close" data-booking-close aria-label="{a(c['close'])}">×</button>
 <h2 id="booking-title">{escape(c['title'])}</h2>
 <p class="booking-item">{escape(c['item'])} <span>{price}</span></p>
 <div class="booking-qty" role="group" aria-labelledby="booking-qty-label">
  <span id="booking-qty-label">{escape(c['quantity_label'])}</span>
  <button type="button" data-qty="-1" aria-label="{a(c['fewer'])}">−</button>
  <output data-qty-value aria-live="polite">1</output>
  <button type="button" data-qty="1" aria-label="{a(c['more'])}">+</button>
 </div>
 <p class="booking-total"><span>{escape(c['total_label'])}</span> <strong data-booking-total>{price}</strong></p>
 {consent}
 <button type="submit" class="cv-button" data-booking-submit>{escape(c['continue'])} <span aria-hidden="true">→</span></button>
 <p class="booking-note">{escape(c['note'])}</p>
 <p class="booking-error" data-booking-error role="alert" hidden>{escape(c['error'])} <a href="{a(ev['payment_url'])}" data-booking-fallback>{escape(c['fallback'])}</a></p>
</form>
</dialog>'''


def with_booking(ev, body):
 if ev['booking'] == 'off':
  return body
 link = f'href="{a(ev["payment_url"])}"'
 return body.replace(link, link+' data-booking')+booking_dialog(ev)


# ---------------------------------------------------------------- assembly

def seo(ev, path, title):
 image = url('/assets/sphere-bowls-1200.webp')
 meta = f'''
  <link rel="canonical" href="{a(url(path))}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <meta property="og:site_name" content="The Sphere">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="en_IN">
  <meta property="og:title" content="{a(title)}">
  <meta property="og:description" content="{a(ev['description'])}">
  <meta property="og:url" content="{a(url(path))}">
  <meta property="og:image" content="{a(image)}">
  <meta property="og:image:alt" content="Singing bowls, a cushion and mats laid out before a Sphere session">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{a(title)}">
  <meta name="twitter:description" content="{a(ev['description'])}">
  <meta name="twitter:image" content="{a(image)}">'''
 offer = {'@type': 'Offer', 'name': 'Entry ticket', 'price': str(ev['price_inr']), 'priceCurrency': 'INR', 'url': url(path)}
 if ev['mode'] != 'soon':
  offer['availability'] = 'https://schema.org/InStock'
 event = {'@type': 'Event', '@id': url(path+'#event'), 'name': ev['name'], 'description': ev['description'],
  'startDate': ev['start'], 'endDate': ev['end'], 'eventStatus': 'https://schema.org/EventScheduled',
  'eventAttendanceMode': 'https://schema.org/OfflineEventAttendanceMode', 'image': [image], 'url': url(path),
  'location': {'@type': 'Place', 'name': ev['venue'], 'address': {'@type': 'PostalAddress', 'addressLocality': ev['city'],
   'addressRegion': CONFIG['region'], 'addressCountry': CONFIG['country']}},
  'organizer': {'@id': url('/#organization')}, 'offers': offer,
  'performer': [{'@type': 'Person', 'name': p['name'], 'sameAs': 'https://www.instagram.com/'+p['instagram']+'/'} for p in PERFORMERS]}
 crumbs = {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'The Sphere', 'item': url()},
  {'@type': 'ListItem', 'position': 2, 'name': ev['name'], 'item': url(path)}]}
 data = json.dumps({'@context': 'https://schema.org', '@graph': [org(), event, crumbs]}, ensure_ascii=False).replace('<', r'<')
 return meta+f'\n  <script type="application/ld+json">{data}</script>\n'


def assemble(home, ev, path, title, body):
 head = re.search(r'<head>(.*?)</head>', (ROOT/'templates/original-index.html').read_text(), re.S)[1]
 head = re.sub(r'<title>.*?</title>', '<title>'+escape(title)+'</title>', head, count=1)
 head = re.sub(r'<meta name="description"[^>]*>', f'<meta name="description" content="{a(ev["description"])}">', head, count=1)
 head = head.replace('width=device-width,initial-scale=1', 'width=device-width,initial-scale=1,viewport-fit=cover')
 head = re.sub(r'<meta name="theme-color"[^>]*>', '<meta name="theme-color" content="#24302a">', head, count=1)
 head = head.replace('</script>', '</script>\n  <link rel="stylesheet" href="/'+ev['slug']+'/event.css?v=7">\n  <script src="/'+ev['slug']+'/event.js?v=7" defer></script>', 1)
 shell = re.search(r'<a class="skip".*?<main id="main">', home, re.S)[0].removesuffix('<main id="main">')
 # On the event page the header's call to action is the ticket itself.
 shell = shell.replace(f'href="{ev["path"]}" data-event-until', f'href="{ev["path"]}" aria-current="page" data-event-until')
 footer = re.search(r'<footer>.*?</footer>', home, re.S)[0]
 invitation = re.search(r'<dialog id="invitation-dialog".*?</dialog>', home, re.S)[0]
 # Hash links borrowed from the home page point back to it; the event's own in-page links stay on this page.
 home_links = lambda part: part.replace('href="#', 'href="/#').replace('href="/#main"', 'href="#main"').replace('href="/#tickets"', 'href="#tickets"')
 shell, footer, invitation = home_links(shell), home_links(footer), home_links(invitation)
 html = f'<!doctype html><html lang="en-IN"><head>{head}{seo(ev, path, title)}</head><body class="event-page">{shell}\n{body}{footer}{invitation}</body></html>'
 html = re.sub(r'(href|src|srcset)="(assets/|style.css|brand.css|premium.css|site.js|motion.js)', r'\1="/\2', html)
 return html



def terms_page(home, ev):
 """/terms/: the club's Terms & Conditions, in the site's own shell."""
 head = re.search(r'<head>(.*?)</head>', (ROOT/'templates/original-index.html').read_text(), re.S)[1]
 title, desc = 'Terms & Conditions | The Sphere Wellness Carnival', f"Terms and Conditions for {ev['name']}, {full_date(ev['start_at'])}, {where(ev)}."
 head = re.sub(r'<title>.*?</title>', '<title>'+escape(title)+'</title>', head, count=1)
 head = re.sub(r'<meta name="description"[^>]*>', f'<meta name="description" content="{a(desc)}">', head, count=1)
 meta = (f'\n  <link rel="canonical" href="{a(url("/terms/"))}">\n  <meta name="robots" content="index,follow">'
  f'\n  <meta property="og:title" content="{a(title)}">\n  <meta property="og:url" content="{a(url("/terms/"))}">\n  <meta property="og:description" content="{a(desc)}">\n')
 shell = re.search(r'<a class="skip".*?<main id="main">', home, re.S)[0].removesuffix('<main id="main">')
 footer = re.search(r'<footer>.*?</footer>', home, re.S)[0]
 invitation = re.search(r'<dialog id="invitation-dialog".*?</dialog>', home, re.S)[0]
 details = f"{ev['name']} takes place on Sunday, {full_date(ev['start_at'])}, {hours(ev)} at {where(ev)}."
 contact = f'For any questions, write to <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>'
 items = ''.join(f'<section><h2>{i}. {h}</h2><p>{escape(details) if i == 1 else (contact if h == "Contact" else escape(t))}</p></section>'
  for i, (h, t) in enumerate(TERMS, 1))
 body = (f'<main id="main"><article class="article-reading terms-page"><p class="eyebrow">{escape(ev["name"]).upper()}</p>'
  f'<h1>Terms &amp; Conditions</h1><div class="article-prose terms-prose">{items}</div>'
  f'<p class="terms-consent">{escape(TERMS_CONSENT)}</p></article></main>')
 html = f'<!doctype html><html lang="en-IN"><head>{head}{meta}</head><body class="article-page">{shell}{body}{footer}{invitation}</body></html>'
 html = re.sub(r'(href|src|srcset)="(assets/|style.css|brand.css|premium.css|site.js|motion.js)', r'\1="/\2', html)
 return html.replace('href="#', 'href="/#').replace('href="/#main"', 'href="#main"')


def booked_page(home, ev):
 """/<slug>/booked/: where Razorpay returns a guest after paying for a website booking. booked.js asks the
 server whether that booking is paid; only then does it show the booking and, if the guest agreed to share
 it with Meta, send the browser Purchase with the same event id as the server's, so Meta counts it once.
 Arriving without Razorpay's details (the shared payment page, a bookmark) shows a plain thank-you and
 sends nothing. Not indexed and not in the sitemap: it says nothing on its own."""
 c = ev['booking_confirmation']
 head = re.search(r'<head>(.*?)</head>', (ROOT/'templates/original-index.html').read_text(), re.S)[1]
 title = f"{c['title']} | {ev['name']}"
 head = re.sub(r'<title>.*?</title>', '<title>'+escape(title)+'</title>', head, count=1)
 head = re.sub(r'<meta name="description"[^>]*>', f'<meta name="description" content="{a(ev["name"])}">', head, count=1)
 head = head.replace('</script>', '</script>\n  <link rel="stylesheet" href="/'+ev['slug']+'/event.css?v=7">\n  <script src="/'+ev['slug']+'/booked.js?v=2" defer></script>', 1)
 meta = '\n  <meta name="robots" content="noindex,nofollow">\n  <meta name="referrer" content="no-referrer">\n'
 shell = re.search(r'<a class="skip".*?<main id="main">', home, re.S)[0].removesuffix('<main id="main">')
 footer = re.search(r'<footer>.*?</footer>', home, re.S)[0]
 invitation = re.search(r'<dialog id="invitation-dialog".*?</dialog>', home, re.S)[0]
 states = ''.join(f'<p data-when="{k}">{escape(c[k])}</p>' for k in ('checking', 'pending', 'closed', 'thanks'))
 paid = (f'<div data-when="paid"><p>{escape(c["paid"])}</p><dl class="booked-details">'
  f'<dt>{escape(c["booking_label"])}</dt><dd data-field="bookingId"></dd>'
  f'<dt>{escape(c["tickets_label"])}</dt><dd data-field="quantity"></dd>'
  f'<dt>{escape(c["total_label"])}</dt><dd data-field="total"></dd></dl></div>')
 body = (f'<main id="main"><article class="article-reading booked-page" data-booked data-state="thanks">'
  f'<p class="eyebrow">{escape(ev["name"]).upper()}</p><h1>{escape(c["title"])}</h1>'
  f'<div class="booked-status" role="status" aria-live="polite">{states}{paid}</div>'
  f'<p class="booked-event"><span>{full_date(ev["start_at"])}, {hours(ev)}</span><span>{escape(where(ev))}</span></p>'
  f'<p class="booked-contact">{escape(c["questions"])} <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>'
  f'<p><a class="text-link" href="{ev["path"]}">{escape(c["back"])} <span aria-hidden="true">→</span></a></p>'
  f'</article></main>')
 html = f'<!doctype html><html lang="en-IN"><head>{head}{meta}</head><body class="article-page">{shell}{body}{footer}{invitation}</body></html>'
 html = re.sub(r'(href|src|srcset)="(assets/|style.css|brand.css|premium.css|site.js|motion.js)', r'\1="/\2', html)
 return html.replace('href="#', 'href="/#').replace('href="/#main"', 'href="#main"')


def build(home):
 ev = load()
 folder = ROOT/'dist'/(ev['slug'] if ev else 'carnival')
 if not ev:
  retire(folder)
  return
 if folder.exists():
  shutil.rmtree(folder)
 folder.mkdir(parents=True)
 for name in ('event.css', 'event.js', 'booked.js'):
  shutil.copyfile(TEMPLATES/name, folder/name)
 if has_montage():
  for name in ('hero.mp4', 'hero.webm', 'hero-poster.jpg'):
   shutil.copyfile(MONTAGE/name, folder/name)
 title = f"{ev['name']} | {full_date(ev['start_at'])}, {ev['city']}"
 (folder/'index.html').write_text(assemble(home, ev, ev['path'], title, with_booking(ev, page(ev))))
 if ev.get('booking_confirmation'):
  (folder/'booked').mkdir()
  (folder/'booked'/'index.html').write_text(booked_page(home, ev))
 terms = ROOT/'dist/terms'; terms.mkdir(exist_ok=True)
 (terms/'index.html').write_text(terms_page(home, ev))
 sitemap = ROOT/'dist/sitemap.xml'
 loc = '  <url><loc>'+escape(url(ev['path']))+'</loc></url>\n'
 if loc not in sitemap.read_text():
  sitemap.write_text(sitemap.read_text().replace('</urlset>', loc+'</urlset>'))
 terms_loc = '  <url><loc>'+escape(url('/terms/'))+'</loc></url>\n'
 if terms_loc not in sitemap.read_text():
  sitemap.write_text(sitemap.read_text().replace('</urlset>', terms_loc+'</urlset>'))
 print(f"Built {ev['path']} ({ev['mode']} booking mode, booking API {ev['booking']}, {'montage' if has_montage() or (ROOT/'dist/assets/montage-carnival/wide.mp4').exists() else 'photo'} hero).")


def retire(folder):
 # Links shared on WhatsApp and Instagram keep working after the event: they land on the home page.
 if not folder.exists():
  return
 shutil.rmtree(folder)
 folder.mkdir()
 (folder/'index.html').write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
  '<meta http-equiv="refresh" content="0;url=/"><title>The Sphere</title><meta name="robots" content="noindex,follow"></head>'
  '<body><a href="/">Enter The Sphere</a></body></html>')
 # Razorpay's payment page sends guests back to /<slug>/booked/, so that address must not break either.
 (folder/'booked').mkdir()
 (folder/'booked'/'index.html').write_text((folder/'index.html').read_text())
 # The carnival's Terms & Conditions go with it.
 terms = folder.parent/'terms'
 if terms.exists():
  (terms/'index.html').write_text((folder/'index.html').read_text())
 print(f'Retired /{folder.name}/ to a redirect.')

#!/usr/bin/env python3
"""
Generate state/region hub pages for SEO.

Creates /race/best-road-races-{state-slug}/index.html for every state or
country with 3+ races. Targets queries like "best road races in Colorado",
"road races Michigan", "road cycling California".

Each page includes:
  - Race cards sorted by score
  - Mini SVG map with dots (US states use US outline, others show dot cluster)
  - Monthly calendar breakdown
  - Training plan CTA
  - JSON-LD (CollectionPage + BreadcrumbList + FAQPage + ItemList)

Usage:
    python wordpress/generate_state_hubs.py
    python wordpress/generate_state_hubs.py --output-dir /tmp/rl-state-test
"""

import argparse
import html as html_mod
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from brand_tokens import COLORS, get_font_face_css, get_ga4_head_snippet, get_tokens_css, RACER_RATING_THRESHOLD, SITE_BASE_URL
from shared_header import get_site_header_css, get_site_header_html
from endure_offer import endure_signup_url
from plan_offer import PRICE_LINE as PLAN_PRICE_LINE
from cookie_consent import get_consent_banner_html

PROJECT_ROOT = Path(__file__).resolve().parent.parent
from season import season_year  # noqa: E402
SEASON_YEAR = season_year()  # rider-facing season; rolls over in September
MIN_RACES = 3

from brand_tokens import TIER_NAMES  # noqa: E402  (one mapping, see brand_tokens)
TIER_COLORS = {
    1: COLORS["primary_brown"],
    2: COLORS["secondary_blue"],
    3: COLORS["steel"],
    4: COLORS["tier_4"],
}

# US state abbreviation → full name
STATE_ABBR = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

US_STATES = set(STATE_ABBR.values())

# Merge sub-regions into parent to avoid content cannibalization.
# Key = raw location suffix, Value = canonical region name.
REGION_MERGES = {
    "England": "UK",
    "Scotland": "UK",
    "Wales": "UK",
    "Northern Ireland": "UK",
    "British Columbia": "Canada",
    "Ontario": "Canada",
    "Quebec": "Canada",
    "Alberta": "Canada",
    "Nova Scotia": "Canada",
    "South Australia": "Australia",
    "Victoria": "Australia",
    "New South Wales": "Australia",
    "Queensland": "Australia",
    "Tasmania": "Australia",
    "Western Australia": "Australia",
}

MONTH_ORDER = {
    "January": 1, "February": 2, "March": 3, "April": 4, "May": 5, "June": 6,
    "July": 7, "August": 8, "September": 9, "October": 10, "November": 11, "December": 12,
}


def esc(text) -> str:
    return html_mod.escape(str(text)) if text else ""


def _slugify(name: str) -> str:
    """Convert state/country name to URL slug."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _discipline_label(races: list) -> str:
    """Return 'Road', 'Gran Fondo', or 'Cycling' based on discipline mix.

    - >= 70% gran_fondo → 'Gran Fondo'
    - >= 70% road → 'Road'
    - mixed → 'Cycling'
    """
    total = len(races)
    if total == 0:
        return "Cycling"
    road = sum(1 for r in races if r.get("discipline") == "road")
    road = sum(1 for r in races if r.get("discipline") == "road")
    if road / total >= 0.7:
        return "Gran Fondo"
    if road / total >= 0.7:
        return "Road"
    return "Cycling"


# ── Grouping logic ───────────────────────────────────────────────

def group_races_by_state(races: list) -> dict:
    """Group races by state/country from location field.

    Applies REGION_MERGES to prevent content cannibalization
    (e.g., England + Scotland → UK).
    """
    state_races = defaultdict(list)
    for r in races:
        loc = r.get("location", "")
        parts = [p.strip() for p in loc.split(",")]
        if len(parts) >= 2:
            state = parts[-1]
            # Normalize abbreviations
            if state in STATE_ABBR:
                state = STATE_ABBR[state]
            # Merge sub-regions into parent
            state = REGION_MERGES.get(state, state)
            state_races[state].append(r)
    # Filter to MIN_RACES+ and sort races by score
    return {
        s: sorted(rs, key=lambda x: -x.get("overall_score", 0))
        for s, rs in state_races.items()
        if len(rs) >= MIN_RACES
    }


# ── SVG map builder ─────────────────────────────────────────────

def build_dot_map_svg(races: list) -> str:
    """Simple dot map showing race locations."""
    lats = [r.get("lat", 0) for r in races if r.get("lat")]
    lngs = [r.get("lng", 0) for r in races if r.get("lng")]
    if len(lats) < 2:
        return ""

    # Compute bounding box with padding
    min_lat, max_lat = min(lats) - 1, max(lats) + 1
    min_lng, max_lng = min(lngs) - 1, max(lngs) + 1

    # Avoid zero range
    if max_lat - min_lat < 2:
        min_lat -= 1
        max_lat += 1
    if max_lng - min_lng < 2:
        min_lng -= 1
        max_lng += 1

    vw, vh = 500, 300
    padding = 40

    def project(lat, lng):
        x = padding + (lng - min_lng) / (max_lng - min_lng) * (vw - 2 * padding)
        y = padding + (max_lat - lat) / (max_lat - min_lat) * (vh - 2 * padding)
        return x, y

    parts = [f'<svg viewBox="0 0 {vw} {vh}" class="rl-state-map-svg" role="img" '
             f'aria-label="Map showing race locations">']

    # Background
    parts.append(f'  <rect width="{vw}" height="{vh}" fill="{COLORS["silver"]}" rx="0"/>')

    # Plot dots with labels
    placed_labels = []
    for r in races:
        lat = r.get("lat")
        lng = r.get("lng")
        if not lat or not lng:
            continue
        x, y = project(lat, lng)
        tier = r.get("tier", 3)
        color = TIER_COLORS.get(tier, COLORS["steel"])
        radius = 7 if tier <= 2 else 5

        parts.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{color}" opacity="0.85">'
                     f'<title>{esc(r["name"])} — T{tier} ({r.get("overall_score",0)})</title></circle>')

        # Label (avoid collision)
        label = r["name"][:20]
        ly = y - 12
        for px, py in placed_labels:
            if abs(x - px) < 80 and abs(ly - py) < 12:
                ly -= 14
        placed_labels.append((x, ly))
        parts.append(f'  <text x="{x:.1f}" y="{ly:.1f}" text-anchor="middle" '
                     f'font-family="JetBrains Mono,monospace" font-size="8" '
                     f'fill="{COLORS["dark_brown"]}">{esc(label)}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


# ── Monthly breakdown ────────────────────────────────────────────

def build_monthly_breakdown(races: list) -> str:
    """Group races by month in a compact list."""
    by_month = defaultdict(list)
    for r in races:
        month = r.get("month", "TBD")
        by_month[month].append(r)

    if not by_month:
        return ""

    months_sorted = sorted(by_month.keys(), key=lambda m: MONTH_ORDER.get(m, 13))

    rows = []
    for month in months_sorted:
        month_races = sorted(by_month[month], key=lambda x: -x.get("overall_score", 0))
        race_links = ", ".join(
            f'<a href="/race/{esc(r["slug"])}/">{esc(r["name"][:30])}</a>'
            for r in month_races
        )
        rows.append(f'<tr><td class="rl-state-month">{esc(month)}</td>'
                     f'<td class="rl-state-month-count">{len(month_races)}</td>'
                     f'<td class="rl-state-month-races">{race_links}</td></tr>')

    return f'''<table class="rl-state-calendar">
  <thead><tr><th>Month</th><th>#</th><th>Races</th></tr></thead>
  <tbody>{"".join(rows)}</tbody>
</table>'''


# ── Race cards ───────────────────────────────────────────────────

def build_race_cards(races: list) -> str:
    """Race card list sorted by score."""
    cards = []
    for r in races:
        score = r.get("overall_score", 0)
        tier = r.get("tier", 3)
        tier_color = TIER_COLORS.get(tier, COLORS["steel"])
        slug = r.get("slug", "")
        name = r.get("name", "")
        location = r.get("location", "")
        tagline = r.get("tagline", "")
        distance = r.get("distance_mi")
        elevation = r.get("elevation_ft")
        month = r.get("month", "")

        stat_parts = []
        if distance:
            stat_parts.append(f"{distance} mi")
        if elevation:
            try:
                stat_parts.append(f"{int(elevation):,} ft")
            except (ValueError, TypeError):
                stat_parts.append(f"{elevation} ft")
        if month:
            stat_parts.append(month)
        stats = " · ".join(stat_parts)

        # Racer rating — show pct if available, otherwise CTA
        rr_pct = r.get("racer_pct")
        rr_total = r.get("racer_total", 0)
        if rr_pct is not None and rr_total >= RACER_RATING_THRESHOLD:
            racer_html = f'''<div class="rl-state-card-racer">
  <div class="rl-state-card-racer-num" style="color:{COLORS["signal_red"]}">{rr_pct}%</div>
  <div class="rl-state-card-racer-label">{rr_total} RATINGS</div>
</div>'''
        else:
            racer_html = f'''<div class="rl-state-card-racer rl-state-card-racer--empty">
  <div class="rl-state-card-racer-num">&mdash;</div>
  <div class="rl-state-card-racer-label">NO RATINGS</div>
</div>'''

        cards.append(f'''<a href="/race/{esc(slug)}/" class="rl-state-card">
  <div class="rl-state-card-scores">
    <div class="rl-state-card-gg">
      <div class="rl-state-card-score" style="color:{tier_color}">{score}</div>
      <div class="rl-state-card-score-label">GG</div>
    </div>
    {racer_html}
  </div>
  <div class="rl-state-card-body">
    <div class="rl-state-card-tier" style="border-color:{tier_color}">T{tier} {esc(TIER_NAMES.get(tier,""))}</div>
    <div class="rl-state-card-name">{esc(name)}</div>
    <div class="rl-state-card-location">{esc(location)}</div>
    <div class="rl-state-card-stats">{esc(stats)}</div>
  </div>
</a>''')

    return "\n".join(cards)


# ── FAQ ──────────────────────────────────────────────────────────

def build_faq(state: str, races: list, disc_label: str = "Road") -> tuple:
    """Build FAQ HTML + JSON-LD. Returns (html, jsonld)."""
    total = len(races)
    t1 = [r for r in races if r.get("tier") == 1]
    t2 = [r for r in races if r.get("tier") == 2]
    top = races[0] if races else None
    dl = disc_label.lower()

    pairs = []

    # Q1: How many races are in {state}?
    pairs.append((
        f"How many {dl} races are in {state}?",
        f"We track {total} {dl} races in {state}, including "
        f"{len(t1)} Elite (Tier 1) and {len(t2)} Contender (Tier 2) events. "
        f"See the full list above, ranked by our 15-dimension Roadie Labs Rating."
    ))

    # Q2: What is the best race in {state}?
    if top:
        pairs.append((
            f"What is the best {dl} race in {state}?",
            f"{top['name']} is the highest-rated race in {state} with a "
            f"Roadie Labs score of {top.get('overall_score',0)}/100. "
            f"Located in {top.get('location','')}, it takes place in {top.get('month','')}."
        ))

    # Q3: When is racing season in {state}?
    months = sorted(set(r.get("month", "") for r in races if r.get("month")),
                    key=lambda m: MONTH_ORDER.get(m, 13))
    if months:
        pairs.append((
            f"When is {dl} racing season in {state}?",
            f"{disc_label} races in {state} run from {months[0]} through {months[-1]}. "
            f"Peak months include {', '.join(months[1:4])}." if len(months) > 3 else
            f"{disc_label} races in {state} take place in {', '.join(months)}."
        ))

    # Q4: Are there beginner-friendly races?
    easy = [r for r in races if r.get("scores", {}).get("technicality", 3) <= 2
            and r.get("scores", {}).get("length", 3) <= 2]
    if easy:
        names = ", ".join(r["name"] for r in easy[:3])
        pairs.append((
            f"Are there beginner-friendly {dl} races in {state}?",
            f"Yes! {names} {'are' if len(easy[:3]) > 1 else 'is'} among the most accessible "
            f"races in {state}, with lower technicality and shorter distances."
        ))

    # Build HTML
    details = []
    for q, a in pairs:
        details.append(
            f'<details class="rl-state-faq-item"><summary>{esc(q)}</summary>'
            f'<p>{esc(a)}</p></details>'
        )
    faq_html = f'''<section class="rl-state-faq">
  <h2>Frequently Asked Questions</h2>
  {"".join(details)}
</section>'''

    # JSON-LD
    faq_entities = [
        {
            "@type": "Question",
            "name": q,
            "acceptedAnswer": {"@type": "Answer", "text": a},
        }
        for q, a in pairs
    ]
    faq_jsonld = json.dumps(
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faq_entities},
        ensure_ascii=False, indent=2,
    )
    return faq_html, faq_jsonld


# ── Page assembly ────────────────────────────────────────────────

def build_state_page(state: str, races: list, total_races: int) -> str:
    """Generate a complete state hub page."""
    slug = _slugify(state)
    page_slug = f"best-road-races-{slug}"
    canonical = f"{SITE_BASE_URL}/race/{page_slug}/"

    is_us_state = state in US_STATES
    region_type = "state" if is_us_state else "country"

    t1_count = sum(1 for r in races if r.get("tier") == 1)
    t2_count = sum(1 for r in races if r.get("tier") == 2)

    disc_label = _discipline_label(races)
    title = f"Best {disc_label} Races in {state} ({SEASON_YEAR}) | Roadie Labs"
    # Keep meta description under 160 chars
    tier_note = ""
    if t1_count:
        tier_note = f" Including {t1_count} Elite-tier events."
    elif t2_count:
        tier_note = f" Including {t2_count} Contender-tier events."
    description = (
        f"All {len(races)} {disc_label.lower()} races in {state}, "
        f"ranked by Roadie Labs Rating.{tier_note} "
        f"Find your next race in {state}."
    )
    # Safety truncation — should never trigger if template is well-designed
    if len(description) > 160:
        description = description[:157] + "..."

    # Build sections
    map_svg = build_dot_map_svg(races)
    cards_html = build_race_cards(races)
    calendar_html = build_monthly_breakdown(races)
    faq_html, faq_jsonld = build_faq(state, races, disc_label)

    font_face = get_font_face_css()
    tokens = get_tokens_css()

    # JSON-LD
    breadcrumb_jsonld = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Road Races", "item": f"{SITE_BASE_URL}/road-races/"},
            {"@type": "ListItem", "position": 3, "name": f"Best in {state}", "item": canonical},
        ],
    }, ensure_ascii=False, indent=2)

    item_list_entries = []
    for i, r in enumerate(races, 1):
        item_list_entries.append({
            "@type": "ListItem",
            "position": i,
            "name": r.get("name", ""),
            "url": f"{SITE_BASE_URL}/race/{r.get('slug', '')}/",
        })
    item_list_jsonld = json.dumps({
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Best {disc_label} Races in {state}",
        "numberOfItems": len(races),
        "itemListOrder": "https://schema.org/ItemListOrderDescending",
        "itemListElement": item_list_entries,
    }, ensure_ascii=False, indent=2)

    # Intro text
    disc_lower = disc_label.lower()
    if t1_count:
        intro = (
            f"{state} is home to {len(races)} {disc_lower} races in our database, "
            f"including {t1_count} Elite-tier events that rank among the best in the world. "
            f"Whether you're chasing a bucket-list finish or exploring new terrain, "
            f"{state} has a race for every rider."
        )
    elif t2_count:
        intro = (
            f"With {len(races)} {disc_lower} races tracked, {state} offers a deep bench of "
            f"quality events — including {t2_count} Contender-tier races with strong reputations "
            f"and competitive fields. Here's every race in {state}, ranked."
        )
    else:
        intro = (
            f"{state} has {len(races)} {disc_lower} races in our database, from grassroots events "
            f"to regional favorites. Explore the full list below, ranked by our "
            f"15-dimension Roadie Labs Rating."
        )

    map_section = f'''<div class="rl-state-map">{map_svg}</div>''' if map_svg else ""

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="icon" href="/favicon.ico" sizes="32x32">
  <link rel="icon" type="image/svg+xml" href="/race/assets/rl-icon.svg?v=siped-1">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical)}">
  <meta property="og:image" content="{SITE_BASE_URL}/og/homepage.jpg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:site_name" content="Roadie Labs">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:image" content="{SITE_BASE_URL}/og/homepage.jpg">
  <script type="application/ld+json">
  {breadcrumb_jsonld}
  </script>
  <script type="application/ld+json">
  {item_list_jsonld}
  </script>
  <script type="application/ld+json">
  {faq_jsonld}
  </script>
  <style>
{font_face}
{tokens}

body {{ margin: 0; background: var(--rl-color-paper); }}
*, *::before, *::after {{ border-radius: 0 !important; box-shadow: none !important; }}

.rl-state-page {{
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px;
  font-family: var(--rl-font-data);
  color: var(--rl-color-ink);
}}

{get_site_header_css()}

/* Breadcrumb */
.rl-state-breadcrumb {{ font-size: 11px; color: var(--rl-color-graphite); padding: 12px 0; letter-spacing: 0.5px; }}
.rl-state-breadcrumb a {{ color: var(--rl-color-graphite); text-decoration: none; }}
.rl-state-breadcrumb a:hover {{ color: var(--rl-color-ink); }}

/* Hero */
.rl-state-hero {{
  background: var(--rl-color-paper);
  color: var(--rl-color-ink);
  padding: 48px 32px;
  margin: 0 -24px;
  border-bottom: 2px solid var(--rl-color-ink);
}}
.rl-state-hero h1 {{
  font-family: var(--rl-font-editorial);
  font-size: 32px;
  font-weight: 700;
  line-height: 1.2;
  margin: 0 0 12px;
  color: var(--rl-color-ink);
}}
.rl-state-hero-count {{
  font-size: 13px;
  color: var(--rl-color-graphite);
  letter-spacing: 1px;
  text-transform: uppercase;
}}
.rl-state-intro {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  line-height: 1.7;
  max-width: 720px;
  padding: 24px 0;
  border-bottom: 2px solid var(--rl-color-silver);
}}

/* Section headings */
.rl-state-page h2 {{
  font-family: var(--rl-font-editorial);
  font-size: 22px;
  font-weight: 700;
  margin: 40px 0 16px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--rl-color-silver);
}}

/* Map */
.rl-state-map {{ margin: 24px 0; text-align: center; }}
.rl-state-map-svg {{ max-width: 600px; width: 100%; height: auto; }}

/* Cards — RT-style with prominent score */
.rl-state-grid {{ display: flex; flex-direction: column; gap: 0; }}
.rl-state-card {{
  display: flex;
  align-items: stretch;
  border-bottom: 1px solid var(--rl-color-silver);
  text-decoration: none;
  color: inherit;
  transition: background 0.15s, border-color 0.15s;
}}
.rl-state-card:first-child {{ border-top: 1px solid var(--rl-color-silver); }}
.rl-state-card:hover {{ background: var(--rl-color-zebra); border-color: var(--rl-color-ink); }}
.rl-state-card-scores {{
  display: flex;
  align-items: stretch;
  border-right: 1px solid var(--rl-color-silver);
}}
.rl-state-card-gg, .rl-state-card-racer {{
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 56px;
  padding: 12px 8px;
}}
.rl-state-card-racer {{
  border-left: 1px solid var(--rl-color-silver);
}}
.rl-state-card-racer--empty {{ opacity: 0.45; }}
.rl-state-card:hover .rl-state-card-racer--empty {{ opacity: 0.7; }}
.rl-state-card-score {{
  font-family: var(--rl-font-editorial);
  font-size: 26px;
  font-weight: 700;
  line-height: 1;
}}
.rl-state-card-score-label {{
  font-family: var(--rl-font-data);
  font-size: 8px;
  font-weight: 700;
  letter-spacing: 2px;
  color: var(--rl-color-graphite);
  margin-top: 3px;
}}
.rl-state-card-racer-num {{
  font-family: var(--rl-font-editorial);
  font-size: 18px;
  font-weight: 700;
  line-height: 1;
}}
.rl-state-card-racer-label {{
  font-family: var(--rl-font-data);
  font-size: 7px;
  font-weight: 700;
  letter-spacing: 1.5px;
  color: var(--rl-color-graphite);
  margin-top: 3px;
  text-transform: uppercase;
}}
.rl-state-card-body {{
  flex: 1;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}}
.rl-state-card-tier {{
  display: inline-block;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  padding: 1px 6px;
  border: 1px solid;
  margin-bottom: 4px;
}}
.rl-state-card-name {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  font-weight: 700;
  margin-bottom: 2px;
  color: var(--rl-color-ink);
}}
.rl-state-card-location {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  text-transform: uppercase;
  letter-spacing: 1px;
  margin-bottom: 0;
}}
.rl-state-card-stats {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  margin-top: 6px;
  letter-spacing: 0.5px;
}}

/* Calendar */
.rl-state-calendar {{
  width: 100%;
  border-collapse: collapse;
  margin: 16px 0;
}}
.rl-state-calendar th {{
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 2px;
  text-transform: uppercase;
  text-align: left;
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
  color: var(--rl-color-graphite);
}}
.rl-state-month {{
  font-weight: 700;
  font-size: 12px;
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
  width: 90px;
}}
.rl-state-month-count {{
  font-size: 12px;
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
  width: 30px;
  text-align: center;
  color: var(--rl-color-graphite);
}}
.rl-state-month-races {{
  font-size: 12px;
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
}}
.rl-state-month-races a {{
  color: var(--rl-color-ink);
  text-decoration: none;
}}
.rl-state-month-races a:hover {{ text-decoration: underline; }}

/* FAQ */
.rl-state-faq {{ margin: 32px 0; }}
.rl-state-faq-item {{ border-bottom: 1px solid var(--rl-color-silver); padding: 12px 0; }}
.rl-state-faq-item summary {{
  font-family: var(--rl-font-editorial);
  font-size: 15px;
  font-weight: 700;
  cursor: pointer;
}}
.rl-state-faq-item summary:hover {{ color: var(--rl-color-ink); }}
.rl-state-faq-item p {{
  font-size: 14px;
  line-height: 1.7;
  margin: 8px 0 0;
  color: var(--rl-color-graphite);
}}

/* CTA */
.rl-state-cta {{
  background: var(--rl-color-paper);
  color: var(--rl-color-ink);
  padding: 32px;
  margin: 32px -24px;
  text-align: center;
  border-top: 2px solid var(--rl-color-ink);
  border-bottom: 2px solid var(--rl-color-ink);
}}
.rl-state-cta h2 {{ color: var(--rl-color-ink); border-bottom-color: var(--rl-color-ink); margin-top: 0; }}
.rl-state-cta p {{ font-size: 14px; line-height: 1.6; color: var(--rl-color-graphite); }}
.rl-state-cta-btn {{
  display: inline-block;
  padding: 12px 28px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 2px;
  text-transform: uppercase;
  text-decoration: none;
  border: 2px solid var(--rl-color-offer);
  color: var(--rl-color-white);
  background: var(--rl-color-offer);
  margin-top: 12px;
  transition: all 0.2s;
}}
.rl-state-cta-btn:hover {{ background: var(--rl-color-offer-dark); border-color: var(--rl-color-offer-dark); }}

/* Footer */
.rl-state-footer {{
  padding: 24px 0;
  margin-top: 32px;
  border-top: 2px solid var(--rl-color-ink);
  text-align: center;
  font-size: 11px;
  color: var(--rl-color-graphite);
  letter-spacing: 1px;
  text-transform: uppercase;
}}
.rl-state-footer a {{ color: var(--rl-color-graphite); text-decoration: none; }}
.rl-state-footer a:hover {{ color: var(--rl-color-ink); }}

/* Mobile */
@media (max-width: 768px) {{
  .rl-state-hero {{ padding: 32px 20px; }}
  .rl-state-hero h1 {{ font-size: 26px; }}
  .rl-state-cta {{ padding: 24px 16px; }}
}}
@media (max-width: 480px) {{
  .rl-state-page {{ padding: 0 12px; }}
  .rl-state-hero {{ padding: 24px 12px; margin: 0 -12px; }}
  .rl-state-hero h1 {{ font-size: 22px; }}
  .rl-state-card-gg, .rl-state-card-racer {{ min-width: 42px; padding: 10px 6px; }}
  .rl-state-card-score {{ font-size: 18px; }}
  .rl-state-card-racer-num {{ font-size: 14px; }}
  .rl-state-card-body {{ padding: 10px 12px; }}
  .rl-state-card-name {{ font-size: 14px; }}
  .rl-state-cta {{ margin: 32px -12px; }}
}}
  </style>
  {get_ga4_head_snippet()}
</head>
<body>

<div class="rl-state-page">

  {get_site_header_html(active="races")}

  <div class="rl-state-breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/road-races/">Road Races</a> &rsaquo; {esc(state)}
  </div>

  <section class="rl-state-hero">
    <h1>Best {disc_label} Races in {esc(state)}</h1>
    <div class="rl-state-hero-count">{len(races)} RACES &middot; RANKED BY ROADIE LABS RATING</div>
  </section>

  <p class="rl-state-intro">{esc(intro)}</p>

  {map_section}

  <h2>All {len(races)} {disc_label} Races in {esc(state)}</h2>
  <div class="rl-state-grid">
    {cards_html}
  </div>

  <h2>Race Calendar</h2>
  {calendar_html}

  {faq_html}

  <section class="rl-state-cta">
    <h2>Racing in {esc(state)}?</h2>
    <p>Train for any {esc(state)} road race in Endure &mdash; structured workouts matched to your race date, terrain, and weekly hours.</p>
    <a href="{esc(endure_signup_url(medium='state-hub', content=f'best-road-races-{_slugify(state)}'))}" class="rl-state-cta-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="state-hub" data-ga-race="" data-ga-label="state_hub_{esc(_slugify(state))}">Train in Endure &mdash; 14 Days Free &rarr;</a>
    <p style="font-size:11px;color:var(--rl-color-graphite);margin-top:8px">14 days free, no card required. Nothing is charged when the trial ends unless you choose a plan: $24/month or $199/year.</p>
  </section>

  <footer class="rl-state-footer">
    <a href="/">Roadie Labs</a> &middot; {total_races} races rated &middot;
    <a href="/road-races/">Search All</a> &middot;
    <a href="/race/methodology/">Methodology</a>
  </footer>

</div>

{get_consent_banner_html()}
</body>
</html>'''


# ── Main ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Generate state/region hub pages")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "wordpress" / "output"

    index_path = PROJECT_ROOT / "web" / "race-index.json"
    if not index_path.exists():
        print("ERROR: web/race-index.json not found.", file=sys.stderr)
        sys.exit(1)

    with open(index_path, "r", encoding="utf-8") as f:
        all_races = json.load(f)
    print(f"Loaded {len(all_races)} races from index")

    state_groups = group_races_by_state(all_races)
    print(f"Found {len(state_groups)} states/countries with {MIN_RACES}+ races")

    generated = 0
    for state, races in sorted(state_groups.items(), key=lambda x: -len(x[1])):
        slug = _slugify(state)
        page_slug = f"best-road-races-{slug}"
        page_dir = output_dir / page_slug
        page_dir.mkdir(parents=True, exist_ok=True)

        page_html = build_state_page(state, races, len(all_races))
        out_path = page_dir / "index.html"
        out_path.write_text(page_html, encoding="utf-8")
        generated += 1
        print(f"  {page_slug}/ ({len(races)} races)")

    print(f"\nDone. {generated} state hub pages generated in {output_dir}/")


if __name__ == "__main__":
    main()

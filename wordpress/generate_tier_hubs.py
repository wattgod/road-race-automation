#!/usr/bin/env python3
"""
Generate tier hub landing pages for SEO.

Creates 4 static pages at /race/tier-{1..4}/index.html with all races
in that tier. Targets "best road races", "bucket list road events",
"regional road races" type queries.

Usage:
    python wordpress/generate_tier_hubs.py
    python wordpress/generate_tier_hubs.py --output-dir /tmp/rl-test
"""

import argparse
import html as html_mod
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from brand_tokens import COLORS, TIER_NAMES, get_font_face_css, get_ga4_head_snippet, get_tokens_css
from endure_offer import endure_signup_url
from shared_header import get_site_header_css, get_site_header_html
from cookie_consent import get_consent_banner_html

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Counts in titles/descriptions are filled from the race index at build time
# ({count}, {Races}, {n_races}); a tier with no races fails the build rather
# than print a number. Tier names come from brand_tokens.TIER_NAMES.
TIER_META = {
    1: {
        "name": TIER_NAMES[1],
        "slug": "tier-1",
        "title": "The {count} Best Road {Races} in the World | Roadie Labs",
        "h1": f"Tier 1 — {TIER_NAMES[1]}",
        "description": "The definitive road events — the deepest fields and the "
                       "courses that anchor the calendar. Tier 1 holds {n_races}.",
        "intro": (
            "These are the races that define road cycling. Every Tier 1 event has earned "
            "its place through a combination of deep competition, demanding terrain, "
            "strong community, and a reputation that carries across the sport. If you only "
            "race road a few times in your life, start here."
        ),
    },
    2: {
        "name": TIER_NAMES[2],
        "slug": "tier-2",
        "title": "{count} Must-Do Road {Races} | " + TIER_NAMES[2] + " Tier | Roadie Labs",
        "h1": f"Tier 2 — {TIER_NAMES[2]}",
        "description": "Established road races with strong reputations and competitive fields. "
                       "The next tier of must-do events for serious road riders.",
        "intro": (
            "Contender-tier races are the backbone of competitive road. Each one brings "
            "something distinctive — whether it's a legendary climb, a grassroots-to-big-time "
            "origin story, or a course that punches well above its profile. These are the races "
            "that regulars swear by and newcomers discover with delight."
        ),
    },
    3: {
        "name": TIER_NAMES[3],
        "slug": "tier-3",
        "title": "Regional Road Favorites | " + TIER_NAMES[3] + " Tier | Roadie Labs",
        "h1": f"Tier 3 — {TIER_NAMES[3]}",
        "description": "Strong local scenes, genuine road character. Regional favorites "
                       "and emerging races worth the entry fee.",
        "intro": (
            f"The {TIER_NAMES[3]} tier is where road gets personal. These are the races your local "
            "riding crew talks about all winter — the events that define a region's road "
            "identity. Smaller fields, raw courses, and the kind of post-race camaraderie "
            "that only happens when everyone shares the same mud-caked suffering."
        ),
    },
    4: {
        "name": TIER_NAMES[4],
        "slug": "tier-4",
        "title": "Grassroots Road Events | " + TIER_NAMES[4] + " Tier | Roadie Labs",
        "h1": f"Tier 4 — {TIER_NAMES[4]}",
        "description": "Up-and-coming races and local grinders. Small fields, raw vibes, "
                       "and the future of the sport.",
        "intro": (
            "Every great race started somewhere. Tier 4 is the proving ground — the events "
            "where a handful of riders show up because someone with a Garmin and a dream "
            "mapped out a route. Low entry fees, zero pretense, and the purest expression "
            "of what road riding was always about."
        ),
    },
}


def esc(text) -> str:
    return html_mod.escape(str(text)) if text else ""


def n_races(count: int) -> str:
    """'1 race' / '25 races'."""
    return f"{count} race" if count == 1 else f"{count} races"


def tier_meta(tier: int, count: int) -> dict:
    """TIER_META[tier] with its counts filled from the race index.

    Refuses (ValueError) when the tier has no races: no page, and no
    made-up number, for a tier the index can't support."""
    if not isinstance(count, int) or count < 1:
        raise ValueError(f"tier {tier} has no races in the index; refusing to build its hub")
    fields = {"count": count, "Races": "Race" if count == 1 else "Races",
              "n_races": n_races(count)}
    return {k: (v.format(**fields) if k in ("title", "description") else v)
            for k, v in TIER_META[tier].items()}


def build_hub_page(tier: int, races: list, all_races: list) -> str:
    """Generate a full tier hub page."""
    meta = tier_meta(tier, len(races))
    tier_color = COLORS.get(f"tier_{tier}", COLORS["primary_brown"])

    # Sort races by score descending
    races = sorted(races, key=lambda r: r.get("overall_score", 0), reverse=True)

    # Build race cards
    cards_html = []
    for r in races:
        score = r.get("overall_score", 0)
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
        stats_line = " · ".join(stat_parts)

        cards_html.append(f'''<a href="/race/{esc(slug)}/" class="rl-hub-card">
      <div class="rl-hub-card-score">{score}</div>
      <div class="rl-hub-card-body">
        <div class="rl-hub-card-name">{esc(name)}</div>
        <div class="rl-hub-card-location">{esc(location)}</div>
        <div class="rl-hub-card-tagline">{esc(tagline)}</div>
        <div class="rl-hub-card-stats">{esc(stats_line)}</div>
      </div>
    </a>''')

    cards = "\n    ".join(cards_html)

    # Build ItemList JSON-LD
    item_list_entries = []
    for i, r in enumerate(races, 1):
        slug = r.get("slug", "")
        item_list_entries.append(json.dumps({
            "@type": "ListItem",
            "position": i,
            "name": r.get("name", ""),
            "url": "https://roadielabs.com/race/" + slug + "/"
        }, ensure_ascii=False))
    item_list_json = ",\n      ".join(item_list_entries)

    # Tier navigation
    tier_nav_items = []
    for t in [1, 2, 3, 4]:
        tm = TIER_META[t]
        active = ' class="active"' if t == tier else ""
        count_t = sum(1 for r in all_races if r.get("tier") == t)
        tier_nav_items.append(
            f'<a href="/race/{tm["slug"]}/"{active}>T{t} {esc(tm["name"])} ({count_t})</a>'
        )
    tier_nav = "\n      ".join(tier_nav_items)

    canonical = f"https://roadielabs.com/race/{meta['slug']}/"

    font_face = get_font_face_css()
    tokens = get_tokens_css()

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(meta["title"])}</title>
  <meta name="description" content="{esc(meta["description"])}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="icon" href="/favicon.ico" sizes="32x32">
  <link rel="icon" type="image/svg+xml" href="/race/assets/rl-icon.svg?v=siped-1">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <meta property="og:title" content="{esc(meta["title"])}">
  <meta property="og:description" content="{esc(meta["description"])}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical)}">
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    "name": "{esc(meta["h1"])}",
    "description": "{esc(meta["description"])}",
    "url": "{esc(canonical)}",
    "numberOfItems": {len(races)},
    "isPartOf": {{
      "@type": "WebSite",
      "name": "Roadie Labs",
      "url": "https://roadielabs.com"
    }}
  }}
  </script>
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    "itemListElement": [
      {{
        "@type": "ListItem",
        "position": 1,
        "name": "Home",
        "item": "https://roadielabs.com/"
      }},
      {{
        "@type": "ListItem",
        "position": 2,
        "name": "Road Races",
        "item": "https://roadielabs.com/road-races/"
      }},
      {{
        "@type": "ListItem",
        "position": 3,
        "name": "Tier {tier} — {esc(meta["name"])}",
        "item": "{esc(canonical)}"
      }}
    ]
  }}
  </script>
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "ItemList",
    "name": "{esc(meta["h1"])}",
    "numberOfItems": {len(races)},
    "itemListOrder": "https://schema.org/ItemListOrderDescending",
    "itemListElement": [
      {item_list_json}
    ]
  }}
  </script>
  <style>
{font_face}
{tokens}

.rl-hub-page {{
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px;
  font-family: var(--rl-font-data);
  color: var(--rl-color-ink);
  background: var(--rl-color-paper);
  min-height: 100vh;
}}
.rl-hub-page *, .rl-hub-page *::before, .rl-hub-page *::after {{
  border-radius: 0 !important;
  box-shadow: none !important;
}}

{get_site_header_css()}

/* Breadcrumb */
.rl-hub-breadcrumb {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  padding: 12px 0;
  letter-spacing: 0.5px;
}}
.rl-hub-breadcrumb a {{
  color: var(--rl-color-graphite);
  text-decoration: none;
}}
.rl-hub-breadcrumb a:hover {{
  color: var(--rl-color-ink);
}}

/* Hero */
.rl-hub-hero {{
  background: var(--rl-color-ink);
  color: var(--rl-color-paper);
  padding: 48px 32px;
  margin: 0 -24px;
  border-bottom: 4px double var(--rl-color-ink);
}}
.rl-hub-hero-tier {{
  display: inline-block;
  background: {tier_color};
  color: var(--rl-color-paper);
  padding: 4px 12px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2px;
  text-transform: uppercase;
  border: 2px solid var(--rl-color-paper);
  margin-bottom: 16px;
}}
.rl-hub-hero h1 {{
  font-family: var(--rl-font-editorial);
  font-size: 36px;
  font-weight: 700;
  line-height: 1.1;
  margin-bottom: 12px;
}}
.rl-hub-hero-count {{
  font-size: 13px;
  color: var(--rl-color-light-steel);
  letter-spacing: 1px;
  text-transform: uppercase;
}}
.rl-hub-intro {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  line-height: 1.7;
  color: var(--rl-color-ink);
  max-width: 720px;
  padding: 24px 0;
  border-bottom: 2px solid var(--rl-color-silver);
}}

/* Tier nav */
.rl-hub-tier-nav {{
  display: flex;
  gap: 0;
  border-bottom: 2px solid var(--rl-color-ink);
}}
.rl-hub-tier-nav a {{
  flex: 1;
  text-align: center;
  padding: 10px 8px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
  text-decoration: none;
  color: var(--rl-color-graphite);
  border-right: 2px solid var(--rl-color-ink);
}}
.rl-hub-tier-nav a:last-child {{
  border-right: none;
}}
.rl-hub-tier-nav a.active {{
  background: var(--rl-color-ink);
  color: var(--rl-color-paper);
}}
.rl-hub-tier-nav a:hover:not(.active) {{
  background: var(--rl-color-zebra);
}}

/* Cards grid */
.rl-hub-grid {{
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 0;
}}
.rl-hub-card {{
  display: flex;
  align-items: stretch;
  border-bottom: 2px solid var(--rl-color-ink);
  text-decoration: none;
  color: inherit;
  transition: background 0.15s;
}}
.rl-hub-card:first-child {{
  border-top: 2px solid var(--rl-color-ink);
}}
.rl-hub-card:hover {{
  background: var(--rl-color-zebra);
}}
.rl-hub-card-score {{
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 64px;
  font-family: var(--rl-font-editorial);
  font-size: 24px;
  font-weight: 700;
  color: {tier_color};
  border-right: 2px solid var(--rl-color-ink);
  padding: 12px 8px;
}}
.rl-hub-card-body {{
  flex: 1;
  padding: 12px 16px;
}}
.rl-hub-card-name {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  font-weight: 700;
  color: var(--rl-color-ink);
  margin-bottom: 2px;
}}
.rl-hub-card-location {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  text-transform: uppercase;
  letter-spacing: 1px;
  margin-bottom: 4px;
}}
.rl-hub-card-tagline {{
  font-family: var(--rl-font-editorial);
  font-size: 13px;
  color: var(--rl-color-ink);
  line-height: 1.4;
}}
.rl-hub-card-stats {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  margin-top: 4px;
  letter-spacing: 0.5px;
}}

/* Endure CTA band */
.rl-hub-cta {{
  background: var(--rl-color-paper);
  color: var(--rl-color-ink);
  padding: 32px;
  margin: 32px -24px 0;
  text-align: center;
  border-top: 2px solid var(--rl-color-ink);
  border-bottom: 2px solid var(--rl-color-ink);
}}
.rl-hub-cta h2 {{
  font-family: var(--rl-font-editorial);
  font-size: 22px;
  font-weight: 700;
  margin: 0 0 10px;
  color: var(--rl-color-ink);
}}
.rl-hub-cta p {{
  font-size: 14px;
  line-height: 1.6;
  color: var(--rl-color-graphite);
  max-width: 560px;
  margin: 0 auto 14px;
}}
.rl-hub-cta-btn {{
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
  transition: background 0.2s, border-color 0.2s;
}}
.rl-hub-cta-btn:hover {{
  background: var(--rl-color-offer-dark);
  border-color: var(--rl-color-offer-dark);
}}
.rl-hub-cta-terms {{
  font-size: 11px;
  color: var(--rl-color-graphite);
  margin: 10px auto 0;
}}

/* Footer */
.rl-hub-footer {{
  padding: 24px 0;
  margin-top: 32px;
  border-top: 4px double var(--rl-color-ink);
  text-align: center;
  font-size: 11px;
  color: var(--rl-color-graphite);
  letter-spacing: 1px;
  text-transform: uppercase;
}}
.rl-hub-footer a {{
  color: var(--rl-color-graphite);
  text-decoration: none;
}}
.rl-hub-footer a:hover {{
  color: var(--rl-color-ink);
}}

/* Mobile */
@media (max-width: 768px) {{
  .rl-hub-hero {{ padding: 32px 20px; }}
  .rl-hub-hero h1 {{ font-size: 28px; }}
  .rl-hub-tier-nav a {{ font-size: 9px; padding: 8px 4px; }}
}}
@media (max-width: 480px) {{
  .rl-hub-page {{ padding: 0 12px; }}
  .rl-hub-hero {{ padding: 24px 12px; margin: 0 -12px; }}
  .rl-hub-hero h1 {{ font-size: 22px; }}
  .rl-hub-card-score {{ min-width: 48px; font-size: 18px; }}
  .rl-hub-card-body {{ padding: 10px 12px; }}
  .rl-hub-card-name {{ font-size: 14px; }}
  .rl-hub-cta {{ margin: 32px -12px 0; padding: 24px 16px; }}
}}
  </style>
  {get_ga4_head_snippet()}
</head>
<body style="margin:0;background:var(--rl-color-paper)">

<div class="rl-hub-page">

  {get_site_header_html(active="races")}

  <div class="rl-hub-breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/road-races/">Road Races</a> &rsaquo; {esc(meta["name"])}
  </div>

  <div class="rl-hub-tier-nav">
    {tier_nav}
  </div>

  <section class="rl-hub-hero">
    <div class="rl-hub-hero-tier">Tier {tier}</div>
    <h1>{esc(meta["h1"])}</h1>
    <div class="rl-hub-hero-count">{n_races(len(races))} &middot; Scored &amp; ranked by Roadie Labs</div>
  </section>

  <p class="rl-hub-intro">{esc(meta["intro"])}</p>

  <div class="rl-hub-grid">
    {cards}
  </div>

  <section class="rl-hub-cta">
    <h2>Train for a Tier {tier} Race in Endure</h2>
    <p>Pick your target event and build structured road training around your race date, climbing profile, and weekly hours.</p>
    <a href="{esc(endure_signup_url(medium='tier-hub', content=meta['slug']))}" class="rl-hub-cta-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="tier-hub" data-ga-race="" data-ga-label="tier_hub_{esc(meta['slug'])}">Start 14-Day Free Trial &rarr;</a>
    <p class="rl-hub-cta-terms">14 days free, no card required. Nothing is charged when the trial ends unless you choose a plan: $24/month or $199/year.</p>
  </section>

  <footer class="rl-hub-footer">
    <a href="/">Roadie Labs</a> &middot; {n_races(len(all_races))} rated &middot;
    <a href="/road-races/">Search All</a> &middot;
    <a href="/race/methodology/">Methodology</a> &middot;
    <a href="/privacy/">Privacy</a> &middot;
    <a href="/terms/">Terms</a>
  </footer>

</div>

{get_consent_banner_html()}
</body>
</html>'''


def main():
    parser = argparse.ArgumentParser(description="Generate tier hub landing pages")
    parser.add_argument("--output-dir", default=None,
                        help="Output directory (default: wordpress/output/)")
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "wordpress" / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load race index
    index_path = PROJECT_ROOT / "web" / "race-index.json"
    if not index_path.exists():
        print("ERROR: web/race-index.json not found. Run generate_index.py first.", file=sys.stderr)
        sys.exit(1)

    with open(index_path, "r", encoding="utf-8") as f:
        all_races = json.load(f)
    print(f"Loaded {len(all_races)} races from index")

    bad = [r.get("slug", "?") for r in all_races if r.get("tier") not in TIER_META]
    if bad:
        print(f"ERROR: {len(bad)} index entries have no valid tier (e.g. {bad[:5]}); "
              "hub counts can't be derived. Fix the index first.", file=sys.stderr)
        sys.exit(1)
    empty = [t for t in TIER_META if not any(r.get("tier") == t for r in all_races)]
    if empty:
        print(f"ERROR: tier(s) {empty} have no races in the index; refusing to "
              "build hubs with counts that can't be derived.", file=sys.stderr)
        sys.exit(1)

    for tier in [1, 2, 3, 4]:
        meta = TIER_META[tier]
        tier_races = [r for r in all_races if r.get("tier") == tier]

        hub_dir = output_dir / meta["slug"]
        hub_dir.mkdir(parents=True, exist_ok=True)

        page_html = build_hub_page(tier, tier_races, all_races)
        out_path = hub_dir / "index.html"
        out_path.write_text(page_html, encoding="utf-8")
        print(f"  Generated {meta['slug']}/index.html ({len(tier_races)} races)")

    print(f"\nDone. 4 tier hub pages in {output_dir}/")


if __name__ == "__main__":
    main()

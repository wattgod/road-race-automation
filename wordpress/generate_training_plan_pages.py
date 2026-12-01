#!/usr/bin/env python3
"""Generate /race/{slug}/training-plan/ pages — northstar Phase 2 (road port).

Commercial-intent SEO: targets "{race} training plan" queries, the space
where competitors fight generic head terms and we have 427 race-specific
data assets. Anti-shill structure: the page IS the free preparation guide
(demand profile, training shape, phase timeline, fueling math, FAQ) and the
product is the personalization of it.

Every number on the page is derived from race JSON + race-pack data — no
fabricated claims. FAQ answers come from the same scoring data behind the
rating.

Usage:
    python3 wordpress/generate_training_plan_pages.py --all
    python3 wordpress/generate_training_plan_pages.py unbound-200

Deploy:
    python3 scripts/push_wordpress.py --sync-plan-pages
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from brand_tokens import (
    get_tokens_css,
    get_font_face_css,
    get_preload_hints,
    get_ga4_head_snippet,
)
from shared_header import get_site_header_html, get_site_header_css
from shared_footer import get_mega_footer_css, get_mega_footer_html
from cookie_consent import get_consent_banner_html
from endure_offer import (
    ENDURE_CTA_PRICE,
    ENDURE_PRICE_SHORT,
    ENDURE_TERMS_SHORT,
    ENDURE_TRIAL_NOTE,
    endure_plan_url,
    endure_signup_url,
)
from plan_offer import (CTA_LABEL as PLAN_CTA_LABEL, PRICE_LINE as PLAN_PRICE_LINE,
                        REFUND_WINDOW_DAYS, plan_quote_js)
from plan_simulator import (get_plan_simulator_css, get_plan_simulator_js,
                            render_plan_simulator)
from race_demand_analyzer import classify_road_event_format
from generate_neo_brutalist import (
    parse_event_dates,
    _safe_json_for_script,
    WORKOUT_SHOWCASE,
    PLAN_SLUG_ALIASES,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
RACE_PACKS_DIR = PROJECT_ROOT / "web" / "race-packs"
OUTPUT_DIR = PROJECT_ROOT / "wordpress" / "output" / "training-plan"

SITE_BASE_URL = "https://roadielabs.com"
QUESTIONNAIRE_URL = f"{SITE_BASE_URL}/questionnaire/"

DIM_LABELS = {
    "durability": "Durability",
    "climbing": "Climbing",
    "vo2_power": "VO2 Power",
    "threshold": "Threshold",
    "technical": "Technical",
    "heat_resilience": "Heat",
    "altitude": "Altitude",
    "race_specificity": "Race Specificity",
}

# What a top demand means for training emphasis — used in "what it takes"
DEMAND_TRAINING = {
    "durability": "long rides that build late-race resilience — the final "
                  "third of this race is decided by who prepared for hour "
                  "four, not who has the best one-hour power",
    "climbing": "sustained climbing strength: low-cadence work, threshold "
                "repeats, and long rides with real elevation",
    "vo2_power": "repeated hard surges — VO2 intervals that prepare you for "
                 "attacks, rollers, and group splits",
    "threshold": "time at threshold: the steady, uncomfortable pace this "
                 "course holds you at for long stretches",
    "technical": "bike-handling under fatigue — skills work belongs in the "
                 "plan, not just fitness",
    "heat_resilience": "heat preparation: acclimatization protocols in the "
                       "final 2-3 weeks plus a fueling plan that survives "
                       "high sweat rates",
    "altitude": "altitude strategy: arrive early or arrive fit — the plan "
                "has to pick one and prepare for it",
    "race_specificity": "race-simulation days that rehearse the exact "
                        "demands of this course — terrain, fueling, pacing",
}


def esc(text) -> str:
    if text is None or text == "":
        return ""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def load_race(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("race", data)


def load_pack(slug: str) -> dict:
    p = RACE_PACKS_DIR / f"{slug}.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def est_hours(rd: dict) -> float:
    """Mid-pack duration estimate: 14 mph baseline, slowed by climbing."""
    vitals = rd.get("vitals", {})
    dist = vitals.get("distance_mi") or 0
    try:
        dist = float(dist)
    except (TypeError, ValueError):
        return 0
    if dist <= 0:
        return 0
    elev = vitals.get("elevation_ft") or 0
    try:
        elev = float(elev)
    except (TypeError, ValueError):
        elev = 0
    speed = 14.0
    if dist > 0 and elev / dist > 80:   # >80 ft/mi is a climbing race
        speed = 12.0
    if dist > 0 and elev / dist > 120:
        speed = 10.5
    return dist / speed


def fueling_numbers(hours: float) -> dict:
    if hours <= 0:
        return {}
    return {
        "hours": round(hours, 1),
        "carbs_low": int(hours * 60),
        "carbs_high": int(hours * 90),
        "cals": int(hours * 250 + 200),
        "bottles": max(2, int(hours * 0.75)),
    }


def commerce_gate_status(rd: dict) -> tuple[bool, bool, str]:
    """Mirror generate_neo_brutalist.py's commerce gate for training-plan pages.

    Returns ``(commerce_blocked, skip_in_batch, reason)``.
    Defunct, cancelled, and catalog-flagged (discipline_mismatch / duplicate_of)
    races are skipped in batch builds and have all plan commerce suppressed if
    rendered directly. Source-blocked active races suppress plan commerce while
    keeping the free guide available.
    """
    flags = rd.get("catalog_flags") or {}
    if flags.get("discipline_mismatch"):
        return True, True, "discipline_mismatch"
    if flags.get("duplicate_of"):
        return True, True, "duplicate_of"
    eligibility_status = str((rd.get("eligibility") or {}).get("status") or "").strip().lower()
    if eligibility_status in ("defunct", "cancelled"):
        return True, True, eligibility_status
    clearance_status = str((rd.get("training_plan_clearance") or {}).get("status") or "").strip().lower()
    if clearance_status == "source_blocked":
        return True, False, "source_blocked"
    return False, False, ""


def _status_notice_text(name: str, reason: str) -> str:
    if reason == "defunct":
        return f"{name} is no longer running. Training plans are not sold for defunct events."
    if reason == "cancelled":
        return f"{name} is currently cancelled. Training plans are paused until a confirmed edition returns."
    if reason == "discipline_mismatch":
        return f"{name} is outside the Roadie Labs road catalog. Road training plans are not offered for this event."
    if reason == "source_blocked":
        return f"Training plans for {name} are paused while next-edition course and date details are verified."
    return f"Training plans are currently unavailable for {name}."


# ── Sections ─────────────────────────────────────────────────


def build_hero(rd: dict, pack: dict, *, commerce_blocked: bool = False, block_reason: str = "") -> str:
    name = rd["name"]
    slug = rd["slug"]
    vitals = rd.get("vitals", {})
    rating = rd.get("fondo_rating", {})
    tier = rating.get("tier", "")
    score = rating.get("overall_score", "")

    facts = []
    if vitals.get("distance_mi"):
        facts.append(f"{vitals['distance_mi']} mi")
    if vitals.get("elevation_ft"):
        try:
            facts.append(f"{int(float(vitals['elevation_ft'])):,} ft of climbing")
        except (TypeError, ValueError):
            pass
    if vitals.get("date_specific"):
        facts.append(esc(vitals["date_specific"]))
    if tier and score:
        facts.append(f"Tier {tier} &middot; RL Score {score}")
    facts_line = " &middot; ".join(facts)

    if commerce_blocked:
        notice = _status_notice_text(name, block_reason)
        return f'''<section class="rl-tpp-hero" id="tpp-hero">
  <p class="rl-tpp-kicker">TRAINING GUIDE</p>
  <h1>How to Train for {esc(name)}</h1>
  <p class="rl-tpp-facts">{facts_line}</p>
  <div class="rl-tpp-status-notice" role="status">{esc(notice)}</div>
  <p class="rl-tpp-lede">This reference archive preserves the course demands and preparation profile for {esc(name)}.</p>
</section>'''

    cd_start, _ = parse_event_dates(vitals.get("date_specific", ""))
    date_attr = f' data-race-date="{esc(cd_start)}"' if cd_start else ""

    endure_href = (
        endure_plan_url(rd, medium="training-plan-page")
        or endure_signup_url(medium="training-plan-page", content=slug, race=slug)
    )
    return f'''<section class="rl-tpp-hero"{date_attr} id="tpp-hero">
  <p class="rl-tpp-kicker">TRAINING PLAN</p>
  <h1>How to Train for {esc(name)}</h1>
  <p class="rl-tpp-facts">{facts_line}</p>
  <p class="rl-tpp-lede">This is what {esc(name)} actually asks of you &mdash;
  from the same data behind our rating. The whole preparation picture is on
  this page, free. If you want it built around your hours, your schedule,
  and your fitness, train for it in Endure Labs.</p>
  <div class="rl-tpp-hero-cta">
    <a href="{esc(endure_href)}" class="rl-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="training-plan-page" data-ga-race="{esc(slug)}" data-ga-label="tpp_hero_{esc(slug)}" id="rl-tpp-hero-cta">TRAIN IN ENDURE &mdash; {ENDURE_CTA_PRICE}</a>
    <span class="rl-tpp-countdown" id="rl-tpp-countdown"></span>
  </div>
</section>'''


def build_demands(rd: dict, pack: dict) -> str:
    demands = pack.get("demands", {})
    if not demands:
        return ""
    bars = []
    for key in DIM_LABELS:
        v = demands.get(key, 0)
        bars.append(
            f'<div class="rl-tpp-demand">'
            f'<span class="rl-tpp-demand-label">{esc(DIM_LABELS[key])}</span>'
            f'<div class="rl-tpp-demand-track"><div class="rl-tpp-demand-fill" style="width:{v * 10}%"></div></div>'
            f'<span class="rl-tpp-demand-score">{esc(v)}</span></div>'
        )
    top3 = sorted(((k, v) for k, v in demands.items() if k in DIM_LABELS),
                  key=lambda kv: kv[1], reverse=True)[:3]
    emphasis = "".join(
        f"<li><strong>{esc(DIM_LABELS[k])} ({v}/10):</strong> "
        f"{esc(DEMAND_TRAINING[k])}.</li>"
        for k, v in top3 if v > 0)

    return f'''<section class="rl-tpp-section" id="demands">
  <h2>What {esc(rd["name"])} Demands</h2>
  <div class="rl-tpp-demand-grid">
    {"".join(bars)}
  </div>
  <h3>So your training has to prioritize:</h3>
  <ul class="rl-tpp-emphasis">{emphasis}</ul>
</section>'''


def build_workouts(rd: dict, pack: dict) -> str:
    """Key workout types from the race's archetype mapping."""
    cards = []
    for tc in pack.get("top_categories", [])[:6]:
        if len(cards) >= 3:
            break
        for w in tc.get("workouts", []):
            sc = WORKOUT_SHOWCASE.get(w)
            if sc:
                cards.append(
                    f'<div class="rl-tpp-workout">'
                    f'<h4>{esc(w.replace("_", " "))}</h4>'
                    f'<p class="rl-tpp-workout-cat">{esc(tc["category"].replace("_", " ").upper())}</p>'
                    f'<p>{esc(sc.get("why", sc.get("description", "")))[:220]}</p>'
                    f'</div>')
                break
    if not cards:
        return ""
    return f'''<section class="rl-tpp-section" id="key-workouts">
  <h2>The Key Workouts</h2>
  <p>Selected from our archetype library against this course&rsquo;s demand
  profile. The race page has <a href="/race/{esc(rd["slug"])}/#train-for-race">the
  full set with execution protocols</a>.</p>
  <div class="rl-tpp-workout-grid">
    {"".join(cards)}
  </div>
</section>'''


def build_timeline(rd: dict) -> str:
    name = esc(rd["name"])
    rows = [
        ("16+ weeks out", "Base", "Aerobic volume, strength foundation, long-ride habit. "
         "Boring on purpose. This is where the race is actually won."),
        ("10&ndash;15 weeks out", "Build", "Intensity arrives: threshold and VO2 work layered "
         "onto the base. Long rides start resembling race demands."),
        ("4&ndash;9 weeks out", "Peak", "Race-specific simulation: course-profile long rides, "
         "fueling rehearsal at race intensity, equipment locked in."),
        ("2&ndash;3 weeks out", "Taper", "Volume drops, intensity stays. You will feel like "
         "you&rsquo;re losing fitness. You aren&rsquo;t."),
        ("Race week", "Race", "Sleep, carbs, logistics. Nothing new. "
         "The work is done."),
    ]
    body = "".join(
        f'<tr><td class="rl-tpp-tl-when">{w}</td>'
        f'<td class="rl-tpp-tl-phase">{p}</td><td>{d}</td></tr>'
        for w, p, d in rows)
    return f'''<section class="rl-tpp-section" id="timeline">
  <h2>The Timeline</h2>
  <p>A proper {name} build is 12&ndash;16 weeks. Less than 8 and you&rsquo;re
  maintaining fitness, not building it &mdash; still worth structuring, but
  be honest about what it is.</p>
  <table class="rl-tpp-timeline">
    <thead><tr><th>When</th><th>Phase</th><th>What matters</th></tr></thead>
    <tbody>{body}</tbody>
  </table>
</section>'''


def build_fueling(rd: dict) -> str:
    hours = est_hours(rd)
    f = fueling_numbers(hours)
    if not f:
        return ""
    name = esc(rd["name"])
    return f'''<section class="rl-tpp-section" id="fueling">
  <h2>The Fueling Math</h2>
  <p>At a mid-pack pace, {name} is roughly a <strong>{f["hours"]}-hour</strong>
  effort. That means:</p>
  <ul class="rl-tpp-fueling">
    <li><strong>{f["carbs_low"]}&ndash;{f["carbs_high"]}g of carbohydrate</strong> during the race (60&ndash;90g/hr)</li>
    <li><strong>~{f["cals"]:,} calories</strong> burned &mdash; you cannot eat it all back; you can only stay ahead of the bonk</li>
    <li><strong>{f["bottles"]}+ bottles</strong> minimum, more in heat</li>
  </ul>
  <p>Gut training starts 6+ weeks out &mdash; race-day fueling at race
  intensity is a trained skill, not a plan you read once. The free
  <a href="/race/{esc(rd["slug"])}/prep-kit/" data-cta="tpp_prep_kit">{name} prep kit</a>
  has the full protocol and a personalized fueling calculator.</p>
</section>'''


def load_sku_link(slug: str) -> dict:
    """Published TP plans for this race, with family links as a fallback.

    Exact race-plan links are synced from the canonical TP database by
    scripts/sync_tp_race_plan_links.py. The older family mapping remains as a
    fallback for races whose dedicated suite has not been published yet.
    """
    try:
        race_links = json.loads(
            (PROJECT_ROOT / "data" / "tp-race-plan-links.json").read_text()
        )
    except (OSError, json.JSONDecodeError):
        race_links = {}
    exact = race_links.get(slug, [])
    if not exact:
        exact = race_links.get(PLAN_SLUG_ALIASES.get(slug, ""), [])
    if exact:
        return {"mode": "race", "links": exact}

    try:
        sku_map = json.loads((PROJECT_ROOT / "data" / "tp-sku-map.json").read_text())
        links = json.loads((PROJECT_ROOT / "data" / "tp-sku-links.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    family = sku_map.get(slug)
    if not family:
        return {}
    fam_links = {w: u for w, u in links.get(family, {}).items() if u}
    return {"mode": "family", "family": family, "links": fam_links} if fam_links else {}


def build_static_plan(rd: dict) -> str:
    sku = load_sku_link(rd["slug"])
    if not sku:
        return ""
    if sku["mode"] == "race":
        links = "\n    ".join(
            f'<a href="{esc(plan["url"])}" class="rl-btn rl-btn--outline" '
            f'data-cta="tpp_race_sku" data-plan-id="{int(plan["planId"])}" '
            f'rel="noopener" target="_blank">{esc(plan["tier"])} &middot; '
            f'{int(plan["weeks"])}WK &middot; ${int(plan["price"])} &rarr;</a>'
            for plan in sku["links"]
        )
        return f"""<section class="rl-tpp-section" id="ready-made">
  <h2>Choose Your {esc(rd["name"])} Plan</h2>
  <p>These are the published, race-specific TrainingPeaks plans for
  <strong>{esc(rd["name"])}</strong>. Pick the tier and runway that match your
  goal; each uses this race&rsquo;s date, terrain, race-week layout, guide, and
  pacing context.</p>
  <div class="rl-tpp-cta-row rl-tpp-plan-grid">
    {links}
  </div>
</section>"""

    fam_label = sku["family"].replace("-", " ").title()
    links = "\n    ".join(
        f'<a href="{esc(u)}" class="rl-btn rl-btn--outline" data-cta="tpp_static_sku" rel="noopener" target="_blank">{w}-WEEK PLAN &rarr;</a>'
        for w, u in sorted(sku["links"].items(), key=lambda kv: int(kv[0])))
    return f"""<section class="rl-tpp-section" id="ready-made">
  <h2>Not Ready for Custom? The Ready-Made Version.</h2>
  <p>{esc(rd["name"])} maps to our <strong>{esc(fam_label)}</strong> family
  &mdash; a structured plan built from the same workout library, sold on
  TrainingPeaks. Fixed structure, lower price. The custom plan adapts all of
  it to your hours and schedule; this one asks you to adapt to it.</p>
  <div class="rl-tpp-cta-row">
    {links}
  </div>
</section>"""

def build_faq(rd: dict, pack: dict) -> tuple[str, list]:
    """Race-specific FAQ + (question, answer) pairs for schema."""
    name = rd["name"]
    vitals = rd.get("vitals", {})
    rating = rd.get("fondo_rating", {})
    tier = rating.get("tier")
    hours = est_hours(rd)
    demands = pack.get("demands", {})

    qa = []
    qa.append((
        f"How long do I need to train for {name}?",
        "12-16 weeks of structured training is the honest answer for a "
        "strong result. 8 weeks is workable if you have an aerobic base. "
        "Under 6 weeks, focus on pacing, fueling, and equipment — fitness "
        "is mostly fixed at that point."))

    dist = vitals.get("distance_mi")
    if dist and hours:
        qa.append((
            f"How many hours a week do I need to train for {name}?",
            f"Most riders prepare for this distance ({dist} miles, roughly "
            f"{round(hours, 1)} hours at mid-pack pace) on 6-10 hours a "
            "week. The non-negotiable is the weekly long ride — that's "
            "where race durability comes from. The rest is making your "
            "limited hours specific."))

    qa.append((
        f"Do I need a power meter to train for {name}?",
        "No. Power makes training more precise, but heart rate or RPE-based "
        "plans work. What matters is structure: easy days actually easy, "
        "hard days actually hard."))

    if demands:
        top = max((k for k in demands if k in DIM_LABELS),
                  key=lambda k: demands[k], default=None)
        if top:
            qa.append((
                f"What makes {name} hard?",
                f"{DIM_LABELS[top]} is the defining demand "
                f"({demands[top]}/10 on our demand profile). Training that "
                f"ignores it produces a fit rider who still has a bad day. "
                f"Specifically: {DEMAND_TRAINING[top]}."))

    if tier:
        beginner = ("Yes, with honest pacing. " if str(tier) in ("3", "4")
                    else "It's a serious target for a first-timer. ")
        qa.append((
            f"Is {name} suitable for beginners?",
            beginner + "The course doesn't care about your experience "
            "level — it cares whether you prepared for its specific "
            "demands. Structure beats heroics."))

    items = "".join(
        f'<details class="rl-tpp-faq-item"><summary>{esc(q)}</summary>'
        f'<p>{esc(a)}</p></details>'
        for q, a in qa)
    html = f'''<section class="rl-tpp-section" id="faq">
  <h2>Questions</h2>
  {items}
</section>'''
    return html, qa


def build_cta(rd: dict) -> str:
    name = esc(rd["name"])
    slug = esc(rd["slug"])
    endure_href = (
        endure_plan_url(rd, medium="training-plan-page")
        or endure_signup_url(medium="training-plan-page", content=rd["slug"], race=rd["slug"])
    )
    return f'''<section class="rl-tpp-section rl-tpp-cta-section" id="get-plan">
  <h2>Everything above, built around your life.</h2>
  <p>The free version of preparing for {name} is this page plus the
  <a href="/race/{slug}/prep-kit/" data-cta="tpp_cta_kit">prep kit</a>.
  Endure Labs builds an adaptive plan from your hours, your schedule, your
  fitness markers, and this exact course &mdash; then adjusts the week as you
  respond to the work.</p>
  <div class="rl-tpp-cta-row">
    <a href="{esc(endure_href)}" class="rl-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="training-plan-page" data-ga-race="{slug}" data-ga-label="tpp_footer_{slug}" id="rl-tpp-footer-cta">TRAIN IN ENDURE &mdash; {ENDURE_CTA_PRICE}</a>
    <a href="/race/{slug}/" class="rl-btn rl-btn--outline" data-cta="tpp_race_page">READ THE {name.upper()} REVIEW</a>
  </div>
  <p class="rl-tpp-guarantee">{esc(ENDURE_TERMS_SHORT)}</p>
</section>'''


def build_custom_plan_preview(rd: dict, pack: dict) -> str:
    """Render the contract-backed calendar simulator."""
    endure_href = (
        endure_plan_url(rd, medium="training-plan-simulator")
        or endure_signup_url(medium="training-plan-simulator", content=rd["slug"], race=rd["slug"])
    )
    return render_plan_simulator(
        brand="roadie_labs",
        race=rd,
        demands=pack.get("demands") or {},
        event_format=classify_road_event_format(rd),
        questionnaire_url=endure_href,
        heading=f"See your {rd['name']} week before you start.",
        lede=("Choose the week you actually have. Preview how your training week "
              "shapes around this race's demands before starting your 14-day free trial in Endure Labs."),
    )


def build_json_ld(rd: dict, qa: list, canonical: str) -> str:
    name = rd["name"]
    data = [
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": q,
                 "acceptedAnswer": {"@type": "Answer", "text": a}}
                for q, a in qa
            ],
        },
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": f"How to Train for {name}",
            "description": f"Training plan guide for {name}: demand profile, key workouts, timeline, and fueling math.",
            "url": canonical,
            "author": {"@type": "Person", "name": "Matti Rowe"},
            "publisher": {"@type": "Organization", "name": "Roadie Labs"},
            "breadcrumb": {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Races", "item": f"{SITE_BASE_URL}/race/"},
                    {"@type": "ListItem", "position": 2, "name": name, "item": f"{SITE_BASE_URL}/race/{rd['slug']}/"},
                    {"@type": "ListItem", "position": 3, "name": "Training Plan", "item": canonical},
                ],
            },
        },
    ]
    return _safe_json_for_script(data, ensure_ascii=False, separators=(",", ":"))


def build_css() -> str:
    return '''
.rl-tpp-page { max-width: 1120px; margin: 0 auto; padding: 0 20px 60px; font-family: var(--rl-font-editorial); color: var(--rl-color-primary-navy); }
.rl-tpp-kicker { font-family: var(--rl-font-data); font-size: 11px; font-weight: 700; letter-spacing: 3px; color: var(--rl-color-graphite); margin: 28px 0 8px; }
.rl-tpp-hero h1 { font-family: var(--rl-font-data); font-size: clamp(26px, 5vw, 40px); text-transform: uppercase; letter-spacing: 0.03em; line-height: 1.15; margin: 0 0 10px; color: var(--rl-color-ink); }
.rl-tpp-facts { font-family: var(--rl-font-data); font-size: 12px; letter-spacing: 1px; text-transform: uppercase; color: var(--rl-color-graphite); margin: 0 0 16px; }
.rl-tpp-lede { font-size: 16px; line-height: 1.65; max-width: 640px; margin: 0 0 18px; }
.rl-tpp-hero-cta { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 8px; }
.rl-tpp-status-notice { border: 3px solid var(--rl-color-ink); background: var(--rl-color-paper); padding: 14px 18px; margin: 14px 0 16px; font-family: var(--rl-font-data); font-size: 13px; font-weight: 700; color: var(--rl-color-ink); }
.rl-tpp-countdown { font-family: var(--rl-font-data); font-size: 11px; font-weight: 700; letter-spacing: 2px; color: var(--rl-color-graphite); }
.rl-btn { display: inline-block; font-family: var(--rl-font-data); font-size: 13px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; text-decoration: none; padding: 13px 26px; background: var(--rl-color-offer); color: var(--rl-color-white); border: 3px solid var(--rl-color-ink); }
.rl-btn:hover { background: var(--rl-color-offer-dark); }
.rl-btn--outline { background: transparent; color: var(--rl-color-ink); border-color: var(--rl-color-ink); }
.rl-btn--outline:hover { background: var(--rl-color-ink); color: var(--rl-color-white); }
.rl-tpp-section { margin: 44px 0; padding-top: 28px; border-top: 3px solid var(--rl-color-ink); }
.rl-tpp-section h2 { font-family: var(--rl-font-data); font-size: 20px; text-transform: uppercase; letter-spacing: 1px; margin: 0 0 14px; color: var(--rl-color-ink); }
.rl-tpp-section h3 { font-family: var(--rl-font-data); font-size: 14px; text-transform: uppercase; letter-spacing: 1px; margin: 22px 0 10px; }
.rl-tpp-demand-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 28px; }
.rl-tpp-demand { display: flex; align-items: center; gap: 8px; }
.rl-tpp-demand-label { font-family: var(--rl-font-data); font-size: 11px; width: 110px; min-width: 90px; text-transform: uppercase; letter-spacing: 1px; }
.rl-tpp-demand-track { flex: 1; height: 7px; background: var(--rl-color-well); border: 1px solid var(--rl-color-silver); }
.rl-tpp-demand-fill { height: 100%; background: var(--rl-color-ink); }
.rl-tpp-demand-score { font-family: var(--rl-font-data); font-size: 11px; width: 18px; text-align: right; }
.rl-tpp-emphasis li { margin-bottom: 10px; line-height: 1.6; }
.rl-tpp-workout-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; }
.rl-tpp-workout { border: 3px solid var(--rl-color-ink); background: var(--rl-color-paper); padding: 16px; }
.rl-tpp-workout h4 { font-family: var(--rl-font-data); font-size: 15px; margin: 0 0 4px; text-transform: uppercase; }
.rl-tpp-workout-cat { font-family: var(--rl-font-data); font-size: 10px; letter-spacing: 2px; color: var(--rl-color-graphite); margin: 0 0 10px; }
.rl-tpp-workout p { font-size: 13px; line-height: 1.55; margin: 0; }
.rl-tpp-timeline { width: 100%; border-collapse: collapse; font-size: 14px; }
.rl-tpp-timeline th { font-family: var(--rl-font-data); font-size: 11px; text-transform: uppercase; letter-spacing: 1px; text-align: left; border-bottom: 3px solid var(--rl-color-ink); padding: 8px 10px 8px 0; }
.rl-tpp-timeline td { border-bottom: 1px solid var(--rl-color-silver); padding: 12px 10px 12px 0; vertical-align: top; line-height: 1.55; }
.rl-tpp-tl-when { font-family: var(--rl-font-data); font-size: 12px; white-space: nowrap; }
.rl-tpp-tl-phase { font-family: var(--rl-font-data); font-weight: 700; text-transform: uppercase; font-size: 12px; color: var(--rl-color-ink); }
.rl-tpp-fueling li { margin-bottom: 8px; line-height: 1.6; }
.rl-tpp-faq-item { border: 2px solid var(--rl-color-ink); margin-bottom: 10px; background: var(--rl-color-white); }
.rl-tpp-faq-item summary { font-family: var(--rl-font-data); font-size: 14px; font-weight: 600; padding: 14px 16px; cursor: pointer; }
.rl-tpp-faq-item p { padding: 0 16px 14px; margin: 0; line-height: 1.6; }
.rl-tpp-cta-section { background: var(--rl-color-paper); border: 4px solid var(--rl-color-ink); padding: 28px; }
.rl-tpp-cta-row { display: flex; gap: 12px; flex-wrap: wrap; margin: 18px 0 10px; }
.rl-tpp-plan-grid .rl-btn { flex: 1 1 220px; text-align: center; }
.rl-tpp-guarantee { font-family: var(--rl-font-data); font-size: 11px; letter-spacing: 1px; text-transform: uppercase; color: var(--rl-color-graphite); margin: 0; }
a { color: var(--rl-color-ink); }
@media (max-width: 640px) { .rl-tpp-demand-grid { grid-template-columns: 1fr; } .rl-tpp-cta-row { flex-direction: column; } .rl-tpp-cta-row .rl-btn { text-align: center; } }
''' + get_plan_simulator_css(
        ink="var(--rl-color-primary-navy)",
        paper="var(--rl-color-cool-white)",
        panel="var(--rl-color-white)",
        line="var(--rl-color-silver)",
        accent="var(--rl-color-signal-red)",
        data_font="var(--rl-font-data)",
        body_font="var(--rl-font-editorial)",
    )


def build_js() -> str:
    """Weeks-to-race countdown. The price stays the rate only: never a
    total or payment count (wordpress/plan_offer.py)."""
    return plan_quote_js() + '''
(function() {
  var hero = document.getElementById('tpp-hero');
  if (!hero) return;
  var dateStr = hero.getAttribute('data-race-date');
  if (!dateStr) return;
  var race = new Date(dateStr + 'T00:00:00Z');
  if (isNaN(race.getTime())) return;
  var now = new Date();
  var today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  var days = Math.round((race.getTime() - today) / 86400000);
  if (days <= 7) return;
  var quote = rlPlanQuote(dateStr);
  if (!quote) return;
  var cd = document.getElementById('rl-tpp-countdown');
  if (cd) cd.textContent = quote.weeks + ' WEEKS UNTIL RACE DAY';
  ['rl-tpp-hero-cta', 'rl-tpp-footer-cta'].forEach(function(id) {
    var el = document.getElementById(id);
    if (el) el.textContent = 'BUILD MY ' + quote.weeks + '-WEEK PLAN';
  });
})();
(function() {
  if (typeof gtag !== 'function') return;
  document.querySelectorAll('a[data-cta]').forEach(function(link) {
    link.addEventListener('click', function() {
      gtag('event', 'cta_click', {
        cta_type: this.dataset.cta.indexOf('build') !== -1 ? 'build_plan' : 'other',
        cta_text: this.textContent.trim().slice(0, 50),
        cta_section: 'training_plan_page',
        cta_href: this.getAttribute('href') || ''
      });
    });
  });
})();
''' + get_plan_simulator_js()


def generate_page(rd: dict, pack: dict) -> str:
    slug = rd["slug"]
    name = rd["name"]
    canonical = f"{SITE_BASE_URL}/race/{slug}/training-plan/"
    commerce_blocked, skip_in_batch, block_reason = commerce_gate_status(rd)

    hero = build_hero(rd, pack, commerce_blocked=commerce_blocked, block_reason=block_reason)
    preview = "" if commerce_blocked else build_custom_plan_preview(rd, pack)
    demands = build_demands(rd, pack)
    workouts = build_workouts(rd, pack)
    timeline = build_timeline(rd)
    fueling = build_fueling(rd)
    static_plan = "" if commerce_blocked else build_static_plan(rd)
    faq_html, qa = build_faq(rd, pack)
    cta = "" if commerce_blocked else build_cta(rd)
    jsonld = build_json_ld(rd, qa, canonical)

    title = f"{name} Training Plan: How to Train for {name} | Roadie Labs"
    if commerce_blocked:
        meta = (f"How to train for {name}: demand profile, key workouts, "
                f"12-16 week timeline, and fueling math — from the race data "
                f"behind our rating.")
    else:
        meta = (f"How to train for {name}: demand profile, key workouts, "
                f"12-16 week timeline, and fueling math — from the race data "
                f"behind our rating. Train in Endure Labs for {ENDURE_PRICE_SHORT} (14 days free).")
    robots_tag = '\n  <meta name="robots" content="noindex, follow">' if skip_in_batch else ""

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(meta)}">{robots_tag}
  <link rel="canonical" href="{canonical}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(meta)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:type" content="article">
  <meta property="og:image" content="{SITE_BASE_URL}/og/{esc(slug)}.jpg">
  <meta property="og:site_name" content="Roadie Labs">
  <meta name="twitter:card" content="summary_large_image">
  <script type="application/ld+json">{jsonld}</script>
  {get_preload_hints("/race/assets/fonts")}
  <style>
{get_font_face_css("/race/assets/fonts")}
{get_tokens_css()}
{get_site_header_css()}
{get_mega_footer_css()}
{build_css()}
  </style>
  {get_ga4_head_snippet()}
</head>
<body>
{get_site_header_html()}
<div class="rl-tpp-page">
{hero}
{preview}
{demands}
{workouts}
{timeline}
{fueling}
{static_plan}
{faq_html}
{cta}
</div>
{get_mega_footer_html()}
<script>
{build_js()}
</script>
{get_consent_banner_html()}
</body>
</html>'''


def main():
    parser = argparse.ArgumentParser(description="Generate training-plan SEO pages")
    parser.add_argument("slug", nargs="?", help="Single race slug")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    files = ([RACE_DATA_DIR / f"{args.slug}.json"] if args.slug
             else sorted(RACE_DATA_DIR.glob("*.json")))

    done = skipped = gated = 0
    for f in files:
        rd = load_race(f)
        rd.setdefault("slug", f.stem)
        _blocked, skip_in_batch, _reason = commerce_gate_status(rd)
        if skip_in_batch:
            stale = OUTPUT_DIR / f"{f.stem}.html"
            if stale.exists():
                stale.unlink()
            gated += 1
            continue
        pack = load_pack(f.stem)
        if not pack.get("demands"):
            skipped += 1
            continue
        html = generate_page(rd, pack)
        (OUTPUT_DIR / f"{f.stem}.html").write_text(html, encoding="utf-8")
        done += 1

    print(f"Generated {done} training-plan pages ({skipped} skipped — no race pack; {gated} gated — defunct/cancelled/flagged)")


if __name__ == "__main__":
    main()

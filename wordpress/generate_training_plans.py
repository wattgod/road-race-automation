#!/usr/bin/env python3
"""
Generate the Roadie Labs Training Plans landing page in neo-brutalist style.

Port of web/training-plans.html (WordPress paste-in) into the generator system.
Full shared header/footer, brand tokens, JSON-LD, and GA4 tracking.

Uses brand tokens exclusively — zero hardcoded hex, no border-radius, no
box-shadow, no opacity transitions, no bounce easing.

Usage:
    python generate_training_plans.py
    python generate_training_plans.py --output-dir ./output
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from generate_neo_brutalist import (
    SITE_BASE_URL,
    _safe_json_for_script,
    get_page_css,
    build_inline_js,
    write_shared_assets,
)
from brand_tokens import get_ab_head_snippet, get_ga4_head_snippet, get_preload_hints
from shared_footer import get_mega_footer_html
from shared_header import get_site_header_html, get_site_header_css
from cookie_consent import get_consent_banner_html
from endure_offer import (
    ENDURE_ANNUAL_PER_MONTH,
    ENDURE_ANNUAL_PRICE,
    ENDURE_PRICE_LINE,
    ENDURE_PRICE_SHORT,
    ENDURE_TERMS_SHORT,
    ENDURE_TRIAL_NOTE,
    endure_signup_url,
)
from plan_offer import (
    BLOCK_PRICE, BLOCK_PRICE_CENTS, PRICE_LINE, PRICE_UNIT, REFUND_WINDOW_DAYS,
)

OUTPUT_DIR = Path(__file__).parent / "output"

# ── Constants ─────────────────────────────────────────────────

ENDURE_PRODUCT_URL = endure_signup_url(medium="training-plans", content="product_page")
QUESTIONNAIRE_URL = f"{SITE_BASE_URL}/questionnaire/"
TRAINING_PLANS_URL = f"{SITE_BASE_URL}/training-plans/"
# Price and terms: wordpress/plan_offer.py (the plan billed every 4 weeks,
# which replaced the one-off $15-a-week plan on 2026-11-13).


def esc(text) -> str:
    """HTML-escape a string."""
    return html.escape(str(text)) if text else ""


# ── Section builders ──────────────────────────────────────────


def build_nav() -> str:
    breadcrumb = f'''<div class="rl-breadcrumb">
  <a href="{SITE_BASE_URL}/">Home</a>
  <span class="rl-breadcrumb-sep">&rsaquo;</span>
  <span class="rl-breadcrumb-current">Training Plans</span>
</div>'''
    return get_site_header_html(active="products") + breadcrumb


def build_hero() -> str:
    return f'''<section class="rl-tp-hero" id="hero">
  <h1 class="rl-tp-hero-title">Your Race. Your Hours. Your Plan.</h1>
  <p class="rl-tp-hero-sub">Endure Labs builds your road cycling training plan from your schedule, your fitness, and the specific demands of your target event &mdash; then adapts the week as you respond to the work.</p>
  <div class="rl-tp-hero-cta">
    <a href="{esc(ENDURE_PRODUCT_URL)}" class="rl-tp-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="training-plans" data-ga-race="" data-ga-label="training_plans_hero">Start Free 14-Day Trial</a>
    <a href="#how-it-works" class="rl-tp-btn rl-tp-btn-secondary" data-cta="hero_how">See How It Works</a>
  </div>
  <div class="rl-tp-hero-bar">
    <div class="rl-tp-hero-bar-item"><strong>14 Days</strong><span>Free Trial</span></div>
    <div class="rl-tp-hero-bar-item"><strong>Adaptive</strong><span>Daily Readiness</span></div>
    <div class="rl-tp-hero-bar-item"><strong>{ENDURE_PRICE_SHORT}</strong><span>Or {ENDURE_ANNUAL_PRICE}</span></div>
    <div class="rl-tp-hero-bar-item"><strong>5 min</strong><span>To Start</span></div>
  </div>
</section>'''


DELIVERABLES = [
    (
        "01",
        "Structured Workouts on Your Calendar",
        "Every workout lands on your TrainingPeaks calendar, one 4-week block "
        "at a time. Power targets, cadence "
        "prescriptions (high RPM for efficiency, low RPM for climbing), "
        "riding position cues (drops, hoods, standing), and durability efforts "
        "that simulate late-race fatigue. These dimensions change the stimulus "
        "even at identical power zones &mdash; because racing isn&rsquo;t just about "
        "watts.",
    ),
    (
        "02",
        "A Training Guide, Plus a Guide to Each Block",
        "The training guide covers the whole plan: your power zones, how to read "
        "the workouts, your fueling protocol, race day. If your race is in the "
        "database: suffering zones, terrain breakdown, altitude warnings, and "
        "the harsh reality of what the course demands. Each block comes with its "
        "own guide that lists every workout in those weeks, day by day.",
    ),
    (
        "03",
        "Heat &amp; Altitude Training Protocols",
        "Climbing to 12,000ft in Colorado or racing alpine passes in July heat? The plan includes acclimatization "
        "protocols calibrated to your race conditions. Heat adaptation timelines. "
        "Altitude adjustment strategies. The stuff that separates finishing from "
        "finishing well.",
    ),
    (
        "04",
        "Race-Optimized Nutrition Plan",
        "Fueling protocol matched to your race distance and conditions. Calorie "
        "targets per hour. Hydration schedule. Race-morning meal timing. What to "
        "eat, when, and how much. Built from the course profile, not a generic "
        "calculator.",
    ),
    (
        "05",
        "Custom Strength Training",
        "Cycling-specific. Not CrossFit. Exercises that transfer to the bike, "
        "scaled to your strength experience &mdash; whether you&rsquo;ve never touched a "
        "barbell or you&rsquo;ve been lifting for years. Matched to whatever equipment "
        "you have. Phases from general strength into race-specific power. "
        "Stops when the taper starts.",
    ),
]

SAMPLE_WEEK_BLOCKS = [
    {
        "cls": "rest",
        "label": "Rest",
        "detail": "Active recovery or full rest. Strategic &mdash; not lazy. Your body adapts during rest, not during intervals.",
    },
    {
        "cls": "intervals",
        "label": "VO2max<br>Intervals<br>1hr",
        "detail": "4x4min @ 108-120% FTP / RPE 9. Cadence: 100-110rpm, seated on the hoods. Full recovery between efforts. Power targets, cadence, and position cues built into the .zwo file.",
        "structure": '[{"z":"z2","w":12,"h":45,"l":"WU 10m"},{"z":"z5","w":8,"h":85,"l":"4m"},{"z":"z1","w":6,"h":30,"l":"4m"},{"z":"z5","w":8,"h":88,"l":"4m"},{"z":"z1","w":6,"h":30,"l":"4m"},{"z":"z5","w":8,"h":90,"l":"4m"},{"z":"z1","w":6,"h":30,"l":"4m"},{"z":"z5","w":8,"h":92,"l":"4m"},{"z":"z2","w":10,"h":40,"l":"CD 8m"}]',
        "meta": "108-120% FTP | 100-110rpm | Hoods, seated",
    },
    {
        "cls": "endurance",
        "label": "Easy<br>Spin<br>45min",
        "detail": "Zone 2 spin. 55-75% FTP / RPE 3-4. Recovery between hard days. Nasal breathing pace.",
        "structure": '[{"z":"z2","w":100,"h":48,"l":"Z2 45m"}]',
        "meta": "55-75% FTP | 85-95rpm | Hoods",
    },
    {
        "cls": "intervals",
        "label": "G-Spot<br>1.5hr",
        "detail": "2x20min @ 88-94% FTP / RPE 7. The workhorse session. Builds sustained power you&rsquo;ll need at mile 60+. Cadence: 85-95rpm seated on the hoods. Position and cadence cues baked into the .zwo file.",
        "structure": '[{"z":"z2","w":12,"h":45,"l":"WU 10m"},{"z":"z3","w":6,"h":58,"l":"5m"},{"z":"z4","w":22,"h":72,"l":"20m"},{"z":"z2","w":6,"h":40,"l":"5m"},{"z":"z4","w":22,"h":74,"l":"20m"},{"z":"z3","w":6,"h":55,"l":"5m"},{"z":"z2","w":10,"h":40,"l":"CD"}]',
        "meta": "88-94% FTP | 85-95rpm | Hoods, seated",
    },
    {
        "cls": "strength",
        "label": "Strength<br>45min",
        "detail": "Cycling-specific. Bulgarian split squats, hip hinge work, single-leg stability. Scaled to your equipment and experience level. 40-50min.",
    },
    {
        "cls": "long-ride",
        "label": "Long<br>Ride<br>3hr",
        "detail": "Endurance ride with late-ride race-pace efforts &mdash; durability work. 2.5hrs zone 2, then 2x10min at threshold in the drops at 55rpm. Practices holding power on tired legs in an aero position at low cadence &mdash; exactly what road racing demands. Fueling targets included.",
        "structure": '[{"z":"z2","w":40,"h":48,"l":"Z2 2.5hrs"},{"z":"z3","w":5,"h":58,"l":""},{"z":"z4","w":10,"h":72,"l":"10m @FTP"},{"z":"z2","w":5,"h":40,"l":"5m"},{"z":"z4","w":10,"h":74,"l":"10m @FTP"},{"z":"z2","w":8,"h":40,"l":"CD"}]',
        "meta": "88-100% FTP (late ride) | 55rpm | Drops",
    },
    {
        "cls": "rest",
        "label": "Rest",
        "detail": "Full rest before the next training week. Sleep well. Eat well. The plan respects that you have a life outside of cycling.",
    },
]

REALITY_CHECKS = [
    "You downloaded a 12-week plan from the internet. It assumed you had 15 hours a week and zero injuries. How'd that go?",
    "Your buddy's training plan worked great. For your buddy. You're not your buddy.",
    "Five available hours calls for different priorities than fifteen. Your plan uses the time you actually have.",
    "You know what a generic plan does at km 150 of L'Etape? Nothing. Because it doesn't know you're climbing the Tourmalet.",
    "Every training plan is a bet. Most plans are betting you're a 25-year-old with unlimited time and perfect recovery. Are you?",
    "The plan said 'tempo ride, 2 hours.' You had 45 minutes before school pickup. So you skipped it. Then you skipped Tuesday too.",
    "Your FTP is 230. Your plan was written for someone with an FTP of 300. You've been training in the wrong zones for 8 weeks.",
    "You have a smart trainer collecting dust. You have a race in 16 weeks. You have no plan. You have excuses. Pick one to fix.",
    "Nutrition plan: 'eat 60g carbs per hour.' At what elevation? In what heat? For what distance? Details matter. Vague advice kills races.",
    "Your strength training is whatever YouTube recommended this week. Your left hip flexor has an opinion about that.",
    "Rest days aren't lazy. They're where adaptation happens. Your plan should know which ones are strategic and which ones are panic.",
    "You're training for a 200km gran fondo with a plan designed for 40km time trials. The specificity isn't there.",
    "Three hours a week can build you for a gran fondo. But not with a plan that wastes two of them on junk miles.",
    "You told your last plan about your bad knee. It gave you plyometrics in week 3.",
    "Heat kills more gran fondos than fitness. If your plan doesn't have an acclimatization protocol, it's not a plan. It's a wish.",
    "You tapered for 3 weeks because 'that's what the article said.' You lost fitness. Race day felt flat. Taper length is individual.",
    "Your race starts at 7,000 feet. Your preparation should account for the altitude.",
    "Training without power zones is like cooking without measurements. You can do it. It's just worse.",
    "You finished your last race. You also bonked at mile 60, walked two climbs, and questioned your life choices. 'Finished' is a low bar.",
    "Somewhere right now, someone is doing their third 'base phase' of the year because they keep restarting the same generic plan.",
    "Your plan says 'G-Spot, 2 hours.' At what cadence? In what position? After how much fatigue? Those dimensions change the workout entirely. Most plans don't even know they exist.",
    "Mile 80 of your race, you'll be grinding at 55rpm in the drops on tired legs. Your training plan should have prepared you for that exact scenario. Did it?",
]


def _build_sample_week() -> str:
    """Build the interactive sample week grid."""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    day_cells = "\n".join(
        f'        <div class="rl-tp-sample-day">{d}</div>' for d in days
    )
    block_cells = ""
    for b in SAMPLE_WEEK_BLOCKS:
        data_detail = f' data-detail="{esc(b["detail"])}"'
        data_structure = ""
        data_meta = ""
        if "structure" in b:
            data_structure = f" data-structure='{b['structure']}'"
        if "meta" in b:
            data_meta = f' data-meta="{esc(b["meta"])}"'
        block_cells += f'        <div class="rl-tp-sample-block {b["cls"]}"{data_detail}{data_structure}{data_meta}>{b["label"]}</div>\n'

    return f'''<div class="rl-tp-sample-week">
      <div class="rl-tp-sample-week-label">Sample Build Week (8 hrs/wk athlete) <span class="rl-tp-sample-hint">&mdash; click a session for details</span></div>
      <div class="rl-tp-sample-grid">
{day_cells}
{block_cells}      </div>
      <div class="rl-tp-sample-detail" id="rl-tp-sample-detail" style="display:none;"></div>
    </div>'''


def build_what_you_get() -> str:
    rows = ""
    for num, title, desc in DELIVERABLES:
        rows += f'''<div class="rl-tp-deliverable-row">
        <div class="rl-tp-deliverable-num">{num}</div>
        <div class="rl-tp-deliverable-content">
          <h3>{title}</h3>
          <p>{desc}</p>
        </div>
      </div>
'''
    sample_week = _build_sample_week()
    return f'''<section class="rl-tp-section" id="what-you-get">
  <div class="rl-tp-section-label">What You Get</div>
  <h2>Five Things. All Custom. Zero Filler.</h2>
  <div class="rl-tp-deliverables">
    {rows}
  </div>
  {sample_week}
</section>'''


def build_how_it_works() -> str:
    process_cards = [
        ("01", "Questionnaire", "5 min form"),
        ("02", "TrainingPeaks", "Connect account"),
        ("03", "Plan Built", "Matched to you"),
        ("04", "You Train", "Block 1 within 24 hours"),
    ]
    cards_html = ""
    for num, title, desc in process_cards:
        cards_html += f'''<div class="rl-tp-process-step">
        <div class="rl-tp-process-num">{num}</div>
        <h4>{esc(title)}</h4>
        <p>{esc(desc)}</p>
      </div>
'''
    steps = [
        ("01", "Fill Out the Questionnaire",
         "Your race. Your hours. Your fitness. Your constraints. Injuries. Goals. The stuff most plans never ask about. Five minutes. Be honest &mdash; the plan is only as good as the data."),
        ("02", "Connect on TrainingPeaks",
         "Attach to my TrainingPeaks Coach Account. This is how the plan gets to your calendar. Free TrainingPeaks account works fine."),
        ("03", "I Build Your Plan",
         "I choose the training approach that fits your available time, experience, and race demands."),
        ("04", "Blocks Land on Your Calendar",
         "I look over every block before it goes on your calendar. Block 1 goes on within 24 hours of your payment or of you connecting TrainingPeaks, whichever is later. A few days before each payment I email to ask what changed, so the next block fits the weeks you have now."),
    ]
    steps_html = ""
    for num, title, desc in steps:
        steps_html += f'''<div class="rl-tp-step">
        <div class="rl-tp-step-num">{num}</div>
        <div>
          <h3>{title}</h3>
          <p>{desc}</p>
        </div>
      </div>
'''
    return f'''<section class="rl-tp-section rl-tp-section-alt" id="how-it-works">
  <div class="rl-tp-section-label">How It Works</div>
  <h2>Four Steps to Your First Block.</h2>
  <div class="rl-tp-process">
    {cards_html}
  </div>
  <div class="rl-tp-steps">
    {steps_html}
  </div>
</section>'''


def build_rotating_quote() -> str:
    first_quote = esc(REALITY_CHECKS[0])
    return f'''<section class="rl-tp-pullquote" id="rl-tp-rotating-quote">
  <span class="rl-tp-reality-label">Reality Check</span>
  <p id="rl-tp-quote-text">{first_quote}</p>
</section>'''


def build_honest_check() -> str:
    buy_items = [
        "You have a race on the calendar and you&rsquo;re done winging it",
        "You have 3-15 hours a week and need every session to count",
        "You want structure that respects your actual life",
        "You can follow a plan without someone texting you every morning",
        "You&rsquo;re tired of generic plans that assume you&rsquo;re 25 with 20 hours",
    ]
    dont_items = [
        "You want ongoing coaching with weekly adjustments",
        "You don&rsquo;t have a target event",
        "Your race is in 3 weeks &mdash; not enough time to build anything real",
        "You need daily accountability to do the work",
        "You just want someone to tell you you&rsquo;re doing great",
    ]
    buy_li = "\n".join(f"          <li>{i}</li>" for i in buy_items)
    dont_li = "\n".join(f"          <li>{i}</li>" for i in dont_items)
    return f'''<section class="rl-tp-section rl-tp-section-alt" id="honest-check">
  <div class="rl-tp-section-label">Honest Check</div>
  <h2>This Isn&rsquo;t For Everyone. Good.</h2>
  <div class="rl-tp-audience-grid">
    <div class="rl-tp-audience-col">
      <h3>Buy This If:</h3>
      <ul class="rl-tp-audience-list rl-tp-for-list">
{buy_li}
      </ul>
    </div>
    <div class="rl-tp-audience-col rl-tp-not-for">
      <h3>Don&rsquo;t Buy This If:</h3>
      <ul class="rl-tp-audience-list rl-tp-not-list">
{dont_li}
      </ul>
    </div>
  </div>
</section>'''


# No testimonials section. Until 2026-09-28 this page carried 3 quotes tagged
# "(gravel)" and credited to Gravel God athletes. They were placeholder text
# written by Claude sessions in Feb 2026, not real people, and were removed.
# Proof returns only as consented, sourced receipts, enforced by
# tests/test_no_unsourced_proof.py.


def build_pricing() -> str:
    return f'''<section class="rl-tp-section" id="pricing">
  <div class="rl-tp-section-label">Pricing</div>
  <h2>{ENDURE_ANNUAL_PRICE} ({ENDURE_ANNUAL_PER_MONTH}) or {ENDURE_PRICE_SHORT}. 14 Days Free.</h2>
  <div class="rl-tp-pricing-wrap">
    <div class="rl-tp-pricing-card">
      <div class="rl-tp-pricing-header">Endure Labs Training Plan</div>
      <div class="rl-tp-price">{ENDURE_ANNUAL_PRICE}<span> ({ENDURE_ANNUAL_PER_MONTH} billed annually) or {ENDURE_PRICE_SHORT} if you choose a plan after the 14-day free trial</span></div>
      <ul class="rl-tp-pricing-list">
        <li>14-day free trial. No card required; nothing is charged unless you choose a plan</li>
        <li>Adaptive road training plan built for your target event, hours, and current fitness</li>
        <li>Daily readiness check-ins that adjust sessions when fatigue, sleep, or life shifts</li>
        <li>Structured workouts with power, heart rate, or RPE targets</li>
        <li>Climbing, pacing, and fueling guidance matched to your course demands</li>
        <li>Strength work scaled to your equipment and season phase</li>
        <li>Cancel online any time in Endure Labs</li>
      </ul>
      <div class="rl-tp-pricing-cta">
        <a href="{esc(ENDURE_PRODUCT_URL)}" class="rl-tp-btn" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="training-plans" data-ga-race="" data-ga-label="training_plans_pricing">Start Free 14-Day Trial</a>
      </div>
    </div>
    <div class="rl-tp-hybrid-card" id="hybrid-plan">
      <div class="rl-tp-hybrid-header">Coach-Reviewed Hybrid &middot; {PRICE_LINE}</div>
      <p class="rl-tp-hybrid-copy">Want a human coach to review every four-week block before it hits your calendar, without paying for weekly 1:1 coaching? One payment per four-week block ({PRICE_LINE}), ending after race week. Cancel any time.</p>
      <div class="rl-tp-hybrid-cta">
        <a href="{QUESTIONNAIRE_URL}" class="rl-tp-btn rl-tp-btn-outline" data-cta="pricing_hybrid">Build a Coach-Reviewed Plan</a>
      </div>
    </div>
  </div>
  <div class="rl-tp-fine">
    <p>{esc(ENDURE_TERMS_SHORT)} Existing 4-week custom plan subscriber? <a href="/plan/manage">Manage or cancel your plan here</a>.</p>
  </div>
</section>'''


FAQ_ITEMS = [
    (
        "Do I need a power meter?",
        "Not required. Every workout includes RPE targets so you can train by feel. A power meter removes guesswork, and heart rate works as a solid middle ground.",
    ),
    (
        "What if I don&rsquo;t know my FTP?",
        "Start with your best estimate or train by RPE. Endure Labs calibrates your zones and adjusts as your completed rides come in.",
    ),
    (
        "How does the plan adapt when my week changes?",
        "Every day you check in with sleep, fatigue, soreness, stress, and mood. Endure Labs combines your readiness with recent load and moves, shortens, or swaps sessions when you need recovery instead of blind intensity.",
    ),
    (
        "How much does Endure Labs cost?",
        f"Start with a 14-day free trial, no card required. Nothing is charged when it ends unless you choose a plan: {ENDURE_PRICE_LINE} or {ENDURE_ANNUAL_PRICE}.",
    ),
    (
        "Is this coaching?",
        "No. Endure Labs is an adaptive self-serve training app built around your goals and schedule. If you want weekly 1:1 review and ongoing strategy from me, apply for coaching.",
    ),
    (
        "How do I cancel?",
        "Cancel online any time in Endure Labs. Existing 4-week custom plan subscribers can still manage or cancel their existing plan at <a href=\"/plan/manage\">roadielabs.com/plan/manage</a>.",
    ),
    (
        "What if my race isn&rsquo;t in the database?",
        "You can enter any target road event date, distance, and climbing in Endure Labs and still get a full adaptive plan built around your schedule.",
    ),
]


def build_faq() -> str:
    faq_html = ""
    for q, a in FAQ_ITEMS:
        faq_html += f'''<div class="rl-tp-faq-item">
        <button class="rl-tp-faq-q" aria-expanded="false">{q}<span class="rl-tp-faq-toggle">+</span></button>
        <div class="rl-tp-faq-a"><p>{a}</p></div>
      </div>
'''
    return f'''<section class="rl-tp-section rl-tp-section-alt" id="faq">
  <div class="rl-tp-section-label">Questions</div>
  <h2>FAQ</h2>
  <div class="rl-tp-faq-list">
    {faq_html}
  </div>
</section>'''


def build_mobile_sticky() -> str:
    return f'''<div class="rl-tp-sticky-cta" id="rl-tp-sticky-cta">
  <a href="{esc(ENDURE_PRODUCT_URL)}" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="training-plans" data-ga-race="" data-ga-label="training_plans_sticky">Start Free 14-Day Trial &mdash; {ENDURE_PRICE_SHORT}</a>
</div>'''


def build_footer() -> str:
    return get_mega_footer_html()


# ── CSS ───────────────────────────────────────────────────────


def build_training_css() -> str:
    return f'''<style>
/* ── Training Plans Page ──────────────────────────────────── */
{get_site_header_css()}

/* ── Breadcrumb ── */
.rl-breadcrumb {{
  padding: var(--rl-spacing-sm) var(--rl-spacing-xl);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  color: var(--rl-color-graphite);
  max-width: 1200px;
  margin: 0 auto;
  letter-spacing: var(--rl-letter-spacing-wide);
}}
.rl-breadcrumb a {{
  color: var(--rl-color-graphite);
  text-decoration: none;
  transition: color var(--rl-transition-hover);
}}
.rl-breadcrumb a:hover {{ color: var(--rl-color-ink); }}
.rl-breadcrumb-sep {{ margin: 0 var(--rl-spacing-xs); }}

/* ── Layout ── */
.rl-tp-section {{
  padding: var(--rl-spacing-2xl) var(--rl-spacing-xl);
  max-width: 1200px;
  margin: 0 auto;
  border-bottom: var(--rl-border-standard);
}}
.rl-tp-section:last-of-type {{ border-bottom: none; }}
.rl-tp-section-alt {{
  background: var(--rl-color-zebra);
  max-width: none;
  border-bottom-color: var(--rl-color-graphite);
}}
.rl-tp-section-alt > * {{
  max-width: 1200px;
  margin-left: auto;
  margin-right: auto;
}}
.rl-tp-section-label {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-ultra-wide);
  color: var(--rl-color-graphite);
  margin-bottom: var(--rl-spacing-sm);
  border-bottom: var(--rl-border-subtle);
  border-bottom-color: var(--rl-color-graphite);
  display: inline-block;
  padding-bottom: var(--rl-spacing-2xs);
}}
.rl-tp-section h2 {{
  font-family: var(--rl-font-data);
  font-size: clamp(24px, 5vw, 36px);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  line-height: var(--rl-line-height-tight);
  color: var(--rl-color-near-black);
  margin: 0 0 var(--rl-spacing-lg) 0;
}}

/* ── Buttons ── */
.rl-tp-btn {{
  display: inline-block;
  background: var(--rl-color-near-black);
  color: var(--rl-color-white);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
  padding: var(--rl-spacing-sm) var(--rl-spacing-xl);
  border: var(--rl-border-standard);
  border-color: var(--rl-color-near-black);
  cursor: pointer;
  text-decoration: none;
  transition: background-color var(--rl-transition-hover), border-color var(--rl-transition-hover);
}}
.rl-tp-btn:hover {{
  background-color: var(--rl-color-graphite);
  border-color: var(--rl-color-graphite);
  color: var(--rl-color-white);
}}
.rl-tp-btn-secondary {{
  background: transparent;
  color: var(--rl-color-near-black);
}}
.rl-tp-btn-secondary:hover {{
  background-color: var(--rl-color-zebra);
  color: var(--rl-color-near-black);
}}

/* ── Hero ── */
.rl-tp-hero {{
  padding: var(--rl-spacing-2xl) var(--rl-spacing-xl) var(--rl-spacing-xl);
  max-width: 1200px;
  margin: 0 auto;
  border-bottom: var(--rl-border-standard);
}}
.rl-tp-hero-title {{
  font-family: var(--rl-font-data);
  font-size: clamp(28px, 5vw, 42px);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-near-black);
  margin: 0 0 var(--rl-spacing-lg) 0;
  max-width: 700px;
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  line-height: var(--rl-line-height-tight);
}}
.rl-tp-hero-sub {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-md);
  color: var(--rl-color-graphite);
  max-width: 600px;
  line-height: var(--rl-line-height-prose);
  margin: 0 0 var(--rl-spacing-xl) 0;
}}
.rl-tp-hero-cta {{
  display: flex;
  gap: var(--rl-spacing-md);
  flex-wrap: wrap;
  margin-bottom: var(--rl-spacing-xl);
}}
.rl-tp-hero-bar {{
  display: flex;
  gap: 0;
  border: var(--rl-border-standard);
  max-width: 550px;
}}
.rl-tp-hero-bar-item {{
  flex: 1;
  text-align: center;
  padding: var(--rl-spacing-sm) var(--rl-spacing-xs);
  border-right: var(--rl-border-standard);
}}
.rl-tp-hero-bar-item:last-child {{ border-right: none; }}
.rl-tp-hero-bar-item strong {{
  display: block;
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-lg);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-near-black);
}}
.rl-tp-hero-bar-item span {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
  color: var(--rl-color-graphite);
  font-weight: var(--rl-font-weight-semibold);
}}

/* ── What You Get — Deliverables ── */
.rl-tp-deliverables {{
  display: flex;
  flex-direction: column;
  gap: 0;
  margin-top: var(--rl-spacing-lg);
  border: var(--rl-border-standard);
}}
.rl-tp-deliverable-row {{
  display: grid;
  grid-template-columns: 60px 1fr;
  border-bottom: var(--rl-border-standard);
}}
.rl-tp-deliverable-row:last-child {{ border-bottom: none; }}
.rl-tp-deliverable-num {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-paper);
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-md);
  font-weight: var(--rl-font-weight-bold);
  border-right: var(--rl-border-standard);
}}
.rl-tp-deliverable-content {{
  padding: var(--rl-spacing-lg);
}}
.rl-tp-deliverable-content h3 {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  margin: 0 0 var(--rl-spacing-xs) 0;
  color: var(--rl-color-near-black);
}}
.rl-tp-deliverable-content p {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  color: var(--rl-color-graphite);
  margin: 0;
  line-height: var(--rl-line-height-prose);
  max-width: 68ch;
}}
.rl-tp-deliverable-row:nth-child(odd) .rl-tp-deliverable-content {{
  background: var(--rl-color-white);
}}
.rl-tp-deliverable-row:nth-child(even) .rl-tp-deliverable-content {{
  background: var(--rl-color-zebra);
}}

/* ── Sample Week ── */
.rl-tp-sample-week {{
  margin-top: var(--rl-spacing-xl);
  border: var(--rl-border-standard);
  background: var(--rl-color-zebra);
  padding: var(--rl-spacing-lg);
}}
.rl-tp-sample-week-label {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-ultra-wide);
  color: var(--rl-color-graphite);
  margin-bottom: var(--rl-spacing-sm);
}}
.rl-tp-sample-hint {{
  color: var(--rl-color-graphite);
  font-weight: var(--rl-font-weight-regular);
}}
.rl-tp-sample-grid {{
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 2px;
}}
.rl-tp-sample-day {{
  text-align: center;
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
  font-weight: var(--rl-font-weight-bold);
  padding: var(--rl-spacing-xs) var(--rl-spacing-2xs);
  color: var(--rl-color-graphite);
}}
.rl-tp-sample-block {{
  text-align: center;
  padding: var(--rl-spacing-xs) var(--rl-spacing-2xs);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  font-weight: var(--rl-font-weight-semibold);
  border: var(--rl-border-subtle);
  min-height: 3.5rem;
  display: flex;
  flex-direction: column;
  justify-content: center;
  line-height: 1.4;
  cursor: pointer;
}}
.rl-tp-sample-block.rest {{
  background: var(--rl-color-white);
  color: var(--rl-color-graphite);
  border-color: var(--rl-color-silver);
}}
.rl-tp-sample-block.endurance {{
  background: var(--rl-color-white);
  color: var(--rl-color-near-black);
}}
.rl-tp-sample-block.intervals {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-paper);
}}
.rl-tp-sample-block.strength {{
  background: var(--rl-color-graphite);
  color: var(--rl-color-paper);
}}
.rl-tp-sample-block.long-ride {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-white);
}}
.rl-tp-sample-block[data-detail] {{
  transition: border-color var(--rl-transition-hover);
}}
.rl-tp-sample-block[data-detail]:hover {{
  border-color: var(--rl-color-graphite);
}}
.rl-tp-sample-block[data-detail].active {{
  border-color: var(--rl-color-ink);
  border-width: var(--rl-border-width-standard);
}}
.rl-tp-sample-detail {{
  margin-top: var(--rl-spacing-sm);
  padding: var(--rl-spacing-sm) var(--rl-spacing-md);
  background: var(--rl-color-white);
  border: var(--rl-border-subtle);
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  line-height: var(--rl-line-height-relaxed);
  color: var(--rl-color-near-black);
}}

/* ── Workout Visualization (zone colors via CSS, not inline hex) ── */
.rl-tp-workout-viz {{
  display: flex;
  align-items: flex-end;
  gap: 1px;
  margin-bottom: var(--rl-spacing-sm);
  min-height: 60px;
}}
.rl-tp-viz-block {{
  display: flex;
  align-items: flex-end;
  justify-content: center;
  border: var(--rl-border-subtle);
  font-family: var(--rl-font-data);
  font-size: 9px;
  font-weight: var(--rl-font-weight-semibold);
  overflow: hidden;
}}
.rl-tp-viz-z1 {{ background: color-mix(in srgb, var(--rl-color-near-black) 8%, var(--rl-color-white)); color: var(--rl-color-near-black); }}
.rl-tp-viz-z2 {{ background: var(--rl-color-silver); border-color: var(--rl-color-ink); color: var(--rl-color-near-black); }}
.rl-tp-viz-z3 {{ background: var(--rl-color-light-steel); color: var(--rl-color-near-black); }}
.rl-tp-viz-z4 {{ background: var(--rl-color-graphite); color: var(--rl-color-paper); }}
.rl-tp-viz-z5 {{ background: var(--rl-color-near-black); color: var(--rl-color-paper); }}
.rl-tp-viz-z6 {{ background: var(--rl-color-near-black); color: var(--rl-color-paper); }}
.rl-tp-viz-label {{
  padding: 2px;
  text-align: center;
  word-break: break-all;
}}
.rl-tp-viz-meta {{
  display: flex;
  gap: var(--rl-spacing-md);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  color: var(--rl-color-graphite);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  margin-top: var(--rl-spacing-xs);
}}

/* ── How It Works — Process Cards ── */
.rl-tp-process {{
  display: flex;
  gap: var(--rl-spacing-md);
  margin-top: var(--rl-spacing-lg);
}}
.rl-tp-process-step {{
  flex: 1;
  padding: var(--rl-spacing-lg) var(--rl-spacing-md);
  text-align: center;
  border: var(--rl-border-standard);
  background: var(--rl-color-white);
  transition: border-color var(--rl-transition-hover);
}}
.rl-tp-process-step:hover {{
  border-color: var(--rl-color-graphite);
}}
.rl-tp-process-step:nth-child(even) {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-paper);
}}
.rl-tp-process-step:nth-child(even) h4 {{ color: var(--rl-color-paper); }}
.rl-tp-process-step:nth-child(even) p {{ color: var(--rl-color-light-steel); }}
.rl-tp-process-step:nth-child(even) .rl-tp-process-num {{ color: var(--rl-color-paper); }}
.rl-tp-process-num {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-xl);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-graphite);
  margin-bottom: var(--rl-spacing-xs);
}}
.rl-tp-process-step h4 {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  margin: 0 0 var(--rl-spacing-2xs) 0;
  color: var(--rl-color-near-black);
}}
.rl-tp-process-step p {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  color: var(--rl-color-graphite);
  line-height: 1.4;
  margin: 0;
}}

/* ── How It Works — Detail Steps ── */
.rl-tp-steps {{
  margin-top: var(--rl-spacing-lg);
}}
.rl-tp-step {{
  display: grid;
  grid-template-columns: 40px 1fr;
  gap: var(--rl-spacing-md);
  padding: var(--rl-spacing-md) 0;
  border-bottom: 1px solid var(--rl-color-silver);
  align-items: start;
}}
.rl-tp-step:last-child {{ border-bottom: none; }}
.rl-tp-step-num {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-xl);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-graphite);
  text-align: right;
  padding-top: 2px;
}}
.rl-tp-step h3 {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  margin: 0 0 var(--rl-spacing-2xs) 0;
  color: var(--rl-color-near-black);
}}
.rl-tp-step p {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  color: var(--rl-color-graphite);
  margin: 0;
  line-height: var(--rl-line-height-prose);
  max-width: 68ch;
}}

/* ── Pullquote / Rotating Reality Check ── */
.rl-tp-pullquote {{
  padding: var(--rl-spacing-xl);
  background: var(--rl-color-near-black);
  min-height: 5rem;
  border-top: var(--rl-border-standard);
  border-top-color: var(--rl-color-graphite);
  border-bottom: var(--rl-border-standard);
  border-bottom-color: var(--rl-color-graphite);
}}
.rl-tp-pullquote p {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-md);
  font-weight: var(--rl-font-weight-semibold);
  color: var(--rl-color-paper);
  margin: 0;
  line-height: var(--rl-line-height-prose);
  max-width: 750px;
}}
.rl-tp-reality-label {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-ultra-wide);
  color: var(--rl-color-light-steel);
  margin-bottom: var(--rl-spacing-sm);
  display: block;
}}

/* ── Honest Check (Audience) ── */
.rl-tp-audience-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--rl-spacing-lg);
  margin-top: var(--rl-spacing-lg);
}}
.rl-tp-audience-col h3 {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  margin-bottom: var(--rl-spacing-sm);
  color: var(--rl-color-graphite);
}}
.rl-tp-not-for h3 {{ color: var(--rl-color-graphite); }}
.rl-tp-audience-list {{
  list-style: none;
  padding: 0;
  margin: 0;
}}
.rl-tp-audience-list li {{
  padding: var(--rl-spacing-xs) 0;
  padding-left: var(--rl-spacing-lg);
  position: relative;
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  color: var(--rl-color-near-black);
  border-bottom: 1px solid var(--rl-color-silver);
  line-height: var(--rl-line-height-normal);
}}
.rl-tp-audience-list li:last-child {{ border-bottom: none; }}
.rl-tp-audience-list li::before {{
  position: absolute;
  left: 0;
  font-family: var(--rl-font-data);
  font-weight: var(--rl-font-weight-bold);
}}
.rl-tp-for-list li::before {{ content: ">"; color: var(--rl-color-graphite); }}
.rl-tp-not-list li::before {{ content: "x"; color: var(--rl-color-graphite); }}


/* ── Pricing ── */
.rl-tp-pricing-wrap {{
  max-width: 500px;
  margin-top: var(--rl-spacing-lg);
}}
.rl-tp-pricing-card {{
  border: var(--rl-border-standard);
  overflow: hidden;
}}
.rl-tp-pricing-header {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-paper);
  padding: var(--rl-spacing-md) var(--rl-spacing-lg);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
}}
.rl-tp-price {{
  font-family: var(--rl-font-data);
  font-size: clamp(32px, 6vw, 42px);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-near-black);
  padding: var(--rl-spacing-md) var(--rl-spacing-lg) 0;
}}
.rl-tp-price span {{
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-regular);
  color: var(--rl-color-graphite);
}}
.rl-tp-pricing-list {{
  list-style: none;
  padding: 0;
  margin: var(--rl-spacing-sm) 0 0;
}}
.rl-tp-pricing-list li {{
  padding: var(--rl-spacing-xs) var(--rl-spacing-lg);
  padding-left: calc(var(--rl-spacing-lg) + var(--rl-spacing-lg));
  position: relative;
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  color: var(--rl-color-near-black);
  border-top: 1px solid var(--rl-color-silver);
  line-height: var(--rl-line-height-normal);
}}
.rl-tp-pricing-list li::before {{
  content: ">";
  position: absolute;
  left: var(--rl-spacing-lg);
  font-family: var(--rl-font-data);
  font-weight: var(--rl-font-weight-bold);
  color: var(--rl-color-graphite);
}}
.rl-tp-pricing-cta {{
  padding: var(--rl-spacing-md) var(--rl-spacing-lg);
}}
.rl-tp-pricing-cta .rl-tp-btn {{
  width: 100%;
  text-align: center;
}}
.rl-tp-pricing-note {{
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-2xs);
  color: var(--rl-color-graphite);
  text-align: center;
  padding: 0 var(--rl-spacing-lg) var(--rl-spacing-md);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
  margin: 0;
}}
.rl-tp-hybrid-card {{
  margin-top: var(--rl-spacing-lg);
  border: var(--rl-border-subtle);
  background: var(--rl-color-paper);
}}
.rl-tp-hybrid-header {{
  background: var(--rl-color-silver);
  color: var(--rl-color-near-black);
  border-bottom: var(--rl-border-subtle);
  padding: var(--rl-spacing-sm) var(--rl-spacing-lg);
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-xs);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wider);
}}
.rl-tp-hybrid-copy {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  line-height: var(--rl-line-height-prose);
  color: var(--rl-color-near-black);
  padding: var(--rl-spacing-md) var(--rl-spacing-lg) 0;
  margin: 0;
}}
.rl-tp-hybrid-cta {{
  padding: var(--rl-spacing-md) var(--rl-spacing-lg);
}}
.rl-tp-hybrid-cta .rl-tp-btn-outline {{
  display: inline-block;
  background: transparent;
  color: var(--rl-color-near-black);
  border: var(--rl-border-standard);
}}
.rl-tp-hybrid-cta .rl-tp-btn-outline:hover {{
  background: var(--rl-color-near-black);
  color: var(--rl-color-paper);
}}

/* ── Fine print (refund and cancel terms) ── */
.rl-tp-fine {{
  margin-top: var(--rl-spacing-md);
  text-align: center;
}}
.rl-tp-fine p {{
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-xs);
  color: var(--rl-color-graphite);
  margin: 0 auto;
  max-width: 60ch;
  line-height: var(--rl-line-height-prose);
}}

/* ── FAQ ── */
.rl-tp-faq-list {{
  margin-top: 0;
}}
.rl-tp-faq-item {{
  border: var(--rl-border-subtle);
  background: var(--rl-color-paper);
  margin-bottom: var(--rl-spacing-xs);
}}
.rl-tp-faq-q {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  padding: var(--rl-spacing-md) var(--rl-spacing-lg);
  cursor: pointer;
  font-family: var(--rl-font-data);
  font-size: var(--rl-font-size-sm);
  font-weight: var(--rl-font-weight-bold);
  text-transform: uppercase;
  letter-spacing: var(--rl-letter-spacing-wide);
  color: var(--rl-color-near-black);
  background: none;
  border: none;
  text-align: left;
}}
.rl-tp-faq-q:hover {{ color: var(--rl-color-graphite); }}
.rl-tp-faq-toggle {{
  font-size: var(--rl-font-size-md);
  font-weight: var(--rl-font-weight-bold);
  line-height: 1;
  color: var(--rl-color-near-black);
  flex-shrink: 0;
  margin-left: var(--rl-spacing-md);
}}
.rl-tp-faq-a {{
  max-height: 0;
  overflow: hidden;
  transition: max-height var(--rl-transition-hover);
  padding: 0 var(--rl-spacing-lg);
  font-family: var(--rl-font-editorial);
  font-size: var(--rl-font-size-sm);
  line-height: var(--rl-line-height-prose);
  color: var(--rl-color-graphite);
}}
.rl-tp-faq-item.open .rl-tp-faq-a {{
  max-height: 500px;
  padding-bottom: var(--rl-spacing-md);
}}
.rl-tp-faq-a p {{
  margin: 0;
}}

/* ── Mobile Sticky CTA ── */
.rl-tp-sticky-cta {{
  display: none;
}}
@media (max-width: 768px) {{
  .rl-tp-sticky-cta {{
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    z-index: 999;
    background: var(--rl-color-near-black);
    padding: var(--rl-spacing-sm) var(--rl-spacing-md);
    text-align: center;
    border-top: var(--rl-border-standard);
    border-top-color: var(--rl-color-graphite);
    visibility: hidden;
    pointer-events: none;
  }}
  .rl-tp-sticky-cta.is-visible {{
    visibility: visible;
    pointer-events: auto;
  }}
  .rl-tp-sticky-cta a {{
    display: block;
    color: var(--rl-color-paper);
    font-family: var(--rl-font-data);
    font-size: var(--rl-font-size-sm);
    font-weight: var(--rl-font-weight-bold);
    text-transform: uppercase;
    letter-spacing: var(--rl-letter-spacing-wider);
    text-decoration: none;
    padding: var(--rl-spacing-2xs) 0;
  }}
}}

/* ── Responsive ── */
@media (max-width: 768px) {{
  .rl-tp-hero {{ padding: var(--rl-spacing-xl) var(--rl-spacing-md); }}
  .rl-tp-hero-title {{ font-size: clamp(22px, 6vw, 28px); }}
  .rl-tp-hero-bar {{ flex-wrap: wrap; }}
  .rl-tp-hero-bar-item {{
    flex: 1 1 48%;
    border-bottom: var(--rl-border-standard);
  }}
  .rl-tp-hero-bar-item:nth-last-child(-n+2) {{ border-bottom: none; }}
  .rl-tp-section {{ padding: var(--rl-spacing-xl) var(--rl-spacing-md); }}
  .rl-tp-section h2 {{ font-size: clamp(20px, 5vw, 28px); }}
  .rl-tp-sample-grid {{ grid-template-columns: repeat(4, 1fr); }}
  .rl-tp-audience-grid {{ grid-template-columns: 1fr; }}
  .rl-tp-process {{ flex-direction: column; gap: var(--rl-spacing-sm); }}
  .rl-neo-brutalist-page {{ padding-bottom: var(--rl-spacing-2xl); }}
}}
</style>'''


# ── JavaScript ────────────────────────────────────────────────


def build_training_js() -> str:
    # Serialize quotes as JSON for safe embedding
    quotes_json = _safe_json_for_script(REALITY_CHECKS)
    return f'''<script>
(function(){{
  /* GA4 analytics helper */
  function track(event, params) {{
    if (typeof gtag === 'function') {{
      gtag('event', event, params || {{}});
    }} else if (window.dataLayer) {{
      var obj = {{ event: event }};
      if (params) {{ for (var k in params) obj[k] = params[k]; }}
      window.dataLayer.push(obj);
    }}
  }}

  track('tp_page_view', {{ page: 'landing' }});

  /* ── Scroll Depth Tracking ── */
  (function() {{
    var depths = {{}};
    var tick = null;
    window.addEventListener('scroll', function() {{
      if (tick) return;
      tick = requestAnimationFrame(function() {{
        tick = null;
        var scrollTop = window.pageYOffset || document.documentElement.scrollTop;
        var docHeight = document.documentElement.scrollHeight - document.documentElement.clientHeight;
        if (docHeight <= 0) return;
        var pct = Math.round((scrollTop / docHeight) * 100);
        [25, 50, 75, 100].forEach(function(d) {{
          if (pct >= d && !depths[d]) {{
            depths[d] = true;
            track('tp_scroll_depth', {{ depth: d, page: 'landing' }});
          }}
        }});
      }});
    }});
  }})();

  /* ── CTA Click Attribution ── */
  document.querySelectorAll('[data-cta]').forEach(function(el) {{
    el.addEventListener('click', function() {{
      track('tp_cta_click', {{ cta_name: el.getAttribute('data-cta'), text: el.textContent.trim().substring(0, 40) }});
    }});
  }});

  /* ── FAQ Accordion ── */
  document.querySelectorAll('.rl-tp-faq-q').forEach(function(btn) {{
    btn.addEventListener('click', function() {{
      var item = btn.parentElement;
      var wasOpen = item.classList.contains('open');
      document.querySelectorAll('.rl-tp-faq-item').forEach(function(el) {{
        el.classList.remove('open');
        el.querySelector('.rl-tp-faq-q').setAttribute('aria-expanded', 'false');
      }});
      if (!wasOpen) {{
        item.classList.add('open');
        btn.setAttribute('aria-expanded', 'true');
        track('tp_faq_open', {{ question: btn.childNodes[0].textContent.trim().substring(0, 60) }});
      }}
    }});
  }});

  /* ── Smooth scroll for #how-it-works ── */
  var howLink = document.querySelector('[data-cta="hero_how"]');
  if (howLink) {{
    howLink.addEventListener('click', function(e) {{
      e.preventDefault();
      var target = document.getElementById('how-it-works');
      if (target) target.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
    }});
  }}

  /* ── Rotating Reality Checks ── */
  var realityChecks = {quotes_json};
  var quoteEl = document.getElementById('rl-tp-quote-text');
  if (quoteEl) {{
    /* Fisher-Yates shuffle */
    for (var qi = realityChecks.length - 1; qi > 0; qi--) {{
      var qj = Math.floor(Math.random() * (qi + 1));
      var tmp = realityChecks[qi];
      realityChecks[qi] = realityChecks[qj];
      realityChecks[qj] = tmp;
    }}
    var quoteIndex = 0;
    quoteEl.textContent = realityChecks[0];
    setInterval(function() {{
      quoteEl.style.visibility = 'hidden';
      setTimeout(function() {{
        quoteIndex = (quoteIndex + 1) % realityChecks.length;
        quoteEl.textContent = realityChecks[quoteIndex];
        quoteEl.style.visibility = 'visible';
      }}, 200);
    }}, 8000);
  }}

  /* ── Sample Week Clickable Blocks ── */
  var sampleDetail = document.getElementById('rl-tp-sample-detail');

  function buildWorkoutViz(structureJSON, meta) {{
    var blocks = JSON.parse(structureJSON);
    var vizHTML = '<div class="rl-tp-workout-viz">';
    blocks.forEach(function(b) {{
      var heightPx = Math.round(b.h * 0.95);
      vizHTML += '<div class="rl-tp-viz-block rl-tp-viz-' + b.z + '" style="flex-basis:' + b.w + '%;height:' + heightPx + 'px;">';
      if (b.l) vizHTML += '<span class="rl-tp-viz-label">' + b.l + '</span>';
      vizHTML += '</div>';
    }});
    vizHTML += '</div>';
    if (meta) {{
      var parts = meta.split(' | ');
      vizHTML += '<div class="rl-tp-viz-meta">';
      parts.forEach(function(p) {{ vizHTML += '<span>' + p + '</span>'; }});
      vizHTML += '</div>';
    }}
    return vizHTML;
  }}

  document.querySelectorAll('.rl-tp-sample-block[data-detail]').forEach(function(block) {{
    block.addEventListener('click', function() {{
      var wasActive = this.classList.contains('active');
      document.querySelectorAll('.rl-tp-sample-block').forEach(function(b) {{
        b.classList.remove('active');
      }});
      if (wasActive) {{
        sampleDetail.style.display = 'none';
      }} else {{
        this.classList.add('active');
        var html = '';
        if (this.dataset.structure) {{
          html += buildWorkoutViz(this.dataset.structure, this.dataset.meta || '');
        }}
        html += '<div>' + this.dataset.detail + '</div>';
        sampleDetail.innerHTML = html;
        sampleDetail.style.display = 'block';
        track('tp_sample_week_click', {{
          workout: this.textContent.trim().replace(/\\s+/g, ' ').substring(0, 30)
        }});
      }}
    }});
  }});

  /* ── Mobile Sticky CTA (visibility-based, scroll-triggered) ── */
  var stickyCta = document.getElementById('rl-tp-sticky-cta');
  var heroSection = document.getElementById('hero');
  if (stickyCta && heroSection) {{
    var stickyShown = false;
    window.addEventListener('scroll', function() {{
      var heroBottom = heroSection.getBoundingClientRect().bottom;
      if (heroBottom < 0 && !stickyShown) {{
        stickyCta.classList.add('is-visible');
        stickyCta.style.display = 'block';
        stickyShown = true;
      }} else if (heroBottom >= 0 && stickyShown) {{
        stickyCta.classList.remove('is-visible');
        stickyShown = false;
      }}
    }});
  }}
}})();
</script>'''


# ── JSON-LD ───────────────────────────────────────────────────


def build_jsonld() -> str:
    return f'''<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "Product",
  "name": "Endure Labs Road Cycling Training Plan",
  "description": "Adaptive road cycling training plan built from your schedule, fitness, and target event in Endure Labs. 14-day free trial, no card required. $24/month or $199/year if you choose a plan.",
  "brand": {{
    "@type": "Organization",
    "name": "Endure Labs",
    "url": "https://endurelabs.app"
  }},
  "offers": {{
    "@type": "Offer",
    "price": "24.00",
    "priceCurrency": "USD",
    "priceSpecification": {{
      "@type": "UnitPriceSpecification",
      "price": "24.00",
      "priceCurrency": "USD",
      "billingDuration": "P1M"
    }},
    "availability": "https://schema.org/InStock"
  }},
  "url": "{TRAINING_PLANS_URL}"
}}
</script>'''


# ── Page assembly ─────────────────────────────────────────────


def generate_training_page(external_assets: dict = None) -> str:
    canonical_url = TRAINING_PLANS_URL

    nav = build_nav()
    hero = build_hero()
    what = build_what_you_get()
    how = build_how_it_works()
    quote = build_rotating_quote()
    honest = build_honest_check()
    pricing = build_pricing()
    faq = build_faq()
    sticky = build_mobile_sticky()
    footer = build_footer()
    training_css = build_training_css()
    training_js = build_training_js()
    jsonld = build_jsonld()

    if external_assets:
        page_css = external_assets['css_tag']
        inline_js = external_assets['js_tag']
    else:
        page_css = get_page_css()
        inline_js = build_inline_js()

    meta_desc = (
        "Adaptive road cycling training plans built for your goal race in Endure Labs. "
        f"14-day free trial, no card required. {ENDURE_PRICE_SHORT} (or {ENDURE_ANNUAL_PRICE}) if you choose a plan."
    )

    og_tags = f'''<meta property="og:title" content="Road Training Plans | Endure Labs &times; Roadie Labs">
  <meta property="og:description" content="Adaptive road cycling training plans in Endure Labs. 14-day free trial, no card required. {ENDURE_PRICE_SHORT} (or {ENDURE_ANNUAL_PRICE}) if you choose a plan. Structured workouts, readiness check-ins, fueling, and strength.">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canonical_url)}">
  <meta property="og:image" content="{SITE_BASE_URL}/og/homepage.jpg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:site_name" content="Roadie Labs">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="Road Training Plans | Endure Labs &times; Roadie Labs">
  <meta name="twitter:description" content="Adaptive road cycling training plans in Endure Labs. 14-day free trial, no card required. {ENDURE_PRICE_SHORT} if you choose a plan.">
  <meta name="twitter:image" content="{SITE_BASE_URL}/og/homepage.jpg">'''

    preload = get_preload_hints()

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Road Racing Training Plans | Roadie Labs</title>
  <meta name="description" content="{esc(meta_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{esc(canonical_url)}">
  <link rel="preconnect" href="https://www.googletagmanager.com" crossorigin>
  {preload}
  {og_tags}
  {jsonld}
  {page_css}
  {training_css}
  {get_ga4_head_snippet()}
  {get_ab_head_snippet()}
</head>
<body>

<div class="rl-neo-brutalist-page">
  {nav}

  {hero}

  {what}

  {how}

  {quote}

  {honest}

  {pricing}

  {faq}

  {footer}
</div>

{sticky}
{inline_js}
{training_js}

{get_consent_banner_html()}
</body>
</html>'''


def main():
    parser = argparse.ArgumentParser(description="Generate Roadie Labs training plans page")
    parser.add_argument("--output-dir", default=str(OUTPUT_DIR), help="Output directory")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    tp_dir = output_dir / "training-plans"
    tp_dir.mkdir(parents=True, exist_ok=True)

    assets = write_shared_assets(output_dir)

    html_content = generate_training_page(external_assets=assets)
    output_file = tp_dir / "index.html"
    output_file.write_text(html_content, encoding="utf-8")
    print(f"Generated {output_file} ({len(html_content):,} bytes)")


if __name__ == "__main__":
    main()

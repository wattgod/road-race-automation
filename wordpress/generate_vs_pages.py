#!/usr/bin/env python3
"""
Generate head-to-head "vs" comparison pages for SEO.

Creates /race/{slug1}-vs-{slug2}/index.html for strategically selected race
pairs. Targets queries like "Unbound vs SBT GRVL", "BWR vs Grinduro",
"Tour Divide vs Colorado Trail Race".

Each page includes:
  - Overlaid radar chart (course dimensions from config/dimensions.json)
  - Side-by-side vitals comparison
  - Dimension-by-dimension breakdown with dot meters
  - Verdict section with "Choose A if..." / "Choose B if..." picks
  - Training plan CTA
  - JSON-LD (ComparisonPage + BreadcrumbList + FAQPage)

Usage:
    python wordpress/generate_vs_pages.py
    python wordpress/generate_vs_pages.py --output-dir /tmp/rl-vs-test
"""

import argparse
import html as html_mod
import json
import math
import re
import shutil
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from brand_tokens import COLORS, get_font_face_css, get_ga4_head_snippet, get_tokens_css, SITE_BASE_URL
from shared_header import get_site_header_css, get_site_header_html
from endure_offer import ENDURE_TERMS_SHORT, endure_plan_url, endure_signup_url
from plan_offer import PRICE_LINE as PLAN_PRICE_LINE
from cookie_consent import get_consent_banner_html

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CURRENT_YEAR = date.today().year

# ── Constants ────────────────────────────────────────────────────
DIMENSIONS_CONFIG = PROJECT_ROOT / "config" / "dimensions.json"


class MissingScoreError(ValueError):
    """A race lacks a usable score on a rubric dimension. Never zero-filled."""


# "Choose X if..." copy for a race that rates higher on the dimension.
# Keyed by config/dimensions.json key; every config dimension must have one
# (checked at load), so a rubric change can't silently drop or genericise copy.
CHOOSE_IF = {
    "distance": "You want the longer day in the saddle",
    "climbing": "You want more climbing",
    "descent_technicality": "You want more technical descending",
    "road_surface": "You want rougher roads and more broken surface",
    "climate_risk": "You can handle harsher, less predictable weather",
    "altitude": "You want higher passes and summit finishes",
    "logistics": "You want an easier, more accessible trip with simpler travel and lodging",
    "prestige": "Prestige and bucket-list status matter to you",
    "organization": "Road closures, timing and on-course support are priorities",
    "scenic_experience": "Scenery is what you're riding for",
    "community_culture": "You want bigger crowds and deeper cycling culture",
    "field_depth": "You want to ride against a deeper competitive field",
    "value": "You want more included for your entry fee",
    "expenses": "You want a more budget-friendly total trip cost",
}

# Course dimensions that make a day harder (logistics is about travel accessibility, not ride difficulty).
DIFFICULTY_DIMS = ["distance", "climbing", "descent_technicality", "road_surface", "climate_risk", "altitude"]
# Lower is friendlier for a first big road event on each of these.
ACCESS_DIMS = ["distance", "climbing", "descent_technicality"]


def load_dimensions(path: Path = DIMENSIONS_CONFIG) -> tuple:
    """Return (course, editorial) lists of (key, label) from the road rubric."""
    with open(path, "r", encoding="utf-8") as f:
        config = json.load(f)
    course, editorial = [], []
    for dim in config["dimensions"]:
        pair = (dim["key"], dim["label"])
        if dim["category"] == "course":
            course.append(pair)
        elif dim["category"] == "editorial":
            editorial.append(pair)
        else:
            raise ValueError(f"{path}: unknown category {dim['category']!r} on {dim['key']}")
    keys = {k for k, _ in course + editorial}
    missing_copy = sorted(keys - CHOOSE_IF.keys())
    if missing_copy:
        raise ValueError(f"generate_vs_pages: no 'Choose if' copy for dimensions {missing_copy}")
    for name, dims in (("DIFFICULTY_DIMS", DIFFICULTY_DIMS), ("ACCESS_DIMS", ACCESS_DIMS)):
        unknown = sorted(set(dims) - keys)
        if unknown:
            raise ValueError(f"generate_vs_pages: {name} names dimensions not in {path}: {unknown}")
    return course, editorial


COURSE_DIMS, EDITORIAL_DIMS = load_dimensions()
ALL_DIMS = COURSE_DIMS + EDITORIAL_DIMS
DIM_LABEL = dict(ALL_DIMS)


def _parse_score(raw, *, race: str, dim: str) -> int:
    """Normalise one rubric score to an int 1-5.

    Same coercion as the homepage's _parse_score ("3.5" and 3.0 parse), but a
    missing or unusable score raises MissingScoreError instead of becoming 0.
    """
    if raw is None or raw == "" or isinstance(raw, bool):
        raise MissingScoreError(f"{race}: no score for '{dim}'")
    try:
        score = int(float(raw))
    except (ValueError, TypeError):
        raise MissingScoreError(f"{race}: unparseable score for '{dim}': {raw!r}") from None
    if not 1 <= score <= 5:
        raise MissingScoreError(f"{race}: score for '{dim}' out of 1-5 range: {raw!r}")
    return score


def race_scores(race: dict) -> dict:
    """All 14 rubric scores for a race, or MissingScoreError naming the gap."""
    name = race.get("slug") or race.get("name") or "<unnamed race>"
    raw = race.get("scores")
    if not isinstance(raw, dict):
        raise MissingScoreError(f"{name}: no scores")
    return {key: _parse_score(raw.get(key), race=name, dim=key) for key, _ in ALL_DIMS}


def overall_score(race: dict) -> int:
    """The race's 0-100 overall score, or MissingScoreError. Never defaults to 0."""
    name = race.get("slug") or race.get("name") or "<unnamed race>"
    raw = race.get("overall_score")
    if raw is None or raw == "" or isinstance(raw, bool):
        raise MissingScoreError(f"{name}: no overall_score")
    try:
        return int(round(float(raw)))
    except (ValueError, TypeError):
        raise MissingScoreError(f"{name}: unparseable overall_score {raw!r}") from None


def _label_list(keys: list) -> str:
    """'distance, climbing and altitude' from config labels."""
    labels = [DIM_LABEL[k].lower() for k in keys]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def _hex_rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


RACE_A_COLOR = COLORS["ink"]
RACE_B_COLOR = COLORS["graphite"]

COMPARE_COLORS = [
    {"stroke": RACE_A_COLOR, "fill": _hex_rgba(RACE_A_COLOR, 0.14), "dash": ""},
    {"stroke": RACE_B_COLOR, "fill": _hex_rgba(RACE_B_COLOR, 0.14), "dash": ' stroke-dasharray="6 4"'},
]

# Max pairs to generate — focus on highest-value comparisons
MAX_PAIRS = 150

from brand_tokens import TIER_NAMES  # noqa: E402  (one mapping, see brand_tokens)


def esc(text) -> str:
    return html_mod.escape(str(text)) if text else ""


def _json_str(text) -> str:
    """Escape text for safe inclusion in JSON-LD strings."""
    return json.dumps(str(text))[1:-1] if text else ""


# ── Pair selection ───────────────────────────────────────────────

def select_pairs(races: list) -> list:
    """Select high-value race pairs for vs pages.

    Strategy:
    1. T1 vs T1 same region (natural rivalries)
    2. T1 vs T1 same month (scheduling decisions)
    3. T1 vs top-T2 same region (aspiration comparisons)
    4. T2 vs T2 same region (only top 5 per region)
    """
    scored = [r for r in races if r.get("scores") and r.get("tier") in (1, 2)]
    by_region = defaultdict(list)
    by_month = defaultdict(list)

    for r in scored:
        by_region[r["region"]].append(r)
        by_month[r.get("month", "")].append(r)

    pairs = set()

    # T1 vs T1 same region
    for region_races in by_region.values():
        t1s = [r for r in region_races if r["tier"] == 1]
        for i, a in enumerate(t1s):
            for b in t1s[i + 1:]:
                pairs.add(tuple(sorted([a["slug"], b["slug"]])))

    # T1 vs T1 same month (cross-region — people choosing between)
    for month_races in by_month.values():
        t1s = [r for r in month_races if r["tier"] == 1]
        for i, a in enumerate(t1s):
            for b in t1s[i + 1:]:
                pairs.add(tuple(sorted([a["slug"], b["slug"]])))

    # T1 vs top T2 same region
    for region_races in by_region.values():
        t1s = [r for r in region_races if r["tier"] == 1]
        t2s = sorted(
            [r for r in region_races if r["tier"] == 2],
            key=lambda x: -x.get("overall_score", 0),
        )[:5]
        for a in t1s:
            for b in t2s:
                pairs.add(tuple(sorted([a["slug"], b["slug"]])))

    # T2 vs T2 same region (top 5 only, high-traffic pairs)
    for region_races in by_region.values():
        t2s = sorted(
            [r for r in region_races if r["tier"] == 2],
            key=lambda x: -x.get("overall_score", 0),
        )[:5]
        for i, a in enumerate(t2s):
            for b in t2s[i + 1:]:
                pairs.add(tuple(sorted([a["slug"], b["slug"]])))

    # Sort by combined score (highest-value pairs first) and cap. Ties break
    # on the slugs: `pairs` is a set, so without the tie-break the cap cut
    # through equal scores in hash order and each run shipped a different
    # set of pages (issue #165).
    race_map = {r["slug"]: r for r in races}
    pair_list = sorted(
        pairs,
        key=lambda p: (
            -(
                race_map.get(p[0], {}).get("overall_score", 0)
                + race_map.get(p[1], {}).get("overall_score", 0)
            ),
            p,
        ),
    )
    return pair_list[:MAX_PAIRS]


# ── SVG builders ─────────────────────────────────────────────────

VS_DIR_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*-vs-[a-z0-9]+(?:-[a-z0-9]+)*$")


def _has_scores(race: dict) -> bool:
    try:
        race_scores(race)
        overall_score(race)
    except MissingScoreError:
        return False
    return True


def planned_pairs(races: list) -> list:
    """The (slug_a, slug_b) pairs this generator writes pages for.

    select_pairs() minus any pair where a race lacks a usable score, which
    main() would refuse rather than draw a zero.
    """
    race_map = {r["slug"]: r for r in races}
    return [
        (a, b) for a, b in select_pairs(races)
        if a in race_map and b in race_map
        and _has_scores(race_map[a]) and _has_scores(race_map[b])
    ]


def planned_vs_slugs(races: list) -> set:
    """Page dir names ("{a}-vs-{b}") for planned_pairs(races)."""
    return {f"{a}-vs-{b}" for a, b in planned_pairs(races)}


def load_index(index_path: Path = PROJECT_ROOT / "web" / "race-index.json") -> list:
    with open(index_path, "r", encoding="utf-8") as f:
        return json.load(f)


def prune_unplanned(output_dir: Path, planned: set) -> list:
    """Delete {a}-vs-{b}/ dirs in output_dir that are not in `planned`.

    Deploys ship every subdir of the stage, so a pair the generator dropped
    would otherwise stay live with its old numbers (issue #165).
    """
    removed = []
    for d in sorted(output_dir.iterdir()) if output_dir.exists() else []:
        if d.is_dir() and VS_DIR_RE.match(d.name) and d.name not in planned:
            shutil.rmtree(d)
            removed.append(d)
    return removed


def build_radar_svg(race_a: dict, race_b: dict) -> str:
    """Overlaid radar of the course dimensions in config/dimensions.json."""
    scored = [(race_a, race_scores(race_a)), (race_b, race_scores(race_b))]
    vw, vh = 560, 350
    cx, cy, r = 280, 160, 120
    n = len(COURSE_DIMS)

    parts = [f'<svg viewBox="0 0 {vw} {vh}" class="rl-vs-radar-svg" role="img" '
             f'aria-label="Radar comparison of {esc(race_a["name"])} vs {esc(race_b["name"])}">']

    # Grid rings
    for scale in [0.2, 0.4, 0.6, 0.8, 1.0]:
        pts = []
        for i in range(n):
            angle = (2 * math.pi * i / n) - math.pi / 2
            pts.append(f"{cx + r * scale * math.cos(angle):.1f},{cy + r * scale * math.sin(angle):.1f}")
        parts.append(f'  <polygon points="{" ".join(pts)}" fill="none" stroke="{COLORS["silver"]}" stroke-width="0.8"/>')

    # Axis lines + labels
    for i in range(n):
        angle = (2 * math.pi * i / n) - math.pi / 2
        lx = cx + (r + 18) * math.cos(angle)
        ly = cy + (r + 18) * math.sin(angle)
        parts.append(f'  <line x1="{cx}" y1="{cy}" x2="{cx + r * math.cos(angle):.1f}" '
                     f'y2="{cy + r * math.sin(angle):.1f}" stroke="{COLORS["silver"]}" stroke-width="0.5"/>')
        anchor = "middle"
        if lx < cx - 10:
            anchor = "end"
        elif lx > cx + 10:
            anchor = "start"
        parts.append(f'  <text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" '
                     f'font-family="JetBrains Mono,monospace" font-size="9" '
                     f'fill="{COLORS["secondary_blue"]}" dominant-baseline="middle">{esc(COURSE_DIMS[i][1])}</text>')

    # Race polygons
    for idx, (race, scores) in enumerate(scored):
        pts = []
        for i, (var, _label) in enumerate(COURSE_DIMS):
            val = scores[var] / 5
            angle = (2 * math.pi * i / n) - math.pi / 2
            pts.append(f"{cx + r * val * math.cos(angle):.1f},{cy + r * val * math.sin(angle):.1f}")
        c = COMPARE_COLORS[idx]
        score_text = " / ".join(f"{label} {scores[v]}/5" for v, label in COURSE_DIMS)
        parts.append(f'  <polygon points="{" ".join(pts)}" fill="{c["fill"]}" '
                     f'stroke="{c["stroke"]}" stroke-width="2.5"{c["dash"]}>'
                     f'<title>{esc(race["name"])}: {esc(score_text)}</title></polygon>')

    # Legend
    ly = vh - 30
    for idx, race in enumerate([race_a, race_b]):
        lx = 90 + idx * 220
        c = COMPARE_COLORS[idx]
        parts.append(f'  <rect x="{lx}" y="{ly}" width="14" height="14" fill="{c["stroke"]}"/>')
        parts.append(f'  <text x="{lx + 20}" y="{ly + 11}" font-family="JetBrains Mono,monospace" '
                     f'font-size="11" fill="{COLORS["dark_brown"]}">{esc(race["name"][:30])}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def build_dot_meter(score: int, color: str = RACE_B_COLOR) -> str:
    """Inline SVG dot meter (1-5 scale)."""
    dots = []
    for i in range(5):
        fill = color if i < score else COLORS["silver"]
        dots.append(f'<circle cx="{7 + i * 14}" cy="6" r="5" fill="{fill}"/>')
    return (f'<svg viewBox="0 0 75 12" class="rl-vs-dots" role="img" '
            f'aria-label="{score} out of 5">{"".join(dots)}</svg>')


def build_bars_comparison(race_a: dict, race_b: dict) -> str:
    """Distance and elevation horizontal bars comparison."""
    dist_a = race_a.get("distance_mi", 0) or 0
    dist_b = race_b.get("distance_mi", 0) or 0
    elev_a = race_a.get("elevation_ft", 0) or 0
    elev_b = race_b.get("elevation_ft", 0) or 0

    max_dist = max(dist_a, dist_b, 1)
    max_elev = max(elev_a, elev_b, 1)

    rows = []
    for label, val_a, val_b, max_val, unit in [
        ("Distance", dist_a, dist_b, max_dist, "mi"),
        ("Elevation", elev_a, elev_b, max_elev, "ft"),
    ]:
        pct_a = (val_a / max_val) * 100
        pct_b = (val_b / max_val) * 100
        fmt_a = f"{val_a:,.0f}" if val_a else "—"
        fmt_b = f"{val_b:,.0f}" if val_b else "—"

        winner_a = " rl-vs-bar-winner" if val_a > val_b else ""
        winner_b = " rl-vs-bar-winner" if val_b > val_a else ""

        rows.append(f'''<div class="rl-vs-bar-row">
  <div class="rl-vs-bar-label">{label}</div>
  <div class="rl-vs-bar-pair">
    <div class="rl-vs-bar-cell">
      <div class="rl-vs-bar{winner_a}" style="width:{pct_a:.0f}%;background:{RACE_A_COLOR}"></div>
      <span class="rl-vs-bar-val">{fmt_a} {unit}</span>
    </div>
    <div class="rl-vs-bar-cell">
      <div class="rl-vs-bar{winner_b}" style="width:{pct_b:.0f}%;background:{RACE_B_COLOR}"></div>
      <span class="rl-vs-bar-val">{fmt_b} {unit}</span>
    </div>
  </div>
</div>''')

    return "\n".join(rows)


# ── Dimension breakdown table ────────────────────────────────────

def build_dimension_table(race_a: dict, race_b: dict) -> str:
    """14-dimension comparison table with dot meters (road rubric)."""
    scores_a = race_scores(race_a)
    scores_b = race_scores(race_b)

    rows = []
    for heading, dims in (("COURSE PROFILE", COURSE_DIMS), ("EDITORIAL ASSESSMENT", EDITORIAL_DIMS)):
        rows.append(f'<tr class="rl-vs-dim-header"><td colspan="3">{heading}</td></tr>')
        for dim, label in dims:
            sa = scores_a[dim]
            sb = scores_b[dim]
            hi_a = " rl-vs-dim-win" if sa > sb else ""
            hi_b = " rl-vs-dim-win" if sb > sa else ""
            rows.append(
                f'<tr data-dim="{esc(dim)}">'
                f'<td class="rl-vs-dim-name">{esc(label)}</td>'
                f'<td class="rl-vs-dim-score{hi_a}">{build_dot_meter(sa, RACE_A_COLOR)}</td>'
                f'<td class="rl-vs-dim-score{hi_b}">{build_dot_meter(sb, RACE_B_COLOR)}</td>'
                f'</tr>'
            )

    return f'''<table class="rl-vs-dim-table">
  <thead>
    <tr>
      <th></th>
      <th class="rl-vs-dim-th-a">{esc(race_a["name"][:22])}</th>
      <th class="rl-vs-dim-th-b">{esc(race_b["name"][:22])}</th>
    </tr>
  </thead>
  <tbody>
    {"".join(rows)}
  </tbody>
</table>'''


# ── Verdict section ──────────────────────────────────────────────

def build_verdict(race_a: dict, race_b: dict, full_a: dict, full_b: dict) -> str:
    """Build the 'Choose A if...' / 'Choose B if...' verdict section."""
    scores_a = race_scores(race_a)
    scores_b = race_scores(race_b)

    # Each race's biggest rubric margins (stable order on ties: rubric order).
    a_wins = []
    b_wins = []
    for dim, _label in ALL_DIMS:
        sa = scores_a[dim]
        sb = scores_b[dim]
        if sa > sb:
            a_wins.append((dim, sa - sb))
        elif sb > sa:
            b_wins.append((dim, sb - sa))

    a_wins.sort(key=lambda x: -x[1])
    b_wins.sort(key=lambda x: -x[1])

    a_bullets = [CHOOSE_IF[dim] for dim, _diff in a_wins[:5]]
    b_bullets = [CHOOSE_IF[dim] for dim, _diff in b_wins[:5]]

    # Add verdict one-liners from full race data
    verdict_a = ""
    verdict_b = ""
    if full_a:
        fv = full_a.get("final_verdict", {})
        verdict_a = fv.get("one_liner", "")
    if full_b:
        fv = full_b.get("final_verdict", {})
        verdict_b = fv.get("one_liner", "")

    def _ul(bullets):
        if not bullets:
            return ""
        lis = "\n      ".join(f"<li>{esc(b)}</li>" for b in bullets)
        return f"<ul>{lis}</ul>"

    a_ul = _ul(a_bullets)
    b_ul = _ul(b_bullets)

    score_a = overall_score(race_a)
    score_b = overall_score(race_b)

    winner_line = ""
    if score_a > score_b:
        diff = score_a - score_b
        winner_line = f'<p class="rl-vs-winner">{esc(race_a["name"])} scores {diff} points higher overall ({score_a} vs {score_b}), but the right choice depends on what you value most.</p>'
    elif score_b > score_a:
        diff = score_b - score_a
        winner_line = f'<p class="rl-vs-winner">{esc(race_b["name"])} scores {diff} points higher overall ({score_b} vs {score_a}), but the right choice depends on what you value most.</p>'
    else:
        winner_line = f'<p class="rl-vs-winner">Both races score {score_a} — it comes down to what you value most.</p>'

    verdict_a_html = f'<p class="rl-vs-verdict-quote">"{esc(verdict_a)}"</p>' if verdict_a else ""
    verdict_b_html = f'<p class="rl-vs-verdict-quote">"{esc(verdict_b)}"</p>' if verdict_b else ""

    return f'''<section class="rl-vs-verdict">
  <h2>The Verdict</h2>
  {winner_line}
  <div class="rl-vs-verdict-grid">
    <div class="rl-vs-verdict-card rl-vs-verdict-a">
      <h3>Choose {esc(race_a["name"][:22])} if...</h3>
      {verdict_a_html}
      {a_ul}
    </div>
    <div class="rl-vs-verdict-card rl-vs-verdict-b">
      <h3>Choose {esc(race_b["name"][:22])} if...</h3>
      {verdict_b_html}
      {b_ul}
    </div>
  </div>
</section>'''


# ── FAQ builder ──────────────────────────────────────────────────

def build_faq(race_a: dict, race_b: dict) -> tuple:
    """Build FAQ HTML and JSON-LD for the vs page. Returns (html, jsonld)."""
    name_a = race_a["name"]
    name_b = race_b["name"]
    score_a = overall_score(race_a)
    score_b = overall_score(race_b)
    scores_a = race_scores(race_a)
    scores_b = race_scores(race_b)

    pairs = []

    # Q1: Which is harder? Mean of the course dimensions that make the day harder.
    diff_labels = _label_list(DIFFICULTY_DIMS)
    difficulty_a = sum(scores_a[d] for d in DIFFICULTY_DIMS) / len(DIFFICULTY_DIMS)
    difficulty_b = sum(scores_b[d] for d in DIFFICULTY_DIMS) / len(DIFFICULTY_DIMS)
    if difficulty_a == difficulty_b:
        q1_answer = (
            f"They rate the same on difficulty: both average {difficulty_a:.1f}/5 across "
            f"{diff_labels}. Compare the climbing and descent ratings above to see where each day hurts."
        )
    else:
        harder, easier = (name_a, name_b) if difficulty_a > difficulty_b else (name_b, name_a)
        hi, lo = max(difficulty_a, difficulty_b), min(difficulty_a, difficulty_b)
        q1_answer = (
            f"{harder} is the harder day. It averages {hi:.1f}/5 across {diff_labels}, "
            f"against {lo:.1f}/5 for {easier}."
        )
    pairs.append((f"Which is harder, {name_a} or {name_b}?", q1_answer))

    # Q2: Which has the better score?
    if score_a != score_b:
        higher = name_a if score_a > score_b else name_b
        h_score = max(score_a, score_b)
        l_score = min(score_a, score_b)
        pairs.append((
            f"Is {name_a} or {name_b} rated higher?",
            f"{higher} scores {h_score}/100 compared to {l_score}/100 in our 15-dimension Roadie Labs Rating. "
            f"The overall score covers the course, prestige, organization, scenery, culture, field depth and cost."
        ))
    else:
        pairs.append((
            f"Is {name_a} or {name_b} rated higher?",
            f"Both races score {score_a}/100 in our Roadie Labs Rating — a dead heat. "
            f"They excel in different dimensions, so the best pick depends on your priorities."
        ))

    # Q3: Which is better for beginners?
    # Lower distance, climbing and descent ratings make a friendlier first event.
    access_labels = _label_list(ACCESS_DIMS)
    load_a = sum(scores_a[d] for d in ACCESS_DIMS)
    load_b = sum(scores_b[d] for d in ACCESS_DIMS)
    max_load = 5 * len(ACCESS_DIMS)
    if load_a == load_b:
        q3_answer = (
            f"Neither has the edge: both rate {load_a}/{max_load} on {access_labels} combined. "
            f"Check each race's full profile for shorter route options."
        )
    else:
        beginner, other = (name_a, name_b) if load_a < load_b else (name_b, name_a)
        lo, hi = min(load_a, load_b), max(load_a, load_b)
        q3_answer = (
            f"{beginner} is the easier first big road event. It rates {lo}/{max_load} on "
            f"{access_labels} combined, against {hi}/{max_load} for {other}. "
            f"Check each race's full profile for shorter route options."
        )
    pairs.append((f"Which is better for beginners, {name_a} or {name_b}?", q3_answer))

    # Q4: When are they held?
    month_a = race_a.get("month", "TBD")
    month_b = race_b.get("month", "TBD")
    if month_a == month_b:
        pairs.append((
            f"When are {name_a} and {name_b} held?",
            f"Both races take place in {month_a}, which means you may need to choose between them. "
            f"Check the official race websites for exact {CURRENT_YEAR} dates."
        ))
    else:
        pairs.append((
            f"When are {name_a} and {name_b} held?",
            f"{name_a} takes place in {month_a} and {name_b} in {month_b}. "
            f"If your calendar allows, you could race both in the same season."
        ))

    # Q5: Where are they located?
    loc_a = race_a.get("location", "")
    loc_b = race_b.get("location", "")
    pairs.append((
        f"Where are {name_a} and {name_b} located?",
        f"{name_a} is held in {loc_a}. {name_b} is held in {loc_b}. "
        f"Consider travel logistics, especially if you're flying in — "
        f"check our full race profiles for airport and lodging details."
    ))

    # Build HTML
    details = []
    for q, a in pairs:
        details.append(
            f'<details class="rl-vs-faq-item"><summary>{esc(q)}</summary>'
            f'<p>{esc(a)}</p></details>'
        )
    faq_html = f'''<section class="rl-vs-faq">
  <h2>Frequently Asked Questions</h2>
  {"".join(details)}
</section>'''

    # Build JSON-LD
    faq_entities = []
    for q, a in pairs:
        faq_entities.append({
            "@type": "Question",
            "name": q,
            "acceptedAnswer": {
                "@type": "Answer",
                "text": a,
            },
        })
    faq_jsonld = json.dumps({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": faq_entities,
    }, ensure_ascii=False, indent=2)

    return faq_html, faq_jsonld


# ── Training CTA ─────────────────────────────────────────────────

def build_training_cta(race_a: dict, race_b: dict) -> str:
    """Training plan CTA block (Endure Labs primary CTA)."""
    href_a = endure_plan_url(race_a, medium="vs-page") or endure_signup_url(
        medium="vs-page", content=race_a["slug"], race=race_a["slug"]
    )
    href_b = endure_plan_url(race_b, medium="vs-page") or endure_signup_url(
        medium="vs-page", content=race_b["slug"], race=race_b["slug"]
    )
    return f'''<section class="rl-vs-cta">
  <h2>Still Deciding?</h2>
  <p>Build an adaptive training plan for either race in Endure Labs &mdash; tailored to your fitness, schedule, and goals.</p>
  <div class="rl-vs-cta-buttons">
    <a href="{esc(href_a)}" class="rl-vs-cta-btn rl-vs-cta-btn-a" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="vs-page" data-ga-race="{esc(race_a["slug"])}" data-ga-label="vs_{esc(race_a["slug"])}">
      Train for {esc(race_a["name"][:25])}
    </a>
    <a href="{esc(href_b)}" class="rl-vs-cta-btn rl-vs-cta-btn-b" data-cta="endure_plan" data-ga="endure_plan_click" data-ga-surface="vs-page" data-ga-race="{esc(race_b["slug"])}" data-ga-label="vs_{esc(race_b["slug"])}">
      Train for {esc(race_b["name"][:25])}
    </a>
  </div>
  <p class="rl-vs-cta-sub">{esc(ENDURE_TERMS_SHORT)}</p>
</section>'''


# ── Page assembly ────────────────────────────────────────────────

def build_vs_page(race_a: dict, race_b: dict, full_a: dict, full_b: dict) -> str:
    """Generate a complete vs comparison page."""
    name_a = race_a["name"]
    name_b = race_b["name"]
    slug_a = race_a["slug"]
    slug_b = race_b["slug"]
    score_a = overall_score(race_a)
    score_b = overall_score(race_b)
    tier_a = race_a.get("tier", 3)
    tier_b = race_b.get("tier", 3)

    page_slug = f"{slug_a}-vs-{slug_b}"
    canonical = f"{SITE_BASE_URL}/race/{page_slug}/"
    title = f"{name_a} vs {name_b} — Head-to-Head Comparison | Roadie Labs"
    description = (
        f"Detailed comparison of {name_a} ({score_a}/100) and {name_b} ({score_b}/100). "
        f"Side-by-side radar chart, 14-dimension breakdown, and verdict to help you choose."
    )

    # Build sections
    radar_svg = build_radar_svg(race_a, race_b)
    bars_html = build_bars_comparison(race_a, race_b)
    dim_table = build_dimension_table(race_a, race_b)
    verdict_html = build_verdict(race_a, race_b, full_a, full_b)
    faq_html, faq_jsonld = build_faq(race_a, race_b)
    cta_html = build_training_cta(race_a, race_b)

    # Taglines
    tagline_a = race_a.get("tagline", "")
    tagline_b = race_b.get("tagline", "")

    font_face = get_font_face_css()
    tokens = get_tokens_css()

    # Breadcrumb JSON-LD
    breadcrumb_jsonld = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Road Races", "item": f"{SITE_BASE_URL}/road-races/"},
            {"@type": "ListItem", "position": 3, "name": f"{name_a} vs {name_b}", "item": canonical},
        ],
    }, ensure_ascii=False, indent=2)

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
  {faq_jsonld}
  </script>
  <style>
{font_face}
{tokens}

/* ── VS Page Layout ── */
body {{ margin: 0; background: var(--rl-color-paper); }}
*, *::before, *::after {{ border-radius: 0 !important; box-shadow: none !important; }}

.rl-vs-page {{
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 24px;
  font-family: var(--rl-font-data);
  color: var(--rl-color-ink);
}}

{get_site_header_css()}

/* Breadcrumb */
.rl-vs-breadcrumb {{ font-size: 11px; color: var(--rl-color-graphite); padding: 12px 0; letter-spacing: 0.5px; }}
.rl-vs-breadcrumb a {{ color: var(--rl-color-graphite); text-decoration: none; }}
.rl-vs-breadcrumb a:hover {{ color: var(--rl-color-ink); }}

/* Hero */
.rl-vs-hero {{
  background: var(--rl-color-ink);
  color: var(--rl-color-paper);
  padding: 48px 32px;
  margin: 0 -24px;
  text-align: center;
}}
.rl-vs-hero h1 {{
  font-family: var(--rl-font-editorial);
  font-size: 32px;
  font-weight: 700;
  line-height: 1.2;
  margin: 0 0 24px;
}}
.rl-vs-hero-matchup {{
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 24px;
  flex-wrap: wrap;
}}
.rl-vs-hero-card {{
  text-align: center;
  flex: 1;
  min-width: 200px;
  max-width: 340px;
}}
.rl-vs-hero-score {{
  font-family: var(--rl-font-editorial);
  font-size: 48px;
  font-weight: 700;
  line-height: 1;
}}
.rl-vs-hero-name {{
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
  margin-top: 8px;
}}
.rl-vs-hero-meta {{
  font-size: 11px;
  color: var(--rl-color-light-steel);
  margin-top: 4px;
}}
.rl-vs-hero-tier {{
  display: inline-block;
  border: 1px solid var(--rl-color-silver);
  padding: 2px 8px;
  font-size: 10px;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  margin-top: 6px;
}}
.rl-vs-hero-vs {{
  font-family: var(--rl-font-editorial);
  font-size: 24px;
  font-weight: 700;
  color: var(--rl-color-white);
}}
.rl-vs-hero-tagline {{
  font-family: var(--rl-font-editorial);
  font-size: 13px;
  color: var(--rl-color-light-steel);
  line-height: 1.5;
  margin-top: 8px;
  max-width: 280px;
  margin-left: auto;
  margin-right: auto;
}}

/* Section headings */
.rl-vs-page h2 {{
  font-family: var(--rl-font-editorial);
  font-size: 22px;
  font-weight: 700;
  margin: 40px 0 16px;
  padding-bottom: 8px;
  border-bottom: 2px solid var(--rl-color-ink);
}}

/* Radar */
.rl-vs-radar {{ text-align: center; margin: 32px 0; }}
.rl-vs-radar-svg {{ max-width: 500px; width: 100%; height: auto; }}

/* Bars comparison */
.rl-vs-bars {{ margin: 24px 0; }}
.rl-vs-bar-row {{ margin-bottom: 16px; }}
.rl-vs-bar-label {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2px;
  text-transform: uppercase;
  margin-bottom: 6px;
  color: var(--rl-color-graphite);
}}
.rl-vs-bar-pair {{ display: flex; gap: 12px; }}
.rl-vs-bar-cell {{ flex: 1; position: relative; height: 28px; background: var(--rl-color-well); }}
.rl-vs-bar {{
  height: 100%;
  transition: width 0.8s ease;
}}
.rl-vs-bar-winner {{ opacity: 1; }}
.rl-vs-bar-val {{
  position: absolute;
  right: 8px;
  top: 50%;
  transform: translateY(-50%);
  font-size: 11px;
  font-weight: 700;
  color: var(--rl-color-ink);
}}

/* Dimension table */
.rl-vs-dim-table {{
  width: 100%;
  border-collapse: collapse;
  margin: 24px 0;
}}
.rl-vs-dim-table th {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
  text-align: left;
  padding: 8px 6px;
  border-bottom: 2px solid var(--rl-color-ink);
  color: var(--rl-color-graphite);
}}
.rl-vs-dim-th-a {{ color: {RACE_A_COLOR}; }}
.rl-vs-dim-th-b {{ color: {RACE_B_COLOR}; }}
.rl-vs-dim-header td {{
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 2px;
  padding: 16px 6px 6px;
  color: var(--rl-color-graphite);
  border-bottom: 1px solid var(--rl-color-silver);
}}
.rl-vs-dim-name {{
  font-size: 12px;
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
  width: 120px;
}}
.rl-vs-dim-score {{
  padding: 8px 6px;
  border-bottom: 1px solid var(--rl-color-silver);
}}
.rl-vs-dim-win {{ background: var(--rl-color-zebra); }}
.rl-vs-dots {{ width: 75px; height: 12px; display: inline-block; vertical-align: middle; }}

/* Verdict */
.rl-vs-verdict {{ margin: 32px 0; }}
.rl-vs-winner {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  line-height: 1.6;
  color: var(--rl-color-ink);
}}
.rl-vs-verdict-grid {{ display: flex; gap: 16px; margin-top: 16px; }}
.rl-vs-verdict-card {{
  flex: 1;
  padding: 20px;
  border: 2px solid var(--rl-color-ink);
}}
.rl-vs-verdict-a {{ border-left: 6px solid {RACE_A_COLOR}; }}
.rl-vs-verdict-b {{ border-left: 6px solid {RACE_B_COLOR}; }}
.rl-vs-verdict-card h3 {{
  font-family: var(--rl-font-editorial);
  font-size: 16px;
  margin: 0 0 8px;
}}
.rl-vs-verdict-quote {{
  font-family: var(--rl-font-editorial);
  font-style: italic;
  font-size: 13px;
  color: var(--rl-color-graphite);
  margin-bottom: 12px;
}}
.rl-vs-verdict-card ul {{
  list-style: none;
  padding: 0;
  margin: 0;
}}
.rl-vs-verdict-card li {{
  font-size: 13px;
  padding: 4px 0;
  border-bottom: 1px solid var(--rl-color-silver);
}}
.rl-vs-verdict-card li:last-child {{ border-bottom: none; }}
.rl-vs-verdict-card li::before {{
  content: "\\2713 ";
  color: var(--rl-color-ink);
  font-weight: 700;
}}

/* FAQ */
.rl-vs-faq {{ margin: 32px 0; }}
.rl-vs-faq-item {{
  border-bottom: 1px solid var(--rl-color-silver);
  padding: 12px 0;
}}
.rl-vs-faq-item summary {{
  font-family: var(--rl-font-editorial);
  font-size: 15px;
  font-weight: 700;
  cursor: pointer;
  color: var(--rl-color-ink);
}}
.rl-vs-faq-item summary:hover {{ color: var(--rl-color-ink); }}
.rl-vs-faq-item p {{
  font-size: 14px;
  line-height: 1.7;
  margin: 8px 0 0;
  color: var(--rl-color-graphite);
}}

/* CTA */
.rl-vs-cta {{
  background: var(--rl-color-ink);
  color: var(--rl-color-paper);
  padding: 32px;
  margin: 32px -24px;
  text-align: center;
}}
.rl-vs-cta h2 {{
  color: var(--rl-color-paper);
  border-bottom-color: var(--rl-color-light-steel);
  margin-top: 0;
}}
.rl-vs-cta p {{ font-size: 14px; line-height: 1.6; }}
.rl-vs-cta-buttons {{ display: flex; gap: 16px; justify-content: center; margin: 20px 0; flex-wrap: wrap; }}
.rl-vs-cta-btn {{
  display: inline-block;
  padding: 12px 24px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 2px;
  text-transform: uppercase;
  text-decoration: none;
  border: 2px solid var(--rl-color-paper);
  color: var(--rl-color-paper);
  transition: all 0.2s;
}}
.rl-vs-cta-btn:hover {{ background: var(--rl-color-paper); color: var(--rl-color-ink); }}
.rl-vs-cta-btn-a {{ border-color: {COLORS["steel"]}; }}
.rl-vs-cta-btn-b {{ border-color: {RACE_B_COLOR}; }}
.rl-vs-cta-sub {{ font-size: 11px; color: var(--rl-color-light-steel); margin-top: 8px; }}

/* Links to profiles */
.rl-vs-profile-links {{
  display: flex;
  gap: 12px;
  justify-content: center;
  margin: 16px 0;
}}
.rl-vs-profile-link {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  color: var(--rl-color-ink);
  text-decoration: none;
  padding: 6px 12px;
  border: 2px solid var(--rl-color-ink);
}}
.rl-vs-profile-link:hover {{ background: var(--rl-color-ink); color: var(--rl-color-paper); }}

/* Footer */
.rl-vs-footer {{
  padding: 24px 0;
  margin-top: 32px;
  border-top: 4px double var(--rl-color-ink);
  text-align: center;
  font-size: 11px;
  color: var(--rl-color-graphite);
  letter-spacing: 1px;
  text-transform: uppercase;
}}
.rl-vs-footer a {{ color: var(--rl-color-graphite); text-decoration: none; }}
.rl-vs-footer a:hover {{ color: var(--rl-color-ink); }}

/* Mobile */
@media (max-width: 768px) {{
  .rl-vs-hero {{ padding: 32px 20px; }}
  .rl-vs-hero h1 {{ font-size: 24px; }}
  .rl-vs-hero-matchup {{ flex-direction: column; gap: 12px; }}
  .rl-vs-hero-score {{ font-size: 36px; }}
  .rl-vs-verdict-grid {{ flex-direction: column; }}
  .rl-vs-cta {{ padding: 24px 16px; margin: 32px -24px; }}
  .rl-vs-dim-table {{ font-size: 11px; }}
  .rl-vs-dots {{ width: 60px; }}
}}
@media (max-width: 480px) {{
  .rl-vs-page {{ padding: 0 12px; }}
  .rl-vs-hero {{ padding: 24px 12px; margin: 0 -12px; }}
  .rl-vs-hero h1 {{ font-size: 20px; }}
  .rl-vs-cta {{ margin: 32px -12px; }}
  .rl-vs-profile-links {{ flex-direction: column; align-items: center; }}
}}
  </style>
  {get_ga4_head_snippet()}
</head>
<body>

<div class="rl-vs-page">

  {get_site_header_html(active="races")}

  <div class="rl-vs-breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/road-races/">Road Races</a> &rsaquo; {esc(name_a)} vs {esc(name_b)}
  </div>

  <section class="rl-vs-hero">
    <h1>{esc(name_a)} vs {esc(name_b)}</h1>
    <div class="rl-vs-hero-matchup">
      <div class="rl-vs-hero-card">
        <div class="rl-vs-hero-score" style="color:{COLORS['steel']}">{score_a}</div>
        <div class="rl-vs-hero-name">{esc(name_a)}</div>
        <div class="rl-vs-hero-meta">{esc(race_a.get("location",""))} &middot; {esc(race_a.get("month",""))}</div>
        <div class="rl-vs-hero-tier">Tier {tier_a} — {esc(TIER_NAMES.get(tier_a, ""))}</div>
        <p class="rl-vs-hero-tagline">{esc(tagline_a[:120])}</p>
      </div>
      <div class="rl-vs-hero-vs">VS</div>
      <div class="rl-vs-hero-card">
        <div class="rl-vs-hero-score" style="color:{COLORS['coral']}">{score_b}</div>
        <div class="rl-vs-hero-name">{esc(name_b)}</div>
        <div class="rl-vs-hero-meta">{esc(race_b.get("location",""))} &middot; {esc(race_b.get("month",""))}</div>
        <div class="rl-vs-hero-tier">Tier {tier_b} — {esc(TIER_NAMES.get(tier_b, ""))}</div>
        <p class="rl-vs-hero-tagline">{esc(tagline_b[:120])}</p>
      </div>
    </div>
  </section>

  <div class="rl-vs-profile-links">
    <a href="/race/{esc(slug_a)}/" class="rl-vs-profile-link">Full {esc(name_a[:20])} Profile</a>
    <a href="/race/{esc(slug_b)}/" class="rl-vs-profile-link">Full {esc(name_b[:20])} Profile</a>
  </div>

  <h2>Course Radar Comparison</h2>
  <div class="rl-vs-radar">
    {radar_svg}
  </div>

  <h2>Distance &amp; Elevation</h2>
  <div class="rl-vs-bars">
    {bars_html}
  </div>

  <h2>14-Dimension Breakdown</h2>
  {dim_table}

  {verdict_html}

  {faq_html}

  {cta_html}

  <footer class="rl-vs-footer">
    <a href="/">Roadie Labs</a> &middot;
    <a href="/road-races/">Search All Races</a> &middot;
    <a href="/race/methodology/">Methodology</a> &middot;
    <a href="/privacy/">Privacy</a> &middot;
    <a href="/terms/">Terms</a>
  </footer>

</div>

{get_consent_banner_html()}
</body>
</html>'''


# ── Main ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Generate vs comparison pages")
    parser.add_argument("--output-dir", default=None,
                        help="Output directory (default: wordpress/output/)")
    args = parser.parse_args()

    output_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "wordpress" / "output"

    # Load race index
    index_path = PROJECT_ROOT / "web" / "race-index.json"
    if not index_path.exists():
        print("ERROR: web/race-index.json not found.", file=sys.stderr)
        sys.exit(1)

    with open(index_path, "r", encoding="utf-8") as f:
        all_races = json.load(f)
    race_map = {r["slug"]: r for r in all_races}
    print(f"Loaded {len(all_races)} races from index")

    # Load full race data for verdict/opinion content
    race_data_dir = PROJECT_ROOT / "race-data"
    full_race_data = {}
    for slug in race_map:
        path = race_data_dir / f"{slug}.json"
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                full_race_data[slug] = data.get("race", {})

    # Select pairs (only those with usable scores on both sides)
    pairs = planned_pairs(all_races)
    print(f"Selected {len(pairs)} vs pairs")
    for stale in prune_unplanned(output_dir, planned_vs_slugs(all_races)):
        print(f"Removed unplanned {stale.name}/")

    generated = 0
    skipped = []
    for slug_a, slug_b in pairs:
        race_a = race_map.get(slug_a)
        race_b = race_map.get(slug_b)
        if not race_a or not race_b:
            continue

        full_a = full_race_data.get(slug_a, {})
        full_b = full_race_data.get(slug_b, {})

        page_slug = f"{slug_a}-vs-{slug_b}"
        try:
            page_html = build_vs_page(race_a, race_b, full_a, full_b)
        except MissingScoreError as exc:
            # Refuse the pair rather than draw a zero the race never earned.
            print(f"SKIP {page_slug}: {exc}", file=sys.stderr)
            skipped.append(page_slug)
            continue
        page_dir = output_dir / page_slug
        page_dir.mkdir(parents=True, exist_ok=True)
        out_path = page_dir / "index.html"
        out_path.write_text(page_html, encoding="utf-8")
        generated += 1

    print(f"\nDone. {generated} vs pages generated in {output_dir}/")
    if skipped:
        print(f"ERROR: {len(skipped)} vs pairs refused for missing scores: {', '.join(skipped)}",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

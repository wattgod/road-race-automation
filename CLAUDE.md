# CLAUDE.md — Roadie Labs: Scored Road Cycling Event Database

## AI writing as Matti

Before drafting, rewriting, or approving copy presented as Matti Rowe or one of
his brands, read `docs/AI_WRITING_POLICY.md`. Its source-retrieval,
provenance, privacy, and anti-slop requirements are binding.
This includes the complete pinned `petergyang/no-ai-slop` skill and eval;
passing a phrase linter alone is not approval.

## Baseline editorial and citation rules

## Tribal Anti-Cringe Calibration (Marketing, CTAs & Reels)

Before drafting or editing any marketing copy, race CTA, email, or reel script in this repo, read `docs/TRIBAL_ANTI_CRINGE_CALIBRATION.md` (mirrors global skill `tribal-anti-cringe-marketing`, calibrated on 138 Bonk Bros episodes / 2.12M words). Run every line through the Bonk Bros 5-Question Roast Test + Normie Test; never play to the camera; use real organic footage only (for XC Ski Labs, `/Users/mattidev/glide-labs-platform/output/learn/media/`).

These rules apply to every agent and every public-facing race, rating, article,
email, and product surface:

- Write the finished judgment, never the research process. Do not say a source's
  "assessment rings true," "according to our research," "sources say," or name
  the person/site that supplied an ordinary fact unless the attribution itself
  materially matters.
- Do not use the brand as a synthetic narrator (for example, "Roadie Labs
  scores..."). State the judgment directly in the brand's established voice.
- Lead every Course and Editorial/Experience rating with one sharp, standalone
  verdict sentence before discussing individual criteria.
- Put a numbered inline marker such as `[3]` on every factual or quoted claim.
  Every marker must resolve to that page's numbered source list; preserve stable
  source order, never invent a source number, and never use attribution prose as
  a substitute for the marker.
- Preserve a real person's exact words inside quotation marks and cite the quote.
  Clean up only the surrounding prose; do not flatten actual human language into
  house style.
- Cut AI filler: importance puffery, vague scene-setting, fake quotations,
  repetitive conclusions, canned transitions, generic superlatives, and words
  such as "delve," "testament," or "game-changing" when a concrete statement
  will do.
- Citation correctness and voice quality are separate gates. A sourced sentence
  can still be bad copy, and clean copy can still be unsupported. Verify both.

## Before starting work

Write down what done means before building: lines that can be checked on the
live site or in the generated output, not "tests pass". Then give every open
question a route:

- **Look it up**: the answer is in the code, `config/`, a handover skill,
  `docs/`, or the live site. Answer it and note the source.
- **Decide it**: nothing answers it and the choice is cheap to change later.
  Pick, and record `Assumed: <choice>, because <reason>` in the pull request.
- **Ask Matt**: only for a change that loses published data, changes what
  anyone pays, or a product or editorial decision nobody has made. Ask once,
  every question in one batch, each with options and a recommendation, and
  keep building whatever does not depend on the answer.

For work of a day or more, or a change to the scoring system, the page
template or every race page at once, post the done-means lines and the
questions and wait for Matt's go before building. Smaller work and bug fixes
start without it.

A question the repository answers never goes to Matt. A score, a quote or a
fact is never a decide-it question: it needs a source.

## Northstar
This repo serves the ecosystem master plan: **rated race databases (gravel/road/ski)
earn trust as honest race critics → convert to a plan/course/coaching ladder →
ultimately delivered on Endure Labs, replacing TrainingPeaks.** Roadie Labs is the
second vertical (largest TAM, strongest gravel cross-sell). When prioritizing,
advance the current phase's KPI gate — read `gravel-god-cycling/NORTHSTAR.md`
(canonical plan, phases, anti-shill rules, baseline metrics) before large or
ambiguous work.

## Race-page deploy source (updated 2026-07-25)
`race-page-canonical-rollout` has been MERGED into main — main's
generate_neo_brutalist.py is now the canonical spine generator (verified:
staged regen from main passes scripts/audit_spine_v2_catalog.py 396/396 and
live pages carry spine-v2-approved). Deploy race pages from main via:
stage to wordpress/output-spine-v2-stage → run the audit → 
`push_wordpress.py --sync-pages --pages-dir wordpress/output-spine-v2-stage`.
`--sync-pages` refuses before pushing if any staged race page's prep kit is
missing from `--prep-kit-dir` (default `wordpress/output/prep-kit`) and ships
each page's kit in the same deploy — regenerate kits first
(`python3 wordpress/generate_prep_kit.py --all`).
Verify after any race-page deploy:
`curl -s https://roadielabs.com/race/paris-brest-paris/ | grep spine-v2-approved`.

## Project Overview
Roadie Labs is a scored event database for road cycling (gran fondos, sportives, centuries, hillclimbs, multi-stage amateur races). Migrated from the Gravel God system in Sprint 41. Clinical, technical, data-driven brand identity.

- **Brand**: Roadie Labs
- **Domain**: roadielabs.com (not yet live)
- **CSS variable prefix**: `--rl-` (not `--gg-`)
- **Palette**: Timing Slip (Nov 2026) — ink `#202322` on paper `#fafaf8`, graphite `#555555` for secondary text. Four role colours, each meaning one thing only: Maillot Red `#b3302a` = the Lab Score and course ratings, Col Blue `#2d5f8b` = editorial/rider opinion, Sprint Green `#2e7a4f` = the training offer, Jersey Gold `#d99a1e` = Tier 1 fill (ink text on it). Oxblood `#8b1a1a` = errors only. Legacy token names (`signal-red`, `orange`, `dark-navy`) resolve to ink/graphite; trust values, not token names. Flat by default; depth (radius, raised, well) only via the `--rl-radius-*` / `--rl-shadow-*` / `--rl-gradient-*` tokens on the score well, rating pips, tier pills, the logo tile and the offer. See `.claude/skills/brand-and-trust/SKILL.md`.
- **Fonts**: JetBrains Mono (data; numbers 800, units 400, tracked-caps labels), Source Serif 4 (editorial). Sometype Mono was replaced Nov 2026; the OG and TrainingPeaks listing image scripts still render with it. Unbounded was removed Jul 2026 (never deployed, preloads 404'd) — don't reintroduce.
- **Brand tokens**: `wordpress/brand_tokens.py` reads from `road-labs-brand` repo

## Architecture
```
road-race-automation/
├── race-data/           ← 422 event JSON profiles (source of truth; 421 public — catalog-flagged ones are redirect stubs)
├── research-dumps/      ← Raw research per event
├── scripts/             ← Generators, validators, scoring, batch tools
├── wordpress/           ← HTML generators, brand tokens, mu-plugins
├── web/                 ← Client-side output (race-index.json, search UI, robots.txt)
├── data/                ← Stripe products, indexes
├── config/              ← dimensions.json, schema.json, seed_events.json
├── tests/               ← pytest suite
├── docs/                ← Scoring system docs, deploy runbook
├── prompts/             ← Claude prompt templates for research/scoring
├── seo/                 ← SEO tooling
├── (Workers live in gravel-race-automation/workers; they are shared across brands)
└── reports/             ← Generated reports
```

## Scoring System
- **14 dimensions** (1-5 scale each): distance, climbing, descent_technicality, road_surface, climate_risk, altitude, logistics, prestige, organization, scenic_experience, community_culture, field_depth, value, expenses
- **Bonus**: cultural_impact (0-5, additive — not included in denominator)
- **Formula**: `overall_score = round((sum_of_14 + cultural_impact) / 70 * 100)`
- **Tiers**: T1 (>=80), T2 (>=60), T3 (>=45), T4 (<45)
- **Prestige override**: p5 + score>=75 → T1, p5 + score<75 → T2 cap, p4 = 1-tier promotion (not into T1)
- **Config source of truth**: `config/dimensions.json`

### Rating Key
```python
# CORRECT — Roadie Labs uses fondo_rating
d['race']['fondo_rating']

# WRONG — this is the Gravel God key, do NOT use
d['race']['gravel_god_rating']
```

### Disciplines
`gran_fondo`, `sportive`, `century`, `multi_stage`, `hillclimb`

### Key Differences from Gravel God
1. Rating key is `fondo_rating`, NOT `gravel_god_rating`
2. Dimension names differ: `distance` (not `length`), `climbing` (not `elevation`), `road_surface` (new), `adventure` (dropped)
3. Dual units: `distance_km` + `distance_mi`, `elevation_m` + `elevation_ft`
4. New `climb_profile` section with per-climb gradient data (many profiles have `_needs_enrichment: true` placeholder)
5. `route_options` array for events with short/medium/long courses

## Handover Skills (load by task)

| Task | Read first |
|------|-----------|
| Deploying / SiteGround / WordPress ops | `.claude/skills/deploy-and-siteground/SKILL.md` |
| Race profiles, scraping, page regen | `.claude/skills/schema-and-data/SKILL.md` |
| Styling, copy, trust-bearing claims | `.claude/skills/brand-and-trust/SKILL.md` |

## Critical Rules
1. **`_safe(0)` must check `is None`** — Python falsiness. `not 0` is True. Check `val is None or val == ""`, not `not val`.
2. **Never use innerHTML with data-derived values** — XSS. Use textContent/createElement.
3. **`json.dumps` inside `<script>` = injection** — `</script>` in data breaks HTML. Use `_safe_json_for_script()`.
4. **Deep copy cached data** — `copy.deepcopy()` on any data returned to callers.
5. **Regenerate output after editing generators** — `generate_*.py` edits don't auto-update output files.
6. **Config is source of truth** — scoring dimensions live in `config/dimensions.json`, never hardcoded.
7. **Scores come from `_parse_score()`** — `int("3.5")` crashes. Always normalize.
8. **Every score needs a citation** — no fabricated claims. Run `scripts/audit_fabricated_claims.py` after batches.
9. **SVG attrs can't resolve `var()`/`color-mix()`** — use CSS classes or the `COLORS` dict from `brand_tokens.py`.
10. **Brand tokens source of truth**: `wordpress/brand_tokens.py`. Never hardcode hex values in generators.
11. **`backdrop-filter` needs `@supports` fallback + `prefers-reduced-motion`** — Firefox/Linux lacks support.

## Running Tests
```bash
python3 -m pytest tests/ -v
```

## Common Commands
```bash
# Recalculate all tiers (dry-run first)
python3 scripts/recalculate_tiers.py --dry-run
python3 scripts/recalculate_tiers.py

# Generate search index
python3 scripts/generate_index.py

# Validate profiles
python3 scripts/validate_profile.py
python3 scripts/audit_fabricated_claims.py

# Preflight quality check
python3 scripts/preflight_quality.py

# Validate citations
python3 scripts/validate_citations.py

# Generate sitemap
python3 scripts/generate_sitemap.py

# Generate race pages
python3 wordpress/generate_neo_brutalist.py

# Generate homepage
python3 wordpress/generate_homepage.py
```

## Key Scripts
| Script | Purpose |
|--------|---------|
| `scripts/recalculate_tiers.py` | Recompute overall_score and tier for all profiles |
| `scripts/generate_index.py` | Build `web/race-index.json` from race-data/ |
| `scripts/validate_profile.py` | Schema validation for race JSON profiles |
| `scripts/audit_fabricated_claims.py` | Check for unsourced claims in profiles |
| `scripts/fact_check_profiles.py` | Cross-reference profile data against sources |
| `scripts/migrate_from_gravel.py` | Sprint 41 migration tool (gravel_god_rating → fondo_rating) |
| `scripts/race_demand_analyzer.py` | Compute demand vectors for training integration |
| `scripts/youtube_enrich.py` | YouTube video enrichment for race profiles |
| `scripts/youtube_extract_intel.py` | Extract rider intel from video transcripts |
| `scripts/preflight.py` | Full pre-deploy checklist runner |
| `wordpress/brand_tokens.py` | CSS custom properties, colors, font-face declarations |
| `wordpress/generate_neo_brutalist.py` | Race page HTML generator |

## Enrichment State
- Many migrated profiles have `climb_profile._needs_enrichment: true` — these are placeholders awaiting gradient data
- YouTube enrichment and rider intel from gravel-race-automation may need re-validation for road context

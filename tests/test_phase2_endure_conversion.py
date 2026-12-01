"""Phase 2B regression tests: Endure-primary conversion, gating, prefill, and GA4 attribution."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wordpress"))
sys.path.insert(0, str(ROOT / "scripts"))

import cookie_consent  # noqa: E402
import endure_offer  # noqa: E402
import generate_calendar as cal  # noqa: E402
import generate_homepage as hp  # noqa: E402
import generate_neo_brutalist as nb  # noqa: E402
import generate_prep_kit as pk  # noqa: E402
import generate_questionnaire as qgen  # noqa: E402
import generate_sitemap as sm  # noqa: E402
import generate_state_hubs as sh  # noqa: E402
import generate_tier_hubs as th  # noqa: E402
import generate_training_plan_pages as tpp  # noqa: E402
import shared_footer  # noqa: E402

TODAY = date(2026, 11, 30)


def _load_raw_race(slug: str) -> dict:
    return json.loads((ROOT / "race-data" / f"{slug}.json").read_text(encoding="utf-8"))["race"]


# ── 1. Dynamic Endure Eligibility & Primary Rollout ───────────


def test_dynamic_endure_plan_url_works_beyond_old_15_slugs():
    """Upcoming active road races beyond the old 15-slug allowlist qualify dynamically."""
    alpe = _load_raw_race("alpe-dhuzes")
    url = endure_offer.endure_plan_url(alpe, TODAY)
    assert url is not None
    parsed = urlparse(url)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ("https", "endurelabs.app", "/sign-up")
    qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert qs["race"] == "alpe-dhuzes"
    assert qs["race_date"] == "2027-06-03"
    assert qs["distance_mi"] == "51"
    assert qs["elevation_ft"] == "21089"
    assert qs["discipline"] == "road"
    assert qs["utm_source"] == "roadie-labs"
    assert qs["utm_medium"] == "race-page"
    assert qs["utm_campaign"] == "endure_plan"

    # Flat upcoming road races without elevation_ft still qualify with distance + future date
    miami = _load_raw_race("gfny-miami")
    miami_url = endure_offer.endure_plan_url(miami, TODAY)
    assert miami_url is not None
    miami_qs = {k: v[0] for k, v in parse_qs(urlparse(miami_url).query).items()}
    assert miami_qs["race"] == "gfny-miami"
    assert miami_qs["discipline"] == "road"
    assert "elevation_ft" not in miami_qs

    # Count across full catalog is well beyond old 15-slug cap
    eligible_count = sum(
        1 for p in (ROOT / "race-data").glob("*.json")
        if endure_offer.endure_plan_url(json.loads(p.read_text(encoding="utf-8"))["race"], TODAY)
    )
    assert eligible_count > 50


def test_dynamic_endure_plan_url_rejects_defunct_cancelled_source_blocked_past_and_mtb():
    base = _load_raw_race("alpe-dhuzes")

    # Defunct
    defunct = {**base, "eligibility": {"status": "defunct"}}
    assert endure_offer.endure_plan_url(defunct, TODAY) is None
    assert endure_offer.endure_plan_url(_load_raw_race("aids-lifecycle"), TODAY) is None

    # Cancelled
    cancelled = {**base, "eligibility": {"status": "cancelled"}}
    assert endure_offer.endure_plan_url(cancelled, TODAY) is None
    assert endure_offer.endure_plan_url(_load_raw_race("ford-ridelondon"), TODAY) is None

    # Source-blocked
    blocked = {**base, "training_plan_clearance": {"status": "source_blocked"}}
    assert endure_offer.endure_plan_url(blocked, TODAY) is None

    # Past date
    past = {**base, "vitals": {**base["vitals"], "date_specific": "2026: June 4"}}
    assert endure_offer.endure_plan_url(past, TODAY) is None

    # MTB / discipline mismatch
    mtb_flag = {**base, "catalog_flags": {"discipline_mismatch": "mtb"}}
    assert endure_offer.endure_plan_url(mtb_flag, TODAY) is None
    mtb_disc = {**base, "discipline": "mtb"}
    assert endure_offer.endure_plan_url(mtb_disc, TODAY) is None
    assert endure_offer.endure_plan_url(_load_raw_race("rift-valley-odyssey"), TODAY) is None


def test_eligible_race_page_promotes_endure_primary_and_sticky_bar():
    rd = nb.normalize_race_data({"race": _load_raw_race("alpe-dhuzes")})
    html = nb.generate_page(rd)

    # Offer block promotes Endure as single primary self-serve CTA (no /questionnaire/ cannibalization)
    offer_start = html.index('data-measure-section="custom-plan"')
    offer_end = html.index("</section>", offer_start)
    offer_block = html[offer_start:offer_end]
    assert 'data-cta="endure_plan"' in offer_block
    assert 'data-ga="endure_plan_click"' in offer_block
    assert 'data-ga-surface="race-page"' in offer_block
    assert 'data-ga-race="alpe-dhuzes"' in offer_block
    assert "https://endurelabs.app/sign-up?" in offer_block
    assert "utm_source=roadie-labs" in offer_block
    assert "utm_medium=race-page" in offer_block
    assert "utm_campaign=endure_plan" in offer_block
    assert "/questionnaire/" not in offer_block

    # 2-rung ladder: Endure primary + 1:1 Coaching escalation
    assert 'data-measure-section="coaching"' in html
    assert "GET ME IN YOUR CORNER" in html

    # Sticky bottom CTA bar points to Endure with sticky-bar attribution
    assert 'id="rl-sticky-cta"' in html
    assert 'id="rl-sticky-cta-link"' in html
    assert 'data-ga-surface="sticky-bar"' in html
    assert 'data-ga-race="alpe-dhuzes"' in html
    assert "utm_medium=sticky-bar" in html


def test_prep_kit_and_hubs_carry_endure_cta_bands():
    # Prep kit: eligible race gets tailored Endure handoff with utm_medium=prep-kit
    alpe_rd = nb.normalize_race_data({"race": _load_raw_race("alpe-dhuzes")})
    pk_eligible = pk.build_pk_footer_cta(alpe_rd)
    assert "https://endurelabs.app/sign-up?" in pk_eligible
    assert "race=alpe-dhuzes" in pk_eligible
    assert "utm_medium=prep-kit" in pk_eligible
    assert "utm_campaign=endure_plan" in pk_eligible
    assert 'data-cta="endure_plan"' in pk_eligible
    assert 'data-ga="endure_plan_click"' in pk_eligible
    assert 'data-ga-surface="prep-kit"' in pk_eligible
    assert 'data-ga-race="alpe-dhuzes"' in pk_eligible

    # Prep kit: undated race falls back to generic Endure sign-up with utm_medium=prep-kit
    undated = {**alpe_rd, "vitals": {**alpe_rd["vitals"], "date_specific": "2027: TBD"}}
    pk_fallback = pk.build_pk_footer_cta(undated)
    assert "https://endurelabs.app/sign-up?" in pk_fallback
    assert "utm_medium=prep-kit" in pk_fallback
    assert 'data-ga-surface="prep-kit"' in pk_fallback
    assert 'data-ga-race="alpe-dhuzes"' in pk_fallback
    pk_fallback_href = re.search(r'href="(https://endurelabs\.app/sign-up[^"]*)"', pk_fallback)
    assert pk_fallback_href and "race=" not in pk_fallback_href.group(1)

    # Tier hub: utm_medium=tier-hub
    sample_races = [
        {"slug": "alpe-dhuzes", "name": "Alpe d'HuZes", "tier": 1, "overall_score": 88,
         "location": "Alpe d'Huez, France", "region": "Europe", "month": "June"},
    ]
    tier_html = th.build_hub_page(1, sample_races, sample_races)
    assert "https://endurelabs.app/sign-up?" in tier_html
    assert "utm_medium=tier-hub" in tier_html
    assert 'data-ga="endure_plan_click"' in tier_html
    assert 'data-ga-surface="tier-hub"' in tier_html

    # State hub: utm_medium=state-hub
    state_races = [
        {"slug": f"co-{i}", "name": f"Colorado Ride {i}", "tier": 2, "overall_score": 75,
         "location": "Boulder, Colorado", "region": "West", "month": "July", "discipline": "road"}
        for i in range(3)
    ]
    state_html = sh.build_state_page("Colorado", state_races, 421)
    assert "https://endurelabs.app/sign-up?" in state_html
    assert "utm_medium=state-hub" in state_html
    assert 'data-ga="endure_plan_click"' in state_html
    assert 'data-ga-surface="state-hub"' in state_html

    # Calendar: utm_medium=calendar
    cal_races = [{
        "slug": "alpe-dhuzes", "name": "Alpe d'HuZes", "tier": 1, "overall_score": 88,
        "location": "Alpe d'Huez, France", "region": "Europe",
        "start_date": "2027-06-03", "end_date": "2027-06-03",
    }]
    cal_html = cal.build_calendar_page(cal_races, year=2027)
    assert "https://endurelabs.app/sign-up?" in cal_html
    assert "utm_medium=calendar" in cal_html
    assert 'data-ga="endure_plan_click"' in cal_html
    assert 'data-ga-surface="calendar"' in cal_html

    # Site footer: utm_medium=site-footer + utm_campaign=endure_plan + endure_plan_click
    footer_html = shared_footer.get_mega_footer_html()
    assert "utm_source=roadie-labs" in footer_html
    assert "utm_medium=site-footer" in footer_html
    assert "utm_campaign=endure_plan" in footer_html
    assert "discipline=road" in footer_html
    assert 'data-ga="endure_plan_click"' in footer_html
    assert 'data-ga-surface="site-footer"' in footer_html
    assert "endure_trial_click" not in footer_html


# ── 2. Gate Defunct / Cancelled / MTB Out of /training-plan/ & Sitemap ──


@pytest.mark.parametrize("slug", ["aids-lifecycle", "ford-ridelondon", "rift-valley-odyssey"])
def test_training_plan_page_suppresses_commerce_on_gated_races(slug: str):
    rd = _load_raw_race(slug)
    rd.setdefault("slug", slug)
    pack = tpp.load_pack(slug) or {"demands": {"climbing": 8, "durability": 7}}
    html = tpp.generate_page(rd, pack)

    assert 'class="rl-tpp-status-notice"' in html
    assert 'content="noindex, follow"' in html
    assert "/questionnaire/" not in html
    assert 'data-cta="tpp_hero_build"' not in html
    assert 'data-cta="tpp_footer_build"' not in html
    assert 'data-cta="tpp_preview_build"' not in html
    assert 'data-cta="tpp_race_sku"' not in html
    assert 'data-cta="tpp_static_sku"' not in html
    assert "$49.99" not in html


def test_sitemap_excludes_defunct_cancelled_and_catalog_flagged_slugs(tmp_path: Path):
    data_dir = tmp_path / "race-data"
    data_dir.mkdir()
    (data_dir / "active-road.json").write_text(json.dumps({"race": {
        "slug": "active-road", "name": "Active Road", "eligibility": {"status": "active"},
    }}), encoding="utf-8")
    (data_dir / "dead-race.json").write_text(json.dumps({"race": {
        "slug": "dead-race", "name": "Dead Race", "eligibility": {"status": "defunct"},
    }}), encoding="utf-8")
    (data_dir / "cancelled-race.json").write_text(json.dumps({"race": {
        "slug": "cancelled-race", "name": "Cancelled Race", "eligibility": {"status": "cancelled"},
    }}), encoding="utf-8")
    (data_dir / "rift-valley-odyssey.json").write_text(json.dumps({"race": {
        "slug": "rift-valley-odyssey", "name": "RVO",
        "catalog_flags": {"discipline_mismatch": "mtb"},
    }}), encoding="utf-8")

    plan_dir = tmp_path / "wordpress" / "output" / "training-plan"
    prep_dir = tmp_path / "wordpress" / "output" / "prep-kit"
    plan_dir.mkdir(parents=True)
    prep_dir.mkdir(parents=True)
    for slug in ("active-road", "dead-race", "cancelled-race", "rift-valley-odyssey"):
        (plan_dir / f"{slug}.html").write_text("<html></html>", encoding="utf-8")
        (prep_dir / f"{slug}.html").write_text("<html></html>", encoding="utf-8")

    race_index = [
        {"slug": "active-road", "tier": 1},
        {"slug": "dead-race", "tier": 3},
        {"slug": "cancelled-race", "tier": 2},
        {"slug": "rift-valley-odyssey", "tier": 4},
    ]
    out = tmp_path / "web" / "sitemap.xml"
    sm.generate_sitemap(race_index, out, project_root=tmp_path)
    root = ElementTree.fromstring(out.read_text(encoding="utf-8"))
    locs = {node.text for node in root.iter() if node.tag.endswith("loc")}

    assert "https://roadielabs.com/race/active-road/" in locs
    assert "https://roadielabs.com/race/active-road/training-plan/" in locs
    assert "https://roadielabs.com/race/active-road/prep-kit/" in locs
    for excluded in ("dead-race", "cancelled-race", "rift-valley-odyssey"):
        assert f"https://roadielabs.com/race/{excluded}/" not in locs
        assert f"https://roadielabs.com/race/{excluded}/training-plan/" not in locs
        assert f"https://roadielabs.com/race/{excluded}/prep-kit/" not in locs

    # Committed web/sitemap.xml also excludes real defunct/cancelled/MTB slugs
    committed = (ROOT / "web" / "sitemap.xml").read_text(encoding="utf-8")
    for slug in ("rift-valley-odyssey", "aids-lifecycle", "ford-ridelondon"):
        assert f"/race/{slug}/" not in committed


# ── 3. Legacy /questionnaire/ Prefill, Metric Units & Dead UA Removal ──


def test_training_plans_form_js_prefills_date_distance_params_and_drops_ua_beacon():
    js = (ROOT / "web" / "training-plans-form.js").read_text(encoding="utf-8")
    assert "google-analytics.com/collect" not in js
    assert "/race-dates.json" in js
    assert 'input[name="race_0_date"]' in js
    assert 'select[name="race_0_distance"]' in js
    assert "urlParams.get('hours')" in js
    assert "urlParams.get('level')" in js
    assert "updatePriceDisplay();" in js


def test_questionnaire_supports_metric_units_and_international_categories():
    html = qgen.generate_questionnaire_page()
    assert 'name="unitSystem"' in html
    assert 'value="metric"' in html
    assert 'name="weightKg"' in html
    assert 'name="heightCm"' in html
    assert "Metric (kg / cm)" in html
    assert "Imperial (lbs / ft-in)" in html
    assert "Gran Fondo / Sportive / Unlicensed" in html
    assert "Current USA Cycling Road Category" not in html


# ── 4. GA4 Conversion Instrumentation (Race Pages + Global [data-ga]) ──


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_race_page_ga4_handler_maps_data_cta_and_sections_accurately():
    inline_js = nb.build_inline_js()
    m = re.search(r"// CTA click tracking — GA4\n(\(function\(\) \{.*?\}\)\(\);)", inline_js, re.S)
    assert m, "GA4 CTA click handler not found in build_inline_js()"
    handler = m.group(1)

    node_script = f"""
    var events = [];
    global.gtag = function(cmd, name, params) {{ events.push({{cmd: cmd, name: name, params: params}}); }};
    function makeLink(cta, text, href, sectionAttrs) {{
      var listeners = {{}};
      return {{
        textContent: text,
        classList: {{ contains: function() {{ return false; }} }},
        getAttribute: function(k) {{
          if (k === 'data-cta') return cta;
          if (k === 'href') return href;
          return null;
        }},
        closest: function(sel) {{
          if (!sectionAttrs) return null;
          return {{
            id: sectionAttrs.id || '',
            className: sectionAttrs.className || '',
            getAttribute: function(k) {{ return sectionAttrs[k] || null; }}
          }};
        }},
        addEventListener: function(ev, fn) {{ listeners[ev] = fn; }},
        click: function() {{ listeners.click.call(this); }}
      }};
    }}
    var endureLink = makeLink('endure_plan', 'TRAIN FOR THIS RACE IN ENDURE ->', 'https://endurelabs.app/sign-up?race=alpe-dhuzes',
      {{'data-measure-section': 'custom-plan', className: 'rl-approved-section rl-offer'}});
    var coachingLink = makeLink('coaching', 'GET ME IN YOUR CORNER ->', 'https://roadielabs.com/coaching/apply/',
      {{'data-measure-section': 'coaching', className: 'rl-coaching-note'}});
    var stickyLink = makeLink('endure_plan', 'TRAIN FOR THIS RACE IN ENDURE', 'https://endurelabs.app/sign-up?race=alpe-dhuzes&utm_medium=sticky-bar',
      {{id: 'rl-sticky-cta', className: 'rl-sticky-cta'}});
    global.document = {{
      querySelector: function(sel) {{
        if (sel === '.rl-neo-brutalist-page') {{
          return {{ getAttribute: function(k) {{ return k === 'data-race-slug' ? 'alpe-dhuzes' : 'spine-v2-approved'; }} }};
        }}
        return null;
      }},
      querySelectorAll: function() {{ return [endureLink, coachingLink, stickyLink]; }}
    }};
    {handler}
    endureLink.click();
    coachingLink.click();
    stickyLink.click();
    process.stdout.write(JSON.stringify(events));
    """
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    events = json.loads(proc.stdout)

    # First click: endure_plan -> endure_plan_click + cta_click(cta_type='endure_plan', cta_section='custom-plan')
    assert events[0]["name"] == "endure_plan_click"
    assert events[0]["params"]["brand"] == "roadie-labs"
    assert events[0]["params"]["surface"] == "race-page"
    assert events[0]["params"]["race_slug"] == "alpe-dhuzes"
    assert events[0]["params"]["discipline"] == "road"
    assert events[0]["params"]["cta_section"] == "custom-plan"
    assert events[1]["name"] == "cta_click"
    assert events[1]["params"]["cta_type"] == "endure_plan"
    assert events[1]["params"]["cta_section"] == "custom-plan"

    # Second click: coaching -> coaching_cta_click + cta_click(cta_type='coaching', cta_section='coaching')
    assert events[2]["name"] == "coaching_cta_click"
    assert events[2]["params"]["cta_section"] == "coaching"
    assert events[3]["name"] == "cta_click"
    assert events[3]["params"]["cta_type"] == "coaching"
    assert events[3]["params"]["cta_section"] == "coaching"

    # Third click: sticky bar -> endure_plan_click + cta_click(cta_section='rl-sticky-cta')
    assert events[4]["name"] == "endure_plan_click"
    assert events[4]["params"]["brand"] == "roadie-labs"
    assert events[4]["params"]["surface"] == "sticky-bar"
    assert events[4]["params"]["race_slug"] == "alpe-dhuzes"
    assert events[4]["params"]["discipline"] == "road"
    assert events[4]["params"]["cta_section"] == "rl-sticky-cta"
    assert events[5]["params"]["cta_type"] == "endure_plan"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_race_page_and_cookie_consent_do_not_double_fire_endure_plan_click():
    inline_js = nb.build_inline_js()
    m = re.search(r"// CTA click tracking — GA4\n(\(function\(\) \{.*?\}\)\(\);)", inline_js, re.S)
    assert m, "GA4 CTA click handler not found in build_inline_js()"
    inline_handler = m.group(1)

    banner_html = cookie_consent.get_consent_banner_html()
    m_banner = re.search(r"<script>(.*?)</script>", banner_html, re.S)
    assert m_banner, "Script block not found in cookie_consent.get_consent_banner_html()"
    banner_js = m_banner.group(1)

    node_script = f"""
    var events = [];
    var docClick = null;
    global.window = {{ rlConsentRequiresOptIn: false, addEventListener: function(){{}}, removeEventListener: function(){{}} }};
    global.gtag = function(cmd, name, params) {{ events.push({{cmd: cmd, name: name, params: params}}); }};
    function makeEl(attrs, text, sectionAttrs) {{
      var listeners = {{}};
      return {{
        textContent: text || '',
        classList: {{ contains: function() {{ return false; }} }},
        getAttribute: function(k) {{ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; }},
        closest: function(sel) {{
          if (sel === '[data-ga]') return attrs['data-ga'] ? this : null;
          if (!sectionAttrs) return null;
          return {{
            id: sectionAttrs.id || '',
            className: sectionAttrs.className || '',
            getAttribute: function(k) {{ return sectionAttrs[k] || null; }}
          }};
        }},
        addEventListener: function(ev, fn) {{ listeners[ev] = fn; }},
        triggerClick: function() {{
          var evt = {{ target: this }};
          if (listeners.click) listeners.click.call(this, evt);
          if (docClick) docClick(evt);
        }}
      }};
    }}
    var raceEndureEl = makeEl({{
      'data-cta': 'endure_plan',
      'data-ga': 'endure_plan_click',
      'data-ga-surface': 'race-page',
      'data-ga-race': 'alpe-dhuzes',
      'data-ga-label': 'race_page_alpe-dhuzes',
      'href': 'https://endurelabs.app/sign-up?race=alpe-dhuzes&utm_medium=race-page'
    }}, 'TRAIN FOR THIS RACE IN ENDURE ->', {{'data-measure-section': 'custom-plan', className: 'rl-approved-section rl-offer'}});
    var stickyEndureEl = makeEl({{
      'data-cta': 'endure_plan',
      'data-ga': 'endure_plan_click',
      'data-ga-surface': 'sticky-bar',
      'data-ga-race': 'alpe-dhuzes',
      'data-ga-label': 'sticky_bar_alpe-dhuzes',
      'href': 'https://endurelabs.app/sign-up?race=alpe-dhuzes&utm_medium=sticky-bar'
    }}, 'TRAIN FOR THIS RACE IN ENDURE', {{id: 'rl-sticky-cta', className: 'rl-sticky-cta'}});
    var footerEndureEl = makeEl({{
      'data-ga': 'endure_plan_click',
      'data-ga-surface': 'site-footer',
      'data-ga-race': '',
      'data-ga-label': 'site_footer',
      'href': 'https://endurelabs.app/sign-up?discipline=road&utm_source=roadie-labs&utm_medium=site-footer&utm_campaign=endure_plan'
    }}, 'Try Endure for 14 days', null);
    global.document = {{
      cookie: '',
      getElementById: function() {{ return null; }},
      querySelector: function(sel) {{
        if (sel === '.rl-neo-brutalist-page' || sel === '[data-race-slug]') {{
          return {{ getAttribute: function(k) {{ return k === 'data-race-slug' ? 'alpe-dhuzes' : 'spine-v2-approved'; }} }};
        }}
        return null;
      }},
      querySelectorAll: function() {{ return [raceEndureEl, stickyEndureEl]; }},
      addEventListener: function(ev, fn) {{ if (ev === 'click') docClick = fn; }}
    }};
    {inline_handler}
    {banner_js}
    raceEndureEl.triggerClick();
    stickyEndureEl.triggerClick();
    footerEndureEl.triggerClick();
    process.stdout.write(JSON.stringify(events));
    """
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    events = json.loads(proc.stdout)
    endure_events = [e for e in events if e["name"] == "endure_plan_click"]
    assert len(endure_events) == 3, f"Expected 3 endure_plan_click events (no double-fire), got {events}"
    assert endure_events[0]["params"]["brand"] == "roadie-labs"
    assert endure_events[0]["params"]["surface"] == "race-page"
    assert endure_events[0]["params"]["race_slug"] == "alpe-dhuzes"
    assert endure_events[0]["params"]["discipline"] == "road"
    assert endure_events[1]["params"]["surface"] == "sticky-bar"
    assert endure_events[1]["params"]["race_slug"] == "alpe-dhuzes"
    assert endure_events[2]["params"]["brand"] == "roadie-labs"
    assert endure_events[2]["params"]["surface"] == "site-footer"
    assert endure_events[2]["params"]["race_slug"] == ""
    assert endure_events[2]["params"]["discipline"] == "road"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_cookie_consent_attaches_global_data_ga_delegated_listener():
    banner_html = cookie_consent.get_consent_banner_html()
    m = re.search(r"<script>(.*?)</script>", banner_html, re.S)
    assert m, "Script block not found in cookie_consent.get_consent_banner_html()"
    js = m.group(1)

    node_script = f"""
    var events = [];
    var docClick = null;
    global.window = {{ rlConsentRequiresOptIn: false, addEventListener: function(){{}}, removeEventListener: function(){{}} }};
    global.gtag = function(cmd, name, params) {{ events.push({{cmd: cmd, name: name, params: params}}); }};
    global.document = {{
      cookie: '',
      getElementById: function() {{ return null; }},
      addEventListener: function(ev, fn) {{ if (ev === 'click') docClick = fn; }}
    }};
    {js}
    function clickTarget(attrs) {{
      docClick({{ target: {{ closest: function(sel) {{
        if (sel !== '[data-ga]') return null;
        return {{ getAttribute: function(k) {{ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; }} }};
      }} }} }});
    }}
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'site-footer', 'data-ga-race': '', 'data-ga-label': 'site_footer', 'href': 'https://endurelabs.app/sign-up?utm_medium=site-footer' }});
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'prep-kit', 'data-ga-race': 'alpe-dhuzes', 'data-ga-label': 'prep_kit_alpe-dhuzes', 'href': 'https://endurelabs.app/sign-up?race=alpe-dhuzes&utm_medium=prep-kit' }});
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'prep-kit', 'data-ga-race': 'gfny-miami', 'data-ga-label': 'prep_kit_gfny-miami', 'href': 'https://endurelabs.app/sign-up?discipline=road&utm_medium=prep-kit' }});
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'tier-hub', 'data-ga-race': '', 'data-ga-label': 'tier_hub_tier-1', 'href': 'https://endurelabs.app/sign-up?utm_medium=tier-hub' }});
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'state-hub', 'data-ga-race': '', 'data-ga-label': 'state_hub_colorado', 'href': 'https://endurelabs.app/sign-up?utm_medium=state-hub' }});
    clickTarget({{ 'data-ga': 'endure_plan_click', 'data-ga-surface': 'calendar', 'data-ga-race': '', 'data-ga-label': 'calendar_2027', 'href': 'https://endurelabs.app/sign-up?utm_medium=calendar' }});
    clickTarget({{ 'data-ga': 'subscribe_click', 'data-ga-label': 'mega_footer' }});
    process.stdout.write(JSON.stringify(events));
    """
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    events = json.loads(proc.stdout)
    assert [e["name"] for e in events] == [
        "endure_plan_click",
        "endure_plan_click",
        "endure_plan_click",
        "endure_plan_click",
        "endure_plan_click",
        "endure_plan_click",
        "subscribe_click",
    ]
    expected = [
        ("site-footer", "", "site_footer"),
        ("prep-kit", "alpe-dhuzes", "prep_kit_alpe-dhuzes"),
        ("prep-kit", "gfny-miami", "prep_kit_gfny-miami"),
        ("tier-hub", "", "tier_hub_tier-1"),
        ("state-hub", "", "state_hub_colorado"),
        ("calendar", "", "calendar_2027"),
    ]
    for ev, (surf, slug, label) in zip(events[:6], expected):
        assert ev["params"]["brand"] == "roadie-labs"
        assert ev["params"]["surface"] == surf
        assert ev["params"]["race_slug"] == slug
        assert ev["params"]["discipline"] == "road"
        assert ev["params"]["event_label"] == label
    assert events[6]["params"]["event_label"] == "mega_footer"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_homepage_ga4_handler_emits_full_endure_plan_click_payload():
    homepage_js = hp.build_homepage_js()
    m = re.search(r"// GA4 event tracking\n(.*?)// Scroll progress", homepage_js, re.S)
    assert m, "GA4 event tracking block not found in build_homepage_js()"
    ga_js = m.group(1)

    node_script = f"""
    var events = [];
    global.window = {{}};
    global.gtag = function(cmd, name, params) {{ events.push({{cmd: cmd, name: name, params: params}}); }};
    function makeEl(attrs) {{
      var listeners = {{}};
      return {{
        getAttribute: function(k) {{ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; }},
        addEventListener: function(ev, fn) {{ listeners[ev] = fn; }},
        click: function() {{ if (listeners.click) listeners.click.call(this); }}
      }};
    }}
    var footerEndure = makeEl({{
      'data-ga': 'endure_plan_click',
      'data-ga-surface': 'site-footer',
      'data-ga-race': '',
      'data-ga-label': 'site_footer',
      'href': {json.dumps(endure_offer.SIGNUP_URL)}
    }});
    var subscribeBtn = makeEl({{ 'data-ga': 'subscribe_click', 'data-ga-label': 'mega_footer' }});
    global.document = {{
      querySelectorAll: function(sel) {{ return sel === '[data-ga]' ? [footerEndure, subscribeBtn] : []; }}
    }};
    {ga_js}
    footerEndure.click();
    subscribeBtn.click();
    process.stdout.write(JSON.stringify({{delegated: global.window.__rlGaDelegated, events: events}}));
    """
    proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["delegated"] is True
    events = payload["events"]
    assert [e["name"] for e in events] == ["endure_plan_click", "subscribe_click"]
    assert events[0]["params"] == {
        "event_label": "site_footer",
        "link_url": endure_offer.SIGNUP_URL,
        "brand": "roadie-labs",
        "surface": "site-footer",
        "race_slug": "",
        "discipline": "road",
    }
    assert events[1]["params"] == {"event_label": "mega_footer"}

"""Tests for wordpress/generate_neo_brutalist.py — race page generator."""

import json
import logging
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

# Ensure wordpress/ is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "wordpress"))

import generate_neo_brutalist as neo

# Build date before the fixture's 2026-06-15 edition, so SportsEvent tests
# exercise an upcoming edition (RL-14 drops past ones).
BEFORE_EDITION = date(2026, 1, 1)

from generate_neo_brutalist import (
    ALL_DIMS,
    COURSE_DIMS,
    DIM_LABELS,
    FAQ_PRIORITY,
    FAQ_TEMPLATES,
    MONTH_NUMBERS,
    OPINION_DIMS,
    RACER_RATING_THRESHOLD,
    _build_race_name_map,
    _editorialize_rating_explanation,
    _rating_bumper,
    _safe_json_for_script,
    build_citations_section,
    build_accordion_html,
    build_course_overview,
    build_course_route,
    build_email_capture,
    build_footer,
    build_hero,
    build_history,
    build_logistics_section,
    build_nav_header,
    build_news_section,
    build_pullquote,
    build_racer_reviews,
    build_radar_charts,
    build_ratings,
    build_similar_races,
    build_sports_event_jsonld,
    parse_event_dates,
    build_faq_jsonld,
    GOAL_CARD_STATE_JS,
    build_goal_card,
    build_sticky_cta,
    build_toc,
    build_training,
    build_verdict,
    build_visible_faq,
    build_webpage_jsonld,
    esc,
    generate_page,
    linkify_alternatives,
    normalize_race_data,
    score_bar_color,
    write_shared_assets,
)


# ── Fixtures ──────────────────────────────────────────────────

@pytest.fixture
def sample_race_data():
    """Minimal but complete race data for testing."""
    return {
        "race": {
            "name": "Test Gravel 100",
            "slug": "test-gravel-100",
            "display_name": "Test Gravel 100",
            "tagline": "A test gravel race for unit testing purposes.",
            "vitals": {
                "distance_mi": 100,
                "elevation_ft": 5000,
                "location": "Emporia, Kansas",
                "location_badge": "EMPORIA, KS",
                "date": "June annually",
                "date_specific": "2026: June 15",
                "terrain_types": ["Gravel roads", "Dirt paths"],
                "field_size": "~500 riders",
                "start_time": "6:00 AM",
                "registration": "Online. Cost: $150-250",
                "aid_stations": "3 aid stations",
                "cutoff_time": "12 hours",
            },
            "climate": {
                "primary": "Hot and humid",
                "description": "Summer heat in Kansas.",
                "challenges": ["Heat", "Humidity"],
            },
            "terrain": {
                "primary": "Mixed gravel",
                "surface": "Limestone and dirt",
                "technical_rating": 3,
                "features": ["Rolling hills"],
            },
            "fondo_rating": {
                "overall_score": 72,
                "tier": 2,
                "tier_label": "TIER 2",
                "logistics": 3, "length": 4, "technicality": 3,
                "elevation": 3, "climate": 3, "altitude": 1, "adventure": 3,
                "prestige": 3, "race_quality": 4, "experience": 4,
                "community": 3, "field_depth": 3, "value": 4, "expenses": 3,
                "discipline": "gravel",
            },
            "biased_opinion": {
                "verdict": "Solid Mid-Tier Gravel",
                "summary": "A well-organized gravel race with good community vibes.",
                "strengths": ["Good organization", "Scenic course"],
                "weaknesses": ["Limited field depth", "Remote location"],
                "bottom_line": "Worth it for Kansas gravel lovers.",
            },
            "biased_opinion_ratings": {
                dim: {"score": 3, "explanation": f"Test explanation for {dim}."}
                for dim in ALL_DIMS
            },
            "final_verdict": {
                "score": "72 / 100",
                "one_liner": "A solid Kansas gravel event.",
                "should_you_race": "Yes if you like gravel.",
                "alternatives": "For bigger events: Unbound Gravel, Mid South. For similar: Gravel Worlds.",
            },
            "course_description": {
                "character": "Rolling Kansas gravel through the Flint Hills.",
                "suffering_zones": [
                    {"mile": 30, "label": "The Wall", "desc": "First big climb."},
                    {"mile": 70, "label": "The Grind", "desc": "Heat hits hard."},
                ],
                "signature_challenge": "Heat and wind on exposed roads.",
                "ridewithgps_id": "12345678",
                "ridewithgps_name": "Test Gravel Route",
            },
            "history": {
                "founded": 2018,
                "founder": "Jim Smith",
                "origin_story": "Founded by local cyclists who wanted a proper gravel challenge in the heartland.",
                "notable_moments": ["2020: First year with 500 riders."],
                "reputation": "Growing regional event.",
            },
            "logistics": {
                "airport": "Wichita (ICT) — 90 minutes",
                "lodging_strategy": "Book early in Emporia.",
                "food": "Local restaurants and BBQ.",
                "packet_pickup": "Friday afternoon.",
                "parking": "Free lots near start.",
                "official_site": "https://testgravel100.com",
            },
        }
    }


@pytest.fixture
def normalized_data(sample_race_data):
    """Pre-normalized race data."""
    return normalize_race_data(sample_race_data)


@pytest.fixture
def sample_race_index():
    """Minimal race index for testing."""
    return [
        {"slug": "test-gravel-100", "name": "Test Gravel 100",
         "tier": 2, "overall_score": 72, "region": "Midwest",
         "location": "Emporia, Kansas"},
        {"slug": "unbound-200", "name": "Unbound Gravel 200",
         "tier": 1, "overall_score": 80, "region": "Midwest",
         "location": "Emporia, Kansas"},
        {"slug": "mid-south", "name": "Mid South",
         "tier": 1, "overall_score": 83, "region": "South",
         "location": "Stillwater, Oklahoma"},
        {"slug": "gravel-worlds", "name": "Gravel Worlds",
         "tier": 1, "overall_score": 79, "region": "Midwest",
         "location": "Lincoln, Nebraska"},
    ]


@pytest.fixture
def stub_race_data():
    """Stub profile with minimal/placeholder content."""
    return {
        "race": {
            "name": "Stub Race",
            "slug": "stub-race",
            "display_name": "Stub Race",
            "tagline": "A stub race.",
            "vitals": {
                "distance_mi": 50,
                "elevation_ft": 2000,
                "location": "Stubtown, Michigan",
                "date": "TBD",
                "field_size": "TBD",
                "registration": "Online",
            },
            "fondo_rating": {
                "overall_score": 40,
                "tier": 4,
                "tier_label": "TIER 4",
                "logistics": 2, "length": 2, "technicality": 2,
                "elevation": 2, "climate": 2, "altitude": 1, "adventure": 2,
                "prestige": 2, "race_quality": 2, "experience": 2,
                "community": 2, "field_depth": 2, "value": 2, "expenses": 2,
                "discipline": "gravel",
            },
            "biased_opinion_ratings": {
                dim: {"score": 2, "explanation": f"Stub explanation for {dim}."}
                for dim in ALL_DIMS
            },
            "biased_opinion": {"summary": "", "strengths": [], "weaknesses": []},
            "final_verdict": {},
            "history": {
                "founder": "Michigan organizers",
                "origin_story": "Michigan gravel event.",
            },
            "logistics": {
                "airport": "Check Michigan cycling calendars",
                "lodging_strategy": "Check Stubtown lodging",
                "official_site": "Check Stub Race website",
            },
        }
    }


# ── Constants ─────────────────────────────────────────────────

class TestConstants:
    def test_all_dims_is_14(self):
        assert len(ALL_DIMS) == 14

    def test_dims_split_7_7(self):
        assert len(COURSE_DIMS) == 7
        assert len(OPINION_DIMS) == 7

    def test_dim_labels_complete(self):
        for dim in ALL_DIMS:
            assert dim in DIM_LABELS

    def test_faq_templates_complete(self):
        for dim in ALL_DIMS:
            assert dim in FAQ_TEMPLATES

    def test_month_numbers_complete(self):
        assert len(MONTH_NUMBERS) == 12
        assert MONTH_NUMBERS["january"] == "01"
        assert MONTH_NUMBERS["december"] == "12"


# ── normalize_race_data ───────────────────────────────────────

class TestNormalize:
    def test_basic_fields(self, normalized_data):
        assert normalized_data["name"] == "Test Gravel 100"
        assert normalized_data["slug"] == "test-gravel-100"
        assert normalized_data["overall_score"] == 72
        assert normalized_data["tier"] == 2

    def test_vitals_parsed(self, normalized_data):
        v = normalized_data["vitals"]
        assert v["distance"] == "100 mi"
        assert "5,000" in v["elevation"]
        assert v["location"] == "Emporia, Kansas"

    def test_date_formatted(self, normalized_data):
        assert "June 15, 2026" in normalized_data["vitals"]["date"]

    def test_entry_cost_extracted(self, normalized_data):
        assert normalized_data["vitals"]["entry_cost"] == "$150-250"

    def test_explanations_populated(self, normalized_data):
        for dim in ALL_DIMS:
            assert dim in normalized_data["explanations"]
            assert "score" in normalized_data["explanations"][dim]
            assert "explanation" in normalized_data["explanations"][dim]

    def test_course_profile_total(self, normalized_data):
        expected = sum(normalized_data["rating"].get(d, 0) for d in COURSE_DIMS)
        assert normalized_data["course_profile"] == expected


# ── Hero ──────────────────────────────────────────────────────

class TestHero:
    def test_hero_shows_real_score(self, normalized_data):
        html = build_hero(normalized_data)
        # The real score is rendered immediately; JS never substitutes a false zero.
        assert '<div class="rl-hero-score-number">72</div>' in html
        assert 'data-target=' not in html

    def test_hero_has_tier_label(self, normalized_data):
        html = build_hero(normalized_data)
        assert "TIER 2" in html


class TestRaceSeoAndCalendar:
    def test_seo_title_uses_confirmed_event_year(self, normalized_data):
        normalized_data["vitals"]["date"] = "April 4, 2027"
        normalized_data["vitals"]["date_specific"] = "2027: April 4 (Sunday)"
        assert "Review 2027" in neo.build_seo_title(normalized_data)

    def test_long_meta_tagline_stops_at_complete_clause(self):
        rd = {
            "tagline": (
                "Closed roads, 2,400 meters of climbing, and 111 mountainous "
                "kilometers in Brazil's Serra do Mar."
            ),
            "overall_score": 64,
            "tier": 2,
            "vitals": {"location": "Cunha, São Paulo, Brazil"},
        }
        description = neo.build_seo_description(rd)
        assert description.startswith("Closed roads, 2,400 meters of climbing.")
        assert "111 mountainous." not in description
        assert len(description) <= 160

    def test_single_day_calendar_uses_exclusive_next_day_end(self, normalized_data):
        normalized_data["vitals"]["date_specific"] = "2027: April 4 (Sunday)"
        html = build_course_overview(normalized_data)
        assert "dates=20270404/20270405" in html
        assert "DTSTART;VALUE=DATE:20270404" in html
        assert "DTEND;VALUE=DATE:20270405" in html

    def test_tagline_in_course_overview(self, normalized_data):
        """Tagline moved from hero to course overview section."""
        html = build_course_overview(normalized_data)
        assert "test gravel race" in html.lower()
        assert "rl-overview-tagline" in html

    def test_hero_has_race_name(self, normalized_data):
        html = build_hero(normalized_data)
        assert "Test Gravel 100" in html


# ── JSON-LD ───────────────────────────────────────────────────

class TestJsonLD:
    def test_sports_event_type(self, normalized_data):
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        assert jsonld["@type"] == "SportsEvent"

    def test_sports_event_country_us(self, sample_race_data):
        sample_race_data["race"]["vitals"]["country"] = "USA"
        rd = normalize_race_data(sample_race_data)
        addr = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]["address"]
        assert addr["addressCountry"] == "US"

    def test_sports_event_country_international(self, sample_race_data):
        sample_race_data["race"]["vitals"]["location"] = "Girona, Spain"
        sample_race_data["race"]["vitals"]["country"] = "Spain"
        rd = normalize_race_data(sample_race_data)
        addr = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]["address"]
        assert addr["addressCountry"] == "ES"

    def test_sports_event_country_uses_explicit_dominican_republic(self, sample_race_data):
        sample_race_data["race"]["vitals"]["location"] = "Punta Cana, Dominican Republic"
        sample_race_data["race"]["vitals"]["country"] = "Dominican Republic"
        rd = normalize_race_data(sample_race_data)
        place = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]
        assert place["name"] == "Punta Cana, Dominican Republic"
        assert place["address"] == {"@type": "PostalAddress", "addressCountry": "DO"}

    # RL-15: address fields come from structured profile fields only.

    def test_gran_fondo_utah_venue_not_split_by_commas(self, sample_race_data):
        v = sample_race_data["race"]["vitals"]
        v["location"] = "Payson Memorial Park, 300 S Main St, Payson, UT 84651, USA"
        v["country"] = "USA"
        rd = normalize_race_data(sample_race_data)
        place = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]
        assert place["name"] == "Payson Memorial Park, 300 S Main St, Payson, UT 84651, USA"
        addr = place["address"]
        assert addr == {"@type": "PostalAddress", "addressCountry": "US"}
        assert "addressLocality" not in addr
        assert "addressRegion" not in addr

    def test_structured_locality_and_region_used(self, sample_race_data):
        v = sample_race_data["race"]["vitals"]
        v["location"] = "Payson Memorial Park, 300 S Main St, Payson, UT 84651, USA"
        v["country"] = "USA"
        v["locality"] = "Payson"
        v["region"] = "UT"
        rd = normalize_race_data(sample_race_data)
        addr = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]["address"]
        assert addr["addressLocality"] == "Payson"
        assert addr["addressRegion"] == "UT"
        assert addr["addressCountry"] == "US"

    def test_city_and_state_aliases_used(self, sample_race_data):
        v = sample_race_data["race"]["vitals"]
        v["country"] = "Italy"
        v["city"] = "Feltre"
        v["state"] = "Veneto"
        rd = normalize_race_data(sample_race_data)
        addr = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]["address"]
        assert addr == {"@type": "PostalAddress", "addressLocality": "Feltre",
                        "addressRegion": "Veneto", "addressCountry": "IT"}

    def test_two_part_location_not_split(self, sample_race_data):
        # "Emporia, Kansas" used to become locality=Emporia, region=Kansas.
        rd = normalize_race_data(sample_race_data)
        place = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]
        assert place["name"] == "Emporia, Kansas"
        assert "address" not in place

    def test_non_country_value_omits_country(self, sample_race_data):
        # vitals.country holding a region or multi-country value is not a
        # country; emit no addressCountry rather than a guessed one.
        for bad in ("Colorado", "Spain/France", "Provence)", "NC 28801"):
            sample_race_data["race"]["vitals"]["country"] = bad
            rd = normalize_race_data(sample_race_data)
            place = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]
            assert "address" not in place, bad

    def test_no_country_no_default_us(self, sample_race_data):
        sample_race_data["race"]["vitals"]["location"] = "Unknown Place, Nowhere"
        rd = normalize_race_data(sample_race_data)
        place = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]
        assert place["name"] == "Unknown Place, Nowhere"
        assert "address" not in place

    def test_country_taiwan_multi_part(self, sample_race_data):
        sample_race_data["race"]["vitals"]["location"] = "Hualien to Wuling Pass, Taiwan"
        sample_race_data["race"]["vitals"]["country"] = "Taiwan"
        rd = normalize_race_data(sample_race_data)
        addr = build_sports_event_jsonld(rd, today=BEFORE_EDITION)["location"]["address"]
        assert addr["addressCountry"] == "TW"
        assert "addressRegion" not in addr
        assert "addressLocality" not in addr

    def test_sports_event_country_poland(self, sample_race_data):
        sample_race_data["race"]["vitals"]["location"] = "Warsaw, Poland"
        sample_race_data["race"]["vitals"]["country"] = "Poland"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        addr = jsonld["location"]["address"]
        assert addr["addressCountry"] == "PL"
        assert "addressRegion" not in addr

    def test_sports_event_start_date(self, normalized_data):
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        assert jsonld["startDate"] == "2026-06-15"

    def test_sports_event_no_self_review(self, normalized_data):
        """Self-authored reviews trigger GSC Product snippet errors."""
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        assert "review" not in jsonld

    def test_faq_jsonld_has_questions(self, normalized_data):
        faq = build_faq_jsonld(normalized_data)
        assert faq is not None
        assert faq["@type"] == "FAQPage"
        assert len(faq["mainEntity"]) >= 1

    def test_organizer_real_founder(self, normalized_data):
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        assert jsonld["organizer"]["name"] == "Jim Smith"

    def test_organizer_suppressed_generic(self, sample_race_data):
        sample_race_data["race"]["history"]["founder"] = "Kansas organizers"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert "organizer" not in jsonld

    def test_webpage_jsonld(self, normalized_data):
        jsonld = build_webpage_jsonld(normalized_data)
        assert jsonld["@type"] == "WebPage"
        assert "speakable" in jsonld

    def test_sports_event_strips_day_of_week(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Friday, June 12th at 8AM"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-06-12"

    def test_sports_event_strips_ordinal_suffix(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Sunday, June 7th"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-06-07"

    def test_sports_event_parenthetical_day(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: August 16 (Saturday)"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-08-16"

    def test_sports_event_skipped_for_tbd(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: TBD"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_check_website(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "Check official website"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_various(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Various dates"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_paused(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "Paused for 2026"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_date_range(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: August 19-23"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-08-19"
        assert jsonld["endDate"] == "2026-08-23"

    def test_sports_event_skipped_for_empty_string(self, sample_race_data):
        """Empty date_specific must return None, not crash."""
        sample_race_data["race"]["vitals"]["date_specific"] = ""
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_missing_key(self, sample_race_data):
        """Missing date_specific key entirely must return None."""
        sample_race_data["race"]["vitals"].pop("date_specific", None)
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_ordinal_range(self, sample_race_data):
        """'Friday, May 29th-30th' — ordinal stripping must work with ranges."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Friday, May 29th-30th"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-05-29"
        assert jsonld["endDate"] == "2026-05-30"

    def test_sports_event_skipped_for_uncertain(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2025: Status uncertain - check official website"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_seasonal_tbd(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Spring/Fall TBD"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_skipped_for_seasonal_approx(self, sample_race_data):
        """'Early September (weather dependent)' — no specific day, must skip."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: Early September (weather dependent)"
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=BEFORE_EDITION) is None

    def test_sports_event_single_day_has_equal_start_end(self, sample_race_data):
        """Single-day event: endDate must equal startDate."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: June 15"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == jsonld["endDate"]

    def test_sports_event_always_has_start_date_when_not_none(self, sample_race_data):
        """If build_sports_event_jsonld returns a dict, startDate MUST be present."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: October 3"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert "startDate" in jsonld, "SportsEvent dict must always contain startDate"
        assert "endDate" in jsonld, "SportsEvent dict must always contain endDate"

    def test_generate_page_omits_sports_event_for_tbd(self, sample_race_data):
        """generate_page() must NOT emit SportsEvent JSON-LD for unparseable dates."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: TBD"
        rd = normalize_race_data(sample_race_data)
        html = generate_page(rd)
        # Parse all JSON-LD blocks
        ld_blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
        types = [json.loads(b).get("@type") for b in ld_blocks]
        assert "SportsEvent" not in types, \
            f"SportsEvent must not appear for TBD dates, found types: {types}"
        # WebPage should still be present
        assert "WebPage" in types

    def test_generate_page_includes_sports_event_for_valid_date(self, sample_race_data):
        """generate_page() must include SportsEvent for an upcoming edition."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2099: June 15"
        html = generate_page(normalize_race_data(sample_race_data))
        ld_blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
        types = [json.loads(b).get("@type") for b in ld_blocks]
        assert "SportsEvent" in types

    # RL-14: a past edition is not a scheduled event.

    def test_generate_page_omits_sports_event_for_past_edition(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2020: June 15"
        html = generate_page(normalize_race_data(sample_race_data))
        assert '"SportsEvent"' not in html

    def test_past_edition_returns_none(self, normalized_data):
        # Fixture edition is 2026-06-15; built on 2026-11-15 it is over.
        assert build_sports_event_jsonld(normalized_data, today=date(2026, 11, 15)) is None

    def test_edition_in_progress_still_scheduled(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: August 19-23"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=date(2026, 8, 21))
        assert jsonld["startDate"] == "2026-08-19"
        assert jsonld["eventStatus"] == "https://schema.org/EventScheduled"
        assert build_sports_event_jsonld(rd, today=date(2026, 8, 24)) is None

    def test_gran_fondo_utah_past_edition_no_event(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = (
            "2026: June 13 (completed, second edition, Payson, part of the Gran "
            "Fondo National Series). 2027 date not yet published.")
        rd = normalize_race_data(sample_race_data)
        assert build_sports_event_jsonld(rd, today=date(2026, 11, 15)) is None

    def test_future_edition_emitted_with_its_own_date(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = (
            "2027: June 27 (38th edition; 37th edition ran June 28, 2026)")
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=date(2026, 11, 15))
        assert jsonld["startDate"] == "2027-06-27"

    def test_all_328_races_sports_event_coverage(self):
        """Regression guard: count valid vs skipped SportsEvent across all races.

        Ensures new race profiles don't silently lose SportsEvent due to
        unexpected date formats. Update expected_min if adding races with
        known-parseable dates.
        """
        import glob
        data_dir = Path(__file__).resolve().parent.parent / 'race-data'
        files = sorted(data_dir.glob('*.json'))
        if len(files) < 300:
            pytest.skip("Not enough race data files for regression guard")

        valid = 0
        skipped = 0
        for f in files:
            with open(f, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            rd = normalize_race_data(data)
            # Parse coverage only: a build date before every edition on file.
            result = build_sports_event_jsonld(rd, today=date(2000, 1, 1))
            if result is not None:
                # Every non-None result MUST have startDate
                assert "startDate" in result, \
                    f"{rd['slug']}: SportsEvent returned without startDate"
                valid += 1
            else:
                skipped += 1

        total = valid + skipped
        # At least 70% of races should have valid SportsEvent
        # (many migrated road/gran fondo profiles have TBD dates without specific days)
        min_valid = int(total * 0.70)
        assert valid >= min_valid, \
            f"Too few valid SportsEvent: {valid}/{total} (need {min_valid}). " \
            f"Did a date format change break parsing?"
        # No more than 30% should be skipped (safety ceiling)
        max_skipped = int(total * 0.30)
        assert skipped <= max_skipped, \
            f"Too many skipped SportsEvent: {skipped}/{total} (max {max_skipped}). " \
            f"Check for new unparseable date patterns."

    def test_sports_event_no_valid_from(self, normalized_data):
        """validFrom was removed — must never appear in offers."""
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        if "offers" in jsonld:
            assert "validFrom" not in jsonld["offers"]

    def test_sports_event_no_performer(self, normalized_data):
        """performer was removed — must never appear in SportsEvent."""
        jsonld = build_sports_event_jsonld(normalized_data, today=BEFORE_EDITION)
        assert "performer" not in jsonld

    def test_aggregate_rating_omits_zero_review_count(self, sample_race_data):
        """reviewCount=0 is invalid per Google schema — must be absent."""
        sample_race_data["race"]["racer_rating"] = {
            "star_average": 4.2,
            "total_ratings": 10,
            "total_reviews": 0,
        }
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        agg = jsonld.get("aggregateRating", {})
        assert "reviewCount" not in agg, \
            "reviewCount=0 must not be emitted — Google rejects it"

    def test_aggregate_rating_includes_nonzero_review_count(self, sample_race_data):
        """reviewCount > 0 should be present when available."""
        sample_race_data["race"]["racer_rating"] = {
            "star_average": 4.5,
            "total_ratings": 15,
            "total_reviews": 8,
        }
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        agg = jsonld.get("aggregateRating", {})
        assert agg.get("reviewCount") == "8"

    def test_sports_event_cross_month_range(self, sample_race_data):
        """Cross-month: 'June 30 - July 2' must use correct months."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: June 30 - July 2"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-06-30"
        assert jsonld["endDate"] == "2026-07-02"

    def test_sports_event_cross_month_ordinal(self, sample_race_data):
        """Cross-month with ordinals: 'October 3rd - November 1st'."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: October 3rd - November 1st"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-10-03"
        assert jsonld["endDate"] == "2026-11-01"

    def test_sports_event_long_cross_month(self, sample_race_data):
        """Long cross-month: Raid Pyreneen 'June 1 - September 30'."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: June 1 - September 30"
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert jsonld is not None
        assert jsonld["startDate"] == "2026-06-01"
        assert jsonld["endDate"] == "2026-09-30"

    def test_unparseable_date_logs_debug(self, sample_race_data, caplog):
        """Unparseable dates should log at debug level for observability."""
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: TBD"
        rd = normalize_race_data(sample_race_data)
        with caplog.at_level(logging.DEBUG, logger="generate_neo_brutalist"):
            result = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert result is None
        assert any("nparseable" in r.message or "TBD" in r.message
                    for r in caplog.records), \
            f"Expected debug log for unparseable date, got: {[r.message for r in caplog.records]}"


# ── parse_event_dates ────────────────────────────────────────

class TestParseEventDates:
    def test_single_day(self):
        assert parse_event_dates("2026: June 15") == ("2026-06-15", "2026-06-15")

    def test_same_month_range(self):
        assert parse_event_dates("2026: August 19-23") == ("2026-08-19", "2026-08-23")

    def test_cross_month(self):
        assert parse_event_dates("2026: June 30 - July 2") == ("2026-06-30", "2026-07-02")

    def test_ordinals(self):
        assert parse_event_dates("2026: May 29th-30th") == ("2026-05-29", "2026-05-30")

    def test_cross_month_ordinals(self):
        assert parse_event_dates("2026: October 3rd - November 1st") == ("2026-10-03", "2026-11-01")

    def test_tbd(self):
        assert parse_event_dates("2026: TBD") == (None, None)

    def test_tbd_prefix_does_not_turn_a_published_window_into_race_day(self):
        assert parse_event_dates(
            "TBD — 2027 event window: June 5-10; exact grand depart pending"
        ) == (None, None)

    def test_empty(self):
        assert parse_event_dates("") == (None, None)

    def test_none(self):
        assert parse_event_dates(None) == (None, None)

    def test_day_of_week_prefix(self):
        assert parse_event_dates("2026: Friday, June 12th at 8AM") == ("2026-06-12", "2026-06-12")

    def test_month_first_date(self):
        assert parse_event_dates("July 5, 2026") == ("2026-07-05", "2026-07-05")
        assert parse_event_dates("Sep 12, 2026 (17th edition)") == ("2026-09-12", "2026-09-12")

    def test_month_first_current_date_wins_over_reschedule_history(self):
        assert parse_event_dates(
            "September 13, 2026 (Sunday; rescheduled from June 7 due to severe-weather risk)"
        ) == ("2026-09-13", "2026-09-13")

    def test_year_only(self):
        """Year with no month/day is unparseable."""
        assert parse_event_dates("2026") == (None, None)

    def test_seasonal_tbd(self):
        assert parse_event_dates("2026: Spring/Fall TBD") == (None, None)

    def test_narrative_years_do_not_become_calendar_days(self):
        assert parse_event_dates(
            "2026: DEFUNCT. HotChillee entered liquidation in August 2024."
        ) == (None, None)
        assert parse_event_dates(
            "2026: CANCELLED (registration closed June 2026)."
        ) == (None, None)

    def test_impossible_calendar_dates_are_rejected(self):
        assert parse_event_dates("2026: February 30") == (None, None)

    # RL-14: only the date the string leads with is the edition date.

    def test_later_unconfirmed_date_is_not_the_edition(self):
        assert parse_event_dates(
            "2026: June 21 (completed). 2027 date not yet confirmed on the official "
            "site; aggregator listings showing June 20, 2027 are unconfirmed."
        ) == ("2026-06-21", "2026-06-21")

    def test_rolled_forward_placeholder_is_not_read(self):
        assert parse_event_dates(
            "2025: Jan 30 - Feb 1 (last confirmed UCI calendar listing). 2026/2027 "
            "dates not officially announced — the on-file Jan 30-Feb 1, 2026 date "
            "appears to be the 2025 dates rolled forward."
        ) == ("2025-01-30", "2025-02-01")

    def test_leading_edition_wins_over_history(self):
        assert parse_event_dates(
            "2027: June 27 (38th edition; 37th edition ran June 28, 2026)"
        ) == ("2027-06-27", "2027-06-27")

    def test_narrative_lead_is_not_parsed(self):
        assert parse_event_dates(
            "Sportive Ride: 10 May 2026, 5:00 a.m. start; overall event ran 9-10 May 2026."
        ) == (None, None)
        assert parse_event_dates("Last held: May 26, 2024. 2025 edition cancelled.") == (None, None)

    def test_abbreviated_month_and_time_of_day(self):
        assert parse_event_dates("2026: Sep 27") == ("2026-09-27", "2026-09-27")
        assert parse_event_dates(
            "2027: Friday evening, June 18 through Saturday, June 19"
        ) == ("2027-06-18", "2027-06-18")

    def test_month_first_range(self):
        assert parse_event_dates("June 12-14, 2026") == ("2026-06-12", "2026-06-14")


# ── Sections ──────────────────────────────────────────────────

class TestSections:
    def test_toc_has_11_links(self):
        html = build_toc()
        assert html.count("<a ") == 11

    def test_course_overview_has_map(self, normalized_data):
        html = build_course_overview(normalized_data)
        assert "ridewithgps.com" in html

    def test_map_has_sample_graph(self, normalized_data):
        """Map iframe must include sampleGraph=true for elevation profile."""
        html = build_course_overview(normalized_data)
        assert "sampleGraph=true" in html

    def test_map_allows_scrolling(self, normalized_data):
        """Map iframe must NOT have scrolling='no' — allow full interaction."""
        html = build_course_overview(normalized_data)
        assert 'scrolling="no"' not in html

    def test_map_allows_fullscreen(self, normalized_data):
        """Map iframe must have allowfullscreen attribute."""
        html = build_course_overview(normalized_data)
        assert "allowfullscreen" in html

    def test_course_overview_has_stat_cards(self, normalized_data):
        html = build_course_overview(normalized_data)
        assert "rl-stat-card" in html

    def test_course_overview_has_difficulty(self, normalized_data):
        html = build_course_overview(normalized_data)
        assert "rl-difficulty-gauge" in html

    def test_history_renders_real_content(self, normalized_data):
        html = build_history(normalized_data)
        assert "Founded by local cyclists" in html

    def test_history_suppresses_stub(self, stub_race_data):
        rd = normalize_race_data(stub_race_data)
        html = build_history(rd)
        assert html == ""

    def test_history_suppresses_generic_founder(self, sample_race_data):
        sample_race_data["race"]["history"]["founder"] = "Kansas organizers"
        rd = normalize_race_data(sample_race_data)
        html = build_history(rd)
        assert "Kansas organizers" not in html

    def test_course_route_has_zones(self, normalized_data):
        html = build_course_route(normalized_data)
        assert "rl-suffering-zone" in html
        assert "The Wall" in html

    def test_ratings_has_click_to_explain_tiles(self, normalized_data):
        html = build_ratings(normalized_data)
        assert html.count("rl-rating-tile") >= 14
        assert "No written explanation is available yet." not in html

    def test_ratings_lead_with_group_verdicts(self, normalized_data):
        html = build_ratings(normalized_data)
        assert "Course verdict" in html
        assert "Rolling Kansas gravel through the Flint Hills." in html
        assert "Editorial verdict" in html
        assert "A solid Kansas gravel event." in html
        assert 'aria-expanded="true"' not in html

    def test_rating_bumper_keeps_short_opening_with_followup(self):
        assert _rating_bumper(
            "Relentless. Not one killer climb, but 200 miles of attrition. Extra detail."
        ) == "Relentless. Not one killer climb, but 200 miles of attrition."

    def test_rating_copy_removes_inline_source_process(self):
        copy = (
            "The event page calls the course mountainous, but no official gain "
            "supports a higher grade.[1][2]"
        )
        cleaned = _editorialize_rating_explanation(copy, citation_count=2)
        assert "event page calls" not in cleaned.lower()
        assert "course is mountainous" in cleaned.lower()
        assert "[1][2]" in cleaned

    def test_rating_copy_drops_only_unresolved_citation_markers(self):
        cleaned = _editorialize_rating_explanation(
            "Supported claim[3].[1]", citation_count=2
        )
        assert cleaned == "Supported claim.[1]"

    def test_citation_list_order_matches_inline_marker_numbers(self):
        html = build_citations_section({
            "citations": [
                {"url": "https://example.com/first", "label": "First", "category": "other"},
                {"url": "https://example.com/second", "label": "Second", "category": "official"},
            ]
        })
        assert html.index('id="rl-citation-1"') < html.index('id="rl-citation-2"')
        assert html.index(">First</a>") < html.index(">Second</a>")

    def test_normalizer_backfills_rating_markers_from_profile_sources(self, sample_race_data):
        sample_race_data["race"]["citations"] = [
            {
                "url": "https://testroadie.com/course",
                "label": "Official course map and climbing profile",
                "category": "official",
            },
            {
                "url": "https://testroadie.com/register",
                "label": "Registration and entry fees",
                "category": "registration",
            },
        ]
        sample_race_data["race"]["biased_opinion_ratings"]["value"]["citation_refs"] = [2]

        rd = normalize_race_data(sample_race_data)

        assert rd["explanations"]["climbing"]["explanation"].endswith("[1]")
        assert rd["explanations"]["value"]["explanation"].endswith("[2]")
        assert re.search(r"\[\d+\]$", rd["rating_summaries"]["course"])
        assert re.search(r"\[\d+\]$", rd["rating_summaries"]["editorial"])

    def test_catalog_rating_copy_contract(self):
        banned = re.compile(
            r"according to|assessment rings true|Roadie Labs scores|"
            r"experts agree|studies show|many argue|widely regarded as|"
            r"stands as a testament|marks a pivotal moment|plays a vital role|"
            r"solidifies its position|underscores its significance|"
            r"\bAs\s+[^,:]{1,100}\s+(?:puts it|notes?|reports?|describes?|captures?)[,:]",
            re.IGNORECASE,
        )
        violations = []
        root = Path(__file__).resolve().parents[1] / "race-data"
        for path in root.glob("*.json"):
            raw = json.loads(path.read_text())
            race = raw.get("race", raw)
            citation_count = len(race.get("citations", []))
            rd = normalize_race_data(raw)
            for group, summary in rd["rating_summaries"].items():
                if not summary or len(summary) > 220:
                    violations.append(f"{path.stem}.{group} summary length={len(summary)}")
                if banned.search(summary):
                    violations.append(f"{path.stem}.{group} summary narrates source process")
                refs = [int(value) for value in re.findall(r"\[(\d+)\]", summary)]
                if not refs:
                    violations.append(f"{path.stem}.{group} summary lacks citation marker")
                elif any(ref > citation_count for ref in refs):
                    violations.append(f"{path.stem}.{group} has unresolved marker {refs}")
            for dim, entry in rd["explanations"].items():
                if banned.search(entry["explanation"]):
                    violations.append(f"{path.stem}.{dim} narrates source process")
                if entry["explanation"]:
                    refs = [int(value) for value in re.findall(r"\[(\d+)\]", entry["explanation"])]
                    if not refs:
                        violations.append(f"{path.stem}.{dim} lacks citation marker")
                    elif any(ref > citation_count for ref in refs):
                        violations.append(f"{path.stem}.{dim} has unresolved marker {refs}")
        assert not violations, "\n".join(violations[:30])

    def test_ratings_has_radar_charts(self, normalized_data):
        html = build_ratings(normalized_data)
        assert "rl-rating-tablist" in html
        assert html.count("rl-radar-chart") == 2
        assert 'fill-opacity="0.16"' in html

    def test_verdict_has_race_skip(self, normalized_data):
        html = build_verdict(normalized_data)
        assert "Race This If" in html
        assert "Skip This If" in html

    def test_verdict_linkifies_alternatives(self, normalized_data):
        index = [
            {"slug": "unbound-200", "name": "Unbound Gravel"},
            {"slug": "mid-south", "name": "Mid South"},
            {"slug": "gravel-worlds", "name": "Gravel Worlds"},
        ]
        html = build_verdict(normalized_data, race_index=index)
        assert 'href="/race/mid-south/"' in html

    def test_pullquote_renders(self, normalized_data):
        html = build_pullquote(normalized_data)
        assert "rl-pullquote" in html
        assert "well-organized" in html

    def test_pullquote_empty_summary(self, stub_race_data):
        rd = normalize_race_data(stub_race_data)
        html = build_pullquote(rd)
        assert html == ""

    def test_training_has_countdown(self, normalized_data):
        html = build_training(normalized_data)
        assert "rl-countdown" in html
        assert "2026-06-15" in html

    def test_countdown_shows_date_not_dashes(self, normalized_data):
        html = build_training(normalized_data)
        # The countdown span should show a real date, not dashes
        assert "June 15, 2026" in html
        assert 'id="rl-days-left">--' not in html

    def test_visible_faq_renders(self, normalized_data):
        html = build_visible_faq(normalized_data)
        assert "rl-faq-item" in html

    def test_email_capture_has_form(self, normalized_data):
        html = build_email_capture(normalized_data)
        assert "rl-email-capture-form" in html

    def test_similar_races(self, normalized_data, sample_race_index):
        html = build_similar_races(normalized_data, sample_race_index)
        assert "rl-similar-card" in html
        assert 'data-related-race=' in html
        assert 'id="similar-races"' in html

    def test_news_section_has_ticker(self, normalized_data):
        html = build_news_section(normalized_data)
        assert "rl-news-ticker" in html


# ── Logistics Placeholder Suppression ─────────────────────────

class TestLogisticsFiltering:
    def test_filters_check_website(self, stub_race_data):
        rd = normalize_race_data(stub_race_data)
        html = build_logistics_section(rd)
        assert "Check Michigan" not in html
        assert "Check Stubtown" not in html

    def test_keeps_real_logistics(self, normalized_data):
        html = build_logistics_section(normalized_data)
        assert "Wichita (ICT)" in html
        assert "Book early" in html

    def test_empty_logistics_returns_empty(self):
        rd = normalize_race_data({"race": {
            "name": "Empty", "slug": "empty",
            "fondo_rating": {"overall_score": 30, "tier": 4, "tier_label": "TIER 4"},
            "logistics": {},
        }})
        assert build_logistics_section(rd) == ""

    def test_official_site_link_rendered(self, normalized_data):
        html = build_logistics_section(normalized_data)
        assert 'href="https://testgravel100.com"' in html

    def test_non_url_official_site_no_link(self, stub_race_data):
        rd = normalize_race_data(stub_race_data)
        html = build_logistics_section(rd)
        assert "OFFICIAL SITE" not in html


# ── Linkify Alternatives ──────────────────────────────────────

class TestLinkify:
    def test_links_from_index(self):
        index = [
            {"slug": "unbound-200", "name": "Unbound Gravel 200"},
            {"slug": "mid-south", "name": "Mid South"},
        ]
        result = linkify_alternatives("Try Unbound Gravel 200 or Mid South.", index)
        assert 'href="/race/unbound-200/"' in result
        assert 'href="/race/mid-south/"' in result

    def test_aliases_work(self):
        result = linkify_alternatives("Try Maratona for an Alpine epic.", [])
        assert 'href="/race/maratona-dles-dolomites/"' in result

    def test_pbp_alias(self):
        result = linkify_alternatives("Try PBP for a 1,200km brevet.", [])
        assert 'href="/race/paris-brest-paris/"' in result

    def test_marmotte_alias(self):
        result = linkify_alternatives("Try Marmotte in July.", [])
        assert 'href="/race/la-marmotte/"' in result

    def test_no_gravel_god_aliases(self):
        result = linkify_alternatives("Try Unbound, BWR, Big Sugar, or Leadville.", [])
        assert "<a " not in result

    def test_empty_text(self):
        assert linkify_alternatives("", []) == ""

    def test_no_match(self):
        result = linkify_alternatives("A random race with no known names.", [])
        assert "<a " not in result

    def test_build_race_name_map(self, sample_race_index):
        name_map = _build_race_name_map(sample_race_index)
        assert name_map["Unbound Gravel 200"] == "unbound-200"
        assert name_map["Mid South"] == "mid-south"


# ── Footer ────────────────────────────────────────────────────

class TestFooter:
    def test_footer_has_mega_footer(self):
        html = build_footer()
        assert "rl-mega-footer" in html

    def test_footer_has_all_races_link(self):
        html = build_footer()
        assert "/road-races/" in html

    def test_footer_has_methodology_link(self):
        html = build_footer()
        assert "/race/methodology/" in html

    def test_footer_has_roadie_newsletter_form(self):
        html = build_footer()
        assert "substack" not in html.lower()
        assert 'data-placement="mega_footer"' in html
        assert "brand:'roadielabs'" in html

    def test_footer_has_disclaimer(self):
        html = build_footer()
        assert "produced independently" in html


# ── Nav ───────────────────────────────────────────────────────

class TestNav:
    def test_header_element_wraps_nav(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert html.strip().startswith("<header")
        assert 'class="rl-site-header"' in html

    def test_logo_links_to_homepage(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert 'class="rl-site-header-logo"' in html
        assert 'aria-label="Roadie Labs"' in html
        assert 'class="rl-site-header-mark"' in html
        # Logo must link to site root
        assert 'href="https://roadielabs.com/"' in html

    def test_five_nav_links_with_correct_urls(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert '>RACES</a>' in html
        assert '>PRODUCTS</a>' in html
        assert '>SERVICES</a>' in html
        assert 'ARTICLES' not in html
        assert '>ABOUT</a>' in html
        assert '/road-races/' in html
        assert '/training-plans/' in html
        assert '/coaching/' in html
        assert 'substack' not in html.lower()
        assert '/about/' in html

    def test_dropdown_containers(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert 'rl-site-header-dropdown' in html
        assert 'rl-site-header-item' in html
        assert 'All Road Races' in html
        assert 'How We Rate' in html

    def test_no_old_nav_classes(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert "rl-site-nav" not in html
        assert "GRAVEL GOD</a>" not in html  # old brand text link

    def test_breadcrumb_outside_header(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        # Breadcrumb should be a separate landmark, not inside <header>.
        header_end = html.index("</header>")
        breadcrumb_start = html.index('class="rl-breadcrumb"')
        assert breadcrumb_start > header_end
        assert '<nav class="rl-breadcrumb" aria-label="Breadcrumb">' in html

    def test_breadcrumb_has_race_name_and_tier(self, normalized_data):
        html = build_nav_header(normalized_data, [])
        assert "rl-breadcrumb" in html
        assert "Test Gravel 100" in html
        tier = normalized_data["tier"]
        tier_label = normalized_data["tier_label"]
        assert tier_label in html
        assert f'href="https://roadielabs.com/race/tier-{tier}/"' in html


class TestNavCrossGenerator:
    """Verify ALL generators produce the same header structure.

    This catches the failure mode where one generator gets updated
    but others are forgotten (Shortcut #15, #16).
    """

    def test_neo_brutalist_css_has_site_header(self):
        from generate_neo_brutalist import get_page_css
        css = get_page_css()
        assert ".rl-site-header " in css or ".rl-site-header{" in css
        assert ".rl-site-header-nav " in css or ".rl-site-header-nav{" in css
        # Must NOT have old classes
        assert ".rl-site-nav " not in css
        assert ".rl-site-nav{" not in css

    def test_methodology_nav_uses_new_header(self):
        from generate_methodology import build_nav
        html = build_nav()
        assert 'class="rl-site-header"' in html
        assert "rl-site-nav" not in html
        assert 'aria-label="Roadie Labs"' in html
        assert '>RACES</a>' in html
        assert '>PRODUCTS</a>' in html
        assert '>SERVICES</a>' in html
        assert 'rl-site-header-dropdown' in html

    def test_guide_nav_uses_new_header(self):
        pytest.importorskip("generate_guide", reason="generate_guide.py not yet migrated")
        from generate_guide import build_nav
        html = build_nav()
        assert 'class="rl-site-header"' in html
        assert "rl-site-nav" not in html
        assert 'aria-label="Roadie Labs"' in html
        assert '>RACES</a>' in html
        assert '>PRODUCTS</a>' in html
        assert '>SERVICES</a>' in html
        assert 'rl-site-header-dropdown' in html


# ── Accordion & Radar ─────────────────────────────────────────

class TestAccordion:
    def test_accordion_14_items(self, normalized_data):
        course = build_accordion_html(COURSE_DIMS, normalized_data["explanations"])
        opinion = build_accordion_html(OPINION_DIMS, normalized_data["explanations"], idx_offset=7)
        assert course.count("rl-accordion-item") == 7
        assert opinion.count("rl-accordion-item") == 7

    def test_accordion_has_scores(self, normalized_data):
        html = build_accordion_html(COURSE_DIMS, normalized_data["explanations"])
        assert "3/5" in html

    def test_radar_charts_render(self, normalized_data):
        html = build_radar_charts(normalized_data["explanations"],
                                  normalized_data["course_profile"],
                                  normalized_data["opinion_total"])
        assert "rl-rating-tablist" in html
        assert 'role="tabpanel"' in html
        assert "<svg" in html


# ── Full Page Assembly ────────────────────────────────────────

class TestFullPage:
    def test_generates_valid_html(self, normalized_data):
        html = generate_page(normalized_data)
        assert html.startswith("<!DOCTYPE html>")
        assert "</html>" in html

    def test_has_favicon(self, normalized_data):
        html = generate_page(normalized_data)
        assert '<link rel="icon" type="image/svg+xml" href="/race/assets/rl-icon.svg?v=siped-1">' in html

    def test_has_skip_link(self, normalized_data):
        html = generate_page(normalized_data)
        assert "rl-skip-link" in html

    def test_title_format(self, normalized_data):
        html = generate_page(normalized_data)
        assert "Roadie Labs" in html
        assert "<title>" in html
        assert "Race Profile" not in html

    def test_has_og_image(self, normalized_data):
        html = generate_page(normalized_data)
        assert "og:image" in html

    def test_has_twitter_card(self, normalized_data):
        html = generate_page(normalized_data)
        assert "twitter:card" in html

    def test_has_canonical(self, normalized_data):
        html = generate_page(normalized_data)
        assert 'rel="canonical"' in html

    def test_has_markdown_alternate_link(self, normalized_data):
        """Head must advertise the Markdown mirror at /race/{slug}.md (AI-search ingestibility)."""
        html = generate_page(normalized_data)
        slug = normalized_data["slug"]
        assert f'<link rel="alternate" type="text/markdown" href="https://roadielabs.com/race/{slug}.md">' in html

    def test_has_jsonld(self, normalized_data):
        html = generate_page(normalized_data)
        assert "application/ld+json" in html

    def test_score_not_zero_in_html(self, normalized_data):
        html = generate_page(normalized_data)
        assert '<div class="rl-hero-score-number">72</div>' in html

    def test_has_all_sections(self, normalized_data):
        html = generate_page(normalized_data)
        assert 'id="course"' in html
        assert 'id="history"' in html
        assert 'id="route"' in html
        assert 'id="ratings"' in html
        assert 'id="verdict"' not in html
        assert 'id="training"' in html
        assert 'id="logistics"' in html
        assert 'data-page-format="spine-v2-approved"' in html

    def test_numeric_kickers_are_sequential_when_sections_are_missing(self, stub_race_data):
        """Optional sections must not leave gaps or duplicate numeric kickers."""
        rd = normalize_race_data(stub_race_data)
        rd["eligibility"] = {"status": "defunct"}
        html = generate_page(rd)

        # This minimal/defunct profile suppresses several optional sections.
        assert 'id="history"' not in html
        assert 'id="route"' not in html
        assert 'class="rl-plan-ladder' not in html

        kickers = re.findall(
            r'<span class="rl-section-kicker">\[(\d{2})\]</span>', html
        )
        assert kickers == [f"{number:02d}" for number in range(1, len(kickers) + 1)]

    def test_toc_numbers_follow_rendered_section_order(self, normalized_data):
        html = generate_page(normalized_data)
        toc = re.search(r'<nav class="rl-toc".*?</nav>', html, re.DOTALL).group(0)
        numbers = re.findall(r'>(\d{2}) ', toc)
        assert numbers == [f"{number:02d}" for number in range(1, len(numbers) + 1)]

    def test_all_skips_catalog_flagged_race_and_continues(self, tmp_path, monkeypatch, capsys):
        data_dir = tmp_path / "race-data"
        output_dir = tmp_path / "output"
        data_dir.mkdir()
        flagged = data_dir / "flagged.json"
        following = data_dir / "following.json"
        flagged.write_text("{}")
        following.write_text("{}")

        generated = []
        monkeypatch.setattr(neo, "write_shared_assets", lambda _output: {})

        def fake_load(path):
            if path == flagged:
                raise SystemExit("REFUSED: catalog-flagged")
            return {"slug": path.stem}

        def fake_generate(rd, _race_index, external_assets=None, seo_overrides=None):
            generated.append(rd["slug"])
            return "<html></html>"

        monkeypatch.setattr(neo, "load_race_data", fake_load)
        monkeypatch.setattr(neo, "generate_page", fake_generate)
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "generate_neo_brutalist.py", "--all", "--data-dir", str(data_dir),
                "--output-dir", str(output_dir),
            ],
        )

        neo.main()

        assert generated == ["following"]
        assert (output_dir / "following.html").exists()
        assert "SKIP: flagged: REFUSED: catalog-flagged" in capsys.readouterr().err

    def test_decision_spine_precedes_deep_dive(self, normalized_data):
        html = generate_page(normalized_data)
        markers = [
            'id="ratings"', 'data-measure-section="custom-plan"',
            'data-measure-section="coaching"', 'id="breakdown"',
            'id="deep-dive"', 'id="course"', 'id="training"',
        ]
        positions = [html.index(marker) for marker in markers]
        assert positions == sorted(positions)
        assert ".rl-deep-dive > section[id]" in html
        assert "related_race_click" in html

    def test_approved_offer_and_coaching_copy_are_single_top_ctas(self, normalized_data):
        html = generate_page(normalized_data)
        deep_start = html.index('id="deep-dive"')
        top = html[:deep_start]
        deep = html[deep_start:]
        assert top.count('TRAIN FOR THIS RACE IN ENDURE &rarr;') == 1
        assert top.count('GET ME IN YOUR CORNER &rarr;') == 1
        assert 'Really want to see what you can do?' in top
        assert 'Less than one gel per ride' not in html
        assert 'TRAIN FOR THIS RACE IN ENDURE' not in deep
        assert 'GET ME IN YOUR CORNER' not in deep

    def test_deep_dive_has_training_intelligence_without_commerce(self, normalized_data):
        html = generate_page(normalized_data)
        deep_start = html.index('id="deep-dive"')
        deep_end = html.index('<footer class="rl-mega-footer">', deep_start)
        deep = html[deep_start:deep_end]
        assert 'id="training"' in deep
        forbidden = [
            'BUILD MY PLAN', 'PREVIEW MY PLAN', 'rl-cfg-bar',
            'rl-pack-cta', '/training-plan/', '/coaching/',
            'rl-sticky-cta',
        ]
        assert not [marker for marker in forbidden if marker in deep]

    def test_approved_markup_uses_only_roadie_brand_prefix(self, normalized_data):
        html = generate_page(normalized_data)
        assert 'class="gg-' not in html
        assert '--gg-' not in html

    def test_external_asset_bundle_resolves(self, normalized_data, tmp_path):
        assets = write_shared_assets(tmp_path)
        html = generate_page(normalized_data, external_assets=assets)
        css_name = re.search(r'/race/assets/([^"\']+\.css)', html).group(1)
        js_name = re.search(r'/race/assets/([^"\']+\.js)', html).group(1)
        assert (tmp_path / 'assets' / css_name).stat().st_size > 0
        assert (tmp_path / 'assets' / js_name).stat().st_size > 0
        assert (tmp_path / 'assets' / 'rl-logo.svg').stat().st_size > 0
        assert (tmp_path / 'assets' / 'rl-icon.svg').stat().st_size > 0
        assert (tmp_path / 'assets' / 'road-labs-logo.png').stat().st_size > 0

    def test_js_has_fetch_timeout(self, normalized_data):
        html = generate_page(normalized_data)
        assert "fetchWithTimeout" in html

    def test_js_does_not_replace_real_score_with_zero(self, normalized_data):
        html = generate_page(normalized_data)
        assert "el.textContent = '0'" not in html

    def test_no_inline_margin_styles(self, normalized_data):
        index = [
            {"slug": "test-gravel-100", "name": "Test Gravel 100",
             "tier": 2, "overall_score": 72, "region": "Midwest",
             "location": "Emporia, Kansas"},
        ]
        html = generate_page(normalized_data, index)
        # Check no leftover inline margin-top styles
        assert 'style="margin-top:16px"' not in html
        assert 'style="margin-top:20px"' not in html

    def test_tablet_breakpoint(self, normalized_data):
        html = generate_page(normalized_data)
        assert "max-width: 1024px" in html

    def test_skip_link_css(self, normalized_data):
        html = generate_page(normalized_data)
        assert "rl-skip-link" in html
        assert ":focus" in html


# ── Utility Functions ─────────────────────────────────────────

class TestUtilities:
    def test_esc_html(self):
        assert esc("<script>") == "&lt;script&gt;"
        assert esc("Flint & Hills") == "Flint &amp; Hills"
        assert esc(None) == ""

    def test_score_bar_color(self):
        from generate_neo_brutalist import COLORS
        assert score_bar_color(5) == COLORS["signal_red"]
        assert score_bar_color(4) == COLORS["orange"]
        assert score_bar_color(1) == COLORS["silver"]


# ── Racer Rating ─────────────────────────────────────────────

class TestRacerRating:
    """Tests for Racer Rating dual-score display."""

    @pytest.fixture
    def race_with_ratings(self, sample_race_data):
        """Race data with full racer_rating data."""
        sample_race_data["race"]["racer_rating"] = {
            "would_race_again_pct": 94,
            "total_ratings": 47,
            "star_average": 4.3,
            "total_reviews": 12,
            "reviews": [
                {
                    "text": "The Flint Hills broke me and I can't wait to go back.",
                    "stars": 5,
                    "would_race_again": True,
                    "finish_category": "mid-pack",
                    "submitted_at": "2026-01-15",
                },
                {
                    "text": "Well organized but brutal heat.",
                    "stars": 4,
                    "would_race_again": True,
                    "finish_category": "back half",
                    "submitted_at": "2026-01-20",
                },
            ],
        }
        return sample_race_data

    @pytest.fixture
    def race_below_threshold(self, sample_race_data):
        """Race data with ratings below display threshold."""
        sample_race_data["race"]["racer_rating"] = {
            "would_race_again_pct": None,
            "total_ratings": 2,
            "star_average": 4.0,
            "total_reviews": 1,
            "reviews": [],
        }
        return sample_race_data

    def test_hero_has_lab_score(self, race_with_ratings):
        """Hero masthead is the dual-score block: Lab Score + Rider Score.

        'GG SCORE' was a fork branding leak (fixed northstar P1.4); the
        Rider Score cell is covered in tests/test_rider_score.py.
        """
        rd = normalize_race_data(race_with_ratings)
        html = build_hero(rd)
        assert "rl-hero-scores" in html
        assert "LAB SCORE" in html
        assert "RL SCORE" not in html
        assert "GG SCORE" not in html
        assert "rl-hero-score-number" in html

    def test_hero_has_vitals_line(self, sample_race_data):
        """Hero shows vitals line (location, date, distance, elevation)."""
        rd = normalize_race_data(sample_race_data)
        html = build_hero(rd)
        assert "rl-hero-vitals" in html

    def test_racer_reviews_section(self, race_with_ratings):
        rd = normalize_race_data(race_with_ratings)
        html = build_racer_reviews(rd)
        assert "rl-racer-reviews" in html
        assert "RATE " in html
        assert "Flint Hills broke me" in html
        assert "mid-pack" in html
        assert "4.3 avg" in html
        assert "12 reviews" in html

    def test_racer_reviews_empty_state(self, sample_race_data):
        rd = normalize_race_data(sample_race_data)
        html = build_racer_reviews(rd)
        assert "rl-racer-empty" in html
        assert "No racer ratings yet" in html
        assert "RATE " in html

    def test_racer_reviews_pending_state(self, race_below_threshold):
        rd = normalize_race_data(race_below_threshold)
        html = build_racer_reviews(rd)
        assert "rl-racer-pending" in html
        assert "1 more needed" in html
        assert "RATE " in html

    def test_jsonld_aggregate_rating_with_data(self, race_with_ratings):
        rd = normalize_race_data(race_with_ratings)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert "aggregateRating" in jsonld
        agg = jsonld["aggregateRating"]
        assert agg["@type"] == "AggregateRating"
        assert agg["ratingValue"] == "4.3"
        assert agg["bestRating"] == "5"
        assert agg["worstRating"] == "1"
        assert agg["ratingCount"] == "47"
        assert agg["reviewCount"] == "12"

    def test_jsonld_no_aggregate_without_data(self, sample_race_data):
        rd = normalize_race_data(sample_race_data)
        jsonld = build_sports_event_jsonld(rd, today=BEFORE_EDITION)
        assert "aggregateRating" not in jsonld

    def test_normalize_includes_racer_rating(self, race_with_ratings):
        rd = normalize_race_data(race_with_ratings)
        rr = rd['racer_rating']
        assert rr['would_race_again_pct'] == 94
        assert rr['total_ratings'] == 47
        assert rr['star_average'] == 4.3
        assert rr['total_reviews'] == 12
        assert len(rr['reviews']) == 2

    def test_normalize_missing_racer_rating(self, sample_race_data):
        rd = normalize_race_data(sample_race_data)
        rr = rd['racer_rating']
        assert rr['would_race_again_pct'] is None
        assert rr['total_ratings'] == 0
        assert rr['star_average'] is None
        assert rr['total_reviews'] == 0
        assert rr['reviews'] == []


class TestNormalizeSilentFailures:
    """Tests for normalize_race_data edge cases that previously failed silently."""

    def test_missing_biased_opinion_ratings_defaults_gracefully(self):
        """Empty biased_opinion_ratings should produce explanations with scores from rating."""
        data = {
            "race": {
                "name": "Test Race",
                "slug": "test-race",
                "fondo_rating": {
                    "overall_score": 65,
                    "tier": 2,
                    "logistics": 3, "distance": 4, "descent_technicality": 3,
                    "climbing": 3, "climate_risk": 3, "altitude": 1, "road_surface": 3,
                    "prestige": 2, "organization": 3, "scenic_experience": 3,
                    "community_culture": 3, "field_depth": 2, "value": 3, "expenses": 3,
                },
                "biased_opinion_ratings": {},
                "vitals": {"location": "Nowhere"},
            }
        }
        rd = normalize_race_data(data)
        # Explanations should exist for all dims with scores from fondo_rating
        assert rd['explanations']['logistics']['score'] == 3
        assert rd['explanations']['distance']['score'] == 4
        assert rd['explanations']['prestige']['score'] == 2
        assert rd['explanations']['logistics']['explanation'].startswith("Regional venue with moderate airport transfers and lodging options (3/5).")
        assert "lands in the middle of the scale" not in rd['explanations']['logistics']['explanation']
        assert rd['explanations']['logistics']['is_authored'] is False

    def test_field_size_none_does_not_crash(self):
        """field_size=None should not throw regex error."""
        data = {
            "race": {
                "name": "Test Race",
                "slug": "test-race",
                "fondo_rating": {"overall_score": 50, "tier": 3},
                "vitals": {"location": "Somewhere", "field_size": None},
            }
        }
        # Should not raise TypeError/AttributeError on regex
        rd = normalize_race_data(data)
        # field_size may be None — that's fine, we just verify no crash
        assert 'field_size' in rd['vitals']


class TestJsonLdSafety:
    """Tests for JSON-LD injection prevention."""

    def test_neo_brutalist_uses_safe_json_for_jsonld(self):
        """Static analysis: generate_page JSON-LD section must not use raw json.dumps."""
        src = Path(__file__).parent.parent / "wordpress" / "generate_neo_brutalist.py"
        content = src.read_text()

        # Find the JSON-LD section and check it doesn't use json.dumps
        in_jsonld = False
        violations = []
        for i, line in enumerate(content.split('\n'), 1):
            if 'application/ld+json' in line:
                in_jsonld = True
            if in_jsonld and 'json.dumps' in line:
                violations.append(f"  Line {i}: {line.strip()}")
            if in_jsonld and 'jsonld_html' in line and '=' in line:
                in_jsonld = False

        # Also check the 4 specific jsonld_parts.append lines
        jsonld_append_lines = [
            (i, line.strip())
            for i, line in enumerate(content.split('\n'), 1)
            if 'jsonld_parts.append' in line and 'json.dumps' in line
        ]
        for lineno, line in jsonld_append_lines:
            violations.append(f"  Line {lineno}: {line}")

        if violations:
            pytest.fail(
                "Raw json.dumps found in JSON-LD section (use _safe_json_for_script):\n"
                + "\n".join(violations)
            )

    def test_jsonld_escapes_close_script_tag(self):
        """JSON-LD output must not contain literal </script>."""
        data = {
            "race": {
                "name": 'Evil Race</script><script>alert(1)',
                "slug": "evil-race",
                "display_name": 'Evil Race</script><script>alert(1)',
                "tagline": "Test XSS prevention",
                "fondo_rating": {
                    "overall_score": 50, "tier": 3, "tier_label": "TIER 3",
                    "logistics": 3, "length": 3, "technicality": 3,
                    "elevation": 3, "climate": 3, "altitude": 1, "adventure": 3,
                    "prestige": 2, "race_quality": 3, "experience": 3,
                    "community": 3, "field_depth": 2, "value": 3, "expenses": 3,
                },
                "vitals": {
                    "location": "Test City",
                    "date_specific": "2026: June 15",
                    "distance_mi": 100,
                    "elevation_ft": 5000,
                },
                "biased_opinion_ratings": {},
                "course_description": {},
                "history": {},
                "logistics": {},
                "final_verdict": {},
            }
        }
        rd = normalize_race_data(data)
        page_html = generate_page(rd)
        # The page should NOT contain literal </script> inside JSON-LD blocks
        # (the safe serializer replaces </ with <\/)
        jsonld_blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>',
            page_html, re.DOTALL
        )
        assert len(jsonld_blocks) > 0, "No JSON-LD blocks found in output"
        for block in jsonld_blocks:
            assert '</script>' not in block, (
                f"JSON-LD block contains literal </script>: {block[:200]}"
            )


class TestGoalCard:
    """Year-round race-page goal card, road build of Gravel God's
    build_goal_card (PR #397): a small interactive card under the ratings
    spine linking into /goals/. Which of the 4 time-window states shows is
    computed in the browser from the race's real date, not at build time."""

    def test_links_to_goals_page_with_race_attribution(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert f"{neo.SITE_BASE_URL}/goals/?src=race&race=test-gravel-100" in html

    def test_hidden_by_default(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert '<section class="rl-goal-card" id="goal-card" data-measure-section="goal-card" hidden>' in html

    def test_state_is_computed_client_side_not_build_time(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert "rlGoalCardCompute(D.startISO, D.endISO, todayISO)" in html
        assert "card.hidden = false" in html
        assert '"2026-06-15"' not in html.split("<script>")[0]

    def test_fires_goal_hero_click_on_button_tap(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert 'gtag("event", "goal_hero_click", { src: "race", race_slug: D.slug, goal_type: goalType })' in html

    def test_fires_on_cta_click_too(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert 'posterCta.addEventListener("click", function() {' in html
        assert "fireClick(lastGoalType)" in html

    def test_never_fires_on_load_or_a_timer(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert "setInterval" not in html
        assert "setTimeout" not in html
        assert html.count("goal_hero_click") == 1

    def test_today_uses_the_visitors_local_date_not_utc(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert 'now.getFullYear() + "-"' in html
        assert 'now.getMonth() + 1' in html
        assert 'now.getDate()' in html
        assert "now.getUTCFullYear()" not in html
        assert "now.getUTCMonth()" not in html
        assert "now.getUTCDate()" not in html

    def test_post_state_poster_label_makes_no_date_claim(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert neo.GOAL_CARD_COPY["poster_label_post"] in html
        assert 'var labelTpl = isPost ? COPY.poster_label_post : COPY.poster_label;' in html

    def test_static_data_is_embedded_with_the_script_safe_json_helper(self):
        import inspect
        from generate_neo_brutalist import build_goal_card as bgc
        src = inspect.getsource(bgc)
        assert "_safe_json_for_script(static_data)" in src
        assert "_safe_json_for_script(GOAL_CARD_COPY)" in src
        assert "json.dumps(" not in src

    def test_no_innerhtml(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert "innerHTML" not in html

    def test_buttons_are_real_buttons_not_divs(self, normalized_data):
        html = build_goal_card(normalized_data)
        for goal in ("finish", "beat_time", "race_it", "same", "bigger"):
            assert f'<button type="button" class="rl-goal-card-btn" data-goal="{goal}"' in html

    def test_poster_has_aria_live(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert 'id="rl-goal-card-poster-wrap" hidden aria-live="polite"' in html

    def test_poster_canvas_sizes_to_the_goal_line_not_a_fixed_box(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert "canvas.height = H;" in html
        assert "lines.length * 40" in html
        assert "var W = canvas.width, H = canvas.height, pad = 28;" not in html

    def test_no_html_entity_arrow_that_would_double_escape(self, normalized_data):
        """A literal "&rarr;" in GOAL_CARD_COPY double-escapes through esc()
        into the visible text "&rarr;" instead of an arrow — caught by
        screenshot review of the shipped card. The copy must use the real
        unicode arrow character."""
        html = build_goal_card(normalized_data)
        assert "&rarr;" not in html
        assert "→" in html

    def test_card_sits_after_ratings_before_custom_plan(self, normalized_data):
        html = generate_page(normalized_data)
        ratings_pos = html.index('data-measure-section="rating"')
        card_pos = html.index('data-measure-section="goal-card"')
        plan_pos = html.index('data-measure-section="custom-plan"')
        assert ratings_pos < card_pos < plan_pos

    def test_suppressed_when_not_running(self, sample_race_data):
        sample_race_data["race"]["eligibility"] = {"status": "defunct"}
        rd = normalize_race_data(sample_race_data)
        html = generate_page(rd, [])
        assert 'data-measure-section="goal-card"' not in html

    def test_suppressed_when_plan_source_blocked(self, sample_race_data):
        sample_race_data["race"]["training_plan_clearance"] = {"status": "source_blocked"}
        rd = normalize_race_data(sample_race_data)
        html = generate_page(rd, [])
        assert 'data-measure-section="goal-card"' not in html

    def test_hidden_entirely_when_date_is_tbd(self, sample_race_data):
        sample_race_data["race"]["vitals"]["date_specific"] = "2026: TBD"
        rd = normalize_race_data(sample_race_data)
        assert build_goal_card(rd) == ""

    def test_hidden_entirely_when_date_is_empty(self, sample_race_data):
        sample_race_data["race"]["vitals"].pop("date_specific", None)
        rd = normalize_race_data(sample_race_data)
        assert build_goal_card(rd) == ""

    def test_prep_kit_link_target(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert 'href="/race/test-gravel-100/prep-kit/"' in html

    def test_copy_dict_is_the_single_source_for_all_strings(self, normalized_data):
        html = build_goal_card(normalized_data)
        for state in ("far", "near", "week", "post"):
            assert neo.GOAL_CARD_COPY[state]["headline"] in html
        for goal_type, line in neo.GOAL_CARD_COPY["goal_lines"].items():
            assert line in html

    def test_freshness_line_shown_when_data_has_it(self, sample_race_data):
        sample_race_data["race"]["research_metadata"] = {"last_verified": "2026-03-03"}
        rd = normalize_race_data(sample_race_data)
        html = build_goal_card(rd)
        assert "Details last checked March 3, 2026" in html

    def test_no_freshness_line_when_data_lacks_it(self, normalized_data):
        html = build_goal_card(normalized_data)
        assert "rl-goal-card-freshness" not in html

    def test_hidden_attribute_css_overrides_are_not_lost(self):
        """A real bug on the Gravel God side (caught by screenshotting the
        far state): the buttons container and the prep-kit link each set an
        explicit CSS `display` (flex / inline-block) for layout, which —
        without a `[hidden]` override — beats the browser's default
        `[hidden] { display: none }` rule and shows them even while their
        `hidden` attribute is true. sol review, 2026-09-27: ported here."""
        css = neo.get_page_css()
        assert ".rl-goal-card-buttons[hidden]" in css
        assert ".rl-goal-card-prep-link[hidden]" in css

    def test_poster_colors_come_from_brand_tokens_not_hardcoded_hex(self, normalized_data):
        # sol review, 2026-09-27: CLAUDE.md requires generators to source
        # colors from brand_tokens.COLORS, never hand-typed hex. The token
        # values happen to equal the same hex today, so this checks the
        # SOURCE (no placeholder left, drawn from build_goal_card's own
        # replace() call), not that the hex string is absent.
        import inspect
        from brand_tokens import COLORS
        assert "__GOAL_CARD_INK__" not in GOAL_CARD_STATE_JS  # sanity: not left in the state fn
        src = inspect.getsource(build_goal_card)
        assert "COLORS['near_black']" in src
        assert "COLORS['cool_white']" in src
        assert "COLORS['signal_red']" in src
        html = build_goal_card(normalized_data)
        # These token values happen to equal the same hex the old hardcoded
        # literal used, so a byte-identical render is expected and correct
        # — the point is that the source now reads it from COLORS (checked
        # above), so a future token change updates this automatically.
        assert json.dumps(COLORS["near_black"]) in html
        assert json.dumps(COLORS["cool_white"]) in html
        assert json.dumps(COLORS["signal_red"]) in html


class TestGoalCardStateMath:
    """The state math (which of the 4 windows, the day count, the weekday,
    the display date) is the literal JS the browser runs — run through
    Node with a frozen "today" rather than re-implemented in Python, so a
    passing test actually pins the deployed logic. Ported from Gravel God's
    equivalent test (sol review, 2026-09-27)."""

    NODE = shutil.which("node")

    @staticmethod
    def _compute(start_iso, end_iso, today_iso):
        script = (
            GOAL_CARD_STATE_JS
            + '\nconsole.log(JSON.stringify(rlGoalCardCompute('
            + f'{json.dumps(start_iso)}, {json.dumps(end_iso)}, {json.dumps(today_iso)})));'
        )
        result = subprocess.run(
            ["node", "-e", script], capture_output=True, text=True, check=True
        )
        return json.loads(result.stdout.strip())

    @pytest.mark.skipif(NODE is None, reason="node not installed")
    @pytest.mark.parametrize(
        ("start_iso", "end_iso", "today_iso", "expected_state"),
        [
            ("2026-12-24", "2026-12-24", "2026-09-24", "far"),    # 91 days out
            ("2026-12-23", "2026-12-23", "2026-09-24", "near"),   # 90 days out (boundary)
            ("2026-10-02", "2026-10-02", "2026-09-24", "near"),   # 8 days out (boundary)
            ("2026-10-01", "2026-10-01", "2026-09-24", "week"),   # 7 days out (boundary)
            ("2026-09-24", "2026-09-24", "2026-09-24", "week"),   # race day itself
            ("2026-09-23", "2026-09-23", "2026-09-24", "post"),   # 1 day ago (boundary)
            ("2026-07-26", "2026-07-26", "2026-09-24", "post"),   # 60 days ago (boundary)
            ("2026-07-25", "2026-07-25", "2026-09-24", "hidden"),  # 61 days ago (boundary)
            ("not-a-date", "not-a-date", "2026-09-24", "hidden"),  # unparseable
            # Multi-day event: started before today, ends after today.
            ("2026-09-21", "2026-09-25", "2026-09-24", "week"),
            # Multi-day event ending exactly today: still running, not "post".
            ("2026-09-20", "2026-09-24", "2026-09-24", "week"),
            # Multi-day event that ended yesterday: post, counted from END
            # date (1 day since it wrapped up), not from the start date.
            ("2026-09-18", "2026-09-23", "2026-09-24", "post"),
        ],
    )
    def test_state_boundaries(self, start_iso, end_iso, today_iso, expected_state):
        assert self._compute(start_iso, end_iso, today_iso)["state"] == expected_state

    @pytest.mark.skipif(NODE is None, reason="node not installed")
    def test_multiday_post_days_counts_from_end_not_start(self):
        result = self._compute("2026-09-18", "2026-09-23", "2026-09-24")
        assert result["days"] == "1 day"  # 1 day since it ENDED, not 6 since it started

    @pytest.mark.skipif(NODE is None, reason="node not installed")
    def test_singular_day_is_not_pluralized(self):
        assert self._compute("2026-09-23", "2026-09-23", "2026-09-24")["days"] == "1 day"

    @pytest.mark.skipif(NODE is None, reason="node not installed")
    def test_plural_days(self):
        assert self._compute("2026-08-25", "2026-08-25", "2026-09-24")["days"] == "30 days"

    @pytest.mark.skipif(NODE is None, reason="node not installed")
    def test_weekday_is_the_races_weekday_not_todays(self):
        # 2026-09-26 is a Saturday
        assert self._compute("2026-09-26", "2026-09-26", "2026-09-24")["weekday"] == "Saturday"


def test_road_plan_offer_is_the_custom_plan_not_the_tp_ladder():
    # Matti, Sep 28: road race pages sell the pipeline-built custom plan
    # (Start my custom plan -> /questionnaire/), not the TP catalog ladder.
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent / "wordpress"))
    import generate_neo_brutalist as g
    assert g.PLAN_LADDER_ENABLED is False

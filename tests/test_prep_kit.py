"""Regression tests for Roadie Labs prep kit generation (Phase 1B).

Verifies authentic road cycling tire recommendations, BRR road-bike-reviews URLs,
absence of dead /tires/ links, and race query-param attribution on the footer CTA.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wordpress"))

import generate_prep_kit as pk  # noqa: E402


@pytest.fixture(scope="module")
def guide_sections():
    return pk.load_guide_sections()


@pytest.mark.parametrize("slug", ["maratona-dles-dolomites", "paris-roubaix-challenge"])
def test_prep_kit_road_credibility_and_links(slug: str, guide_sections):
    data_file = ROOT / "race-data" / f"{slug}.json"
    rd = pk.load_race_data(data_file)
    raw = pk.load_raw_training_data(data_file)
    html = pk.generate_prep_kit_page(rd, raw, guide_sections)

    # Zero fake/gravel tire leaks or broken BRR path
    assert "RoadKing" not in html
    assert "cx-road-reviews" not in html
    assert "smooth road roads" not in html
    assert "Terra Speed" not in html
    assert "G-One" not in html
    assert "Swampero" not in html
    assert "Pathfinder Pro" not in html
    assert "45mm+" not in html

    # Zero dead /tires/ or /fueling-methodology links
    assert "/tires/" not in html
    assert "/fueling-methodology" not in html

    # Authentic BRR road-bike-reviews links present
    assert "https://www.bicyclerollingresistance.com/road-bike-reviews" in html

    # Bottom CTA points to Endure with tailored race handoff and prep-kit attribution
    assert 'class="rl-pk-btn rl-pk-btn--primary"' in html
    assert f"https://endurelabs.app/sign-up?race={slug}&amp;" in html
    assert "utm_medium=prep-kit" in html


def test_maratona_gets_road_tarmac_tires(guide_sections):
    data_file = ROOT / "race-data" / "maratona-dles-dolomites.json"
    rd = pk.load_race_data(data_file)
    raw = pk.load_raw_training_data(data_file)
    html = pk.build_tire_recommendation(raw, rd)

    assert "28-32mm" in html or "28-30mm" in html
    assert "Continental Grand Prix 5000" in html
    assert "Vittoria Corsa Pro" in html


def test_paris_roubaix_gets_cobbles_road_tires(guide_sections):
    data_file = ROOT / "race-data" / "paris-roubaix-challenge.json"
    rd = pk.load_race_data(data_file)
    raw = pk.load_raw_training_data(data_file)
    html = pk.build_tire_recommendation(raw, rd)

    assert "30-34mm" in html
    assert "Challenge Strada Bianca Pro HTLR 30" in html
    assert "Continental Grand Prix 5000" in html

"""Dynamic race-specific Endure sign-up links on Roadie Labs race pages."""
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wordpress"))

import endure_offer as offer  # noqa: E402
from generate_neo_brutalist import generate_page, normalize_race_data  # noqa: E402

TODAY = date(2026, 11, 29)

FLAGSHIP_SAMPLE = (
    "triple-bypass", "letape-du-tour", "maratona-dles-dolomites",
    "la-marmotte", "paris-roubaix-challenge", "alpe-dhuzes",
)


def _race(slug):
    return json.loads((ROOT / "race-data" / f"{slug}.json").read_text())["race"]


def test_link_carries_exactly_the_params_endure_reads():
    url = urlparse(offer.endure_plan_url(_race("triple-bypass"), TODAY))
    assert (url.scheme, url.netloc, url.path) == ("https", "endurelabs.app", "/sign-up")
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q == {
        "race": "triple-bypass",
        "race_name": _race("triple-bypass")["name"],
        "race_date": "2027-07-10",
        "distance_mi": "118",
        "elevation_ft": "10800",
        "discipline": "road",
        "utm_source": "roadie-labs",
        "utm_medium": "race-page",
        "utm_campaign": "endure_plan",
    }


def test_dynamic_eligibility_covers_confirmed_future_road_races_beyond_original_15():
    eligible = []
    for path in sorted((ROOT / "race-data").glob("*.json")):
        race = json.loads(path.read_text())["race"]
        url = offer.endure_plan_url(race, TODAY)
        if url:
            eligible.append(race["slug"])
            when = date.fromisoformat(parse_qs(urlparse(url).query)["race_date"][0])
            assert TODAY < when <= date(2028, 11, 28), race["slug"]
    assert len(eligible) > 50
    assert "alpe-dhuzes" in eligible


def test_no_link_for_defunct_cancelled_mtb_unsure_dates_or_missing_distance():
    assert offer.endure_plan_url(_race("aids-lifecycle"), TODAY) is None
    assert offer.endure_plan_url(_race("ford-ridelondon"), TODAY) is None
    assert offer.endure_plan_url(_race("rift-valley-odyssey"), TODAY) is None

    r = _race("triple-bypass")
    for text in ["2027: TBD", "2027: July 10 (PATTERN ESTIMATE)", "2027: July 10-12", "July 10", "2026: July 10"]:
        r2 = {**r, "vitals": {**r["vitals"], "date_specific": text}}
        assert offer.endure_plan_url(r2, TODAY) is None, text
    assert offer.endure_plan_url(r, date(2027, 7, 10)) is None
    r_no_dist = {**r, "vitals": {**r["vitals"], "distance_mi": None}}
    assert offer.endure_plan_url(r_no_dist, TODAY) is None


def test_upcoming_road_races_emit_endure_link_from_normalized_page_data():
    for slug in FLAGSHIP_SAMPLE:
        rd = normalize_race_data({"race": _race(slug)})
        assert offer.endure_plan_url(rd, TODAY), slug


def test_eligible_race_page_promotes_endure_primary_and_defunct_omits_it():
    html_eligible = generate_page(normalize_race_data({"race": _race("triple-bypass")}))
    assert 'data-cta="endure_plan"' in html_eligible
    assert "race=triple-bypass" in html_eligible
    assert "discipline=road" in html_eligible
    assert offer.ENDURE_RACE_CTA.upper() in html_eligible
    assert "utm_medium=sticky-bar" in html_eligible

    html_defunct = generate_page(normalize_race_data({"race": _race("aids-lifecycle")}))
    assert 'data-cta="endure_plan"' not in html_defunct

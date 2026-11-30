"""Race-specific Endure sign-up links on Roadie Labs beta race pages."""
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


def test_every_listed_road_race_builds_a_valid_link_in_2_year_window():
    assert 10 <= len(offer.ENDURE_PLAN_RACES) <= 20
    for slug in offer.ENDURE_PLAN_RACES:
        url = offer.endure_plan_url(_race(slug), TODAY)
        assert url, slug
        when = date.fromisoformat(parse_qs(urlparse(url).query)["race_date"][0])
        assert TODAY < when <= date(2028, 11, 28), slug


def test_no_link_for_unlisted_races_unsure_dates_or_missing_vitals():
    assert offer.endure_plan_url(_race("alpe-dhuzes"), TODAY) is None
    r = _race("triple-bypass")
    for text in ["2027: TBD", "2027: July 10 (PATTERN ESTIMATE)", "2027: July 10-12", "July 10", "2026: July 10"]:
        r2 = {**r, "vitals": {**r["vitals"], "date_specific": text}}
        assert offer.endure_plan_url(r2, TODAY) is None, text
    assert offer.endure_plan_url(r, date(2027, 7, 10)) is None
    for key in ("distance_mi", "elevation_ft"):
        r3 = {**r, "vitals": {**r["vitals"], key: None}}
        assert offer.endure_plan_url(r3, TODAY) is None, key


def test_listed_road_races_emit_endure_link_from_normalized_page_data():
    for slug in offer.ENDURE_PLAN_RACES:
        rd = normalize_race_data({"race": _race(slug)})
        assert offer.endure_plan_url(rd, TODAY), slug


def test_beta_race_page_renders_endure_link_and_unlisted_omits_it():
    html_beta = generate_page(normalize_race_data({"race": _race("triple-bypass")}))
    assert 'data-cta="endure_plan"' in html_beta
    assert "race=triple-bypass" in html_beta
    assert "discipline=road" in html_beta
    assert offer.ENDURE_PLAN_COPY in html_beta

    html_unlisted = generate_page(normalize_race_data({"race": _race("alpe-dhuzes")}))
    assert 'data-cta="endure_plan"' not in html_unlisted
    assert offer.ENDURE_PLAN_COPY not in html_unlisted

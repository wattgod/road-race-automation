"""
Cross-cutting data quality tests for race-data/*.json profiles.

Catches recurring issues from batch generation:
- Malformed slugs, dates, suffering zones
- Sponsor names in race names
- Self-referencing alternative slugs
- Coordinate plausibility
- Discipline mismatches
"""

import json
import re
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RACE_DATA_DIR = ROOT / "race-data"
CONFIG_PATH = ROOT / "config" / "dimensions.json"
RACE_INDEX_PATH = ROOT / "web" / "race-index.json"


def get_all_profiles():
    """Load all race profiles as (filename, slug, data) tuples."""
    profiles = []
    for f in sorted(RACE_DATA_DIR.glob("*.json")):
        with open(f) as fh:
            data = json.load(fh)
        profiles.append((f.name, f.stem, data))
    return profiles


class TestSlugFormat:
    """Slugs must be URL-safe."""

    def test_all_slugs_are_url_safe(self):
        """Slugs must match ^[a-z0-9-]+$ — no accents, spaces, uppercase."""
        pattern = re.compile(r'^[a-z0-9-]+$')
        violations = []
        for fname, slug, data in get_all_profiles():
            race = data.get("race", data)
            json_slug = race.get("slug", "")
            if not pattern.match(json_slug):
                violations.append(f"  {fname}: slug={json_slug!r}")
            if not pattern.match(slug):
                violations.append(f"  {fname}: filename slug={slug!r}")

        if violations:
            pytest.fail(
                f"{len(violations)} non-URL-safe slugs:\n" + "\n".join(violations)
            )


class TestDateFormat:
    """date_specific must follow expected patterns."""

    def test_date_specific_format(self):
        """Every date_specific must match one of the accepted formats.

        Accepted:
        - 'YYYY: Month Day' (standard)
        - 'Month Day, YYYY' (US-style)
        - Placeholder text like 'Check ... for date', 'TBD', 'Paused', etc.
        - Status notes like 'Event cancelled', 'Status: UNCERTAIN'
        """
        # Patterns that indicate valid date content
        valid_patterns = [
            re.compile(r'^\d{4}:\s+\w+'),                     # 2026: June 15
            re.compile(r'^\d{4}\s+\w+'),                       # 2026 Arizona: ...
            re.compile(r'^[A-Z][a-z]+ \d{1,2},? \d{4}'),      # June 15, 2026
            re.compile(r'^[A-Z][a-z]+ \d{1,2}[-–]'),          # June 15-17
            re.compile(r'(?i)^check\b'),                       # Check official website
            re.compile(r'(?i)\b(tbd|paused|cancelled|canceled|uncertain|no future|final)\b'),
            re.compile(r'(?i)^(event|status)'),                # Event cancelled, Status: ...
            re.compile(r'(?i)^self-scheduled'),                # Self-scheduled events
            # Honest-register statuses (Jul 2026 editorial campaign):
            re.compile(r'(?i)\b(revival announced|not yet announced|no confirmed edition|rescheduled|one edition ever held)\b'),
            re.compile(r'(?i)^(sportive ride|classic three-day format)\b'),
            re.compile(r'(?i)^(no \d{4} edition|last (confirmed |completed )?(edition|held)|\d{4} (event|edition|adult edition)|\d{1,2}(st|nd|rd|th) edition)\b'),
            re.compile(r'(?i)\b(postponed|not take place|never revived)\b'),
            re.compile(r'(?i)\b(sunday|saturday|friday|monday|tuesday|wednesday|thursday),\s+\w+\s+\d{1,2},?\s+\d{4}'),
            re.compile(r'(?i)^(defunct|discontinued|dormant|unannounced|unconfirmed|suspended|no fixed date|most recent confirmed edition)\b'),
            re.compile(r'(?i)^(friday|saturday|sunday|monday|tuesday|wednesday|thursday),\s'),
            re.compile(r'(?i)\b(defunct|discontinued|dormant|noncompetitive)\b'),
        ]
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            vitals = race.get("vitals", {})
            ds = vitals.get("date_specific", "")
            if not ds or not isinstance(ds, str):
                continue
            ds = ds.strip()
            if not ds:
                continue
            if any(p.search(ds) for p in valid_patterns):
                continue
            violations.append(f"  {fname}: date_specific={ds!r}")

        if violations:
            pytest.fail(
                f"{len(violations)} date_specific values with unexpected format:\n"
                + "\n".join(violations)
            )

    def test_no_boolean_in_date_specific(self):
        """date_specific must be a string, not True/False/None."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            vitals = race.get("vitals", {})
            ds = vitals.get("date_specific")
            if ds is None:
                continue
            if not isinstance(ds, str):
                violations.append(f"  {fname}: date_specific={ds!r} (type={type(ds).__name__})")

        if violations:
            pytest.fail(
                f"{len(violations)} date_specific values with wrong type:\n"
                + "\n".join(violations)
            )


class TestSufferingZones:
    """Suffering zones must be valid and ordered."""

    def test_suffering_zones_have_required_fields(self):
        """Each zone must be a non-empty string (Roadie canonical) or a dict with label+desc."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            zones = race.get("course_description", {}).get("suffering_zones", [])
            for i, zone in enumerate(zones):
                if isinstance(zone, str):
                    if not zone.strip():
                        violations.append(f"  {fname}: zone[{i}] is an empty string")
                    continue
                if not isinstance(zone, dict):
                    violations.append(f"  {fname}: zone[{i}] must be str or dict, got {type(zone).__name__}")
                    continue
                has_label = any(k in zone for k in ("label", "name", "named_section", "stage", "event"))
                has_desc = any(k in zone for k in ("desc", "description", "survival_strategy"))
                missing = []
                if not has_label:
                    missing.append("label (label/name)")
                if not has_desc:
                    missing.append("desc (desc/description)")
                if missing:
                    violations.append(f"  {fname}: zone[{i}] missing {missing}")

        if violations:
            pytest.fail(
                f"{len(violations)} suffering zones with missing fields:\n"
                + "\n".join(violations)
            )

    def test_suffering_zones_ordered_by_distance(self):
        """Structured dict zones with mile/km markers must be in ascending distance order."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            zones = race.get("course_description", {}).get("suffering_zones", [])
            distances = []
            for zone in zones:
                if not isinstance(zone, dict):
                    continue
                m = zone.get("mile") or zone.get("miles") or zone.get("km") or zone.get("distance_km")
                if m is not None and isinstance(m, (int, float)):
                    distances.append(m)
            if distances != sorted(distances):
                violations.append(f"  {fname}: distances={distances}")

        if violations:
            pytest.fail(
                f"{len(violations)} profiles with out-of-order suffering zones:\n"
                + "\n".join(violations)
            )


class TestAlternativeSlugs:
    """Alternative slug references must be valid."""

    def test_alternative_slugs_not_self_referencing(self):
        """A race's alternative_slugs must not contain its own slug."""
        violations = []
        for fname, slug, data in get_all_profiles():
            race = data.get("race", data)
            alts = race.get("alternative_slugs", [])
            if not isinstance(alts, list):
                continue
            if slug in alts:
                violations.append(f"  {fname}: self-references in alternative_slugs")

        if violations:
            pytest.fail(
                f"{len(violations)} profiles with self-referencing alternative_slugs:\n"
                + "\n".join(violations)
            )

    def test_alternative_slugs_reference_existing_races(self):
        """Alt slugs must point to real race-data files."""
        all_slugs = {f.stem for f in RACE_DATA_DIR.glob("*.json")}
        missing_refs = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            alts = race.get("alternative_slugs", [])
            if not isinstance(alts, list):
                continue
            for alt in alts:
                if alt not in all_slugs:
                    missing_refs.append(f"  {fname}: alt slug {alt!r} has no matching file")

        if missing_refs:
            pytest.fail(
                f"{len(missing_refs)} alternative_slugs reference non-existent races:\n"
                + "\n".join(missing_refs)
            )


class TestCoordinates:
    """Coordinates must be plausible."""

    def test_coordinate_plausibility(self):
        """When lat/lng present, lat in [-90,90], lng in [-180,180]."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            vitals = race.get("vitals", {})
            lat = vitals.get("lat")
            lng = vitals.get("lng")
            if lat is not None and isinstance(lat, (int, float)):
                if not (-90 <= lat <= 90):
                    violations.append(f"  {fname}: lat={lat} out of range [-90,90]")
            if lng is not None and isinstance(lng, (int, float)):
                if not (-180 <= lng <= 180):
                    violations.append(f"  {fname}: lng={lng} out of range [-180,180]")

        if violations:
            pytest.fail(
                f"{len(violations)} profiles with implausible coordinates:\n"
                + "\n".join(violations)
            )


class TestRaceNameQuality:
    """Race names must be clean."""

    def test_no_sponsor_names_in_race_name(self):
        """Race names must not contain | (catches 'Sponsor | Race Name' pattern)."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            name = race.get("name", "")
            if "|" in name:
                violations.append(f"  {fname}: name={name!r}")

        if violations:
            pytest.fail(
                f"{len(violations)} race names contain '|' (likely sponsor prefix):\n"
                + "\n".join(violations)
            )


class TestDisciplineConsistency:
    """Discipline values must be consistent across sections."""

    def test_discipline_matches_between_rating_and_vitals(self):
        """If both fondo_rating.discipline and vitals.discipline exist, they must match."""
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            rating_disc = race.get("fondo_rating", {}).get("discipline")
            vitals_disc = race.get("vitals", {}).get("discipline")
            if rating_disc and vitals_disc and rating_disc != vitals_disc:
                violations.append(
                    f"  {fname}: rating.discipline={rating_disc!r} != vitals.discipline={vitals_disc!r}"
                )

        if violations:
            pytest.fail(
                f"{len(violations)} profiles with discipline mismatch:\n"
                + "\n".join(violations)
            )


class TestRoadieSchemaIntegrity:
    """Enforce Roadie Labs canonical 14-dimension schema, disciplines, and copy hygiene."""

    GG_LEGACY_KEYS = (
        "gravel_god_rating",
        "length",
        "technicality",
        "elevation",
        "climate",
        "race_quality",
        "experience",
        "community",
        "adventure",
    )
    BRAND_LEAK_MARKERS = ("gravel god", "gravelgod", "unbound")
    REFUSAL_MARKERS = (
        "i cannot",
        "i'm unable",
        "as an ai",
        "i don't have access",
        "cannot verify",
        "unable to provide",
    )

    def test_all_disciplines_valid_roadie_disciplines(self):
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        valid_disciplines = set(cfg["disciplines"])
        violations = []
        for fname, _, data in get_all_profiles():
            disc = data.get("race", data).get("fondo_rating", {}).get("discipline")
            if disc not in valid_disciplines:
                violations.append(f"  {fname}: discipline={disc!r} (allowed: {sorted(valid_disciplines)})")
        assert not violations, "Invalid disciplines:\n" + "\n".join(violations)

    def test_all_profiles_have_14_roadie_dimensions_and_no_gg_keys(self):
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        canonical_dims = [d["key"] for d in cfg["dimensions"]]
        assert len(canonical_dims) == 14

        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            if "gravel_god_rating" in race:
                violations.append(f"  {fname}: has legacy gravel_god_rating block")
            rating = race.get("fondo_rating", {})
            for dim in canonical_dims:
                val = rating.get(dim)
                if not isinstance(val, (int, float)) or not (1 <= val <= 5):
                    violations.append(f"  {fname}: fondo_rating.{dim}={val!r}")
            for legacy_k in self.GG_LEGACY_KEYS:
                if legacy_k in rating:
                    violations.append(f"  {fname}: fondo_rating contains GG legacy key {legacy_k!r}")
        assert not violations, "Schema violations:\n" + "\n".join(violations)

    def test_no_gravel_god_brand_leaks_in_ratings_or_index(self):
        violations = []
        for fname, _, data in get_all_profiles():
            bor = data.get("race", data).get("biased_opinion_ratings") or {}
            for dim, entry in bor.items():
                exp = (entry.get("explanation") or "") if isinstance(entry, dict) else ""
                low = exp.lower()
                for marker in self.BRAND_LEAK_MARKERS:
                    if marker in low:
                        violations.append(f"  {fname}: biased_opinion_ratings.{dim} contains {marker!r}")

        index = json.loads(RACE_INDEX_PATH.read_text(encoding="utf-8"))
        for row in index:
            low = json.dumps(row).lower()
            for marker in self.BRAND_LEAK_MARKERS:
                if marker in low:
                    violations.append(f"  race-index.json[{row.get('slug')}]: contains {marker!r}")

        assert not violations, "Gravel God brand leaks found:\n" + "\n".join(violations)

    def test_no_llm_refusal_strings_in_profiles_or_index(self):
        violations = []
        for fname, _, data in get_all_profiles():
            race = data.get("race", data)
            candidates = [
                ("tagline", race.get("tagline", "")),
                ("biased_opinion.summary", (race.get("biased_opinion") or {}).get("summary", "")),
                ("final_verdict.one_liner", (race.get("final_verdict") or {}).get("one_liner", "")),
                ("final_verdict.should_you_race", (race.get("final_verdict") or {}).get("should_you_race", "")),
            ]
            for dim, entry in (race.get("biased_opinion_ratings") or {}).items():
                if isinstance(entry, dict):
                    candidates.append((f"biased_opinion_ratings.{dim}", entry.get("explanation", "")))
            for field, text in candidates:
                if isinstance(text, str):
                    low = text.lower()
                    for marker in self.REFUSAL_MARKERS:
                        if marker in low:
                            violations.append(f"  {fname}: {field} contains refusal {marker!r}")

        index = json.loads(RACE_INDEX_PATH.read_text(encoding="utf-8"))
        for row in index:
            low = json.dumps(row).lower()
            for marker in self.REFUSAL_MARKERS:
                if marker in low:
                    violations.append(f"  race-index.json[{row.get('slug')}]: contains refusal {marker!r}")

        assert not violations, "LLM refusal strings found:\n" + "\n".join(violations)


class TestRealRoadieFixtures:
    """Verify invariants on canonical real Roadie Labs race profiles."""

    REAL_FIXTURES = (
        "maratona-dles-dolomites",
        "letape-du-tour",
        "strade-bianche-gran-fondo",
        "eroica-dolomiti",
        "cape-town-cycle-tour",
        "chasing-cancellara-bern-zermatt",
        "paris-roubaix-challenge",
    )

    @pytest.mark.parametrize("slug", REAL_FIXTURES)
    def test_real_roadie_profile_invariants(self, slug: str):
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        canonical_dims = set(d["key"] for d in cfg["dimensions"])
        valid_disciplines = set(cfg["disciplines"])

        path = RACE_DATA_DIR / f"{slug}.json"
        assert path.exists(), f"Missing fixture profile: {slug}.json"
        race = json.loads(path.read_text(encoding="utf-8"))["race"]

        rating = race["fondo_rating"]
        assert rating["discipline"] in valid_disciplines
        assert canonical_dims.issubset(rating.keys())

        zones = race["course_description"]["suffering_zones"]
        assert zones and all(isinstance(z, str) and z.strip() for z in zones)

        bor = race.get("biased_opinion_ratings")
        if bor is not None:
            assert set(bor.keys()).issubset(canonical_dims)

    def test_fixture_polarity_and_surface_values(self):
        strade = json.loads((RACE_DATA_DIR / "strade-bianche-gran-fondo.json").read_text(encoding="utf-8"))["race"]
        eroica = json.loads((RACE_DATA_DIR / "eroica-dolomiti.json").read_text(encoding="utf-8"))["race"]
        assert strade["fondo_rating"]["road_surface"] == 5
        assert eroica["fondo_rating"]["road_surface"] == 5

        cape = json.loads((RACE_DATA_DIR / "cape-town-cycle-tour.json").read_text(encoding="utf-8"))["race"]
        assert cape["fondo_rating"]["expenses"] == 5
        assert cape["fondo_rating"]["logistics"] == 5

        chasing = json.loads((RACE_DATA_DIR / "chasing-cancellara-bern-zermatt.json").read_text(encoding="utf-8"))["race"]
        assert chasing["fondo_rating"]["expenses"] == 1
        assert "biased_opinion_ratings" in chasing
        assert set(chasing["biased_opinion_ratings"].keys()) == {d["key"] for d in json.loads(CONFIG_PATH.read_text(encoding="utf-8"))["dimensions"]}

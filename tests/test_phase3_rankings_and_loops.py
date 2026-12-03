"""Phase 3B regression tests: scoring polarity, surface ratings, FAQ integrity, orphan cleanup, and CI auto-deploy."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RACE_DATA_DIR = ROOT / "race-data"
RACE_PACKS_DIR = ROOT / "web" / "race-packs"
WORKFLOWS_DIR = ROOT / ".github" / "workflows"

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "wordpress"))

from generate_methodology import generate_methodology_page  # noqa: E402
from generate_neo_brutalist import (  # noqa: E402
    build_faq_jsonld,
    build_visible_faq,
    normalize_race_data,
)
from recalculate_tiers import recalculate_race  # noqa: E402


STRADE_AND_EROICA_SLUGS = (
    "strade-bianche-gran-fondo",
    "leroica",
    "eroica-california",
    "eroica-cuba",
    "eroica-dolomiti",
    "eroica-germania",
    "eroica-hispania",
    "eroica-japan",
    "eroica-south-africa",
)

DEAD_GGC_WORKFLOWS = (
    "aggressive-process.yml",
    "auto-process-races.yml",
    "batch-process.yml",
    "fast-process-races.yml",
    "research-race.yml",
    "update-existing.yml",
)

ROBOTIC_PHRASES = (
    "sits at the top of the scale",
    "lands high on the scale",
    "lands in the middle of the scale",
    "lands low on the scale",
    "sits at the bottom of the scale",
)


class TestScoringPolarityAndSurfaceRatings:
    def test_strade_bianche_and_all_eroica_have_road_surface_5(self):
        for slug in STRADE_AND_EROICA_SLUGS:
            path = RACE_DATA_DIR / f"{slug}.json"
            assert path.exists(), f"Missing profile: {slug}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            rating = data["race"]["fondo_rating"]
            assert rating["road_surface"] == 5, (
                f"{slug}: expected road_surface == 5, got {rating['road_surface']}"
            )

    def test_dimensions_config_has_positive_polarity_for_expenses_and_logistics(self):
        cfg = json.loads((ROOT / "config" / "dimensions.json").read_text(encoding="utf-8"))
        dims = {d["key"]: d for d in cfg["dimensions"]}

        exp_rubric = dims["expenses"]["rubric"]
        assert "budget" in exp_rubric["5"].lower() or "<$300" in exp_rubric["5"]
        assert "premium destination" in exp_rubric["1"].lower() or "$2,000+" in exp_rubric["1"]

        log_rubric = dims["logistics"]["rubric"]
        assert "city center" in log_rubric["5"].lower() or "<30min" in log_rubric["5"]
        assert "remote mountain village" in log_rubric["1"].lower() or "3hr+" in log_rubric["1"]

        rs_rubric = dims["road_surface"]["rubric"]
        assert "smooth tarmac" in rs_rubric["1"].lower()
        assert "strade bianche" in rs_rubric["5"].lower()

    def test_methodology_page_reflects_positive_polarity(self):
        html = generate_methodology_page()
        assert "5 = easy city-center hub, 1 = remote mountain village" in html
        assert "5 = budget-friendly" in html
        assert "1 = premium destination $2,000+" in html

    def test_repaired_inverted_profiles_follow_positive_polarity(self):
        bz = json.loads(
            (RACE_DATA_DIR / "chasing-cancellara-bern-zermatt.json").read_text(encoding="utf-8")
        )["race"]
        assert bz["fondo_rating"]["expenses"] == 1
        assert bz["biased_opinion_ratings"]["expenses"]["score"] == 1

        ct = json.loads(
            (RACE_DATA_DIR / "cape-town-cycle-tour.json").read_text(encoding="utf-8")
        )["race"]
        assert ct["fondo_rating"]["expenses"] == 5
        assert ct["fondo_rating"]["logistics"] == 5

    def test_zero_score_or_tier_mismatches_across_all_profiles(self):
        profiles = sorted(RACE_DATA_DIR.glob("*.json"))
        assert len(profiles) == 422

        mismatches = []
        for path in profiles:
            data = json.loads(path.read_text(encoding="utf-8"))
            change = recalculate_race(copy.deepcopy(data), path.stem)
            if change["score_changed"] or change["tier_changed"]:
                mismatches.append(
                    f"{path.stem}: score {change['old_score']}->{change['overall_score']}, "
                    f"tier T{change['old_tier']}->T{change['new_tier']}"
                )
        assert not mismatches, "Score/tier mismatches found:\n" + "\n".join(mismatches)

    def test_race_index_matches_profile_scores_and_tiers(self):
        index = json.loads((ROOT / "web" / "race-index.json").read_text(encoding="utf-8"))
        by_slug = {row["slug"]: row for row in index}
        for slug in ("strade-bianche-gran-fondo", "cape-town-cycle-tour", "chasing-cancellara-bern-zermatt", "eroica-dolomiti"):
            rating = json.loads((RACE_DATA_DIR / f"{slug}.json").read_text(encoding="utf-8"))["race"]["fondo_rating"]
            assert by_slug[slug]["overall_score"] == rating["overall_score"]
            assert by_slug[slug]["tier"] == rating["tier"]


class TestFaqEditorialIntegrity:
    def test_maratona_faq_jsonld_has_no_robotic_madlibs(self):
        raw = json.loads(
            (RACE_DATA_DIR / "maratona-dles-dolomites.json").read_text(encoding="utf-8")
        )
        rd = normalize_race_data(raw)
        faq = build_faq_jsonld(rd)
        assert faq is not None
        assert faq["@type"] == "FAQPage"
        assert len(faq["mainEntity"]) >= 3

        serialized = json.dumps(faq)
        for phrase in ROBOTIC_PHRASES:
            assert phrase not in serialized, f"Robotic phrase leaked into FAQ JSON-LD: {phrase!r}"

        questions = [q["name"] for q in faq["mainEntity"]]
        assert any("How long is Maratona dles Dolomites" in q for q in questions)
        assert any("When and where is Maratona dles Dolomites" in q for q in questions)
        assert any("Should I race Maratona dles Dolomites?" == q for q in questions)

    def test_maratona_visible_faq_and_explanations_have_no_robotic_madlibs(self):
        raw = json.loads(
            (RACE_DATA_DIR / "maratona-dles-dolomites.json").read_text(encoding="utf-8")
        )
        rd = normalize_race_data(raw)
        visible_faq = build_visible_faq(rd)
        assert "rl-faq-item" in visible_faq
        for phrase in ROBOTIC_PHRASES:
            assert phrase not in visible_faq
        for dim, entry in rd["explanations"].items():
            assert entry["is_authored"] is False
            for phrase in ROBOTIC_PHRASES:
                assert phrase not in entry["explanation"], f"{dim}: {entry['explanation']}"


class TestOrphansAndCiHardening:
    def test_zero_orphan_race_packs(self):
        race_slugs = {p.stem for p in RACE_DATA_DIR.glob("*.json")}
        pack_slugs = {p.stem for p in RACE_PACKS_DIR.glob("*.json")}
        orphans = sorted(pack_slugs - race_slugs)
        assert orphans == [], f"Orphan race-packs found: {orphans}"
        assert race_slugs == pack_slugs

    def test_dead_ggc_workflows_removed(self):
        for wf in DEAD_GGC_WORKFLOWS:
            assert not (WORKFLOWS_DIR / wf).exists(), f"Dead workflow still present: {wf}"

    def test_auto_deploy_workflow_valid_and_dispatches_deploy_roadie_site(self):
        wf_path = WORKFLOWS_DIR / "auto-deploy.yml"
        assert wf_path.exists(), "Missing .github/workflows/auto-deploy.yml"
        raw = wf_path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw)

        # PyYAML parses top-level `on:` as boolean True in YAML 1.1
        triggers = parsed.get("on") or parsed.get(True)
        assert isinstance(triggers, dict)
        assert "push" in triggers
        assert "workflow_dispatch" in triggers
        assert triggers["push"]["branches"] == ["main"]

        paths = set(triggers["push"]["paths"])
        for required in ("race-data/**", "wordpress/**", "web/**", "config/**", "data/**"):
            assert required in paths, f"Missing auto-deploy path filter: {required}"

        assert parsed["permissions"] == {"contents": "read"}
        assert "secrets.GH_PAT" in raw
        assert "gh workflow run deploy-roadie-site.yml" in raw
        assert "--repo wattgod/gravel-race-automation" in raw
        assert "--ref main" in raw

    def test_test_workflow_hardened_with_pipefail_and_expanded_paths(self):
        wf_path = WORKFLOWS_DIR / "test.yml"
        raw = wf_path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw)

        triggers = parsed.get("on") or parsed.get(True)
        paths = set(triggers["push"]["paths"])
        for required in ("scripts/**", "tests/**", "wordpress/**", "race-data/**", "web/**", "config/**", "data/**"):
            assert required in paths, f"Missing test.yml push path: {required}"

        assert "set -o pipefail" in raw
        assert "python scripts/audit_citation_quality.py" in raw

    def test_weekly_date_recheck_opens_gated_prs_with_validation(self):
        wf_path = WORKFLOWS_DIR / "weekly-date-recheck.yml"
        assert wf_path.exists()
        raw = wf_path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw)

        assert parsed["permissions"] == {"contents": "write", "pull-requests": "write"}
        assert "persist-credentials: false" in raw
        assert "fact_check_profiles.py --auto-fix" in raw
        assert "generate_index.py" in raw
        assert "generate_race_dates.py" in raw
        assert "validate_profile.py --all" in raw
        assert "audit_fabricated_claims.py" in raw
        assert "validate_citations.py" in raw
        assert "gh pr create" in raw
        assert "gh issue create" not in raw
        assert "gh pr merge" not in raw

    def test_link_check_workflow_runs_offline_staged_check(self):
        wf_path = WORKFLOWS_DIR / "link-check.yml"
        assert wf_path.exists()
        raw = wf_path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw)

        assert parsed["permissions"] == {"contents": "read"}
        triggers = parsed.get("on") or parsed.get(True)
        assert "pull_request" in triggers
        assert "push" in triggers
        assert "schedule" in triggers
        assert "workflow_dispatch" in triggers
        assert "scripts/check_staged_links.py" in raw
        assert "generate_neo_brutalist.py --all" in raw

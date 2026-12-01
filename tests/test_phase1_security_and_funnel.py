"""Phase 1B regression tests: security hardening, funnel integrity, and copy hygiene."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wordpress"))
sys.path.insert(0, str(ROOT / "scripts"))


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── 1. Reflected DOM XSS in web/road-labs-search.js ───────────


def test_search_render_active_pills_uses_safe_dom_construction():
    src = (ROOT / "web" / "road-labs-search.js").read_text(encoding="utf-8")
    m = re.search(r"function renderActivePills\(\)\s*\{.*?\n  \}", src, re.DOTALL)
    assert m, "renderActivePills() not found in web/road-labs-search.js"
    body = m.group(0)

    assert "innerHTML" not in body
    assert "onclick=" not in body
    assert "document.createElement" in body
    assert "addEventListener" in body
    assert "rl-filter-pill" in body
    assert "rl-clear-all" in body


# ── 2. Defense-in-depth: _safe_json_for_script in 6 generators ─


@pytest.mark.parametrize(
    "rel_path",
    [
        "wordpress/generate_about.py",
        "wordpress/generate_coaching_apply.py",
        "wordpress/generate_courses_page.py",
        "wordpress/generate_methodology.py",
        "wordpress/generate_training_plans.py",
        "wordpress/generate_blog_index_page.py",
    ],
)
def test_generators_use_safe_json_for_script(rel_path: str):
    src = (ROOT / rel_path).read_text(encoding="utf-8")
    assert "_safe_json_for_script" in src
    assert "json.dumps(" not in src


# ── 2B. push_wordpress.py REMOTE_BASE validation + quoting ────


def test_push_wordpress_validates_and_quotes_remote_paths():
    pw = _load_module("push_wordpress_sec", "scripts/push_wordpress.py")

    assert pw._validate_remote_base("/home/customer/www/roadielabs.com/public_html") == (
        "/home/customer/www/roadielabs.com/public_html"
    )
    assert pw._validate_remote_base("~/www/roadielabs.com/public_html") == (
        "~/www/roadielabs.com/public_html"
    )

    for bad in [
        "/tmp/foo; rm -rf /",
        "/tmp/$(whoami)",
        "/tmp/with spaces",
        "/tmp/../etc",
        "relative/path",
        "",
    ]:
        with pytest.raises(ValueError):
            pw._validate_remote_base(bad)

    # Leading ~/ expands via $HOME rather than being suppressed by single quotes
    assert pw._quote_remote_path("~/www/roadielabs.com/public_html") == (
        '"$HOME/"www/roadielabs.com/public_html'
    )
    assert pw._quote_remote_path("~/my dir/sub") == '"$HOME/"\'my dir/sub\''
    assert pw._quote_remote_path("/srv/public_html/race") == "/srv/public_html/race"
    assert pw._quote_remote_path("/srv/a;b") == "'/srv/a;b'"


def test_push_wordpress_no_dead_gravel_redirects_or_unreachable_code():
    pw = _load_module("push_wordpress_clean", "scripts/push_wordpress.py")
    block = pw.REDIRECT_BLOCK
    for dead in [
        "unbound-gravel-200-race-guide",
        "^midsouth/?$",
        "gravel-god-the-midsouth",
        "dirty-kanza",
        "barry-roubaix-race-guide",
    ]:
        assert dead not in block, f"Dead Gravel God redirect still in REDIRECT_BLOCK: {dead}"

    # retire_stale_power_rankings must have no dead code after return
    src = (ROOT / "scripts" / "push_wordpress.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "retire_stale_power_rankings"
    )
    # Only docstring + single return statement
    non_doc = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    assert len(non_doc) == 1 and isinstance(non_doc[0], ast.Return)


# ── 2C. GitHub Actions explicit permissions ───────────────────


def test_all_github_workflows_declare_top_level_permissions():
    workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    assert workflows, "No workflow files found"
    missing = [
        wf.name
        for wf in workflows
        if not re.search(r"^permissions:", wf.read_text(encoding="utf-8"), re.M)
    ]
    assert not missing, f"Workflows missing top-level permissions: {missing}"


# ── 4. Homepage emits zero dead /guide/ links ─────────────────


def test_homepage_has_zero_dead_guide_links():
    import generate_homepage as hp

    race_index = json.loads((ROOT / "web" / "race-index.json").read_text(encoding="utf-8"))
    html = hp.generate_homepage(race_index)
    assert "/guide/" not in html
    assert hp.build_guide_preview([{"number": 1, "title": "T", "subtitle": "S", "gated": False}]) == ""


# ── 5. Hero renders climbing gain on race pages ───────────────


def test_hero_renders_climbing_gain_for_maratona():
    import generate_neo_brutalist as nb

    rd = nb.load_race_data(ROOT / "race-data" / "maratona-dles-dolomites.json")
    assert rd["vitals"]["elevation_ft"] == 13878
    assert rd["vitals"]["elevation_m"] == 4230
    hero_html = nb.build_hero(rd)
    assert "13,878 ft" in hero_html


# ── 6. Checkout monitor product & email capture error handling ─


def test_checkout_monitor_sends_race_plan_4weekly(monkeypatch):
    import checkout_monitor as cm

    captured = {}

    def fake_post(url, payload, origin):
        captured["payload"] = payload
        return 200, {"checkout_url": "https://checkout.stripe.com/c/pay/cs_test"}

    monkeypatch.setattr(cm, "_post_json", fake_post)
    res = cm.check_checkout("road")
    assert res["ok"] is True
    assert captured["payload"]["product"] == "race_plan_4weekly"


def test_email_capture_checks_response_ok_before_success():
    src = (ROOT / "wordpress" / "generate_neo_brutalist.py").read_text(encoding="utf-8")
    m = re.search(
        r"var form=document\.getElementById\('rl-email-capture-form'\);.*?\}\)\(\);",
        src,
        re.DOTALL,
    )
    assert m, "rl-email-capture-form script block not found"
    block = m.group(0)

    # Must check r.ok in .then() inside the submit handler before showing success or firing GA4
    submit_block = block[block.index("form.addEventListener('submit'"):]
    assert "if(!r.ok)" in submit_block
    assert submit_block.index("if(!r.ok)") < submit_block.index("gtag('event','email_capture'")
    assert submit_block.index("if(!r.ok)") < submit_block.index("rl-email-capture-success")
    assert "rl-email-capture-error" in submit_block
    assert ".catch(function()" in submit_block


# ── 7. Scrubbed Gravel God copy leaks ─────────────────────────


def test_gravel_god_copy_leaks_scrubbed():
    meth = (ROOT / "wordpress" / "generate_methodology.py").read_text(encoding="utf-8")
    assert "Unbound 200" not in meth

    tp = (ROOT / "wordpress" / "generate_training_plans.py").read_text(encoding="utf-8")
    assert "Kansas in June" not in tp
    assert "6,700ft" not in tp

    vd = (ROOT / "scripts" / "validate_deploy.py").read_text(encoding="utf-8")
    assert "/race/unbound-200/" not in vd
    assert "/race/maratona-dles-dolomites/" in vd


class TestM1BCopyAndSurfaceHygiene:
    """M1B regression guards: contact email, GG leak sweep, /guide/ retirement, /tires/, meta descriptions."""

    SCAN_EXTS = {".py", ".js", ".html", ".txt", ".php", ".json", ".css", ".md", ".xml", ".yml"}

    def _iter_text_files(self, *rel_dirs: str):
        for rel in rel_dirs:
            base = ROOT / rel
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if not p.is_file():
                    continue
                if "__pycache__" in p.parts or "output" in p.parts:
                    continue
                if p.suffix and p.suffix.lower() not in self.SCAN_EXTS and p.name != "htaccess-root":
                    continue
                yield p

    def test_repo_wide_no_unintended_gravel_god_leaks(self):
        forbidden = (
            "Unbound 200",
            "Kansas in June",
            "/midsouth",
            "gravelgodcoaching@gmail.com",
            "/race/unbound-200/",
        )
        hits = []
        for path in self._iter_text_files("web", "wordpress", "scripts"):
            text = path.read_text(encoding="utf-8", errors="replace")
            for needle in forbidden:
                if needle in text:
                    hits.append(f"{path.relative_to(ROOT)}: contains {needle!r}")
        assert not hits, "Gravel God copy leaks found:\n" + "\n".join(hits)

    def test_roadie_contact_email_standardized(self):
        llms = (ROOT / "web" / "llms.txt").read_text(encoding="utf-8")
        assert "Email: coach@roadielabs.com" in llms
        assert "gravelgodcoaching@gmail.com" not in llms

        sec_txt = (ROOT / "web" / ".well-known" / "security.txt").read_text(encoding="utf-8")
        assert "Contact: mailto:coach@roadielabs.com" in sec_txt
        assert "gravelgodcoaching@gmail.com" not in sec_txt

        digest = (ROOT / "scripts" / "send_digest.py").read_text(encoding="utf-8")
        assert "coach@roadielabs.com" in digest
        assert "gravelgodcoaching@gmail.com" not in digest

        form_js = (ROOT / "web" / "training-plans-form.js").read_text(encoding="utf-8")
        assert "Maratona dles Dolomites" in form_js
        assert "roadielabs.com/questionnaire" in form_js
        assert "gravelgodcycling.com/training-plans/questionnaire" not in form_js

        ab_js = (ROOT / "web" / "rl-ab-tests.js").read_text(encoding="utf-8")
        assert "unbound-200" not in ab_js.lower()

        georgia = json.loads((ROOT / "race-data" / "tour-of-georgia-gran-fondo.json").read_text(encoding="utf-8"))
        summary = georgia["race"]["biased_opinion"]["summary"]
        assert "gravel god" not in summary.lower()

    def test_rl_race_ctas_uses_real_roadie_slugs(self):
        src = (ROOT / "wordpress" / "mu-plugins" / "rl-race-ctas.php").read_text(encoding="utf-8")
        assert "427" not in src
        for gravel_slug in ("bwr-california", "ned-gravel", "steamboat-gravel", "big-horn-gravel",
                            "gunni-grinder", "red-granite-grinder", "foco-fondo"):
            assert gravel_slug not in src
        for slug in re.findall(r"=>\s*'([a-z0-9-]+)'", src):
            assert (ROOT / "race-data" / f"{slug}.json").exists(), f"Missing race-data/{slug}.json"

    def test_guide_surface_retired_in_redirects_header_and_validator(self):
        pw = _load_module("push_wordpress_guide", "scripts/push_wordpress.py")
        block = pw.build_redirect_block()
        assert "RewriteRule ^guide\\.html$ /training-plans/ [R=301,L]" in block
        assert "RewriteRule ^guide(/.*)?$ /training-plans/ [R=301,L]" in block
        assert "^guide\\.html$ /guide/" not in block

        hp_src = (ROOT / "wordpress" / "generate_homepage.py").read_text(encoding="utf-8")
        assert 'href="/guide/' not in hp_src
        rl_header = (ROOT / "wordpress" / "mu-plugins" / "rl-header.php").read_text(encoding="utf-8")
        assert "/guide/" not in rl_header

        vd = (ROOT / "scripts" / "validate_deploy.py").read_text(encoding="utf-8")
        assert '("/guide/", "Training guide")' not in vd
        assert "def check_guide_cluster" not in vd
        assert '("/guide/", "/training-plans/")' in vd

    def test_guide_retirement_safety_gates(self, monkeypatch):
        import subprocess
        pw = _load_module("push_wordpress_guide_retire", "scripts/push_wordpress.py")

        good_htaccess = "RewriteEngine On\nRewriteRule ^guide(/.*)?$ /training-plans/ [R=301,L]\n"
        assert pw.is_guide_retirable(good_htaccess, ["guide", "training-plans", "race"]) is True
        assert pw.is_guide_retirable("", ["guide", "training-plans"]) is False
        assert pw.is_guide_retirable(good_htaccess, ["guide", "race"]) is False
        assert pw.is_guide_retirable(good_htaccess, ["training-plans", "race"]) is False

        # Mocked retire_stale_guide_dir deletes ONLY remote_base/guide when safe
        calls = []

        def fake_run(cmd, *a, **kw):
            remote = cmd[-1]
            calls.append(remote)
            if remote.startswith("ls -1"):
                return subprocess.CompletedProcess(cmd, 0, "guide\ntraining-plans\nrace\n", "")
            if remote.startswith("cat "):
                return subprocess.CompletedProcess(cmd, 0, good_htaccess, "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(pw.subprocess, "run", fake_run)
        assert pw.retire_stale_guide_dir("h", "u", "22", "/srv/public_html") is True
        rm_calls = [c for c in calls if c.startswith("rm -rf ")]
        assert rm_calls == ["rm -rf /srv/public_html/guide"]

        # Without rule in .htaccess, never deletes
        calls.clear()
        monkeypatch.setattr(
            pw.subprocess,
            "run",
            lambda cmd, *a, **kw: (
                calls.append(cmd[-1]),
                subprocess.CompletedProcess(
                    cmd, 0,
                    "guide\ntraining-plans\n" if cmd[-1].startswith("ls -1") else "RewriteEngine On\n",
                    "",
                ),
            )[1],
        )
        assert pw.retire_stale_guide_dir("h", "u", "22", "/srv/public_html") is True
        assert not any(c.startswith("rm -rf ") for c in calls)

    def test_build_tire_picks_has_no_dead_tires_link(self):
        src = (ROOT / "wordpress" / "generate_neo_brutalist.py").read_text(encoding="utf-8")
        m = re.search(r"def build_tire_picks\(.*?\n(?=\ndef )", src, re.DOTALL)
        assert m, "build_tire_picks() not found"
        assert "/tires/" not in m.group(0)

    def test_generate_meta_descriptions_clean_and_valid(self):
        import generate_meta_descriptions as gmd

        entries = gmd.generate_entries()
        assert len(entries) == 131
        assert sum(1 for e in entries if e["wp_type"] == "page") == 54
        assert sum(1 for e in entries if e["wp_type"] == "post") == 77

        race_data_entries = [e for e in entries if e.get("source") == "race-data"]
        assert len(race_data_entries) == 22
        for e in race_data_entries:
            assert (ROOT / "race-data" / f"{e['race_data_slug']}.json").exists()

        errors, _warnings = gmd.validate_entries(entries)
        assert errors == []

        serialized = json.dumps(entries).lower()
        for leak in ("unbound", "flint hills", "mid south", "barry-roubaix", "sbt grvl",
                     "belgian waffle", "gravel"):
            assert leak not in serialized, f"Leaked {leak!r} in generate_meta_descriptions output"

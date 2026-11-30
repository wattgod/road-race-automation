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

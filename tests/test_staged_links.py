"""Unit tests for scripts/check_staged_links.py — offline staged site link & asset validation."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_staged_links as csl  # noqa: E402
import push_wordpress  # noqa: E402


def _write(path: Path, content: str | bytes = "ok") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def _build_minimal_staged_site(tmp_path: Path):
    stage = tmp_path / "output-site-stage"
    output = tmp_path / "output"
    web = tmp_path / "web"
    og = tmp_path / "og"

    _write(
        stage / "letape-du-tour.html",
        '<!doctype html><html><head>'
        '<link rel="stylesheet" href="/race/assets/rl-styles.abc123.css">'
        '<link rel="alternate" type="text/markdown" href="/race/letape-du-tour.md">'
        '<meta property="og:image" content="https://roadielabs.com/og/letape-du-tour.jpg">'
        '</head><body>'
        '<a href="/about/#who">About</a>'
        '<a href="#train-for-race">Train</a>'
        '<section id="train-for-race">Training</section>'
        '<script src="/ab/rl-ab-tests.js"></script>'
        '</body></html>',
    )
    _write(stage / "tier-1" / "index.html", '<html><body><a href="/race/letape-du-tour/">Race</a></body></html>')
    _write(
        stage / "assets" / "rl-styles.abc123.css",
        "@font-face { src: url('/race/assets/fonts/SometypeMono.woff2') format('woff2'); }",
    )
    _write(stage / "assets" / "fonts" / "SometypeMono.woff2", b"woff2")

    _write(output / "homepage.html", '<html><body><a href="/race/tier-1/">Tier 1</a></body></html>')
    _write(output / "about.html", '<html><body><div id="who">Bio</div><img src="/coaching/img/matti.webp"></body></html>')
    _write(output / "coaching.html", '<html><body><img src="/coaching/img/matti.webp"></body></html>')
    _write(output / "coaching-img" / "matti.webp", b"webp")
    _write(output / "prep-kit" / "letape-du-tour.html", '<html><body><a href="/race/letape-du-tour/">Back</a></body></html>')
    _write(output / "training-plan" / "letape-du-tour.html", '<html><body><a href="/plan/manage">Manage</a></body></html>')

    _write(web / "rl-ab-tests.js", "console.log('ab');")
    _write(web / "ab" / "experiments.json", "{}")
    _write(web / "markdown" / "letape-du-tour.md", "# L'Etape")
    _write(og / "letape-du-tour.jpg", b"jpg")

    return stage, output, web, og


class TestVirtualRootMapping:
    def test_mirrors_siteground_layout_and_hashed_ab_js(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        vroot = csl.build_virtual_root(stage, output, web, og)

        assert "/index.html" in vroot
        assert "/about/index.html" in vroot
        assert "/race/letape-du-tour/index.html" in vroot
        assert "/race/letape-du-tour/prep-kit/index.html" in vroot
        assert "/race/letape-du-tour/training-plan/index.html" in vroot
        assert "/race/tier-1/index.html" in vroot
        assert "/race/letape-du-tour.md" in vroot
        assert "/coaching/img/matti.webp" in vroot
        assert "/og/letape-du-tour.jpg" in vroot

        expected_hash = hashlib.md5(b"console.log('ab');").hexdigest()[:8]
        assert f"/ab/rl-ab-tests.{expected_hash}.js" in vroot


class TestRedirectAndLinkChecks:
    def test_clean_site_passes_with_redirects_anchors_fonts_and_og(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken, stats = csl.check_staged_site(vroot, rules=rules, check_og=True)
        assert broken == []
        assert stats["redirects_resolved"] >= 1
        assert stats["css_assets_checked"] == 1

    def test_detects_broken_image_link(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        _write(output / "about.html", '<html><body><div id="who">Bio</div><img src="/about/matti-avatar.png"></body></html>')
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken, _ = csl.check_staged_site(vroot, rules=rules)
        assert len(broken) == 1
        assert broken[0].source == "/about/index.html"
        assert broken[0].target == "/about/matti-avatar.png"

    def test_detects_missing_fragment_anchor(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        _write(output / "about.html", '<html><body><div id="other">Bio</div></body></html>')
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken, _ = csl.check_staged_site(vroot, rules=rules)
        assert len(broken) == 1
        assert "missing anchor #who" in broken[0].reason

    def test_detects_missing_css_font_asset(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        (stage / "assets" / "fonts" / "SometypeMono.woff2").unlink()
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken, _ = csl.check_staged_site(vroot, rules=rules)
        assert len(broken) == 1
        assert broken[0].source == "/race/assets/rl-styles.abc123.css"
        assert "SometypeMono.woff2" in broken[0].target

    def test_detects_missing_og_image_when_check_og_enabled(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        (og / "letape-du-tour.jpg").unlink()
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken_off, _ = csl.check_staged_site(vroot, rules=rules, check_og=False)
        assert broken_off == []

        broken_on, _ = csl.check_staged_site(vroot, rules=rules, check_og=True)
        assert len(broken_on) == 1
        assert "/og/letape-du-tour.jpg" in broken_on[0].target

    def test_flags_410_gone_redirect_target(self, tmp_path):
        stage, output, web, og = _build_minimal_staged_site(tmp_path)
        _write(
            output / "homepage.html",
            '<html><body><a href="/race/aitana-tour-vs-gran-fondo-stelvio/">Gone</a></body></html>',
        )
        vroot = csl.build_virtual_root(stage, output, web, og)
        rules = csl.parse_redirect_rules(push_wordpress.build_redirect_block())

        broken, _ = csl.check_staged_site(vroot, rules=rules)
        assert len(broken) == 1
        assert "410 Gone" in broken[0].reason

    def test_main_returns_nonzero_when_no_html_staged(self, tmp_path):
        rc = csl.main(["--stage-dir", str(tmp_path / "missing"), "--output-dir", str(tmp_path / "missing2")])
        assert rc == 1

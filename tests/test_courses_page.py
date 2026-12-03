"""Tests for the Roadie Labs /courses/ cross-sell page generator."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "wordpress"))

from generate_courses_page import (
    DIRT_CRAFT_PRICE,
    DIRT_CRAFT_URL,
    HYDRATION_PRICE,
    HYDRATION_URL,
    build_course_cards,
    build_courses_css,
    build_courses_js,
    build_faq,
    build_frame,
    build_hero,
    build_jsonld,
    build_nav,
    generate_courses_page,
)
from brand_tokens import GA_MEASUREMENT_ID


@pytest.fixture(scope="module")
def page_html():
    return generate_courses_page()


# ── Page generation ───────────────────────────────────────────


class TestPageGenerates:
    def test_page_is_nonempty_html(self, page_html):
        assert page_html.startswith("<!DOCTYPE html>")
        assert len(page_html) > 10_000

    def test_title_present(self, page_html):
        assert "<title>Courses" in page_html

    def test_canonical_url(self, page_html):
        assert '<link rel="canonical" href="https://roadielabs.com/courses/">' in page_html

    def test_meta_description(self, page_html):
        assert '<meta name="description"' in page_html

    def test_indexable(self, page_html):
        assert '<meta name="robots" content="index, follow">' in page_html

    def test_jsonld_present(self, page_html):
        assert 'application/ld+json' in page_html
        assert '"FAQPage"' in page_html

    def test_consent_banner_present(self, page_html):
        assert "rl_consent" in page_html


# ── Analytics ─────────────────────────────────────────────────


class TestAnalytics:
    def test_ga4_snippet_present(self, page_html):
        assert GA_MEASUREMENT_ID in page_html
        assert "googletagmanager.com/gtag/js" in page_html

    def test_crosssell_event_wired(self, page_html):
        assert "course_crosssell_click" in page_html
        assert "course_id" in page_html

    def test_event_uses_addeventlistener(self):
        js = build_courses_js()
        assert "addEventListener" in js
        assert "course_crosssell_click" in js

    def test_cta_data_attributes(self, page_html):
        for course_id in ["hydration_mastery", "dirt_craft"]:
            assert f'data-course-cta="{course_id}"' in page_html

    def test_gtag_guarded(self):
        js = build_courses_js()
        # gtag must be feature-checked, never assumed
        assert "typeof gtag === 'function'" in js


# ── No inline handlers ────────────────────────────────────────


class TestNoInlineHandlers:
    def test_no_inline_event_handlers(self, page_html):
        matches = re.findall(r'\son(click|load|mouseover|submit|change|toggle|error)\s*=', page_html)
        assert matches == [], f"Inline event handlers found: {matches}"

    def test_no_javascript_urls(self, page_html):
        assert "javascript:" not in page_html


# ── Brand / styling ───────────────────────────────────────────


class TestBrandCompliance:
    def test_no_raw_hex_in_courses_css(self):
        css = build_courses_css()
        css_no_comments = re.sub(r'/\*.*?\*/', '', css)
        hex_matches = re.findall(r'#[0-9a-fA-F]{3,8}\b', css_no_comments)
        assert hex_matches == [], f"Raw hex found in courses CSS: {hex_matches}"

    def test_no_border_radius(self):
        css = build_courses_css()
        assert "border-radius" not in css

    def test_no_box_shadow(self):
        css = build_courses_css()
        assert "box-shadow" not in css

    def test_uses_rl_tokens(self):
        css = build_courses_css()
        assert "var(--rl-color-" in css
        assert "var(--rl-font-data)" in css
        assert "var(--rl-font-editorial)" in css

    def test_fonts_present(self, page_html):
        # Standalone build embeds full page CSS with @font-face declarations
        assert "JetBrains Mono" in page_html
        assert "Source Serif 4" in page_html

    def test_header_present(self, page_html):
        assert 'class="rl-site-header"' in page_html

    def test_courses_nav_item_active(self, page_html):
        assert 'aria-current="page">COURSES</a>' in page_html

    def test_footer_present(self, page_html):
        assert 'class="rl-mega-footer"' in page_html

    def test_responsive_breakpoint(self):
        css = build_courses_css()
        assert "@media (max-width: 768px)" in css


# ── Cross-sell content ────────────────────────────────────────


class TestCrossSellContent:
    def test_hydration_cta_url(self, page_html):
        assert HYDRATION_URL == "https://gravelgodcycling.com/course/gravel-hydration-mastery/"
        assert HYDRATION_URL in page_html

    def test_dirt_craft_cta_url(self, page_html):
        assert DIRT_CRAFT_URL == "https://gravelgodcycling.com/course/dirt-craft/"
        assert DIRT_CRAFT_URL in page_html

    def test_no_bundle_offer(self, page_html):
        # Each course sells at its own price; no cheaper bundle (Matti, 2026-11-15).
        lowered = page_html.lower()
        assert "bundle" not in lowered
        assert "$39" not in page_html
        assert "saves $" not in lowered

    def test_offsite_ctas_open_safely_and_show_external_indicator(self, page_html):
        for url, course_id in [
            (HYDRATION_URL, "hydration_mastery"),
            (DIRT_CRAFT_URL, "dirt_craft"),
        ]:
            cta = re.search(
                rf'<a href="{re.escape(url)}"[^>]*data-course-cta="{course_id}"[^>]*>(.*?)</a>',
                page_html,
                re.DOTALL,
            )
            assert cta, f"Missing {course_id} CTA"
            opening_tag = cta.group(0).split(">", 1)[0]
            assert 'target="_blank"' in opening_tag
            assert 'rel="noopener"' in opening_tag
            assert 'class="rl-external-indicator"' in cta.group(1)

    def test_prices(self, page_html):
        assert HYDRATION_PRICE == 19
        # Dirt Craft is $49 (gravel-race-automation data/courses/dirt-craft/
        # course.json price_usd; Matti ruling 2026-11-14). No bundle discount (2026-11-15).
        assert DIRT_CRAFT_PRICE == 49
        assert "$19" in page_html
        assert "$49" in page_html
        for stale in ("DIRT CRAFT &mdash; $29", "Dirt Craft ($29)", "($29,"):
            assert stale not in page_html
        assert "GET DIRT CRAFT &mdash; $49" in page_html

    def test_lesson_counts(self, page_html):
        assert "8 interactive lessons" in page_html
        assert "21 lessons across 7 modules" in page_html
        assert "12 lessons" not in page_html

    def test_sister_brand_disclosure(self, page_html):
        # Honest cross-brand framing must be present
        assert "Gravel God Cycling" in page_html
        assert "sister brand" in page_html

    def test_no_defensive_messaging(self, page_html):
        # Never plant doubt with "no sponsors / no affiliates" framing
        lowered = page_html.lower()
        assert "no sponsors" not in lowered
        assert "no affiliates" not in lowered
        assert "not an affiliate" not in lowered

    def test_no_exclamation_marks_in_copy(self):
        # Brand voice: dry, editorial, no hype. Check copy-bearing builders.
        for builder in [build_hero, build_frame, build_course_cards, build_faq]:
            assert "!" not in builder(), f"Exclamation mark in {builder.__name__}"

    def test_faq_three_items(self, page_html):
        assert page_html.count('class="rl-courses-faq-item"') == 3

    def test_faq_content(self, page_html):
        assert "lifetime access" in page_html
        assert "Full refund within 30 days" in page_html
        assert "money-back" not in page_html and "money back" not in page_html
        assert "gravel bike" in page_html

    def test_faq_endure_link_uses_endure_plan_utm_campaign(self, page_html):
        faq_html = build_faq()
        expected_url = (
            "https://endurelabs.app/sign-up?"
            "discipline=road&amp;interval=year&amp;"
            "utm_source=roadie-labs&amp;utm_medium=courses&amp;utm_campaign=endure_plan"
        )
        assert "utm_campaign=endure_trial" not in faq_html
        assert "utm_campaign=endure_trial" not in page_html
        assert "utm_campaign=endure_plan" in faq_html
        assert expected_url in faq_html
        assert expected_url in page_html


# ── Structure ─────────────────────────────────────────────────


class TestStructure:
    def test_breadcrumb(self):
        nav = build_nav()
        assert "rl-breadcrumb" in nav
        assert "Courses" in nav

    def test_hero_kicker(self):
        hero = build_hero()
        assert ">COURSES</div>" in hero

    def test_two_course_cards(self, page_html):
        assert page_html.count('class="rl-course-card"') == 2

    def test_jsonld_valid_json(self):
        import json as _json

        jsonld = build_jsonld()
        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', jsonld, re.DOTALL
        )
        assert len(blocks) == 2
        for block in blocks:
            _json.loads(block)


def test_headline_total_is_the_sum_of_both_courses(page_html):
    assert "Two Courses. 29 Lessons. Same Coach." in page_html
    assert "20 Lessons" not in page_html

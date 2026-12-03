#!/usr/bin/env python3
"""Offline staged link, asset, CSS font, and anchor checker for Roadie Labs.

Builds a virtual document root mirroring scripts/push_wordpress.py's exact
SiteGround deployment layout and parses push_wordpress.build_redirect_block()
(.htaccess RewriteRule entries). Crawls every staged HTML and CSS file offline
to catch broken internal links, missing assets/fonts, missing #fragment
anchors, and (with --check-og) missing og:image/twitter:image targets.

Usage:
    python3 scripts/check_staged_links.py --stage-dir wordpress/output-site-stage
    python3 scripts/check_staged_links.py --stage-dir wordpress/output-site-stage --og-dir web/og --check-og
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

SITE_HOSTS = {"", "roadielabs.com", "www.roadielabs.com"}
IGNORED_SCHEMES = ("mailto:", "tel:", "data:", "javascript:")

# Matches push_wordpress.sync_*() single-page HTML targets under wordpress/output/
FLAT_SINGLE_PAGES = {
    "homepage.html": "/index.html",
    "about.html": "/about/index.html",
    "coaching.html": "/coaching/index.html",
    "consulting.html": "/consulting/index.html",
    "insights.html": "/insights/index.html",
    "privacy.html": "/privacy/index.html",
    "terms.html": "/terms/index.html",
    "cookies.html": "/cookies/index.html",
    "coaching-apply.html": "/coaching/apply/index.html",
    "consult-intake.html": "/consulting/intake/index.html",
    "training-plans-success.html": "/training-plans/success/index.html",
    "coaching-welcome.html": "/coaching/welcome/index.html",
    "consulting-confirmed.html": "/consulting/confirmed/index.html",
    "blog-index.html": "/blog/index.html",
}

# Directories in wordpress/output/ mounted directly at their URL prefix
DIR_MOUNTS = {
    "coaching-exit": "/coaching/exit",
    "coaching-img": "/coaching/img",
    "courses": "/courses",
    "training-plans": "/training-plans",
    "questionnaire": "/questionnaire",
    "goals": "/goals",
    "race-debrief": "/race-debrief",
    "road-races": "/road-races",
    "search": "/search",
    "methodology": "/methodology",
    "course": "/course",
    "mission-control": "/mission-control",
}

STAGE_SKIP_DIRS = {"assets", "og", "prep-kit", "blog", "race"}

CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)([^)'\"\s]+)\1\s*\)")
REWRITE_RULE_RE = re.compile(r"^\s*RewriteRule\s+(\S+)\s+(\S+)\s+\[([^\]]+)\]")


@dataclass(frozen=True)
class RedirectRule:
    pattern: re.Pattern[str]
    target: str
    flags: tuple[str, ...]

    @property
    def is_gone(self) -> bool:
        return "G" in self.flags


@dataclass(frozen=True)
class BrokenLink:
    source: str
    target: str
    reason: str


class StagedHTMLParser(HTMLParser):
    """Collect element anchors (id/name), href/src links, and og/twitter images."""

    def __init__(self, check_og: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.check_og = check_og
        self.anchors: set[str] = set()
        self.links: list[str] = []
        self.og_images: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        for anchor_attr in ("id", "name"):
            anchor_val = attr_map.get(anchor_attr)
            if anchor_val:
                self.anchors.add(anchor_val)

        tag_lower = tag.lower()
        if tag_lower in ("a", "area", "link"):
            href = attr_map.get("href")
            if href is not None:
                self.links.append(href)
        if tag_lower in ("img", "script", "iframe", "source", "audio", "video", "embed", "track", "input"):
            src = attr_map.get("src")
            if src is not None:
                self.links.append(src)
        if tag_lower == "video" and attr_map.get("poster"):
            self.links.append(attr_map["poster"])  # type: ignore[arg-type]

        if self.check_og and tag_lower == "meta":
            prop = (attr_map.get("property") or attr_map.get("name") or "").lower()
            if prop in ("og:image", "twitter:image") and attr_map.get("content"):
                self.og_images.append(attr_map["content"])  # type: ignore[arg-type]


def parse_redirect_rules(redirect_block: str) -> list[RedirectRule]:
    """Parse Apache RewriteRule lines from push_wordpress.build_redirect_block()."""
    rules: list[RedirectRule] = []
    for line in redirect_block.splitlines():
        m = REWRITE_RULE_RE.match(line)
        if not m:
            continue
        pattern_str, target, flags_raw = m.group(1), m.group(2), m.group(3)
        flags = tuple(f.strip() for f in flags_raw.split(",") if f.strip())
        rules.append(RedirectRule(pattern=re.compile(pattern_str), target=target, flags=flags))
    return rules


def build_virtual_root(
    stage_dir: Path | None = None,
    output_dir: Path | None = None,
    web_dir: Path | None = None,
    og_dir: Path | None = None,
) -> dict[str, Path]:
    """Build a virtual document root mapping URL paths to staged files on disk."""
    vroot: dict[str, Path] = {}

    if stage_dir and stage_dir.is_dir():
        for html_file in sorted(stage_dir.glob("*.html")):
            vroot[f"/race/{html_file.stem}/index.html"] = html_file

        for subdir in sorted(stage_dir.iterdir()):
            if not subdir.is_dir() or subdir.name in STAGE_SKIP_DIRS:
                continue
            for file_path in sorted(subdir.rglob("*")):
                if file_path.is_file():
                    rel = file_path.relative_to(stage_dir).as_posix()
                    vroot[f"/race/{rel}"] = file_path

        stage_assets = stage_dir / "assets"
        if stage_assets.is_dir():
            for asset_path in sorted(stage_assets.rglob("*")):
                if asset_path.is_file():
                    rel = asset_path.relative_to(stage_assets).as_posix()
                    vroot[f"/race/assets/{rel}"] = asset_path

    if output_dir and output_dir.is_dir():
        for filename, mount_path in FLAT_SINGLE_PAGES.items():
            candidate = output_dir / filename
            if candidate.is_file():
                vroot[mount_path] = candidate

        for dir_name, url_prefix in DIR_MOUNTS.items():
            src_dir = output_dir / dir_name
            if src_dir.is_dir():
                for file_path in sorted(src_dir.rglob("*")):
                    if file_path.is_file():
                        rel = file_path.relative_to(src_dir).as_posix()
                        vroot[f"{url_prefix}/{rel}"] = file_path

        prep_kit_dir = output_dir / "prep-kit"
        if prep_kit_dir.is_dir():
            root_pk = prep_kit_dir / "index.html"
            if root_pk.is_file():
                vroot["/prep-kit/index.html"] = root_pk
            for html_file in sorted(prep_kit_dir.glob("*.html")):
                if html_file.name != "index.html":
                    vroot[f"/race/{html_file.stem}/prep-kit/index.html"] = html_file

        plan_dir = output_dir / "training-plan"
        if plan_dir.is_dir():
            for html_file in sorted(plan_dir.glob("*.html")):
                vroot[f"/race/{html_file.stem}/training-plan/index.html"] = html_file

        tires_dir = output_dir / "tires"
        if tires_dir.is_dir():
            for html_file in sorted(tires_dir.glob("*.html")):
                vroot[f"/race/{html_file.stem}/tires/index.html"] = html_file

        blog_dir = output_dir / "blog"
        if blog_dir.is_dir():
            for html_file in sorted(blog_dir.glob("*.html")):
                if html_file.name == "index.html":
                    vroot["/blog/index.html"] = html_file
                else:
                    vroot[f"/blog/{html_file.stem}/index.html"] = html_file

        output_assets = output_dir / "assets"
        if output_assets.is_dir():
            for asset_path in sorted(output_assets.rglob("*")):
                if asset_path.is_file():
                    rel = asset_path.relative_to(output_assets).as_posix()
                    vroot.setdefault(f"/race/assets/{rel}", asset_path)

    if web_dir and web_dir.is_dir():
        root_files = (
            "robots.txt",
            "sitemap.xml",
            "race-dates.json",
            "llms.txt",
            "llms-full.txt",
            "favicon.ico",
            "favicon-32x32.png",
            "apple-touch-icon.png",
            "404.html",
        )
        for name in root_files:
            p = web_dir / name
            if p.is_file():
                vroot[f"/{name}"] = p
        if (web_dir / "sitemap.xml").is_file():
            vroot["/race-sitemap.xml"] = web_dir / "sitemap.xml"

        for txt in sorted(web_dir.glob("*.txt")):
            vroot.setdefault(f"/{txt.name}", txt)

        for subdir_name in (".well-known", "feed", "embed"):
            subdir = web_dir / subdir_name
            if subdir.is_dir():
                for file_path in sorted(subdir.rglob("*")):
                    if file_path.is_file():
                        rel = file_path.relative_to(subdir).as_posix()
                        vroot[f"/{subdir_name}/{rel}"] = file_path

        ab_cfg = web_dir / "ab" / "experiments.json"
        if ab_cfg.is_file():
            vroot["/ab/experiments.json"] = ab_cfg
        ab_js = web_dir / "rl-ab-tests.js"
        if ab_js.is_file():
            vroot["/ab/rl-ab-tests.js"] = ab_js
            # Non-cryptographic cache-busting filename parity with wordpress/brand_tokens.py and scripts/push_wordpress.py
            js_hash = hashlib.md5(  # nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5
                ab_js.read_text(encoding="utf-8").encode(),
                usedforsecurity=False,
            ).hexdigest()[:8]
            vroot[f"/ab/rl-ab-tests.{js_hash}.js"] = ab_js

        for search_name in ("road-labs-search.js", "rl-search.css", "race-index.json"):
            sp = web_dir / search_name
            if sp.is_file():
                vroot[f"/search/{search_name}"] = sp

        md_dir = web_dir / "markdown"
        if md_dir.is_dir():
            for md_file in sorted(md_dir.glob("*.md")):
                vroot[f"/race/{md_file.stem}.md"] = md_file

    effective_og_dir = og_dir if og_dir else (web_dir / "og" if web_dir else None)
    if effective_og_dir and effective_og_dir.is_dir():
        for og_file in sorted(effective_og_dir.glob("*.jpg")):
            vroot[f"/og/{og_file.name}"] = og_file

    return vroot


def _lookup_vroot_key(path: str, vroot: dict[str, Path]) -> str | None:
    """Resolve a normalized URL path (leading '/') to its key in vroot."""
    norm = "/" + path.lstrip("/") if path else "/"
    if norm in vroot:
        return norm
    base = norm.rstrip("/")
    idx_candidate = f"{base}/index.html" if base else "/index.html"
    if idx_candidate in vroot:
        return idx_candidate
    return None


def _apply_redirect(
    path: str,
    rules: Iterable[RedirectRule],
) -> tuple[str, str] | None:
    """Match a URL path against .htaccess RewriteRules.

    Returns ("gone", target) | ("external", target) | ("internal", resolved_path), or None.
    """
    rel = path.lstrip("/")
    for rule in rules:
        m = rule.pattern.match(rel)
        if not m:
            continue
        if rule.is_gone:
            return ("gone", rule.target)
        target = rule.target
        for idx, group in enumerate(m.groups(), start=1):
            target = target.replace(f"${idx}", group or "")
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme in ("http", "https"):
            if parsed.netloc.lower() in SITE_HOSTS:
                return ("internal", parsed.path or "/")
            return ("external", target)
        return ("internal", parsed.path or "/")
    return None


def _canonical_page_url(vroot_key: str) -> str:
    """Convert a vroot key like '/about/index.html' to '/about/' for urljoin base."""
    if vroot_key == "/index.html":
        return "/"
    if vroot_key.endswith("/index.html"):
        return vroot_key[: -len("index.html")]
    return vroot_key


def check_staged_site(
    vroot: dict[str, Path],
    rules: list[RedirectRule] | None = None,
    check_og: bool = False,
) -> tuple[list[BrokenLink], dict[str, int]]:
    """Validate all HTML links, fragments, CSS url() refs, and optional OG images."""
    rules = rules or []
    broken: list[BrokenLink] = []

    html_keys = sorted(k for k in vroot if k.endswith(".html"))
    css_keys = sorted(k for k in vroot if k.endswith(".css"))

    anchors_by_key: dict[str, set[str]] = {}
    parsed_links_by_key: dict[str, list[str]] = {}
    og_by_key: dict[str, list[str]] = {}

    for key in html_keys:
        parser = StagedHTMLParser(check_og=check_og)
        parser.feed(vroot[key].read_text(encoding="utf-8", errors="replace"))
        parser.close()
        anchors_by_key[key] = parser.anchors
        parsed_links_by_key[key] = parser.links
        if check_og:
            og_by_key[key] = parser.og_images

    links_checked = 0
    redirects_resolved = 0

    for source_key in html_keys:
        source_base = f"https://roadielabs.com{_canonical_page_url(source_key)}"
        candidates = list(parsed_links_by_key[source_key])
        if check_og:
            candidates.extend(og_by_key[source_key])

        for raw_ref in candidates:
            ref = raw_ref.strip()
            if not ref or ref == "#":
                continue
            low = ref.lower()
            if low.startswith(IGNORED_SCHEMES):
                continue

            if ref.startswith("#"):
                links_checked += 1
                frag = urllib.parse.unquote(ref[1:])
                if frag and frag != "top" and frag not in anchors_by_key[source_key]:
                    broken.append(BrokenLink(source_key, raw_ref, f"missing anchor #{frag} on {source_key}"))
                continue

            joined = urllib.parse.urljoin(source_base, ref)
            parsed = urllib.parse.urlparse(joined)
            if parsed.scheme not in ("http", "https", ""):
                continue
            if parsed.netloc.lower() not in SITE_HOSTS:
                continue

            links_checked += 1
            path = urllib.parse.unquote(parsed.path or "/")
            fragment = urllib.parse.unquote(parsed.fragment) if parsed.fragment else ""

            target_key = _lookup_vroot_key(path, vroot)
            if target_key is None:
                redir = _apply_redirect(path, rules)
                if redir is None:
                    broken.append(BrokenLink(source_key, raw_ref, f"target not found in staged site ({path})"))
                    continue
                kind, target_val = redir
                if kind == "gone":
                    broken.append(BrokenLink(source_key, raw_ref, f"matches 410 Gone rule ({path})"))
                    continue
                if kind == "external":
                    redirects_resolved += 1
                    continue
                target_key = _lookup_vroot_key(target_val, vroot)
                if target_key is None:
                    broken.append(
                        BrokenLink(
                            source_key,
                            raw_ref,
                            f"redirect target not found in staged site ({path} -> {target_val})",
                        )
                    )
                    continue
                redirects_resolved += 1

            if fragment and target_key.endswith(".html") and fragment != "top":
                if fragment not in anchors_by_key.get(target_key, set()):
                    broken.append(
                        BrokenLink(
                            source_key,
                            raw_ref,
                            f"missing anchor #{fragment} in {target_key}",
                        )
                    )

    css_assets_checked = 0
    for css_key in css_keys:
        css_text = vroot[css_key].read_text(encoding="utf-8", errors="replace")
        css_base = f"https://roadielabs.com{css_key}"
        for _, raw_url in CSS_URL_RE.findall(css_text):
            ref = raw_url.strip()
            if not ref or ref.lower().startswith(IGNORED_SCHEMES):
                continue
            joined = urllib.parse.urljoin(css_base, ref)
            parsed = urllib.parse.urlparse(joined)
            if parsed.netloc.lower() not in SITE_HOSTS:
                continue
            css_assets_checked += 1
            path = urllib.parse.unquote(parsed.path or "/")
            if _lookup_vroot_key(path, vroot) is None:
                broken.append(BrokenLink(css_key, raw_url, f"CSS asset not found in staged site ({path})"))

    stats = {
        "html_pages": len(html_keys),
        "css_files": len(css_keys),
        "virtual_files": len(vroot),
        "links_checked": links_checked,
        "css_assets_checked": css_assets_checked,
        "redirects_resolved": redirects_resolved,
    }
    return broken, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate internal links, anchors, and assets against a staged Roadie Labs build"
    )
    parser.add_argument(
        "--stage-dir",
        default=str(PROJECT_ROOT / "wordpress" / "output-site-stage"),
        help="Path to staged /race/ build directory (default: wordpress/output-site-stage)",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "wordpress" / "output"),
        help="Path to top-level output directory (default: wordpress/output)",
    )
    parser.add_argument(
        "--web-dir",
        default=str(PROJECT_ROOT / "web"),
        help="Path to web/ static assets directory (default: web)",
    )
    parser.add_argument(
        "--og-dir",
        default=None,
        help="Optional directory of generated OG images mounted at /og/",
    )
    parser.add_argument(
        "--check-og",
        action="store_true",
        help="Also verify <meta property='og:image'> and <meta name='twitter:image'> URLs exist",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    import push_wordpress

    vroot = build_virtual_root(
        stage_dir=Path(args.stage_dir),
        output_dir=Path(args.output_dir),
        web_dir=Path(args.web_dir),
        og_dir=Path(args.og_dir) if args.og_dir else None,
    )
    if not any(k.endswith(".html") for k in vroot):
        print(f"ERROR: No staged HTML files found in {args.stage_dir} or {args.output_dir}")
        return 1

    rules = parse_redirect_rules(push_wordpress.build_redirect_block())
    broken, stats = check_staged_site(vroot, rules=rules, check_og=args.check_og)

    print(
        f"Staged link check: {stats['html_pages']} HTML pages, "
        f"{stats['css_files']} CSS files, "
        f"{stats['links_checked']} HTML links/assets, "
        f"{stats['css_assets_checked']} CSS url() assets, "
        f"{stats['redirects_resolved']} .htaccess redirects resolved"
    )

    if broken:
        print(f"\nBROKEN STAGED LINKS ({len(broken)}):")
        for item in broken:
            print(f"  [{item.source}] {item.target} — {item.reason}")
        return 1

    print("All staged internal links, assets, CSS fonts, and anchors resolved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

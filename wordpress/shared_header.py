"""Shared site header used by all generated pages.

Provides get_site_header_html() and get_site_header_css() for a consistent
5-item dropdown nav (RACES, PRODUCTS, COURSES, SERVICES, ABOUT) across
homepage, race profiles, coaching, about, prep kits, series hubs, guide,
methodology, state hubs, vs pages, power rankings, calendar, tier hubs,
and coaching apply pages.
"""
from __future__ import annotations

SITE_BASE_URL = "https://roadielabs.com"
# "Powered by Endurelabs" beside the logo: a plain, crawlable link to the
# Endure Labs home page (Matti, 2026-12-19). No query string, so search
# engines credit endurelabs.app itself.
ENDURE_URL = "https://endurelabs.app/"
POWERED_BY_HTML = f'<a href="{ENDURE_URL}" class="rl-powered-by">Powered by Endurelabs</a>'

LOGO_MARK_HTML = '<img class="rl-site-header-mark" src="/race/assets/rl-logo.svg?v=siped-1" alt="" width="14" height="48">'
# Timing Slip glyph tile (Nov 2026): the mark on a raised paper tile, turned
# -4deg, with the red dot ringed in the page colour. Logo only, never a score.
LOGO_TILE_HTML = (
    '<span class="rl-site-header-tile" aria-hidden="true">'
    + LOGO_MARK_HTML
    + '<span class="rl-site-header-dot"></span></span>'
)


def get_site_header_html(active: str | None = None) -> str:
    """Return the shared site header HTML block.

    The menu toggle script ships with the markup, so every page that renders
    the header can open the phone menu (618 pages had the button and no
    script, Nov 2026). The script binds once however many copies a page has.

    Args:
        active: Which top-level nav item is current. One of:
                "races", "products", "courses", "services", "about".
                Adds aria-current="page" to the matching top-level link.
    """

    def _aria(key: str) -> str:
        return ' aria-current="page"' if active == key else ""

    return f'''<header class="rl-site-header">
  <div class="rl-site-header-inner">
    <div class="rl-site-header-brand">
      <a href="{SITE_BASE_URL}/" class="rl-site-header-logo" aria-label="Roadie Labs">
        {LOGO_TILE_HTML}
        <span class="rl-site-header-wordmark" aria-hidden="true">ROADIE <span>LABS</span></span>
      </a>
      {POWERED_BY_HTML}
    </div>
    <button class="rl-site-header-toggle" type="button" aria-controls="rl-site-header-nav" aria-expanded="false" aria-label="Open navigation">
      <span></span><span></span><span></span>
    </button>
    <nav class="rl-site-header-nav" id="rl-site-header-nav">
      <div class="rl-site-header-item">
        <a href="{SITE_BASE_URL}/road-races/"{_aria("races")}>RACES</a>
        <div class="rl-site-header-dropdown">
          <a href="{SITE_BASE_URL}/road-races/">All Road Races</a>
          <a href="{SITE_BASE_URL}/race/methodology/">How We Rate</a>
        </div>
      </div>
      <div class="rl-site-header-item">
        <a href="{SITE_BASE_URL}/training-plans/"{_aria("products")}>PRODUCTS</a>
        <div class="rl-site-header-dropdown">
          <a href="{SITE_BASE_URL}/training-plans/">Custom Training Plans</a>
        </div>
      </div>
      <a href="{SITE_BASE_URL}/courses/"{_aria("courses")}>COURSES</a>
      <div class="rl-site-header-item">
        <a href="{SITE_BASE_URL}/coaching/"{_aria("services")}>SERVICES</a>
        <div class="rl-site-header-dropdown">
          <a href="{SITE_BASE_URL}/coaching/">Coaching</a>
          <a href="{SITE_BASE_URL}/consulting/">Consulting</a>
        </div>
      </div>
      <a href="{SITE_BASE_URL}/about/"{_aria("about")}>ABOUT</a>
    </nav>
  </div>
</header>
<script>{get_site_header_js()}</script>'''


def get_site_header_css() -> str:
    """Return the site header CSS using var(--rl-*) design tokens."""
    return """
/* ── Site Header ──────────────────────────────────────── */
.rl-site-header { position: sticky; top: 0; z-index: 900; padding: 14px 24px; border-bottom: 1px solid var(--rl-color-dark-navy); background: var(--rl-color-cool-white); }
.rl-site-header-inner { display: flex; align-items: center; justify-content: space-between; max-width: 1200px; margin: 0 auto; }
.rl-site-header-brand { display: flex; flex-wrap: wrap; align-items: center; column-gap: 16px; row-gap: 0; }
.rl-powered-by { color: var(--rl-color-dark-navy); opacity: .75; text-decoration: none; font-family: var(--rl-font-data); font-size: 10px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; white-space: nowrap; transition: color 0.2s, opacity 0.2s; }
.rl-powered-by:hover { color: var(--rl-color-orange); opacity: 1; }
.rl-site-header-logo { display: inline-flex; align-items: center; gap: 14px; min-height: 44px; color: var(--rl-color-dark-navy); text-decoration: none; }
.rl-site-header-tile { position: relative; display: inline-flex; flex: none; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: var(--rl-radius-md); transform: rotate(-4deg); background: var(--rl-gradient-raised); box-shadow: var(--rl-shadow-raised-sm); }
.rl-site-header-mark { display: block; height: 34px; width: auto; flex: none; }
.rl-site-header-dot { position: absolute; right: -3px; bottom: -3px; width: 10px; height: 10px; border-radius: 50%; background: var(--rl-color-score); box-shadow: 0 0 0 2.5px var(--rl-color-cool-white); }
.rl-site-header-wordmark { font-family: var(--rl-font-data); font-size: 17px; font-weight: 700; letter-spacing: .08em; white-space: nowrap; }
.rl-site-header-wordmark span { font-weight: 400; }
.rl-site-header-nav { display: flex; gap: 24px; align-items: center; }
.rl-site-header-toggle { display: none; width: 44px; height: 44px; padding: 10px; border: 2px solid var(--rl-color-dark-navy); background: var(--rl-color-cool-white); cursor: pointer; }
/* Lines never shrink: in the phone flex column, 5px margins overflowed the
   20px content box and flex-shrink squeezed every line to 0px (empty box). */
.rl-site-header-toggle span { display: block; flex: none; width: 20px; height: 2px; margin: 0; background: var(--rl-color-dark-navy); transition: background-color 0.2s; }
.rl-site-header-toggle:hover { background: var(--rl-color-silver); }
.rl-site-header-nav > a,
.rl-site-header-item > a { color: var(--rl-color-dark-navy); text-decoration: none; font-family: var(--rl-font-data); font-size: 11px; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; transition: color 0.2s; }
.rl-site-header-nav > a:hover,
.rl-site-header-item > a:hover { color: var(--rl-color-orange); }
.rl-site-header-nav > a[aria-current="page"],
.rl-site-header-item > a[aria-current="page"] { color: var(--rl-color-orange); }
.rl-external-indicator { margin-left: 2px; font-size: 0.75em; letter-spacing: normal; vertical-align: 0.15em; }

/* Dropdown container */
.rl-site-header-item { position: relative; }
.rl-site-header-dropdown { display: none; position: absolute; top: 100%; left: 0; min-width: 200px; padding: 8px 0; background: var(--rl-color-cool-white); border: 2px solid var(--rl-color-dark-navy); z-index: 1000; }
.rl-site-header-item:hover .rl-site-header-dropdown,
.rl-site-header-item:focus-within .rl-site-header-dropdown { display: block; }
.rl-site-header-dropdown a { display: block; padding: 8px 16px; font-family: var(--rl-font-data); font-size: 11px; font-weight: 400; letter-spacing: 1px; color: var(--rl-color-dark-navy); text-decoration: none; transition: color 0.2s; }
.rl-site-header-dropdown a:hover { color: var(--rl-color-orange); }

@media (max-width: 600px) {
  .rl-site-header { padding: 8px 16px; }
  .rl-site-header-inner { flex-wrap: wrap; justify-content: space-between; gap: 8px; }
  .rl-site-header-mark { height: 42px; }
  .rl-site-header-wordmark { font-size: 14px; }
  .rl-site-header-brand { flex-direction: column; align-items: flex-start; }
  .rl-powered-by { font-size: 9px; margin-top: -4px; }
  .rl-site-header-toggle { display: inline-flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px; }
  .rl-site-header-nav { display: none; width: 100%; flex-direction: column; align-items: stretch; gap: 0; border-top: 2px solid var(--rl-color-dark-navy); padding-top: 8px; }
  .rl-site-header-nav.is-open { display: flex; }
  .rl-site-header-item { width: 100%; }
  .rl-site-header-nav > a,
  .rl-site-header-item > a { display: flex; align-items: center; min-height: 44px; padding: 0 4px; font-size: 11px; letter-spacing: 1.5px; }
  .rl-site-header-dropdown { display: block; position: static; min-width: 0; padding: 0 0 8px 12px; border: 0; background: transparent; }
  .rl-site-header-dropdown a { min-height: 44px; display: flex; align-items: center; padding: 0 4px; font-size: 11px; }
}
"""


def get_site_header_js() -> str:
    """Return the shared header behavior without inline handlers."""
    return """
(function() {
  var toggle = document.querySelector('.rl-site-header-toggle');
  var nav = document.getElementById('rl-site-header-nav');
  if (!toggle || !nav) return;
  // Bind once: pages also carry this script inline or in rl-scripts.<hash>.js,
  // and a second listener closed the menu on the same tap (Nov 2026).
  if (toggle.getAttribute('data-rl-nav-bound') === '1') return;
  toggle.setAttribute('data-rl-nav-bound', '1');
  toggle.addEventListener('click', function() {
    var expanded = toggle.getAttribute('aria-expanded') === 'true';
    toggle.setAttribute('aria-expanded', expanded ? 'false' : 'true');
    toggle.setAttribute('aria-label', expanded ? 'Open navigation' : 'Close navigation');
    nav.classList.toggle('is-open', !expanded);
  });
})();
"""

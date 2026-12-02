"""Separate Endure subscription offer; plan and coaching purchases keep their terms."""
import re
from datetime import date, timedelta
from urllib.parse import urlencode

SIGNUP_URL = "https://endurelabs.app/sign-up?" + urlencode({
    "discipline": "road", "interval": "year", "utm_source": "roadie-labs",
    "utm_medium": "site-footer", "utm_campaign": "endure_plan",
    "utm_content": "site_footer",
})

def get_endure_offer_html() -> str:
    return f'''<aside class="endure-trial-offer" aria-label="Endure training app">
<style>
.endure-trial-offer {{max-width:960px;margin:0 auto;padding:24px;box-sizing:border-box;text-align:left;color:var(--rl-color-silver);background:var(--rl-color-dark-navy);border-top:1px solid currentColor}}
.endure-trial-offer h4 {{font:700 14px var(--rl-font-data,monospace);letter-spacing:.08em;margin:0 0 8px}}
.endure-trial-offer p {{font:16px/1.5 var(--rl-font-editorial,Georgia,serif);margin:8px 0;max-width:66ch;color:inherit}}
.endure-trial-offer nav {{display:flex;flex-wrap:wrap;gap:12px}}
.endure-trial-offer a {{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;color:inherit;font:700 13px var(--rl-font-data,monospace);text-decoration:underline}}
.endure-trial-offer a:focus-visible {{outline:2px solid currentColor;outline-offset:3px}}
.endure-trial-offer .endure-trial-terms {{font-size:14px}}
</style>
<h4>ENDURE</h4>
<p>Your training, in one place.</p>
<nav aria-label="Endure"><a href="{SIGNUP_URL.replace('&', '&amp;')}" data-ga="endure_plan_click" data-ga-surface="site-footer" data-ga-race="" data-ga-label="site_footer">Try Endure for 14 days</a><a href="https://endurelabs.app/help">Endure Help Center</a></nav>
<p class="endure-trial-terms">14 days free. Card required. Then your selected plan bills automatically unless you cancel. Cancel online before your trial ends to avoid a charge. Available to eligible new subscribers.</p>
</aside>'''


ENDURE_RACE_CTA = "Train for this race in Endure"
ENDURE_PRICE_SHORT = "$24/mo"
ENDURE_PRICE_LINE = "$24/month"
ENDURE_ANNUAL_PRICE = "$199/yr"
ENDURE_ANNUAL_PER_MONTH = "$16.58/mo"
ENDURE_CTA_PRICE = "$24/MO"
ENDURE_TRIAL_NOTE = "14-day free trial \u00b7 $24/mo after (or $199/yr)"
ENDURE_TERMS_SHORT = (
    "14-day free trial, then $24/mo (or $199/yr). Card required. "
    "Cancel before the trial ends to avoid a charge."
)
ENDURE_PLAN_COPY = "Or train in Endure: $24/month, 14 days free"

_EXCLUDED_ELIGIBILITY = frozenset({"defunct", "cancelled"})
_EXCLUDED_CLEARANCE = frozenset({"source_blocked"})

_MONTHS = {
    "January": 1, "Jan": 1, "February": 2, "Feb": 2, "March": 3, "Mar": 3,
    "April": 4, "Apr": 4, "May": 5, "June": 6, "Jun": 6, "July": 7, "Jul": 7,
    "August": 8, "Aug": 8, "September": 9, "Sep": 9, "October": 10, "Oct": 10,
    "November": 11, "Nov": 11, "December": 12, "Dec": 12,
}
_DATE_RE = re.compile(r"^(\d{4}): ([A-Z][a-z]+) (\d{1,2})(?![\d\u2013-])")
_UNSURE_RE = re.compile(r"PATTERN|ESTIMATE|TBD|DROPPED|CANCEL|tentative", re.I)
_MAX_DAYS_AHEAD = 730


def _race_date(vitals: dict, today: date) -> "date | None":
    text = vitals.get("date_specific") or ""
    match = _DATE_RE.match(text)
    if not match or _UNSURE_RE.search(text):
        return None
    month = _MONTHS.get(match.group(2))
    if not month:
        return None
    try:
        when = date(int(match.group(1)), month, int(match.group(3)))
    except ValueError:
        return None
    return when if today < when <= today + timedelta(days=_MAX_DAYS_AHEAD) else None


def _number(value) -> "str | None":
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return f"{value:g}"


def _climbing_ft(vitals: dict) -> "str | None":
    raw = _number(vitals.get("elevation_ft"))
    if raw:
        return raw
    match = re.fullmatch(r"([\d,]+(?:\.\d+)?) ft", str(vitals.get("elevation") or "").strip())
    return _number(float(match.group(1).replace(",", ""))) if match else None


def _is_eligible_road_race(race: dict) -> bool:
    """Return True if a race is an active, non-blocked, road-discipline event."""
    slug = race.get("slug")
    if not isinstance(slug, str) or not slug.strip():
        return False
    eligibility_status = str((race.get("eligibility") or {}).get("status") or "").strip().lower()
    if eligibility_status in _EXCLUDED_ELIGIBILITY:
        return False
    clearance_status = str((race.get("training_plan_clearance") or {}).get("status") or "").strip().lower()
    if clearance_status in _EXCLUDED_CLEARANCE:
        return False
    flags = race.get("catalog_flags") or {}
    if flags.get("discipline_mismatch") or flags.get("duplicate_of"):
        return False
    discipline = str(race.get("discipline") or "").strip().lower()
    if discipline and discipline != "road":
        return False
    return True


def endure_signup_url(
    *,
    medium: str = "site-footer",
    campaign: str = "endure_plan",
    content: "str | None" = None,
    race: "str | None" = None,
    interval: str = "year",
) -> str:
    """Generic road Endure sign-up link with Roadie Labs UTM attribution."""
    params = {
        "discipline": "road",
        "interval": interval,
        "utm_source": "roadie-labs",
        "utm_medium": medium,
        "utm_campaign": campaign,
    }
    if content:
        params["utm_content"] = content
    if race:
        clean_slug = re.sub(r"[^a-z0-9-]", "", str(race).strip().lower())
        if clean_slug:
            params["race"] = clean_slug
    return "https://endurelabs.app/sign-up?" + urlencode(params)


def endure_plan_url(
    race: dict,
    today: "date | None" = None,
    *,
    medium: str = "race-page",
    campaign: str = "endure_plan",
) -> "str | None":
    """Endure sign-up link carrying confirmed road-race facts for Endure's race handoff."""
    if not _is_eligible_road_race(race):
        return None
    vitals = race.get("vitals") or {}
    when = _race_date(vitals, today or date.today())
    distance = _number(vitals.get("distance_mi"))
    climbing = _climbing_ft(vitals)
    name = race.get("name")
    if not (when and distance and isinstance(name, str) and name.strip()):
        return None
    params = {
        "race": race["slug"].strip(),
        "race_name": name.strip(),
        "race_date": when.isoformat(),
        "distance_mi": distance,
    }
    if climbing:
        params["elevation_ft"] = climbing
    params.update({
        "discipline": "road",
        "utm_source": "roadie-labs",
        "utm_medium": medium,
        "utm_campaign": campaign,
    })
    return "https://endurelabs.app/sign-up?" + urlencode(params)

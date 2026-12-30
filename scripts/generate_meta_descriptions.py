#!/usr/bin/env python3
"""Generate meta-descriptions.json for WordPress AIOSEO override.

Produces seo/meta-descriptions.json with meta descriptions for all WordPress
pages and posts. All entries are hand-crafted — race guide pages preserve
source=race-data linkage for cross-referencing with race-data JSON.

Usage:
    python scripts/generate_meta_descriptions.py             # Generate JSON
    python scripts/generate_meta_descriptions.py --dry-run   # Show without writing
    python scripts/generate_meta_descriptions.py --stats     # Show statistics
    python scripts/generate_meta_descriptions.py --validate  # Run validation checks
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RACE_DATA_DIR = PROJECT_ROOT / "race-data"
OUTPUT_FILE = PROJECT_ROOT / "seo" / "meta-descriptions.json"

# ── Race guide entries: hand-crafted with race-data linkage ───────────
# Format: (wp_id, wp_slug, race_data_slug, description, focus_keyword)
# Each description uses the race's personality — no templates, no filler.

RACE_GUIDE_ENTRIES = [
    (4993, "letape-du-tour-race-guide", "letape-du-tour",
     "L'Etape du Tour race guide: 106 miles and 17,717 ft on an official Tour de France stage. Tier 1, 90/100. Closed alpine roads at full intensity.",
     "L'Etape du Tour"),
    (4994, "maratona-dles-dolomites-race-guide", "maratona-dles-dolomites",
     "Maratona dles Dolomites race guide: 86 miles and 13,878 ft across seven Dolomite passes. Tier 1, 90/100. Europe's premier closed-road gran fondo.",
     "Maratona dles Dolomites"),
    (4995, "cheaha-challenge-gran-fondo-race-guide", "cheaha-challenge-gran-fondo",
     "Cheaha Challenge Gran Fondo race guide: 126 miles and 13,000 ft across Alabama's steepest ridges. Tier 1, 87/100. America's toughest UCI qualifier.",
     "Cheaha Challenge Gran Fondo"),
    (4996, "haute-route-alps-race-guide", "haute-route-alps",
     "Haute Route Alps race guide: 502 miles and 63,173 ft over iconic French Alpine cols. Tier 1, 87/100. Seven days of pro-style stage racing.",
     "Haute Route Alps"),
    (4997, "la-marmotte-race-guide", "la-marmotte",
     "La Marmotte race guide: 110 miles and 16,990 ft over Glandon, Telegraphe, Galibier, and Alpe d'Huez. Tier 1, 86/100. The benchmark Alpine sportive.",
     "La Marmotte"),
    (4998, "mallorca-312-race-guide", "mallorca-312",
     "Mallorca 312 race guide: 194 miles and 16,568 ft around the Serra de Tramuntana before broom wagons catch you. Tier 1, 86/100.",
     "Mallorca 312"),
    (4999, "tour-of-flanders-sportive-race-guide", "tour-of-flanders-sportive",
     "Tour of Flanders Sportive race guide: 154 miles over Flemish cobbles and steep bergs. Tier 1, 86/100. Paterberg and Koppenberg test everything.",
     "Tour of Flanders Sportive"),
    (5000, "le-loop-race-guide", "le-loop",
     "Le Loop race guide: ride the entire Tour de France route one week before the pros. Tier 1, 84/100. 2,130 miles and 172,566 ft of climbing.",
     "Le Loop"),
    (5001, "quebrantahuesos-race-guide", "quebrantahuesos",
     "Quebrantahuesos race guide: 123 miles and 11,483 ft through the Spanish and French Pyrenees. Tier 1, 84/100. Spain's most storied gran fondo.",
     "Quebrantahuesos"),
    (5002, "gran-fondo-maryland-race-guide", "gran-fondo-maryland",
     "Gran Fondo Maryland race guide: 87 miles and 8,500 ft with timed mountain KOM segments near Frederick. Tier 1, 83/100. East Coast climbing benchmark.",
     "Gran Fondo Maryland"),
    (5003, "leroica-race-guide", "leroica",
     "L'Eroica race guide: 131 miles across Tuscany's white roads on pre-1987 vintage steel bikes. Tier 1, 83/100. Pure cycling heritage in Chianti.",
     "L'Eroica"),
    (5004, "mount-baker-hill-climb-race-guide", "mount-baker-hill-climb",
     "Mount Baker Hill Climb race guide: 22 miles and 4,462 ft straight up to Artist Point. Tier 1, 83/100. Pacing and power-to-weight decide the day.",
     "Mount Baker Hill Climb"),
    (5005, "paris-brest-paris-race-guide", "paris-brest-paris",
     "Paris-Brest-Paris race guide: 758 miles and 36,089 ft of nonstop randonneuring across France. Tier 1, 83/100. Sleep strategy defines survival.",
     "Paris-Brest-Paris"),
    (5006, "strade-bianche-gran-fondo-race-guide", "strade-bianche-gran-fondo",
     "Strade Bianche Gran Fondo race guide: 86 miles finishing on Siena's Piazza del Campo. Tier 1, 83/100. Tuscan white sectors and punchy climbs.",
     "Strade Bianche Gran Fondo"),
    (5007, "lardechoise-race-guide", "lardechoise",
     "L'Ardechoise race guide: 137 miles and 14,485 ft through southern France's Ardeche gorges. Tier 1, 81/100. Entire villages line the roadside.",
     "L'Ardechoise"),
    (5008, "paris-roubaix-challenge-race-guide", "paris-roubaix-challenge",
     "Paris-Roubaix Challenge race guide: 106 miles across Northern France's brutal pavé to the Roubaix Velodrome. Tier 1, 81/100. Bike setup saves hands.",
     "Paris-Roubaix Challenge"),
    (5009, "eroica-japan-race-guide", "eroica-japan",
     "Eroica Japan race guide: 113 miles and 12,651 ft through Ibaraki prefecture on classic steel frames. Tier 1, 80/100. Vintage ritual meets Japanese roads.",
     "Eroica Japan"),
    (5010, "gfny-lourdes-tourmalet-race-guide", "gfny-lourdes-tourmalet",
     "GFNY Lourdes Tourmalet race guide: 98 miles and 13,333 ft climbing Col du Tourmalet and Hautacam. Tier 1, 80/100. Pure Pyrenean suffering.",
     "GFNY Lourdes Tourmalet"),
    (5011, "grafton-to-inverell-classic-race-guide", "grafton-to-inverell-classic",
     "Grafton to Inverell Classic race guide: 142 miles and 11,096 ft over Gibraltar Range. Tier 1, 80/100. Australia's toughest one-day road race.",
     "Grafton to Inverell Classic"),
    (5012, "haute-route-dolomites-race-guide", "haute-route-dolomites",
     "Haute Route Dolomites race guide: 280 miles and 47,572 ft across iconic Italian mountain passes. Tier 1, 80/100. Five days of relentless vertical.",
     "Haute Route Dolomites"),
    (5013, "taiwan-kom-challenge-race-guide", "taiwan-kom-challenge",
     "Taiwan KOM Challenge race guide: 65 miles climbing from sea level to 10,745 ft at Wuling Pass. Tier 1, 80/100. One continuous mountain ascent.",
     "Taiwan KOM Challenge"),
    (5014, "cape-town-cycle-tour-race-guide", "cape-town-cycle-tour",
     "Cape Town Cycle Tour race guide: 68 miles along Chapman's Peak and Suikerbossie. Tier 1, 76/100. 35,000 riders and fierce coastal crosswinds.",
     "Cape Town Cycle Tour"),
]

# Skipped pages (noindexed utility pages)
SKIP_IDS = {3938, 3246, 3245, 3244}  # cart, instructor-reg, student-reg, dashboard

MAX_DESC_LENGTH = 160
MIN_DESC_LENGTH = 50
MAX_TITLE_LENGTH = 60
MIN_TITLE_LENGTH = 30

# ── Title overrides: keyword-forward, 30-60 chars, "{Topic} | Roadie Labs" ──
# Indexed by wp_id. Every entry in RACE_GUIDE_ENTRIES and MANUAL_ENTRIES
# should have a corresponding title here.

TITLE_MAP = {
    # ── Race Guide Pages ──
    4993: "L'Etape du Tour Race Guide | Roadie Labs",
    4994: "Maratona dles Dolomites Guide | Roadie Labs",
    4995: "Cheaha Challenge Race Guide | Roadie Labs",
    4996: "Haute Route Alps Race Guide | Roadie Labs",
    4997: "La Marmotte Race Guide | Roadie Labs",
    4998: "Mallorca 312 Race Guide | Roadie Labs",
    4999: "Tour of Flanders Sportive Guide | Roadie Labs",
    5000: "Le Loop Tour Route Race Guide | Roadie Labs",
    5001: "Quebrantahuesos Race Guide | Roadie Labs",
    5002: "Gran Fondo Maryland Guide | Roadie Labs",
    5003: "L'Eroica Chianti Race Guide | Roadie Labs",
    5004: "Mount Baker Hill Climb Guide | Roadie Labs",
    5005: "Paris-Brest-Paris Race Guide | Roadie Labs",
    5006: "Strade Bianche Gran Fondo Guide | Roadie Labs",
    5007: "L'Ardechoise Race Guide | Roadie Labs",
    5008: "Paris-Roubaix Challenge Guide | Roadie Labs",
    5009: "Eroica Japan Race Guide | Roadie Labs",
    5010: "GFNY Lourdes Tourmalet Guide | Roadie Labs",
    5011: "Grafton to Inverell Race Guide | Roadie Labs",
    5012: "Haute Route Dolomites Guide | Roadie Labs",
    5013: "Taiwan KOM Challenge Guide | Roadie Labs",
    5014: "Cape Town Cycle Tour Guide | Roadie Labs",

    # ── Core Pages ──
    448: "Road Race Database & Training Plans | Roadie Labs",
    451: "Contact & Support | Roadie Labs",
    470: "The Ultimate Road Cycling Guide | Roadie Labs",
    5016: "Road Cycling Training Plans | Roadie Labs",
    5017: "Training Plan Questionnaire | Roadie Labs",
    5018: "Road Race Database | Roadie Labs",
    5042: "Road Cycling Resources | Roadie Labs",
    5043: "Road Cycling Coaching | Roadie Labs",
    5045: "Road Cycling Articles | Roadie Labs",

    # ── Training Content Pages ──
    5027: "Popular Road Training Plans | Roadie Labs",
    5029: "Anaerobic Assessment for Cycling | Roadie Labs",
    5030: "Training and Relationships | Roadie Labs",
    5031: "Aerobic Endurance Test | Roadie Labs",
    5032: "How to Improve Cycling Performance | Roadie Labs",
    5033: "Frequency, Duration & Intensity | Roadie Labs",
    5034: "TrainingPeaks Training Zones | Roadie Labs",
    5035: "Aerobic Threshold Assessment | Roadie Labs",
    5036: "How Much Faster Could You Be? | Roadie Labs",
    5037: "Custom Road Training Plans | Roadie Labs",
    5038: "Is Cycling Coaching Worth It? | Roadie Labs",
    5039: "Training Plans FAQ | Roadie Labs",

    # ── Standalone Race Pages ──
    5019: "La Stelvio Santini Gran Fondo | Roadie Labs",
    5020: "Triple Bypass Colorado Ride | Roadie Labs",
    5021: "Otztaler Radmarathon Guide | Roadie Labs",
    5022: "GFNY NYC Gran Fondo Race | Roadie Labs",
    5023: "Maratona Dolomites Breakdown | Roadie Labs",
    5026: "Paris-Roubaix Challenge Race | Roadie Labs",
    5028: "Mt. Washington Hillclimb Race | Roadie Labs",

    # ── Other Pages ──
    5024: "Road Cycling Services | Roadie Labs",
    5025: "Roadie Labs Values | Roadie Labs",
    5040: "TrainingPeaks User Guide | Roadie Labs",
    5041: "TrainingPeaks Athlete Guide | Roadie Labs",

    # ── Blog Posts: Race Reports ──
    1923: "L'Etape du Tour Race Report | Roadie Labs",
    1964: "Maratona Dolomites Race Report | Roadie Labs",
    2065: "Triple Bypass Race Report | Roadie Labs",
    2209: "Granfondo Nove Colli Report | Roadie Labs",
    2324: "GFNY NYC Race Report | Roadie Labs",
    2790: "Iron Horse Classic Race Report | Roadie Labs",
    2844: "Nove Colli Return Race Report | Roadie Labs",
    3203: "Maratona Best Bike Split Pacing | Roadie Labs",
    3353: "Mt. Washington Hillclimb Report | Roadie Labs",
    3433: "Maratona Clean Ride Report | Roadie Labs",
    3483: "Strade Bianche Gran Fondo Report | Roadie Labs",
    3504: "Quebrantahuesos Race Report | Roadie Labs",
    3520: "GFNY NYC Redemption Ride | Roadie Labs",
    3537: "Granfondo Nove Colli Part 3 | Roadie Labs",
    3749: "Paris-Roubaix Challenge Report | Roadie Labs",
    3796: "La Marmotte Race Report | Roadie Labs",

    # ── Blog Posts: Tour of the Gila (2024) ──
    3631: "Tour of the Gila Stage 3 | Roadie Labs",
    3641: "Tour of the Gila Stage 2 | Roadie Labs",
    3653: "Tour of the Gila Stage 1 | Roadie Labs",
    3662: "Tour of the Gila Stage 4 | Roadie Labs",
    3673: "Tour of the Gila Stage 5 | Roadie Labs",

    # ── Blog Posts: Tour of the Gila (2023) ──
    3278: "Gila Tyrone Time Trial | Roadie Labs",
    3281: "Gila Inner Loop Road Race | Roadie Labs",
    3297: "Gila Silver City Criterium | Roadie Labs",
    3306: "Gila Monster Stage Report | Roadie Labs",
    3335: "Gila Mogollon Stage Report | Roadie Labs",

    # ── Blog Posts: The Double ──
    2552: "The Double: Day 1 | Roadie Labs",
    2563: "The Double: Day 2 | Roadie Labs",
    2592: "The Double: Day 3 | Roadie Labs",
    2608: "The Double: Day 4 | Roadie Labs",
    2623: "The Double: Day 5 | Roadie Labs",
    2635: "The Double: Day 6 | Roadie Labs",
    2649: "The Double: Day 8 | Roadie Labs",
    2663: "The Double: Day 9 | Roadie Labs",
    2673: "The Double: Day 10 | Roadie Labs",
    2684: "The Double: Day 11 | Roadie Labs",
    2696: "The Double: Day 12 | Roadie Labs",
    2716: "The Double: Day 13 | Roadie Labs",

    # ── Blog Posts: Training & Mindset ──
    2014: "Road Race Hydration Guide | Roadie Labs",
    2161: "Dopamine and Cycling Performance | Roadie Labs",
    2191: "Train Your Heart for Cycling | Roadie Labs",
    2298: "Cycling Goal Setting | Roadie Labs",
    2394: "Training Consistency | Roadie Labs",
    2414: "The Racing Mindset Switch | Roadie Labs",
    2445: "Your Frame of Reference | Roadie Labs",
    2469: "How to Do Cycling Workouts Right | Roadie Labs",
    2521: "HRV for Endurance Athletes | Roadie Labs",
    2904: "Athletic Advice BS Detector | Roadie Labs",
    2927: "Stop Sandbagging Your Goals | Roadie Labs",
    2942: "Holiday Training Guide | Roadie Labs",
    2956: "Masters Cycling Advantage | Roadie Labs",
    1269: "Beer and Cycling Performance | Roadie Labs",
    1431: "Cross-Training for Cyclists | Roadie Labs",
    1499: "Cycling Nutrition Habits | Roadie Labs",
    1533: "Talent vs. Work in Cycling | Roadie Labs",
    1626: "Power Meter Mistakes | Roadie Labs",
    915: "Strength Training for Cyclists | Roadie Labs",

    # ── Blog Posts: Reviews & Analysis ──
    901: "WHOOP Review for Cyclists | Roadie Labs",
    1078: "Do You Need a Power Meter? | Roadie Labs",
    1186: "Why Did Tom Dumoulin Retire? | Roadie Labs",
    1230: "In Defense of FTP | Roadie Labs",
    1496: "How to Measure Cycling Fitness | Roadie Labs",
    4060: "FasCat AI Coaching Review | Roadie Labs",

    # ── Blog Posts: Culture & Philosophy ──
    922: "The Tao of Tom — Cycling Mentor | Roadie Labs",
    1673: "Sportsmanship in Road Racing | Roadie Labs",
    1879: "Humility Precedes Mastery | Roadie Labs",
    2345: "Gratitude in Cycling | Roadie Labs",
    2830: "Irony in Cycling Culture | Roadie Labs",
    2916: "End of Cycling Season | Roadie Labs",
    3581: "Cycling Work Ethic | Roadie Labs",
    3594: "Eight Years of Coaching Nate | Roadie Labs",
    3617: "Yoga for Cyclists | Roadie Labs",
    3694: "Lessons from Silver City | Roadie Labs",
    3791: "Stay Present on the Bike | Roadie Labs",
    3811: "Cycling Daily Habits | Roadie Labs",
    3825: "Cycling Injury Recovery | Roadie Labs",
    3945: "Cycling Motivation | Roadie Labs",
}


# ── Manual entries: hand-crafted meta descriptions ─────────────────────
# Format: (wp_id, wp_type, slug, description, og_description, focus_keyword)

MANUAL_ENTRIES = [
    # ── Core Pages ──
    (448, "page", "home",
     "Road cycling data, coaching, and training plans. {race_count} gran fondos and sportives rated on 14 criteria. Built for cyclists who take road racing seriously.",
     "Road cycling data, coaching, and training plans. {race_count} gran fondos and sportives rated and ranked on 14 criteria.",
     "road cycling"),
    (451, "page", "contact",
     "Contact Roadie Labs with questions about races, training plans, coaching, or the race database. We respond to everything.",
     None, "contact road labs"),
    (470, "page", "the-ultimate-road-racing-guide",
     "The definitive road cycling guide: bike setup, training, nutrition, race strategy, and everything between the start and finish line.",
     None, "road cycling guide"),
    (5016, "page", "training-plans",
     "Adaptive road cycling training plans built for your goal race in Endure Labs. 14-day free trial, no card required. $24/mo (or $199/yr) if you choose a plan.",
     "Road cycling training plans built for your goal race. 16-week periodized programs with race-specific prep.",
     "road cycling training plans"),
    (5017, "page", "questionnaire",
     "Training plan questionnaire: tell us your cycling background, goals, and target race. Your answers build a plan tailored to your life.",
     None, "training plan questionnaire"),
    (5018, "page", "road-races",
     "Search, filter, and compare {race_count} road races worldwide. Rated on 14 criteria including prestige, climbing, and logistics.",
     "Search and compare {race_count} road races worldwide. Rated on 14 criteria including prestige, climbing, and logistics.",
     "road races"),
    (5042, "page", "resources",
     "Road cycling resources: race calendars, training tools, nutrition calculators, and recommended gear from real experience.",
     None, "road cycling resources"),
    (5043, "page", "coaching",
     "Road cycling coaching: structured training, race strategy, and honest feedback from a real coach. Plans from $199 every 4 weeks.",
     "Road cycling coaching with structured training and race strategy. Plans from $199 every 4 weeks.",
     "road cycling coaching"),
    (5045, "page", "articles",
     "Road cycling articles: race reports, training insights, and analysis. First-person accounts from the start line to the finish.",
     None, "road cycling articles"),

    # ── Training Content Pages ──
    (5027, "page", "popular-training-plans",
     "Browse popular road cycling training plans by race. Gran fondos, sportives, centuries, and more. Each plan is race-specific.",
     None, "road cycling training plans"),
    (5029, "page", "the-anaerobic-assessment-2",
     "Anaerobic assessment for cycling: structured 30-second and 1-minute efforts to test your capacity. Know where you stand.",
     None, "anaerobic assessment"),
    (5030, "page", "how-to-make-sure-training-doesnt-destroy-your-relationship",
     "Cycling and relationships: how to train seriously without wrecking your partnership. Practical advice for athletes with lives.",
     None, "cycling and relationships"),
    (5031, "page", "the-aerobic-endurance-test",
     "Aerobic endurance test: a structured field protocol to assess your engine before building your training plan.",
     None, "aerobic endurance test"),
    (5032, "page", "how-to-improve-at-anything",
     "How to improve cycling performance through deliberate practice: feedback loops, progressive overload, and focused work.",
     None, "improve cycling performance"),
    (5033, "page", "the-big-three-frequency-duration-and-intensity",
     "Frequency, duration, and intensity: the three training variables that determine your fitness. Master them and you master cycling.",
     None, "training variables"),
    (5034, "page", "how-and-why-to-set-your-training-zones-in-trainingpeaks",
     "Set TrainingPeaks training zones correctly. Why it matters, how to do it, and the mistakes most athletes make.",
     None, "TrainingPeaks training zones"),
    (5035, "page", "the-assessment-aerobic-6",
     "The aerobic threshold assessment: a structured protocol to find your Zone 2 ceiling and build endurance training around it.",
     None, "aerobic threshold assessment"),
    (5036, "page", "how-much-faster-could-you-be",
     "Faster road cycling: how much faster could you be? A realistic breakdown of where time gains come from with structured training.",
     None, "faster road cycling"),
    (5037, "page", "custom-training-plans",
     "Custom road training plans built around your schedule, your race, and your physiology. Not a template. A real plan.",
     None, "custom road training plan"),
    (5038, "page", "is-coaching-worth-it",
     "Is cycling coaching worth it? An honest breakdown of when coaching works, when it doesn't, and who actually benefits.",
     None, "cycling coaching worth it"),
    (5039, "page", "training-plans-faq",
     "Training plan FAQ: how they work, what's included, how to adjust for life, and what happens when things go sideways.",
     None, "training plan FAQ"),

    # ── Standalone Race Pages (hand-crafted to avoid duplicating race-guide descriptions) ──
    (5019, "page", "la-stelvio-santini",
     "La Stelvio Santini: 94 miles and 15,010 ft from Bormio over Mortirolo and Passo dello Stelvio. How to pace Italy's toughest climbs.",
     None, "La Stelvio Santini"),
    (5020, "page", "triple-bypass",
     "Triple Bypass in Colorado: 118 miles across Juniper, Loveland, and Vail passes at altitude. Pacing and hydration above 11,000 feet.",
     None, "Triple Bypass"),
    (5021, "page", "otztaler-radmarathon",
     "Otztaler Radmarathon: 141 miles and 18,045 ft over four Alpine passes from Solden. Course strategy, nutrition, and pacing traps.",
     None, "Otztaler Radmarathon"),
    (5022, "page", "gfny-nyc",
     "GFNY NYC: racing 85 miles from the George Washington Bridge through Bear Mountain and Rockland County. Pack tactics and climb pacing.",
     None, "GFNY NYC"),
    (5023, "page", "maratona-dles-dolomites-2",
     "Maratona dles Dolomites breakdown: pacing the Sella Ronda loop, Passo Giau's brutal gradients, and fueling for 13,878 ft of climbing.",
     None, "Maratona dles Dolomites"),
    (5026, "page", "paris-roubaix-challenge",
     "Paris-Roubaix Challenge: everything about 106 miles across Northern France's pavé sectors. Tire pressure, hand care, and cobble pacing.",
     None, "Paris-Roubaix Challenge"),
    (5028, "page", "mt-washington-hillclimb",
     "Mt. Washington Hillclimb: 7.6 miles at 12% average grade up the Auto Road. Pacing strategy for the relentless gradient and summit wind.",
     None, "Mt. Washington Hillclimb"),

    # ── Other Pages ──
    (5024, "page", "articles-2",
     "Road cycling services: coaching, custom training plans, consulting, and race preparation for every level of cyclist.",
     None, "road cycling services"),
    (5025, "page", "road-labs-values",
     "Roadie Labs values: honest coaching, data-driven training, and respect for the athletes doing the actual work.",
     None, "road labs values"),
    (5040, "page", "trainingpeaks-athlete-user-guide-2",
     "TrainingPeaks user guide: how to read your dashboard, interpret metrics, and get the most from your training plan.",
     None, "TrainingPeaks user guide"),
    (5041, "page", "trainingpeaks-athlete-user-guide",
     "TrainingPeaks guide for athletes: dashboard, metrics, compliance, and how to communicate effectively with your coach.",
     None, "TrainingPeaks guide"),

    # ── Blog Posts: Race Reports ──
    (1923, "post", "i-screwed-up-letape-du-tour-so-you-dont-have-to",
     "L'Etape du Tour race report: what went wrong, what I learned, and what you should do differently on 106 miles of Alpine climbing.",
     None, "L'Etape du Tour race report"),
    (1964, "post", "i-screwed-up-maratona-dolomites-so-you-dont-have-to",
     "Maratona dles Dolomites race report: the pacing mistakes I made across 13,878 feet of Dolomite passes, so you can avoid them.",
     None, "Maratona dles Dolomites race report"),
    (2065, "post", "i-screwed-up-triple-bypass-so-you-dont-have-to",
     "Triple Bypass race report: pacing mistakes, altitude miscalculations, and lessons from Colorado's 118-mile mountain classic.",
     None, "Triple Bypass race report"),
    (2209, "post", "i-didnt-screw-up-nove-colli-and-neither-do-you",
     "Nove Colli race report: how to execute a clean gran fondo across nine Romagna hills when everything finally goes according to plan.",
     None, "Nove Colli race report"),
    (2324, "post", "i-screwed-up-gfny-nyc-so-you-dont-have-to",
     "GFNY NYC race report: surging too early out of Fort Lee and the pacing lessons I keep learning the hard way on Bear Mountain.",
     None, "GFNY NYC race report"),
    (2790, "post", "i-screwed-up-the-ironhorse-classic-so-you-dont-have-to",
     "Iron Horse race report: what happens when ego writes checks your legs can't cash on Durango's climbs at the Bicycle Classic.",
     None, "Iron Horse race report"),
    (2844, "post", "i-didnt-screw-up-nove-colli-again-and-neither-do-you",
     "Nove Colli race report, part two: another clean execution in Cesenatico and proof that consistency beats early heroics.",
     None, "Nove Colli"),
    (3203, "post", "hacking-maratona-dolomites-with-best-bike-split",
     "Best Bike Split for Maratona Dolomites: how to build a data-driven pacing plan for seven passes and 13,878 feet of climbing.",
     None, "Best Bike Split"),
    (3353, "post", "i-screwed-up-mt-washington-so-you-dont-have-to",
     "Mt. Washington Hillclimb race report: overgeared on the Auto Road and the pacing mistakes that turned 7.6 miles into a survival march.",
     None, "Mt. Washington Hillclimb race report"),
    (3433, "post", "i-didnt-screw-up-maratona-dolomites-and-you-dont-have-to-either",
     "Maratona dles Dolomites race report: what a well-executed Alpine gran fondo looks like when you finally respect Passo Giau.",
     None, "Maratona dles Dolomites race report"),
    (3483, "post", "i-didnt-screw-up-strade-bianche-and-neither-do-you",
     "Strade Bianche Gran Fondo race report: executing a clean ride on Tuscany's white sectors and finishing strong in Siena.",
     None, "Strade Bianche Gran Fondo race report"),
    (3504, "post", "i-screwed-up-quebrantahuesos-so-you-dont-have-to",
     "Quebrantahuesos race report: overcooked Marie Blanque, paid the price on Portalet. Lessons from 123 miles in the Pyrenees.",
     None, "Quebrantahuesos race report"),
    (3520, "post", "i-didnt-screw-up-gfny-nyc-and-neither-do-you",
     "GFNY NYC race report: a clean ride across Bear Mountain and Harriman State Park. What redemption looks like after years of mistakes.",
     None, "GFNY NYC race report"),
    (3537, "post", "i-didnt-screw-up-nove-colli-and-neither-do-you-2",
     "Nove Colli race report: the third time back in Cesenatico, another clean ride. Some gran fondos just fit your strengths.",
     None, "Nove Colli"),
    (3749, "post", "i-screwed-up-paris-roubaix-challenge-so-you-dont-have-to",
     "Paris-Roubaix Challenge race report: the tire pressure and pacing mistakes that stack up across 106 miles of French pavé.",
     None, "Paris-Roubaix Challenge race report"),
    (3796, "post", "i-messed-up-la-marmotte-so-you-dont-have-to",
     "La Marmotte race report: the Croix de Fer, the Galibier, and the pacing mistakes that leave you empty before Alpe d'Huez.",
     None, "La Marmotte race report"),

    # ── Blog Posts: Tour of the Gila (2024) ──
    (3631, "post", "tour-of-the-gila-stage-3-my-life-is-a-mistake",
     "Tour of the Gila Stage 3 race report: the Gila Monster stage, where the climbs get personal and the legs stop cooperating.",
     None, "Tour of the Gila stage 3"),
    (3641, "post", "tour-of-the-gila-stage-what-is-cole-doing",
     "Tour of the Gila Stage 2 race report: tactics, breakaways, and the chaos of racing in Silver City's high desert.",
     None, "Tour of the Gila stage 2"),
    (3653, "post", "tour-of-the-gila-stage-1-full-tilt-like-a-peter-built",
     "Tour of the Gila Stage 1 race report: full gas from the start, lessons in managing aggression over a five-day stage race.",
     None, "Tour of the Gila stage 1"),
    (3662, "post", "tour-of-the-gila-stage-4-its-not-the-rider-its-the-bike",
     "Tour of the Gila Stage 4 race report: when mechanicals test your resolve and you learn what stage racing really demands.",
     None, "Tour of the Gila stage 4"),
    (3673, "post", "tour-of-the-gila-stage-5-the-big-sad",
     "Tour of the Gila Stage 5 race report: the final stage, the emotional crash, and what five days of racing teaches you.",
     None, "Tour of the Gila stage 5"),

    # ── Blog Posts: Tour of the Gila (2023) ──
    (3278, "post", "tour-of-the-gila-tyrone-time-trial",
     "Tour of the Gila Tyrone Time Trial: racing alone against the clock on a New Mexico mine road with 2,000 feet of climbing.",
     None, "Tour of the Gila"),
    (3281, "post", "tour-of-the-gila-inner-loop-road-race",
     "Tour of the Gila Inner Loop road race: 100 miles of New Mexico desert racing with real tactics and punishing climbs.",
     None, "Tour of the Gila inner loop"),
    (3297, "post", "tour-of-the-gila-silver-city-criterium",
     "Tour of the Gila Silver City Criterium: short, fast, and chaotic. What happens when stage racers try to sprint.",
     None, "Tour of the Gila"),
    (3306, "post", "tour-of-the-gila-the-gila-monster",
     "Tour of the Gila Gila Monster stage: the queen stage with relentless climbing and a descent that redefines sketchy.",
     None, "Tour of the Gila Gila Monster"),
    (3335, "post", "tour-of-the-gila-the-mogollon",
     "Tour of the Gila Mogollon stage: the climb that defines this race. 5 miles straight up at altitude in the New Mexico sun.",
     None, "Tour of the Gila Mogollon"),

    # ── Blog Posts: The Double ──
    (2552, "post", "the-double-day-1",
     "The Double Day 1: starting a 13-day stage race experiment. Two races, two weeks, one question: is this even possible?",
     None, "The Double day 1"),
    (2563, "post", "the-double-day-2-thiccc-is-kwik",
     "The Double Day 2: learning that race weight is a myth and diesel engines win road races. Thick legs, fast bikes.",
     None, "The Double day 2"),
    (2592, "post", "the-double-day-3-yield-to-tonnage",
     "The Double Day 3: yielding to tonnage when the bigger riders set the pace and the climbers pay the price on flat roads.",
     None, "The Double day 3"),
    (2608, "post", "the-double-day-4-sheeesh",
     "The Double Day 4: when accumulated fatigue starts whispering and the legs negotiate every pedal stroke independently.",
     None, "The Double day 4"),
    (2623, "post", "the-double-day-5-rolly-gang-rolly-gang-rolly-gang",
     "The Double Day 5: deep into the experiment, the body adapts and the mind starts playing creative games with suffering.",
     None, "The Double day 5"),
    (2635, "post", "the-double-day-6-do-you-know-what-rolly-gang-means",
     "The Double Day 6: mid-race existential clarity and the unexpected benefits of voluntary, structured suffering.",
     None, "The Double day 6"),
    (2649, "post", "the-double-day-8-check-yourself-before-you-wreck-yourself",
     "The Double Day 8: knowing when to ease off before the body makes that decision for you. Ego management in real time.",
     None, "The Double day 8"),
    (2663, "post", "the-double-day-9-gruppetto-gods",
     "The Double Day 9: embracing the gruppetto, learning that sometimes the back of the race is where the real stories are.",
     None, "The Double day 9"),
    (2673, "post", "the-double-day-10-im-not-sure-what-an-18-hrv-means",
     "The Double Day 10: when your HRV drops to 18 and the body sends signals your brain refuses to acknowledge.",
     None, "The Double day 10"),
    (2684, "post", "the-double-day-11-how-do-you-get-excited-for-crits",
     "The Double Day 11: trying to find motivation for criteriums when stage race fatigue has consumed every reserve.",
     None, "The Double day 11"),
    (2696, "post", "the-double-day-12-i-like-the-way-you-die-boy",
     "The Double Day 12: the penultimate stage, where finishing becomes the only goal and performance is a distant memory.",
     None, "The Double day 12"),
    (2716, "post", "the-double-day-13-the-hangover",
     "The Double Day 13: the finale of a 13-day racing experiment. What 2 weeks of back-to-back stage racing does to a person.",
     None, "The Double day 13"),

    # ── Blog Posts: Training & Mindset ──
    (2014, "post", "how-to-hydrate-so-you-dont-die-in-your-road-race",
     "Road race hydration guide: how much to drink, sodium math, and the fueling mistakes that send riders to the med tent.",
     None, "road race hydration"),
    (2161, "post", "how-to-manage-dopamine-to-be-a-better-cyclist",
     "Dopamine cycling: how reward circuits affect your motivation and performance. Manage them to train harder and recover better.",
     None, "dopamine cycling"),
    (2191, "post", "if-you-really-want-to-race-bikes-fast-train-your-heart",
     "Why cardiac output limits endurance cycling and how to train your heart for road racing. The engine matters most.",
     None, "train your heart"),
    (2298, "post", "how-to-achieve-your-goals-and-stop-ruining-your-dreams",
     "Cycling goal setting that actually works: how to set targets that drive improvement instead of guaranteeing disappointment.",
     None, "cycling goal setting"),
    (2394, "post", "no-one-cares-if-youre-bored",
     "Training consistency: why boredom is a feature, not a bug. The uncomfortable truth about showing up and endurance gains.",
     None, "training consistency"),
    (2414, "post", "to-make-it-count-flip-the-switch",
     "The racing mindset switch: how to access real intensity when the effort actually matters. Training is practice, racing is war.",
     None, "racing mindset"),
    (2445, "post", "your-frame-is-all-there-is",
     "Your frame of reference shapes your cycling. How you see effort, competition, and progress determines how fast you get.",
     None, "frame of reference"),
    (2469, "post", "how-to-do-workouts-the-right-way",
     "How to execute cycling interval workouts correctly: pacing, recovery, RPE calibration, and the mistakes that waste time.",
     None, "cycling interval workouts"),
    (2521, "post", "what-is-hrv-and-why-should-i-care",
     "HRV training guide: what heart rate variability is, why it matters for endurance athletes, and how to use it for load management.",
     None, "HRV training"),
    (2904, "post", "how-to-develop-your-athletic-sht-detector",
     "How to filter cycling advice: develop an evidence-based detector for the training myths, supplement scams, and bad coaching.",
     None, "cycling advice"),
    (2927, "post", "maybe-stop-sandbagging-your-goals",
     "Stop sandbagging your cycling goals. Set targets that scare you enough to actually change your training behavior.",
     None, "cycling goals"),
    (2942, "post", "how-to-not-fk-up-your-holiday-training",
     "Holiday training done right: how to handle disruptions without losing fitness or sanity. A realistic off-season approach.",
     None, "holiday training"),
    (2956, "post", "how-to-beat-people-20-years-younger-than-you",
     "Masters cycling advantage: how experience, pacing, and consistency let older riders beat younger ones in road races.",
     None, "masters cycling"),
    (1269, "post", "does-beer-make-you-slow",
     "Beer and cycling performance: does alcohol make you slower? The evidence on recovery, adaptation, and whether it matters.",
     None, "beer and cycling"),
    (1431, "post", "you-dont-need-to-bike-to-bike-fast",
     "Cross-training for cyclists: why off-the-bike work makes you faster on the bike, and what actually transfers to performance.",
     None, "cross-training"),
    (1499, "post", "your-eating-habits-are-killing-your-performance",
     "How your cycling nutrition habits undermine performance. Practical daily changes that make measurable differences on the bike.",
     None, "cycling nutrition habits"),
    (1533, "post", "if-youre-not-talented-you-should-probably-quit",
     "Talent vs. work in cycling: why genetic ceiling arguments miss the point and consistency beats ability every time.",
     None, "talent vs. work"),
    (1626, "post", "5-ways-to-become-a-power-meter-clown",
     "Five power meter mistakes cyclists make: staring at watts mid-ride, chasing FTP, and data obsessions that slow you down.",
     None, "power meter mistakes"),
    (915, "post", "so-why-do-you-skip-weight-training",
     "Why cyclists skip strength training and why that's a mistake. The case for weights, when to lift, and what actually helps.",
     None, "strength training"),

    # ── Blog Posts: Reviews & Analysis ──
    (901, "post", "since-no-one-asked-my-take-on-whoop",
     "WHOOP review for cyclists: what the data actually tells you, what it doesn't, and whether it's worth the subscription.",
     None, "WHOOP review"),
    (1078, "post", "controversial-opinion-you-dont-need-a-power-meter-to-be-fast",
     "Do you need a power meter to be fast? Probably not. When data helps, when it hurts, and what actually makes you faster.",
     None, "power meter"),
    (1186, "post", "since-no-one-asked-why-did-dumoulin-retire-he-just-wants-to-eat-some-cheese",
     "Why Tom Dumoulin retired from pro cycling. The pressure, the burnout, and what his exit says about sustainable performance.",
     None, "Tom Dumoulin"),
    (1230, "post", "since-no-one-asked-why-did-dumoulin-retire-he-just-wants-to-eat-some-cheese-2",
     "Why FTP matters for cycling training more than the internet says. A defense of threshold power as a tool for real athletes.",
     None, "FTP"),
    (1496, "post", "how-do-i-know-if-im-getting-fitter",
     "How to measure cycling fitness: the metrics that matter, the ones that don't, and what getting fitter actually feels like.",
     None, "cycling fitness"),
    (4060, "post", "i-opened-a-fascat-ai-coaching-email-so-you-dont-have-to",
     "FasCat AI coaching review: what their emails actually contain, how the advice compares to real coaching, and who it's for.",
     None, "FasCat AI coaching review"),

    # ── Blog Posts: Culture & Philosophy ──
    (922, "post", "the-tao-of-tom",
     "A cycling philosophy from a mentor named Tom: the ride matters more than the result. Lessons that changed how I train.",
     None, "cycling philosophy"),
    (1673, "post", "you-know-people-remember-how-you-race-right",
     "Sportsmanship in road racing: how you race matters as much as how you finish. Your reputation travels faster than you.",
     None, "road racing"),
    (1879, "post", "the-jester-precedes-the-king",
     "Cycling humility: why it precedes mastery. The athletes who get fast are the ones who stop pretending they already are.",
     None, "cycling humility"),
    (2345, "post", "gratitude-and-toilet-bowls",
     "Cycling gratitude: how perspective transforms suffering into appreciation and makes every ride count differently.",
     None, "cycling gratitude"),
    (2830, "post", "the-tyranny-of-irony-in-cycling",
     "Irony in cycling culture: how cynicism and detachment undermine the honest effort that makes this sport worth doing.",
     None, "cycling culture"),
    (2916, "post", "and-just-like-that-its-over",
     "End of cycling season reflection: what a full year of road racing teaches you about effort, aging, and starting over.",
     None, "end of cycling season"),
    (3581, "post", "david-beckham-has-something-to-say-to-cyclists",
     "Cycling work ethic from David Beckham: consistency, professionalism, and showing up when it's not fun.",
     None, "cycling work ethic"),
    (3594, "post", "eight-years-of-nate-wilson",
     "Eight years of long-term cycling coaching with Nate Wilson: what athlete development looks like when someone commits.",
     None, "long-term cycling coaching"),
    (3617, "post", "i-got-into-yoga-so-you-dont-have-to",
     "Yoga for cyclists: a practical review from someone who resisted it for years. What helps, what doesn't, and why I kept going.",
     None, "yoga for cyclists"),
    (3694, "post", "listening-to-robert-in-silver-city",
     "You're never fast enough to be too cool. A Silver City encounter that reframes what cycling ambition should look like.",
     None, "cycling ambition"),
    (3791, "post", "random-midweek-thought-stay-present",
     "Cycling mindfulness: stay present on the bike. A midweek reflection on why chasing future fitness ruins the ride you're on.",
     None, "cycling mindfulness"),
    (3811, "post", "but-are-you-eating-almonds-out-of-your-purse",
     "Cycling daily habits that shape performance. The almonds-in-your-purse approach to building consistency off the bike.",
     None, "cycling daily habits"),
    (3825, "post", "right-now-i-cant",
     "Cycling injury recovery: dealing with setbacks, burnout, or life disruptions as a competitive athlete. It's temporary.",
     None, "cycling injury recovery"),
    (3945, "post", "maybe-a-hate-poster-is-what-youve-been-missing",
     "Cycling motivation from an unlikely source: how a hater poster on your wall might be the missing piece in your performance.",
     None, "cycling motivation"),
]


RACE_INDEX = Path(__file__).resolve().parent.parent / "web" / "race-index.json"


def race_count(index_path: Path = RACE_INDEX) -> int:
    """Races in web/race-index.json; the {race_count} token in copy states it."""
    races = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(races, list) or not races:
        raise ValueError(f"{index_path} holds no races; refusing to print a count")
    return len(races)


def _fill_count(text, count):
    return text.replace("{race_count}", str(count)) if text else text


def generate_entries():
    """Generate all meta description entries."""
    count = race_count()
    entries = []
    used_ids = set()

    # 1. Add race guide entries (hand-crafted, linked to race-data JSON)
    for wp_id, wp_slug, race_slug, desc, keyword in RACE_GUIDE_ENTRIES:
        entry = {
            "wp_id": wp_id,
            "wp_type": "page",
            "slug": wp_slug,
            "description": desc,
            "focus_keyword": keyword,
            "source": "race-data",
            "race_data_slug": race_slug,
        }
        if wp_id in TITLE_MAP:
            entry["title"] = TITLE_MAP[wp_id]
        entries.append(entry)
        used_ids.add(wp_id)

    # 2. Add manual entries
    for wp_id, wp_type, slug, desc, og_desc, keyword in MANUAL_ENTRIES:
        desc, og_desc = _fill_count(desc, count), _fill_count(og_desc, count)
        if wp_id in used_ids:
            print(f"  WARNING: Duplicate wp_id {wp_id} (manual entry for '{slug}' conflicts with race entry)")
            continue
        entry = {
            "wp_id": wp_id,
            "wp_type": wp_type,
            "slug": slug,
            "description": desc,
            "og_description": og_desc,
            "focus_keyword": keyword,
            "source": "manual",
        }
        if wp_id in TITLE_MAP:
            entry["title"] = TITLE_MAP[wp_id]
        entries.append(entry)
        used_ids.add(wp_id)

    # Sort by wp_id
    entries.sort(key=lambda e: e["wp_id"])

    return entries


def validate_entries(entries):
    """Run validation checks on entries. Returns (errors, warnings)."""
    errors = []
    warnings = []

    # Length checks
    for e in entries:
        desc = e["description"]
        if len(desc) < MIN_DESC_LENGTH:
            errors.append(f"Too short ({len(desc)} chars): wp_id={e['wp_id']} '{e['slug']}'")
        if len(desc) > MAX_DESC_LENGTH:
            errors.append(f"Too long ({len(desc)} chars): wp_id={e['wp_id']} '{e['slug']}'")
        if e.get("og_description") and len(e["og_description"]) > MAX_DESC_LENGTH:
            warnings.append(f"OG too long ({len(e['og_description'])} chars): wp_id={e['wp_id']}")

    # Title checks
    for e in entries:
        title = e.get("title")
        if not title:
            warnings.append(f"Missing title: wp_id={e['wp_id']} '{e['slug']}'")
            continue
        if len(title) < MIN_TITLE_LENGTH:
            errors.append(f"Title too short ({len(title)} chars): wp_id={e['wp_id']} '{e['slug']}'")
        if len(title) > MAX_TITLE_LENGTH:
            errors.append(f"Title too long ({len(title)} chars): wp_id={e['wp_id']} '{e['slug']}'")
        if not title.endswith("| Roadie Labs"):
            errors.append(f"Title missing '| Roadie Labs' suffix: wp_id={e['wp_id']} '{e['slug']}'")

    # Duplicate title checks
    seen_titles = {}
    for e in entries:
        title = e.get("title")
        if title:
            if title in seen_titles:
                errors.append(
                    f"Duplicate title: wp_id={e['wp_id']} and wp_id={seen_titles[title]}")
            seen_titles[title] = e["wp_id"]

    # Duplicate checks
    seen_descs = {}
    for e in entries:
        desc = e["description"]
        if desc in seen_descs:
            errors.append(
                f"Duplicate description: wp_id={e['wp_id']} and wp_id={seen_descs[desc]}")
        seen_descs[desc] = e["wp_id"]

    # Python repr leak check
    for e in entries:
        for field in ("description", "og_description"):
            val = e.get(field) or ""
            if "\\n" in val or "\\t" in val or val.startswith("[") or val.startswith("{"):
                errors.append(f"Possible repr leak in {field}: wp_id={e['wp_id']}")

    # WP ID uniqueness
    ids = [e["wp_id"] for e in entries]
    if len(ids) != len(set(ids)):
        dupes = [i for i in ids if ids.count(i) > 1]
        errors.append(f"Duplicate wp_ids: {set(dupes)}")

    # Focus keyword in description (warning only)
    for e in entries:
        kw = e.get("focus_keyword")
        if kw and kw.lower() not in e["description"].lower():
            warnings.append(f"Focus keyword '{kw}' not in description: wp_id={e['wp_id']}")

    return errors, warnings


def print_stats(entries):
    """Print statistics about the entries."""
    print(f"\nTotal entries: {len(entries)}")

    pages = [e for e in entries if e["wp_type"] == "page"]
    posts = [e for e in entries if e["wp_type"] == "post"]
    print(f"  Pages: {len(pages)}")
    print(f"  Posts: {len(posts)}")

    race_data = [e for e in entries if e.get("source") == "race-data"]
    manual = [e for e in entries if e.get("source") == "manual"]
    print(f"  Race-data generated: {len(race_data)}")
    print(f"  Hand-crafted: {len(manual)}")

    lengths = [len(e["description"]) for e in entries]
    print(f"\nDescription lengths:")
    print(f"  Min: {min(lengths)} chars")
    print(f"  Max: {max(lengths)} chars")
    print(f"  Avg: {sum(lengths) / len(lengths):.0f} chars")

    with_og = [e for e in entries if e.get("og_description")]
    with_kw = [e for e in entries if e.get("focus_keyword")]
    with_title = [e for e in entries if e.get("title")]
    print(f"  With og_description: {len(with_og)}")
    print(f"  With focus_keyword: {len(with_kw)}")
    print(f"  With title: {len(with_title)}")

    if with_title:
        title_lengths = [len(e["title"]) for e in with_title]
        print(f"\nTitle lengths:")
        print(f"  Min: {min(title_lengths)} chars")
        print(f"  Max: {max(title_lengths)} chars")
        print(f"  Avg: {sum(title_lengths) / len(title_lengths):.0f} chars")


def main():
    parser = argparse.ArgumentParser(description="Generate meta-descriptions.json")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show entries without writing to file")
    parser.add_argument("--stats", action="store_true",
                        help="Show statistics about entries")
    parser.add_argument("--validate", action="store_true",
                        help="Run validation checks")
    args = parser.parse_args()

    print("Generating meta descriptions...")
    entries = generate_entries()

    if args.stats:
        print_stats(entries)

    if args.validate:
        errors, warnings = validate_entries(entries)
        print(f"\nValidation: {len(errors)} errors, {len(warnings)} warnings")
        for e in errors:
            print(f"  ERROR: {e}")
        for w in warnings:
            print(f"  WARN: {w}")
        if errors:
            return 1

    if args.dry_run:
        print(f"\n{len(entries)} entries (dry run, not writing)")
        for e in entries:
            print(f"  [{e['wp_id']}] {e['slug']}: {e['description'][:80]}...")
        return 0

    # Write output
    output = {"entries": entries}

    # Clean None values for compact JSON
    for e in output["entries"]:
        for key in list(e.keys()):
            if e[key] is None:
                del e[key]

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(entries)} entries to {OUTPUT_FILE}")

    # Always validate after generating
    errors, warnings = validate_entries(entries)
    if errors:
        print(f"\nValidation FAILED: {len(errors)} errors")
        for e in errors:
            print(f"  ERROR: {e}")
        return 1
    else:
        print(f"Validation passed ({len(warnings)} warnings)")
        return 0


if __name__ == "__main__":
    sys.exit(main())

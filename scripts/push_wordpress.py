#!/usr/bin/env python3
"""Deploy Roadie Labs static-site content to SiteGround."""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import date

from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

# macOS tar writes an AppleDouble "._name" file beside every file that carries
# extended attributes, and those shipped to the live site (3,919 on
# 2026-11-15, issue #176). COPYFILE_DISABLE stops bsdtar creating them and the
# exclude drops any already on disk. GNU tar accepts the exclude too.
os.environ["COPYFILE_DISABLE"] = "1"
TAR_NO_MAC_METADATA = ("--exclude=._*",)

SAFE_REMOTE_PATH_RE = re.compile(r"^(~?/[a-zA-Z0-9/_.-]+)$")


def _validate_remote_base(path: str) -> str:
    """Validate REMOTE_BASE against a strict safe-path regex."""
    if not isinstance(path, str) or not SAFE_REMOTE_PATH_RE.match(path) or ".." in path.split("/"):
        raise ValueError(f"Unsafe REMOTE_BASE path: {path!r}")
    return path


def _quote_remote_path(path: str) -> str:
    """Safely quote a remote path for SSH shell commands.

    Preserves leading '~/' expansion by emitting '"$HOME/" + shlex.quote(rel)'
    so single quotes never suppress tilde expansion.
    """
    if path.startswith("~/"):
        return '"$HOME/"' + shlex.quote(path[2:])
    return shlex.quote(path)


SSH_KEY = Path.home() / ".ssh" / "roadlabs_key"
REMOTE_BASE = _validate_remote_base(
    os.environ.get("REMOTE_BASE", "/home/customer/www/roadielabs.com/public_html")
)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"

# Power rankings live at /race/power-rankings-{season}/. The first season page
# shipped was 2026; every earlier-than-current season 301s to the current one.
FIRST_POWER_RANKINGS_SEASON = 2026
POWER_RANKINGS_DIR_RE = re.compile(r"^power-rankings-(\d{4})$")


def current_season() -> int:
    """The rider-facing season, from the same rule the generators use."""
    sys.path.insert(0, str(PROJECT_ROOT / "wordpress"))
    try:
        from season import season_year
    finally:
        sys.path.pop(0)
    return season_year()


def stale_power_rankings_dirs(names, season: int) -> list:
    """Names of power-rankings-{year} dirs for any season other than `season`."""
    stale = []
    for name in names:
        m = POWER_RANKINGS_DIR_RE.match(name)
        if m and int(m.group(1)) != season:
            stale.append(name)
    return sorted(stale)


VS_DIR_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*-vs-[a-z0-9]+(?:-[a-z0-9]+)*$")


def planned_vs_dirs() -> set:
    """Vs page dir names generate_vs_pages.py produces from web/race-index.json."""
    sys.path.insert(0, str(PROJECT_ROOT / "wordpress"))
    try:
        from generate_vs_pages import load_index, planned_vs_slugs
    finally:
        sys.path.pop(0)
    return planned_vs_slugs(load_index())


def season_redirect_rules(season: int) -> str:
    """301 rules sending every past season's power rankings to `season`'s page."""
    return "".join(
        f"RewriteRule ^race/power-rankings-{year}/?$ "
        f"/race/power-rankings-{season}/ [R=301,L]\n"
        for year in range(FIRST_POWER_RANKINGS_SEASON, season)
    )


def get_ssh_credentials():
    """Return (host, user, port) or None with warning."""
    host = os.environ.get("SSH_HOST")
    user = os.environ.get("SSH_USER")
    port = os.environ.get("SSH_PORT", "18765")

    if not all([host, user]):
        print("⚠️  SSH credentials not set. Required env vars:")
        print("   SSH_HOST, SSH_USER (optional: SSH_PORT)")
        return None
    if not SSH_KEY.exists():
        print(f"⚠️  SSH key not found: {SSH_KEY}")
        return None

    # Validate credentials to prevent command injection
    _bad_chars = re.compile(r'[;\s|&`$]')
    if _bad_chars.search(host):
        print(f"⚠️  SSH_HOST contains invalid characters: {host!r}")
        return None
    if _bad_chars.search(user):
        print(f"⚠️  SSH_USER contains invalid characters: {user!r}")
        return None
    if not port.isdigit():
        print(f"⚠️  SSH_PORT must be numeric: {port!r}")
        return None

    return host, user, port


def sync_index(index_file: str):
    """Upload the live search index to /search/ via SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    index_path = Path(index_file)
    if not index_path.exists():
        print(f"✗ Index file not found: {index_path}")
        return None

    remote_path = f"{REMOTE_BASE}/search/race-index.json"
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(f'{REMOTE_BASE}/search')} && chmod 755 {_quote_remote_path(f'{REMOTE_BASE}/search')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(index_path),
                f"{user}@{host}:{remote_path}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        public_url = "https://roadielabs.com/search/race-index.json"
        print(f"✓ Uploaded: {public_url}")
        return public_url
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading: {e}")
        return None


def sync_widget(widget_file: str):
    """Deploy the static search assets and both search-page wrappers."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    widget_path = Path(widget_file)
    if not widget_path.exists():
        print(f"✗ Widget file not found: {widget_path}")
        return None

    css_match = re.search(r'<link[^>]+href=["\'](?:/search/)?([^?"\']+\.css)', widget_path.read_text())
    css_path = widget_path.parent / css_match.group(1) if css_match else None
    if css_path and not css_path.exists():
        print(f"✗ Search CSS referenced by {widget_path} not found: {css_path}")
        return None

    wrapper_paths = [
        PROJECT_ROOT / "wordpress" / "output" / "road-races" / "index.html",
        PROJECT_ROOT / "wordpress" / "output" / "search" / "index.html",
    ]
    # Always rebuild: a wrapper left from an older build would ship stale
    # headings beside the new search JS.
    print("  Building static search wrappers")
    build = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "build_search_page.py")],
        capture_output=False,
        timeout=60,
    )
    if build.returncode != 0 or not all(path.exists() for path in wrapper_paths):
        print("✗ Could not build static search wrappers")
        return None

    uploads = [
        (widget_path.parent / "road-labs-search.js", f"{REMOTE_BASE}/search/road-labs-search.js"),
        (wrapper_paths[0], f"{REMOTE_BASE}/road-races/index.html"),
        (wrapper_paths[1], f"{REMOTE_BASE}/search/index.html"),
    ]
    if css_path:
        uploads.insert(1, (css_path, f"{REMOTE_BASE}/search/{css_path.name}"))
    missing = [local for local, _ in uploads if not local.exists()]
    if missing:
        print(f"✗ Search deploy files not found: {', '.join(map(str, missing))}")
        return None

    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(f'{REMOTE_BASE}/search')} {_quote_remote_path(f'{REMOTE_BASE}/road-races')} && "
                f"chmod 755 {_quote_remote_path(f'{REMOTE_BASE}/search')} {_quote_remote_path(f'{REMOTE_BASE}/road-races')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create search directories: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error preparing search deploy: {e}")
        return None

    succeeded = 0
    for local, remote in uploads:
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(local),
                    f"{user}@{host}:{remote}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            succeeded += 1
            print(f"✓ Uploaded search asset: /{remote.removeprefix(REMOTE_BASE + '/')}")
        except subprocess.CalledProcessError as e:
            print(f"✗ SCP failed for {local.name}: {e.stderr.strip()}")
        except Exception as e:
            print(f"✗ Error uploading {local.name}: {e}")

    if succeeded != len(uploads):
        print(f"✗ Search deploy incomplete: {succeeded}/{len(uploads)} files uploaded")
        return None
    print(f"✓ Search surface deployed: {succeeded}/{len(uploads)} files")
    return "https://roadielabs.com/road-races/"


def sync_guide(guide_dir: str):
    """Upload guide/index.html + guide-assets/ to /guide/ on SiteGround via tar+ssh."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    guide_path = Path(guide_dir)
    html_file = guide_path / "guide.html"
    assets_dir = guide_path / "guide-assets"

    if not html_file.exists():
        print(f"✗ Guide HTML not found: {html_file}")
        print("  Run: python3 wordpress/generate_guide.py first")
        return None

    # Remote base: public_html/guide/
    remote_base = f"{REMOTE_BASE}/guide"

    # Create remote directory structure
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(f'{remote_base}/guide-assets')} {_quote_remote_path(f'{remote_base}/media')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload guide.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_file),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        print(f"✓ Uploaded guide HTML: {SITE_BASE_URL}/guide/")
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for guide HTML: {e.stderr.strip()}")
        return None

    # Upload guide-assets/
    if assets_dir.exists():
        asset_files = list(assets_dir.iterdir())
        for asset_file in asset_files:
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset_file),
                        f"{user}@{host}:{remote_base}/guide-assets/{asset_file.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                print(f"✓ Uploaded asset: guide-assets/{asset_file.name}")
            except subprocess.CalledProcessError as e:
                print(f"✗ SCP failed for {asset_file.name}: {e.stderr.strip()}")
    else:
        print(f"⚠ No guide-assets/ directory found (inline mode?)")

    # Upload guide/media/ (generated images)
    # Media lives at project_root/guide/media/, not in the output dir
    project_root = Path(__file__).resolve().parent.parent
    media_dir = project_root / "guide" / "media"
    if media_dir.exists():
        media_files = [f for f in media_dir.iterdir() if f.suffix in (".webp", ".mp4")]
        if media_files:
            # Create remote media directory
            try:
                subprocess.run(
                    [
                        "ssh", "-i", str(SSH_KEY), "-p", port,
                        f"{user}@{host}",
                        f"mkdir -p {_quote_remote_path(f'{remote_base}/media')}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            except subprocess.CalledProcessError as e:
                print(f"✗ Failed to create remote media directory: {e.stderr.strip()}")
                return None

            # Upload via tar+ssh pipe for efficiency
            file_list = [f.name for f in media_files]
            try:
                tar_cmd = subprocess.Popen(
                    ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(media_dir)] + file_list,
                    stdout=subprocess.PIPE,
                )
                ssh_cmd = subprocess.run(
                    [
                        "ssh", "-i", str(SSH_KEY), "-p", port,
                        f"{user}@{host}",
                        f"tar -xf - -C {_quote_remote_path(f'{remote_base}/media')}",
                    ],
                    stdin=tar_cmd.stdout,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                tar_cmd.wait()
                if ssh_cmd.returncode == 0:
                    print(f"✓ Uploaded {len(media_files)} media files to /guide/media/")
                else:
                    print(f"✗ Media upload failed: {ssh_cmd.stderr.strip()}")
            except Exception as e:
                print(f"✗ Media upload error: {e}")
        else:
            print(f"⚠ No .webp/.mp4 files in {media_dir}")
    else:
        print(f"⚠ No guide/media/ directory found (run generate_guide_media.py first)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    return f"{wp_url}/guide/"


def sync_guide_cluster(cluster_dir: str):
    """Upload guide cluster pages (pillar + 8 chapters) to /guide/ on SiteGround via tar+ssh.

    Each page is structured as {slug}/index.html under the cluster output directory.
    The pillar page is at index.html (root of cluster_dir).
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    cluster_path = Path(cluster_dir)
    if not cluster_path.exists():
        print(f"✗ Guide cluster directory not found: {cluster_path}")
        print("  Run: python3 wordpress/generate_guide_cluster.py first")
        return None

    # Verify pillar page exists
    pillar = cluster_path / "index.html"
    if not pillar.exists():
        print(f"✗ Guide pillar page not found: {pillar}")
        return None

    # Find all chapter directories with index.html
    chapter_dirs = sorted([
        d for d in cluster_path.iterdir()
        if d.is_dir() and (d / "index.html").exists()
    ])
    if not chapter_dirs:
        print(f"✗ No guide chapter pages found in {cluster_path}")
        return None

    remote_base = f"{REMOTE_BASE}/guide"

    # Create remote directory structure
    chapter_mkdir = " ".join(_quote_remote_path(f"{remote_base}/{d.name}") for d in chapter_dirs)
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)} {chapter_mkdir}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directories: {e.stderr.strip()}")
        return None

    page_count = 1 + len(chapter_dirs)
    print(f"  Uploading {page_count} guide cluster pages via tar+ssh...")

    # Build list of items to tar: index.html + each chapter dir
    items = ["index.html"] + [d.name for d in chapter_dirs]
    try:
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(cluster_path)] + items
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)}",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=300)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (300s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading guide cluster pages: {e}")
        return None

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod -R 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        print("⚠️  Warning: could not fix /guide/ permissions — verify manually")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} guide cluster pages to {wp_url}/guide/")
    return f"{wp_url}/guide/"


SITE_BASE_URL = os.environ.get("WP_URL", "https://roadielabs.com")


def sync_homepage(homepage_file: str):
    """Upload homepage.html to /homepage/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(homepage_file)
    if not html_path.exists():
        print(f"✗ Homepage HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_homepage.py first")
        return None

    # Root index.html IS the homepage on this static nginx site — writing to
    # /homepage/ left the real root stale (Jul-2 → Jul-10). Deploy to root.
    remote_base = REMOTE_BASE

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload homepage.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
        print(f"✓ Uploaded homepage: {wp_url}/homepage/")
        return f"{wp_url}/homepage/"
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for homepage: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading homepage: {e}")
        return None


def sync_goals(goals_file: str):
    """Upload the 2027 goals page to /goals/index.html (SSH mkdir + SCP)."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh
    html_path = Path(goals_file)
    if not html_path.exists():
        print(f"✗ Goals page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_goals_2027.py first")
        return None
    remote_base = f"{REMOTE_BASE}/goals"
    try:
        subprocess.run(["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
                        f"mkdir -p {_quote_remote_path(remote_base)}"],
                       check=True, capture_output=True, text=True, timeout=30)
        subprocess.run(["scp", "-i", str(SSH_KEY), "-P", port, str(html_path),
                        f"{user}@{host}:{remote_base}/index.html"],
                       check=True, capture_output=True, text=True, timeout=60)
    except subprocess.CalledProcessError as e:
        print(f"✗ Goals page upload failed: {(e.stderr or '').strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading goals page: {e}")
        return None
    print("✓ Uploaded goals page: https://roadielabs.com/goals/")
    return True


def sync_exit_interview(exit_file: str):
    """Upload the athlete exit interview to /coaching/exit/index.html."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh
    html_path = Path(exit_file)
    if not html_path.exists():
        print(f"✗ Exit interview not found: {html_path}")
        print("  Run: python3 wordpress/generate_exit_interview.py first")
        return None
    remote_base = f"{REMOTE_BASE}/coaching/exit"
    try:
        subprocess.run(
            ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
             f"mkdir -p {_quote_remote_path(remote_base)} && chmod 755 {_quote_remote_path(f'{REMOTE_BASE}/coaching')} {_quote_remote_path(remote_base)}"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        subprocess.run(
            ["scp", "-i", str(SSH_KEY), "-P", port, str(html_path),
             f"{user}@{host}:{remote_base}/index.html"],
            check=True, capture_output=True, text=True, timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Exit interview upload failed: {e.stderr.strip()}")
        return None
    print("✓ Uploaded exit interview: https://roadielabs.com/coaching/exit/")
    return True


def sync_race_debrief(debrief_file: str):
    """Upload the race debrief to /race-debrief/index.html (SSH mkdir + SCP).

    Deploy order (gravel-race-automation's plan_debrief PR): Mission Control,
    then the fueling-lead-intake worker, then this page. An older worker
    rejects source=plan_debrief, and an older Mission Control routes it into
    marketing.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh
    html_path = Path(debrief_file)
    if not html_path.exists():
        print(f"✗ Race debrief HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_race_debrief.py first")
        return None
    remote_base = f"{REMOTE_BASE}/race-debrief"
    try:
        subprocess.run(["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
                        f"mkdir -p {_quote_remote_path(remote_base)}"],
                       check=True, capture_output=True, text=True, timeout=30)
        subprocess.run(["scp", "-i", str(SSH_KEY), "-P", port, str(html_path),
                        f"{user}@{host}:{remote_base}/index.html"],
                       check=True, capture_output=True, text=True, timeout=60)
    except subprocess.CalledProcessError as e:
        print(f"✗ Race debrief upload failed: {(e.stderr or '').strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading race debrief: {e}")
        return None
    print("✓ Uploaded race debrief: https://roadielabs.com/race-debrief/")
    return True


def sync_about(about_file: str):
    """Upload about.html to /about/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(about_file)
    if not html_path.exists():
        print(f"✗ About page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_about.py first")
        return None

    remote_base = f"{REMOTE_BASE}/about"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload about.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for about page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading about page: {e}")
        return None

    # Upload avatar image if present
    avatar_path = html_path.parent / "matti-avatar.png"
    if avatar_path.exists():
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(avatar_path),
                    f"{user}@{host}:{remote_base}/matti-avatar.png",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.CalledProcessError:
            print("  ⚠ Could not upload matti-avatar.png (non-fatal)")

    # Upload shared CSS/JS assets (about page references them via /race/assets/)
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded about page: {wp_url}/about/")
    return f"{wp_url}/about/"


def sync_questionnaire(questionnaire_dir: str):
    """Upload questionnaire page + form JS to /questionnaire/ via SSH+SCP.

    The directory must contain index.html and training-plans-form.js
    (both produced by wordpress/generate_questionnaire.py). The form JS is
    served from the same directory so the page has no server-side dependency.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    q_dir = Path(questionnaire_dir)
    html_path = q_dir / "index.html"
    js_path = q_dir / "training-plans-form.js"
    if not html_path.exists():
        print(f"✗ Questionnaire HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_questionnaire.py first")
        return None
    if not js_path.exists():
        print(f"✗ Form JS not found: {js_path} — the page cannot submit without it")
        return None

    remote_base = f"{REMOTE_BASE}/questionnaire"

    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)} && chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    for local in (html_path, js_path):
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(local),
                    f"{user}@{host}:{remote_base}/{local.name}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.CalledProcessError as e:
            print(f"✗ SCP failed for {local.name}: {e.stderr.strip()}")
            return None
        except Exception as e:
            print(f"✗ Error uploading {local.name}: {e}")
            return None

    # Upload shared CSS/JS assets the page references via /race/assets/
    assets_dir = q_dir.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded questionnaire page: {wp_url}/questionnaire/")
    return f"{wp_url}/questionnaire/"


def coaching_page_images(html_path: Path):
    """The staged files for every /coaching/img/<name> the page references,
    or None (with the reason printed) if any is missing or there are none."""
    names = sorted(set(re.findall(r'/coaching/img/([\w.-]+)', html_path.read_text(encoding="utf-8"))))
    img_dir = html_path.parent / "coaching-img"
    if not names:
        print(f"✗ {html_path.name} references no /coaching/img/ pictures; refusing to deploy it")
        return None
    missing = [n for n in names if not (img_dir / n).is_file()]
    if missing:
        print(f"✗ Coaching images missing from {img_dir}: {', '.join(missing)}. Run: python3 wordpress/generate_coaching.py")
        return None
    return [img_dir / n for n in names]


def sync_coaching(coaching_file: str):
    """Upload coaching.html to /coaching/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(coaching_file)
    if not html_path.exists():
        print(f"✗ Coaching page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_coaching.py first")
        return None

    # Every picture the page points at must be staged next to it, or nothing
    # goes up: the live page never references an image that isn't there.
    images = coaching_page_images(html_path)
    if images is None:
        return None

    remote_base = f"{REMOTE_BASE}/coaching"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload the page's images (photo, v6.7 cartoon) to /coaching/img/
    # BEFORE the page, so the live page never points at a picture that
    # isn't there. Any failure stops the deploy.
    try:
        subprocess.run(
            ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}", f"mkdir -p {_quote_remote_path(f'{remote_base}/img')}"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        subprocess.run(
            ["scp", "-i", str(SSH_KEY), "-P", port, *[str(i) for i in images],
             f"{user}@{host}:{remote_base}/img/"],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to upload coaching images: {e.stderr.strip()}")
        return None

    # Upload coaching.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for coaching page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading coaching page: {e}")
        return None

    # Upload shared CSS/JS assets (coaching page references them via /race/assets/)
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded coaching page: {wp_url}/coaching/")
    return f"{wp_url}/coaching/"


def sync_success(output_dir: str):
    """Upload success pages to SiteGround via SSH+SCP.

    Deploys 3 pages:
      - training-plans-success.html -> /training-plans/success/index.html
      - coaching-welcome.html       -> /coaching/welcome/index.html
      - consulting-confirmed.html   -> /consulting/confirmed/index.html
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    pages = [
        ("training-plans-success.html", "training-plans/success"),
        ("coaching-welcome.html", "coaching/welcome"),
        ("consulting-confirmed.html", "consulting/confirmed"),
    ]

    out_dir = Path(output_dir)
    remote_root = f"{REMOTE_BASE}"
    uploaded = []

    for filename, remote_path in pages:
        html_path = out_dir / filename
        if not html_path.exists():
            print(f"✗ Success page not found: {html_path}")
            print("  Run: python3 wordpress/generate_success_pages.py first")
            continue

        remote_dir = f"{remote_root}/{remote_path}"

        # Create remote directory
        try:
            subprocess.run(
                [
                    "ssh", "-i", str(SSH_KEY), "-p", port,
                    f"{user}@{host}",
                    f"mkdir -p {_quote_remote_path(remote_dir)}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except subprocess.CalledProcessError as e:
            print(f"✗ Failed to create {remote_path}/: {e.stderr.strip()}")
            continue

        # Upload as index.html
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(html_path),
                    f"{user}@{host}:{remote_dir}/index.html",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            uploaded.append(remote_path)
        except subprocess.CalledProcessError as e:
            print(f"✗ SCP failed for {filename}: {e.stderr.strip()}")
            continue

    # Upload shared CSS/JS assets
    assets_dir = out_dir / "assets"
    remote_assets = f"{remote_root}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    for path in uploaded:
        print(f"✓ Uploaded success page: {wp_url}/{path}/")

    if len(uploaded) == len(pages):
        print(f"✓ All {len(uploaded)} success pages deployed")
    elif uploaded:
        print(f"⚠ {len(uploaded)}/{len(pages)} success pages deployed")
    else:
        print("✗ No success pages deployed")
        return None

    return uploaded


def sync_consulting(consulting_file: str):
    """Upload consulting.html to /consulting/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(consulting_file)
    if not html_path.exists():
        print(f"✗ Consulting page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_consulting.py first")
        return None

    remote_base = f"{REMOTE_BASE}/consulting"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload consulting.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for consulting page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading consulting page: {e}")
        return None

    # Upload shared CSS/JS assets (consulting page references them via /race/assets/)
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded consulting page: {wp_url}/consulting/")
    return f"{wp_url}/consulting/"


def sync_consult_intake(consult_intake_file: str):
    """Upload consult-intake.html to /consulting/intake/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(consult_intake_file)
    if not html_path.exists():
        print(f"✗ Consult intake page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_consult_intake.py first")
        return None

    remote_base = f"{REMOTE_BASE}/consulting/intake"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload consult-intake.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for consult intake page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading consult intake page: {e}")
        return None

    # Upload shared CSS/JS assets (intake page references them via /race/assets/)
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded consult intake page: {wp_url}/consulting/intake/")
    return f"{wp_url}/consulting/intake/"


def sync_legal(output_dir: str):
    """Upload privacy.html, terms.html, cookies.html to /privacy/, /terms/, /cookies/ on SiteGround."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    out = Path(output_dir)
    pages = {"privacy": "privacy.html", "terms": "terms.html", "cookies": "cookies.html"}
    uploaded = []

    for slug, filename in pages.items():
        html_path = out / filename
        if not html_path.exists():
            print(f"✗ Legal page not found: {html_path}")
            print("  Run: python3 wordpress/generate_legal_pages.py first")
            continue

        remote_dir = f"{REMOTE_BASE}/{slug}"
        try:
            subprocess.run(
                ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}", f"mkdir -p {_quote_remote_path(remote_dir)}"],
                check=True, capture_output=True, text=True, timeout=15,
            )
            subprocess.run(
                ["scp", "-i", str(SSH_KEY), "-P", port, str(html_path), f"{user}@{host}:{remote_dir}/index.html"],
                check=True, capture_output=True, text=True, timeout=30,
            )
            uploaded.append(slug)
        except subprocess.CalledProcessError as e:
            print(f"✗ Failed to upload {slug}: {e.stderr.strip()}")

    if uploaded:
        wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
        for slug in uploaded:
            print(f"✓ Uploaded legal page: {wp_url}/{slug}/")

    # Upload shared CSS/JS assets
    assets_dir = out / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    ["scp", "-i", str(SSH_KEY), "-P", port, str(asset), f"{user}@{host}:{remote_assets}/{asset.name}"],
                    check=True, capture_output=True, text=True, timeout=30,
                )
            except subprocess.CalledProcessError:
                pass

    return uploaded or None


def sync_training_plans(training_plans_file: str):
    """Upload training-plans/index.html to /training-plans/ on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(training_plans_file)
    if not html_path.exists():
        print(f"✗ Training plans page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_training_plans.py first")
        return None

    remote_base = f"{REMOTE_BASE}/training-plans"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload training-plans/index.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for training plans page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading training plans page: {e}")
        return None

    # Upload shared CSS/JS assets (training plans page references them via /race/assets/)
    assets_dir = html_path.parent.parent / "assets"
    if not assets_dir.exists():
        assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError:
                print(f"  ⚠ Could not upload {asset.name} (non-fatal)")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded training plans page: {wp_url}/training-plans/")
    return f"{wp_url}/training-plans/"


def sync_methodology(methodology_file: str):
    """Upload methodology/index.html to /methodology/ on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(methodology_file)
    if not html_path.exists():
        print(f"✗ Methodology HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_methodology.py first")
        return None

    remote_base = f"{REMOTE_BASE}/methodology"

    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to upload methodology page: {e.stderr.strip()}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded methodology page: {wp_url}/methodology/")
    return f"{wp_url}/methodology/"


def coaching_apply_problems(html: str) -> list:
    """Shared contract check (wordpress/coaching_apply_contract.py)."""
    sys.path.insert(0, str(PROJECT_ROOT / "wordpress"))
    try:
        from coaching_apply_contract import apply_page_problems
    finally:
        sys.path.pop(0)
    return apply_page_problems(html)


def sync_coaching_apply(apply_file: str):
    """Upload coaching-apply.html to /coaching/apply/index.html on SiteGround via SSH+SCP.

    Refuses (returns None) before touching the server if the file would break
    applications: FormSubmit present, coaching-intake Worker or tier missing.
    This covers --sync-coaching-apply, --coaching-apply-file and --deploy-all.
    """
    html_path = Path(apply_file)
    if not html_path.exists():
        print(f"✗ Coaching apply HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_coaching_apply.py first")
        return None

    problems = coaching_apply_problems(
        html_path.read_text(encoding="utf-8", errors="replace"))
    if problems:
        print(f"✗ Refusing to upload {html_path}: it would break coaching applications")
        for problem in problems:
            print(f"  - {problem}")
        print("  Regenerate from main: python3 wordpress/generate_coaching_apply.py")
        return None

    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    remote_base = f"{REMOTE_BASE}/coaching/apply"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload coaching-apply.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for coaching apply page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading coaching apply page: {e}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded coaching apply page: {wp_url}/coaching/apply/")
    return f"{wp_url}/coaching/apply/"


def expected_og_filenames(data_dir=None) -> list:
    """Every /og/*.jpg a page generator references: homepage.jpg (site card
    used by home, plans, vs pages and other non-race pages) plus one per race
    profile. Mirrors generate_og_images.expected_og_filenames without
    importing Pillow."""
    data_dir = Path(data_dir) if data_dir else PROJECT_ROOT / "race-data"
    return ["homepage.jpg"] + [f"{f.stem}.jpg" for f in sorted(data_dir.glob("*.json"))]


def missing_og_images(og_dir, data_dir=None) -> list:
    """Referenced OG filenames absent from og_dir."""
    og_dir = Path(og_dir)
    return [name for name in expected_og_filenames(data_dir) if not (og_dir / name).is_file()]


def sync_og(og_dir: str):
    """Upload OG images to /og/ on SiteGround via tar+ssh pipe.

    Only syncs *.jpg files (ignores stale .png artifacts).
    Uses tar pipe for efficiency — all files in one connection.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    og_path = Path(og_dir)
    if not og_path.exists():
        print(f"✗ OG image directory not found: {og_path}")
        return None

    jpg_files = list(og_path.glob("*.jpg"))
    if not jpg_files:
        print(f"✗ No .jpg files found in {og_path}")
        return None

    missing = missing_og_images(og_path)
    if missing:
        print(f"✗ {len(missing)} referenced OG images missing from {og_path} "
              f"(e.g. {', '.join(missing[:5])}). Run: "
              f"python3 scripts/generate_og_images.py --all --output-dir {og_path}")
        return None

    remote_base = f"{REMOTE_BASE}/og"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # tar+ssh pipe: local tar → ssh → remote tar extract
    # Only include *.jpg files
    filenames = [f.name for f in jpg_files]
    print(f"  Uploading {len(filenames)} OG images via tar+ssh...")

    try:
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(og_path)] + filenames
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)}",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=120)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None

        wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
        print(f"✓ Uploaded {len(filenames)} OG images to {wp_url}/og/")
        return f"{wp_url}/og/"
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (120s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading OG images: {e}")
        return None


DEFAULT_PREP_KIT_DIR = PROJECT_ROOT / "wordpress" / "output" / "prep-kit"


def prep_kit_gaps(pages: dict, kit_slugs) -> list:
    """Pure gate decision for a race-page deploy.

    `pages` maps slug -> generated race-page HTML; `kit_slugs` is the set of
    slugs that have a generated prep kit on disk. A page is *gated* when it
    links to /race/{slug}/prep-kit/ (generate_neo_brutalist.py's email-capture
    CTA puts that link on every race page). Returns, sorted, every gated slug
    with no kit — exactly the URLs that would 404 from Matti's day-0 kit email
    if the deploy went ahead. Pages without the link are not gated and never
    block. No I/O.
    """
    kits = set(kit_slugs)
    return sorted(
        slug for slug, html in pages.items()
        if f"/race/{slug}/prep-kit/" in (html or "") and slug not in kits
    )


def find_prep_kit_gaps(html_files, prep_kit_dir) -> list:
    """I/O wrapper around prep_kit_gaps: read staged pages, list generated kits."""
    kit_dir = Path(prep_kit_dir)
    pages = {}
    for html_file in html_files:
        html_file = Path(html_file)
        pages[html_file.stem] = html_file.read_text(encoding="utf-8", errors="replace")
    kit_slugs = (
        {p.stem for p in kit_dir.glob("*.html") if p.name != "index.html"}
        if kit_dir.is_dir() else set()
    )
    return prep_kit_gaps(pages, kit_slugs)


def sync_pages(pages_dir: str, prep_kit_dir=None):
    """Upload race pages to /race/ on SiteGround via tar+ssh pipe.

    Converts flat {slug}.html files to {slug}/index.html directory structure.
    Also uploads shared assets/ directory. Ensures /race/ directory has 755
    permissions so Apache/Googlebot can access the pages.

    Prep-kit gate (2026-09-04, issue #11): every race page links to
    /race/{slug}/prep-kit/, but kits only ever shipped through the separate
    opt-in --sync-prep-kits, so new races went live with a 404 kit page (15+
    slugs before anyone noticed). This refuses BEFORE touching the server when
    any staged page's kit is missing from `prep_kit_dir`, and otherwise ships
    each page's kit in the same tar as the page, so the two can't drift.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    pages_path = Path(pages_dir)
    if not pages_path.exists():
        print(f"✗ Pages directory not found: {pages_path}")
        return None

    html_files = sorted(pages_path.glob("*.html"))
    kit_dir = Path(prep_kit_dir) if prep_kit_dir else DEFAULT_PREP_KIT_DIR
    gaps = find_prep_kit_gaps(html_files, kit_dir)
    if gaps:
        print(f"✗ Prep-kit gate: {len(gaps)} race page(s) link to a prep kit that is "
              f"not generated in {kit_dir} — nothing pushed:")
        for slug in gaps:
            print(f"    {slug}")
        print("  Generate first (python3 wordpress/generate_prep_kit.py --all, or one "
              "slug), then re-run.")
        return None
    # Season gate (issue #164): wordpress/output keeps last season's
    # power-rankings dir after the rollover, and copying it into a stage dir
    # re-uploaded /race/power-rankings-2026/ after it had been replaced.
    season = current_season()
    stale_staged = stale_power_rankings_dirs(
        [d.name for d in pages_path.iterdir() if d.is_dir()], season
    )
    if stale_staged:
        print(f"✗ Season gate: {pages_path} holds power rankings for a season other "
              f"than {season} — nothing pushed:")
        for name in stale_staged:
            print(f"    {name}")
        print("  Delete those dirs (python3 wordpress/generate_power_rankings.py prunes "
              "them from its output), then re-run.")
        return None
    # Vs gate (issue #165): a stage copied from wordpress/output carried vs
    # pages the generator no longer plans, and they stayed live with old zeros.
    planned_vs = planned_vs_dirs()
    unplanned_staged = sorted(
        d.name for d in pages_path.iterdir()
        if d.is_dir() and VS_DIR_RE.match(d.name) and d.name not in planned_vs
    )
    if unplanned_staged:
        print(f"✗ Vs gate: {len(unplanned_staged)} staged vs page(s) are not produced "
              f"by generate_vs_pages.py — nothing pushed:")
        for name in unplanned_staged:
            print(f"    {name}")
        print("  Re-run python3 wordpress/generate_vs_pages.py (it prunes them from its "
              "output) and delete them from the stage, then re-run.")
        return None
    # Also check for pre-built subdirectories (vs pages, state hubs, etc.)
    SKIP_DIRS = {"assets", "og", "prep-kit", "blog", "race"}
    subdirs_with_pages = [
        d for d in sorted(pages_path.iterdir())
        if d.is_dir() and d.name not in SKIP_DIRS
        and ((d / "index.html").exists() or any(d.rglob("index.html")))
    ]
    if not html_files and not subdirs_with_pages:
        print(f"✗ No .html files or page subdirectories found in {pages_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race"

    # Create remote directory with correct permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)} && chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Build tar archive with {slug}/index.html directory structure
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        page_count = 0
        kit_count = 0
        for html_file in html_files:
            slug = html_file.stem
            slug_dir = tmpdir / slug
            slug_dir.mkdir()
            shutil.copy2(html_file, slug_dir / "index.html")
            page_count += 1
            kit_file = kit_dir / f"{slug}.html"
            if kit_file.is_file():
                (slug_dir / "prep-kit").mkdir()
                shutil.copy2(kit_file, slug_dir / "prep-kit" / "index.html")
                kit_count += 1
        if kit_count:
            print(f"  Including {kit_count} prep kits (same deploy as their race pages)")

        # Also include pre-built subdirectories (e.g., tier-1/, vs pages, state hubs, calendar)
        SKIP_DIRS = {"assets", "og", "prep-kit", "blog", "race"}
        for subdir in sorted(pages_path.iterdir()):
            if subdir.is_dir() and subdir.name not in SKIP_DIRS:
                # Check for index.html directly or in nested subdirs (e.g., calendar/2026/)
                has_index = (subdir / "index.html").exists()
                has_nested = any(subdir.rglob("index.html")) if not has_index else False
                if has_index or has_nested:
                    dst = tmpdir / subdir.name
                    shutil.copytree(subdir, dst, dirs_exist_ok=True)
                    page_count += 1

        # Also include assets/ if present
        assets_src = pages_path / "assets"
        if assets_src.exists():
            shutil.copytree(assets_src, tmpdir / "assets", dirs_exist_ok=True)
            print(f"  Including shared assets/")

        print(f"  Uploading {page_count} race pages via tar+ssh...")

        try:
            # List all items in tmpdir for tar
            items = [p.name for p in sorted(tmpdir.iterdir())]
            tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(tmpdir)] + items
            ssh_cmd = [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"tar -xf - -C {_quote_remote_path(remote_base)}",
            ]

            tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
            ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            tar_proc.stdout.close()
            stdout, stderr = ssh_proc.communicate(timeout=300)

            if ssh_proc.returncode != 0:
                print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
                return None
        except subprocess.TimeoutExpired:
            print("✗ Upload timed out (300s)")
            tar_proc.kill()
            ssh_proc.kill()
            return None
        except Exception as e:
            print(f"✗ Error uploading race pages: {e}")
            return None

    # Fix permissions on /race/ directory (prevents 403 for Googlebot)
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        print("⚠️  Warning: could not fix /race/ permissions — verify manually")

    if not retire_stale_power_rankings(host, user, port, remote_base, season):
        print("⚠️  Warning: could not retire past-season power rankings — verify manually")
    if not retire_unplanned_vs(host, user, port, remote_base, planned_vs):
        print("⚠️  Warning: could not retire unplanned vs pages — verify manually")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} race pages to {wp_url}/race/")
    return f"{wp_url}/race/"


def retirable_dirs(candidates, htaccess: str, listing) -> tuple:
    """Split candidate /race/ dirs into (safe to delete, kept).

    A dir is only safe to delete once the live .htaccess already answers its
    URL: a 410 rule, or a 301 whose /race/{target}/ exists on the server.
    Otherwise deleting it turns a working page into a 404 (PR #167 review).
    """
    present = set(listing)
    safe, kept = [], []
    for name in sorted(candidates):
        m = re.search(
            rf"^RewriteRule \^race/{re.escape(name)}/\?\$ (\S+) \[", htaccess, re.M
        )
        target = m.group(1) if m else None
        target_dir = (target or "").strip("/").removeprefix("race/")
        if target == "-" or (target and target_dir in present and "/" not in target_dir):
            safe.append(name)
        else:
            kept.append(name)
    return safe, kept


def _retire_dirs(host, user, port, remote_base, pick, label) -> bool:
    """Delete the /race/ dirs `pick(listing)` names, if .htaccess covers them."""
    ssh_base = ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}"]
    try:
        listing = subprocess.run(
            ssh_base + [f"ls -1 {_quote_remote_path(remote_base)}"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout.split()
        site_root = remote_base.removesuffix("/race")
        htaccess = subprocess.run(
            ssh_base + [f"cat {_quote_remote_path(f'{site_root}/.htaccess')}"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False
    safe, kept = retirable_dirs(pick(listing), htaccess, listing)
    if kept:
        print(f"⚠️  Kept {len(kept)} {label} dir(s) on the server: the live .htaccess has "
              f"no rule for them or their 301 target is missing. Run --sync-redirects "
              f"(and upload the target page), then deploy again:")
        for name in kept:
            print(f"    {name}")
    if not safe:
        return True
    targets = " ".join(_quote_remote_path(f"{remote_base}/{name}") for name in safe)
    try:
        subprocess.run(
            ssh_base + [f"rm -rf {targets}"],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False
    print(f"  Retired {len(safe)} {label} dir(s): {', '.join(safe)}")
    return True


def retire_unplanned_vs(host, user, port, remote_base, planned) -> bool:
    """Delete /race/{a}-vs-{b}/ dirs on the server that the generator doesn't plan.

    Their .htaccess 301/410 rules only take effect once the dir is gone, and a
    dir is only deleted once the live .htaccess covers it (see retirable_dirs).
    """
    return _retire_dirs(
        host, user, port, remote_base,
        lambda listing: [n for n in listing if VS_DIR_RE.match(n) and n not in planned],
        "unplanned vs page",
    )


def retire_stale_power_rankings(host, user, port, remote_base, season) -> bool:
    """Delete past-season power-rankings dirs under /race/ on the server.

    SiteGround's nginx serves an existing file before .htaccess is consulted,
    so the season 301 (see season_redirect_rules) only works once the old dir
    is gone. A dir is deleted only when the live .htaccess already 301s it to
    a current-season page that exists on the server.
    """
    return _retire_dirs(
        host, user, port, remote_base,
        lambda listing: stale_power_rankings_dirs(listing, season),
        "past-season power rankings",
    )


def is_guide_retirable(htaccess: str, listing) -> bool:
    """True only when /guide/ and /training-plans/ exist and .htaccess redirects ^guide(/.*)?$."""
    present = set(listing)
    if "guide" not in present or "training-plans" not in present:
        return False
    return bool(re.search(r"^RewriteRule \^guide\(/\.\*\)\?\$ /training-plans/ \[R=301,", htaccess, re.M))


def retire_stale_guide_dir(host, user, port, remote_base) -> bool:
    """Remove orphaned public_html/guide/ once live .htaccess redirects ^guide(/.*)?$ to /training-plans/.

    SiteGround's nginx serves existing physical files before .htaccess is consulted,
    so the 301 rule only takes effect after public_html/guide/ is removed.
    """
    remote_base = _validate_remote_base(remote_base)
    ssh_base = ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}"]
    try:
        listing = subprocess.run(
            ssh_base + [f"ls -1 {_quote_remote_path(remote_base)}"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout.split()
        htaccess = subprocess.run(
            ssh_base + [f"cat {_quote_remote_path(f'{remote_base}/.htaccess')}"],
            check=True, capture_output=True, text=True, timeout=30,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False
    if "guide" not in set(listing):
        return True
    if not is_guide_retirable(htaccess, listing):
        print("⚠️  Kept /guide/ on the server: live .htaccess lacks ^guide(/.*)?$ -> /training-plans/ or /training-plans/ is missing.")
        return True
    try:
        subprocess.run(
            ssh_base + [f"rm -rf {_quote_remote_path(f'{remote_base}/guide')}"],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return False
    print("  Retired stale /guide/ directory from server")
    return True


REDIRECT_BLOCK = """\
# BEGIN Roadie Labs Redirects
<IfModule mod_rewrite.c>
RewriteEngine On

# /plan/manage -> the custom plan manage page (cancel, refund, next race),
# served by the training-plan pipeline on Railway. Stripe checkout terms and
# plan emails link riders here. The page reads its #t= token from the URL
# fragment, which browsers keep across a redirect, and posts to relative
# /api/race-plan/* paths, so it can't be copied to this site. 302: the
# Railway address may change and a 301 is cached.
RewriteRule ^plan/manage/?$ https://athlete-custom-training-plan-pipeline-production.up.railway.app/plan/manage [R=302,L]

# /page/N/ → / (homepage pagination is meaningless, prevents noindex gap)
RewriteRule ^page/\\d+/?$ / [R=301,L]

# /guide.html & /guide/ → /training-plans/ (guide retired; physical /guide/ dir removed on deploy)
RewriteRule ^guide\\.html$ /training-plans/ [R=301,L]
RewriteRule ^guide(/.*)?$ /training-plans/ [R=301,L]

# /race/ directory index → search page (prevents 403)
RewriteRule ^race/?$ /road-races/ [R=301,L]

# chiang-mai-gran-fondo: fabricated-as-named (2026-07-23 audit — GFNY never
# ran Chiang Mai; every reference was circular self-sourcing). Subpaths covered.
RewriteRule ^race/chiang-mai-gran-fondo/?$ /road-races/ [R=301,L]
RewriteRule ^race/chiang-mai-gran-fondo/(.*)$ /road-races/ [R=301,L]

# gfny-bali -> gfny-belitung (event relocated/rebranded 2026; bali.gfny.com
# itself 301s to belitung.gfny.com). Subpaths preserved.
RewriteRule ^race/gfny-bali/?$ /race/gfny-belitung/ [R=301,L]
RewriteRule ^race/gfny-bali/(.*)$ /race/gfny-belitung/$1 [R=301,L]

# Chasing Cancellara is an organizer series, not one race. The retired generic
# profile mixed three different formats. Its physical page directory must stay
# retired because SiteGround nginx serves existing files before this rule.
RewriteRule ^race/chasing-cancellara/?$ /race/chasing-cancellara-bern-zermatt/ [R=301,L]
RewriteRule ^race/chasing-cancellara/(.*)$ /race/chasing-cancellara-bern-zermatt/$1 [R=301,L]

# letape-norway -> letape-trondheim (duplicate profile and plan fleet for the
# same Trondheim event; the newer slug has the current source dossier and the
# fully receipt-verified TrainingPeaks ladder). The physical legacy page must
# stay retired because SiteGround nginx serves existing files first.
RewriteRule ^race/letape-norway/?$ /race/letape-trondheim/ [R=301,L]
RewriteRule ^race/letape-norway/(.*)$ /race/letape-trondheim/$1 [R=301,L]

# gran-fondo-greece-loutraki -> gran-fondo-loutraki (duplicate profile of the
# same event, adjudicated deleted 2026-07-20; canonical page carries the
# published plan ladder). NOTE: the physical page dir must stay deleted on the
# server — SiteGround's nginx serves existing files before this rule is ever
# consulted. Subpaths preserved.
RewriteRule ^race/gran-fondo-greece-loutraki/?$ /race/gran-fondo-loutraki/ [R=301,L]
RewriteRule ^race/gran-fondo-greece-loutraki/(.*)$ /race/gran-fondo-loutraki/$1 [R=301,L]

# dreilaendergiro -> dreilander-giro (duplicate profile of the same event,
# adjudicated deleted 2026-07-27 via immune-fix PR #4; canonical kept the
# richer profile). Physical page dir must stay deleted on the server.
RewriteRule ^race/dreilaendergiro/?$ /race/dreilander-giro/ [R=301,L]
RewriteRule ^race/dreilaendergiro/(.*)$ /race/dreilander-giro/$1 [R=301,L]

# mount-washington-hillclimb -> mt-washington-hillclimb (duplicate profile of
# the same event, adjudicated deleted 2026-07-27 via immune-fix PR #4).
# Physical page dir must stay deleted on the server.
RewriteRule ^race/mount-washington-hillclimb/?$ /race/mt-washington-hillclimb/ [R=301,L]
RewriteRule ^race/mount-washington-hillclimb/(.*)$ /race/mt-washington-hillclimb/$1 [R=301,L]

# 2026-11-07 race-profile audit (wattgod/gravel-race-automation#547). Delete
# each slug's physical /race/{slug}/ dir and /race/{slug}.md mirror on the
# server first: SiteGround nginx serves existing files before these rules.
#
# gran-fondo-coimbra -> granfondo-leiria: the UCI moved the event to Leiria and
# renamed it for 2026 (one event, one page). Subpaths preserved.
RewriteRule ^race/gran-fondo-coimbra/?$ /race/granfondo-leiria/ [R=301,L]
RewriteRule ^race/gran-fondo-coimbra/(.*)$ /race/granfondo-leiria/$1 [R=301,L]
RewriteRule ^race/gran-fondo-coimbra\\.md$ /race/granfondo-leiria.md [R=301,L]

# gfny-philippines: no edition since Iloilo, Sept 22 2019 (philippines.gfny.com
# results list only 2019; absent from GFNY's race finder) -> Asia race list.
RewriteRule ^race/gfny-philippines/?$ /road-races/?region=Asia [R=301,L]
RewriteRule ^race/gfny-philippines/(.*)$ /road-races/?region=Asia [R=301,L]
RewriteRule ^race/gfny-philippines\\.md$ /road-races/?region=Asia [R=301,L]

# granfondo-alpe-adria: no event under this name; it was the Alpe-Adria Giro
# (Villach), 2014-2016, and its festival site no longer resolves -> Western
# Europe race list.
RewriteRule ^race/granfondo-alpe-adria/?$ /road-races/?region=Western+Europe [R=301,L]
RewriteRule ^race/granfondo-alpe-adria/(.*)$ /road-races/?region=Western+Europe [R=301,L]
RewriteRule ^race/granfondo-alpe-adria\\.md$ /road-races/?region=Western+Europe [R=301,L]

# the-majestics: the UCI gravel race The Majestics Gravel (Aigle to
# Villars-sur-Ollon), not a road race. Gravel God covers it. Deploy only after
# gravelgodcycling.com/race/the-majestics-gravel/ is live.
RewriteRule ^race/the-majestics/?$ https://gravelgodcycling.com/race/the-majestics-gravel/ [R=301,L]
RewriteRule ^race/the-majestics/(.*)$ https://gravelgodcycling.com/race/the-majestics-gravel/ [R=301,L]
RewriteRule ^race/the-majestics\\.md$ https://gravelgodcycling.com/race/the-majestics-gravel.md [R=301,L]

# nordsjorittet: ridden on CX/gravel, MTB, hybrid and e-bikes per the organizer
# (nordsjorittet.no), not a road race. Gravel God covers it.
RewriteRule ^race/nordsjorittet/?$ https://gravelgodcycling.com/race/nordsjorittet/ [R=301,L]
RewriteRule ^race/nordsjorittet/(.*)$ https://gravelgodcycling.com/race/nordsjorittet/ [R=301,L]
RewriteRule ^race/nordsjorittet\\.md$ https://gravelgodcycling.com/race/nordsjorittet.md [R=301,L]

# /about-me/ → /about/ (old WP page trashed, consolidate 1,169 impressions)
RewriteRule ^about-me/?$ /about/ [R=301,L]

# /products/training-plans/ was a duplicate of /training-plans/
RewriteRule ^products/training-plans/?$ /training-plans/ [R=301,L]

# Duplicate profiles folded into their canonical race in the 2026-07-24
# catalog prune (7c16483). They were served as meta-refresh stubs until
# issue #177; the stub dirs and .md mirrors must stay deleted on the server
# because SiteGround nginx serves existing files before these rules.
RewriteRule ^race/gran-fondo-stelvio/?$ /race/la-stelvio-santini/ [R=301,L]
RewriteRule ^race/gran-fondo-stelvio/(.*)$ /race/la-stelvio-santini/$1 [R=301,L]
RewriteRule ^race/gran-fondo-stelvio\\.md$ /race/la-stelvio-santini.md [R=301,L]
RewriteRule ^race/granfondo-nove-colli/?$ /race/nove-colli/ [R=301,L]
RewriteRule ^race/granfondo-nove-colli/(.*)$ /race/nove-colli/$1 [R=301,L]
RewriteRule ^race/granfondo-nove-colli\\.md$ /race/nove-colli.md [R=301,L]
RewriteRule ^race/granfondo-strade-bianche/?$ /race/strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche/(.*)$ /race/strade-bianche-gran-fondo/$1 [R=301,L]
RewriteRule ^race/granfondo-strade-bianche\\.md$ /race/strade-bianche-gran-fondo.md [R=301,L]
RewriteRule ^race/oetztaler-radmarathon/?$ /race/otztaler-radmarathon/ [R=301,L]
RewriteRule ^race/oetztaler-radmarathon/(.*)$ /race/otztaler-radmarathon/$1 [R=301,L]
RewriteRule ^race/oetztaler-radmarathon\\.md$ /race/otztaler-radmarathon.md [R=301,L]

# Retired vs pages (issue #165). The generator stopped producing these when
# duplicate profiles were folded into their canonical race (gran-fondo-stelvio
# -> la-stelvio-santini, granfondo-nove-colli -> nove-colli,
# granfondo-strade-bianche -> strade-bianche-gran-fondo, oetztaler-radmarathon
# -> otztaler-radmarathon) or the pair fell out of select_pairs(). A pair with
# a current canonical comparison 301s to it; the rest are 410 Gone. sync_pages
# deletes unplanned vs dirs from the server, since nginx serves files first.
# Issue #195 moved three prestige-4 races to T1, which reshuffled the
# capped pair set: the pairs that fell out are 410 Gone, and so are the old
# 301s whose target fell out. Phase 3B (Strade Bianche road_surface 1->5 and
# Cape Town/Eroica Japan promotions) restored haute-route-dolomites-vs-strade-bianche-gran-fondo
# and dropped haute-route-dolomites-vs-la-stelvio-santini from the 150-pair cap.
RewriteRule ^race/gran-fondo-stelvio-vs-leroica/?$ /race/la-stelvio-santini-vs-leroica/ [R=301,L]
RewriteRule ^race/gran-fondo-stelvio-vs-mallorca-312/?$ /race/la-stelvio-santini-vs-mallorca-312/ [R=301,L]
RewriteRule ^race/gran-fondo-stelvio-vs-maratona-dles-dolomites/?$ /race/la-stelvio-santini-vs-maratona-dles-dolomites/ [R=301,L]
RewriteRule ^race/gran-fondo-stelvio-vs-quebrantahuesos/?$ /race/la-stelvio-santini-vs-quebrantahuesos/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche-vs-haute-route-dolomites/?$ /race/haute-route-dolomites-vs-strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche-vs-leroica/?$ /race/leroica-vs-strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche-vs-mallorca-312/?$ /race/mallorca-312-vs-strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche-vs-maratona-dles-dolomites/?$ /race/maratona-dles-dolomites-vs-strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/granfondo-strade-bianche-vs-quebrantahuesos/?$ /race/quebrantahuesos-vs-strade-bianche-gran-fondo/ [R=301,L]
RewriteRule ^race/haute-route-alps-vs-oetztaler-radmarathon/?$ /race/haute-route-alps-vs-otztaler-radmarathon/ [R=301,L]
RewriteRule ^race/la-marmotte-vs-oetztaler-radmarathon/?$ /race/la-marmotte-vs-otztaler-radmarathon/ [R=301,L]
RewriteRule ^race/le-loop-vs-oetztaler-radmarathon/?$ /race/le-loop-vs-otztaler-radmarathon/ [R=301,L]
RewriteRule ^race/letape-du-tour-vs-oetztaler-radmarathon/?$ /race/letape-du-tour-vs-otztaler-radmarathon/ [R=301,L]
RewriteRule ^race/oetztaler-radmarathon-vs-paris-brest-paris/?$ /race/otztaler-radmarathon-vs-paris-brest-paris/ [R=301,L]
RewriteRule ^race/oetztaler-radmarathon-vs-tour-of-flanders-sportive/?$ /race/otztaler-radmarathon-vs-tour-of-flanders-sportive/ [R=301,L]
RewriteRule ^race/aitana-tour-vs-gran-fondo-stelvio/?$ - [G,L]
RewriteRule ^race/aitana-tour-vs-granfondo-nove-colli/?$ - [G,L]
RewriteRule ^race/aitana-tour-vs-haute-route-dolomites/?$ - [G,L]
RewriteRule ^race/best-buddies-challenge-hyannis-port-vs-oregon-gran-fondo/?$ - [G,L]
RewriteRule ^race/cheaha-challenge-gran-fondo-vs-white-rose-classic/?$ - [G,L]
RewriteRule ^race/dreilander-giro-vs-gfny-lourdes-tourmalet/?$ - [G,L]
RewriteRule ^race/dreilander-giro-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/gfny-cannes-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/gfny-cannes-vs-schleck-gran-fondo/?$ - [G,L]
RewriteRule ^race/gfny-lourdes-tourmalet-vs-gran-fondo-stelvio/?$ - [G,L]
RewriteRule ^race/gfny-lourdes-tourmalet-vs-haute-route-ventoux/?$ - [G,L]
RewriteRule ^race/gfny-lourdes-tourmalet-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/gfny-lourdes-tourmalet-vs-otztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/gran-fondo-la-fausto-coppi-vs-gran-fondo-stelvio/?$ - [G,L]
RewriteRule ^race/gran-fondo-la-fausto-coppi-vs-granfondo-nove-colli/?$ - [G,L]
RewriteRule ^race/gran-fondo-maryland-vs-white-rose-classic/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-granfondo-nove-colli/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-granfondo-strade-bianche/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-haute-route-dolomites/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-la-marmotte/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-la-stelvio-santini/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-le-loop/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-strade-bianche-gran-fondo/?$ - [G,L]
RewriteRule ^race/gran-fondo-stelvio-vs-the-millars-gran-fondo/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-granfondo-strade-bianche/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-haute-route-dolomites/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-la-stelvio-santini/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-leroica/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-mallorca-312/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-maratona-dles-dolomites/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-quebrantahuesos/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-strade-bianche-gran-fondo/?$ - [G,L]
RewriteRule ^race/granfondo-nove-colli-vs-the-millars-gran-fondo/?$ - [G,L]
RewriteRule ^race/haute-route-dolomites-vs-la-stelvio-santini/?$ - [G,L]
RewriteRule ^race/haute-route-pyrenees-vs-midnight-sun-randonnee/?$ - [G,L]
RewriteRule ^race/haute-route-ventoux-vs-lardechoise/?$ - [G,L]
RewriteRule ^race/haute-route-ventoux-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/haute-route-ventoux-vs-paris-roubaix-challenge/?$ - [G,L]
RewriteRule ^race/lardechoise-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/lardechoise-vs-otztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/liege-bastogne-liege-challenge-vs-oetztaler-radmarathon/?$ - [G,L]
RewriteRule ^race/liege-bastogne-liege-challenge-vs-schleck-gran-fondo/?$ - [G,L]
RewriteRule ^race/mallorca-312-vs-the-millars-gran-fondo/?$ - [G,L]
RewriteRule ^race/maratona-dles-dolomites-vs-the-millars-gran-fondo/?$ - [G,L]
RewriteRule ^race/mount-baker-hill-climb-vs-white-rose-classic/?$ - [G,L]
RewriteRule ^race/oetztaler-radmarathon-vs-paris-roubaix-challenge/?$ - [G,L]
RewriteRule ^race/oetztaler-radmarathon-vs-schleck-gran-fondo/?$ - [G,L]
RewriteRule ^race/otztaler-radmarathon-vs-paris-roubaix-challenge/?$ - [G,L]
RewriteRule ^race/quebrantahuesos-vs-the-millars-gran-fondo/?$ - [G,L]
RewriteRule ^race/taiwan-kom-challenge-vs-tour-of-nilgiris/?$ - [G,L]

# Past-season power rankings -> current season (issue #164). Rules are
# appended by build_redirect_block() from the season rule, so a rollover
# needs no edit here.
{season_rules}
# Broken URL from GSC → parent page (404 fix)
# TODO: Update email reference for Roadie Labs
RewriteRule ^training-plans-faq/coach@roadielabs.com$ /training-plans-faq/ [R=301,L]
</IfModule>
# END Roadie Labs Redirects
"""

REDIRECT_MARKER = "# BEGIN Roadie Labs Redirects"


def build_redirect_block(season=None) -> str:
    """REDIRECT_BLOCK with the season-dependent power-rankings rules filled in."""
    season = current_season() if season is None else season
    return REDIRECT_BLOCK.replace("{season_rules}", season_redirect_rules(season).rstrip("\n"))


def sync_redirects():
    """Add redirect rules to the root .htaccess on SiteGround.

    Reads the current .htaccess, prepends our redirect block if not already
    present, and uploads the updated file. Safe: never touches the WordPress
    section or SGO directives.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    remote_htaccess = f"{REMOTE_BASE}/.htaccess"

    # Read current .htaccess
    try:
        result = subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"cat {_quote_remote_path(remote_htaccess)}",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        current = result.stdout
        # A failed read must never be treated as an empty .htaccess: the write
        # below would erase the hand-deployed rules (web/htaccess-root) under
        # our block. Require a clean exit AND recognizable content.
        if result.returncode != 0 or "RewriteEngine On" not in current:
            print("✗ Refusing to write: remote .htaccess read failed or "
                  f"content unrecognized (rc={result.returncode}, "
                  f"{len(current)} bytes)")
            return False
    except Exception as e:
        print(f"✗ Failed to read remote .htaccess: {e}")
        return False

    # Keep a dated remote backup so a bad block is one `cp` from reverted.
    backup = subprocess.run(
        [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"cp {_quote_remote_path(remote_htaccess)} {_quote_remote_path(remote_htaccess)}.bak-$(date +%Y%m%d-%H%M%S)",
        ],
        capture_output=True, text=True, timeout=15,
    )
    if backup.returncode != 0:
        print(f"✗ Refusing to write: remote .htaccess backup failed: "
              f"{backup.stderr.strip()}")
        return False

    # Check if our block already exists
    if REDIRECT_MARKER in current:
        # Replace existing block
        import re
        pattern = r"# BEGIN Roadie Labs Redirects.*?# END Roadie Labs Redirects\n?"
        updated = re.sub(pattern, "", current, flags=re.DOTALL)
        updated = build_redirect_block() + "\n" + updated
        print("  Updating existing redirect block...")
    else:
        # Prepend our block before WordPress rules
        updated = build_redirect_block() + "\n" + current
        print("  Adding new redirect block...")

    # Upload via stdin to avoid temp file issues
    try:
        proc = subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"cat > {_quote_remote_path(remote_htaccess)}",
            ],
            input=updated,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            print(f"✗ Failed to write .htaccess: {proc.stderr.strip()}")
            return False
        print("✓ Redirect rules deployed to .htaccess")
        print("  Roadie Labs utility and duplicate-content redirects active (301)")
        if not retire_stale_guide_dir(host, user, port, REMOTE_BASE):
            print("⚠️  Warning: could not retire stale /guide/ directory — verify manually")
        return True
    except Exception as e:
        print(f"✗ Failed to upload .htaccess: {e}")
        return False


def build_sitemap_index(today: str, has_blog_sitemap: bool) -> str:
    """Build an index containing only sitemap files this deploy owns."""
    entries = [("race-sitemap.xml", today)]
    if has_blog_sitemap:
        entries.append(("blog-sitemap.xml", today))

    sitemap_entries = "".join(
        f"""  <sitemap>
    <loc>https://roadielabs.com/{filename}</loc>
    <lastmod>{lastmod}</lastmod>
  </sitemap>
"""
        for filename, lastmod in entries
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{sitemap_entries}</sitemapindex>
"""


def sync_sitemap():
    """Deploy race-sitemap.xml and a sitemap index to the server.

    Uploads the generated race sitemap as race-sitemap.xml, then creates a
    sitemap index at sitemap.xml that references only files successfully
    deployed by this repository. This avoids advertising phantom plugin
    sitemaps that return 404.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    project_root = Path(__file__).resolve().parent.parent
    race_sitemap = project_root / "web" / "sitemap.xml"
    if not race_sitemap.exists():
        print(f"✗ Race sitemap not found: {race_sitemap}")
        print("  Run: python scripts/generate_sitemap.py")
        return False

    remote_root = f"{REMOTE_BASE}"
    today = date.today().isoformat()

    # 1. Upload race sitemap as race-sitemap.xml
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(race_sitemap),
                f"{user}@{host}:{remote_root}/race-sitemap.xml",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        print("✓ Uploaded race-sitemap.xml")
    except Exception as e:
        print(f"✗ Failed to upload race-sitemap.xml: {e}")
        return False

    # 1b. Upload blog sitemap if it exists
    blog_sitemap = project_root / "web" / "blog-sitemap.xml"
    has_blog_sitemap = blog_sitemap.exists()
    if has_blog_sitemap:
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(blog_sitemap),
                    f"{user}@{host}:{remote_root}/blog-sitemap.xml",
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            print("✓ Uploaded blog-sitemap.xml")
        except Exception as e:
            print(f"  WARN: Failed to upload blog-sitemap.xml: {e}")
            has_blog_sitemap = False

    # 2. Create an index referencing only successfully uploaded sub-sitemaps.
    sitemap_index = build_sitemap_index(today, has_blog_sitemap)

    # 3. Upload sitemap index as sitemap.xml
    try:
        proc = subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"cat > {_quote_remote_path(f'{remote_root}/sitemap.xml')}",
            ],
            input=sitemap_index,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            print(f"✗ Failed to write sitemap.xml: {proc.stderr.strip()}")
            return False
        # Count actual page URLs (exclude image:loc entries)
        try:
            import re as _re
            sitemap_text = race_sitemap.read_text()
            # Count <url> elements, not <loc> (which includes image entries)
            race_url_count = len(_re.findall(r'<url>', sitemap_text))
        except Exception:
            race_url_count = '?'
        print("✓ Deployed sitemap index (sitemap.xml)")
        print(f"  → race-sitemap.xml ({race_url_count} URLs)")
        if has_blog_sitemap:
            print("  → blog-sitemap.xml (blog content)")
        return True
    except Exception as e:
        print(f"✗ Failed to upload sitemap.xml: {e}")
        return False


def sync_ab():
    """Deploy A/B test assets for static pages.

    Uploads:
      - web/rl-ab-tests.js       → /ab/rl-ab-tests.js
      - web/rl-ab-tests.js       → /ab/rl-ab-tests.{hash}.js (for static pages)
      - web/ab/experiments.json   → /ab/experiments.json
    """
    import hashlib

    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    project_root = Path(__file__).resolve().parent.parent
    js_file = project_root / "web" / "rl-ab-tests.js"
    config_file = project_root / "web" / "ab" / "experiments.json"
    for f, label in [(js_file, "rl-ab-tests.js"), (config_file, "experiments.json")]:
        if not f.exists():
            print(f"✗ A/B file not found: {f}")
            print(f"  Run: python wordpress/ab_experiments.py first")
            return False

    # Compute content hash for cache-busted JS filename
    js_content = js_file.read_text()
    js_hash = hashlib.md5(js_content.encode()).hexdigest()[:8]
    hashed_js_name = f"rl-ab-tests.{js_hash}.js"

    remote_base = f"{REMOTE_BASE}"
    remote_ab = f"{remote_base}/ab"

    # Create /ab/ directory and clean old hashed JS files
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_ab)} && chmod 755 {_quote_remote_path(remote_ab)} && "
                f"rm -f {_quote_remote_path(remote_ab)}/rl-ab-tests.*.js",
            ],
            check=True, capture_output=True, text=True, timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create /ab/ directory: {e.stderr.strip()}")
        return False

    # Upload unhashed and cache-busted JS plus the experiment configuration.
    uploads = [
        (js_file, f"{remote_ab}/rl-ab-tests.js"),
        (js_file, f"{remote_ab}/{hashed_js_name}"),
        (config_file, f"{remote_ab}/experiments.json"),
    ]
    for local, remote in uploads:
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(local),
                    f"{user}@{host}:{remote}",
                ],
                capture_output=True, text=True, timeout=15, check=True,
            )
        except Exception as e:
            print(f"✗ Failed to upload {local.name}: {e}")
            return False

    print("✓ Deployed A/B testing assets:")
    print(f"  /ab/rl-ab-tests.js")
    print(f"  /ab/{hashed_js_name} (cache-busted, for static pages)")
    print("  /ab/experiments.json")
    return True


def purge_cache():
    """Flush SiteGround's static-site cache after an HTML deploy."""
    ssh = get_ssh_credentials()
    if not ssh:
        return False
    host, user, port = ssh

    try:
        result = subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                "site-tools-client domain update id=1 flush_cache=1 2>&1",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        output = result.stdout.strip()
        if result.returncode == 0 and "msg=OK" in output:
            print("✓ SiteGround static cache purged (site-tools-client)")
            return True
        print(f"✗ Cache purge failed: {output}")
        return False
    except subprocess.TimeoutExpired:
        print("✗ Cache purge timed out (30s)")
        return False
    except Exception as e:
        print(f"✗ Cache purge error: {e}")
        return False




def sync_photos(photos_dir: str):
    """Upload race photos to /race-photos/ on SiteGround via tar+ssh.

    Uploads {slug}/ directories containing optimized JPG photos.
    Photos are served from /race-photos/{slug}/{filename}.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    photos_path = Path(photos_dir)
    if not photos_path.exists():
        print(f"✗ Photos directory not found: {photos_path}")
        return None

    # Find slug directories that contain photos
    slug_dirs = [d for d in sorted(photos_path.iterdir())
                 if d.is_dir() and any(d.glob("*.jpg"))]
    if not slug_dirs:
        print(f"✗ No photo directories found in {photos_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race-photos"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # tar+ssh pipe: upload all slug directories
    items = [d.name for d in slug_dirs]
    total_photos = sum(len(list(d.glob("*.jpg"))) for d in slug_dirs)
    print(f"  Uploading {total_photos} photos from {len(slug_dirs)} races via tar+ssh...")

    try:
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(photos_path)] + items
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)}",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=300)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (300s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading photos: {e}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {total_photos} photos ({len(slug_dirs)} races) to {wp_url}/race-photos/")
    return f"{wp_url}/race-photos/"


def sync_prep_kits(prep_kit_dir: str):
    """Upload prep kit pages to /race/{slug}/prep-kit/ and /prep-kit/.

    Converts flat {slug}.html files to {slug}/prep-kit/index.html directory
    structure under /race/. If index.html exists, uploads it to /prep-kit/.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    pk_path = Path(prep_kit_dir)
    if not pk_path.exists():
        print(f"✗ Prep kit directory not found: {pk_path}")
        return None

    root_index = pk_path / "index.html"
    html_files = sorted(p for p in pk_path.glob("*.html") if p.name != "index.html")
    if not html_files:
        print(f"✗ No .html files found in {pk_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race"
    root_uploaded = False

    if root_index.exists():
        try:
            subprocess.run(
                [
                    "ssh", "-i", str(SSH_KEY), "-p", port,
                    f"{user}@{host}",
                    f"mkdir -p {_quote_remote_path(f'{REMOTE_BASE}/prep-kit')}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(root_index),
                    f"{user}@{host}:{REMOTE_BASE}/prep-kit/index.html",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            root_uploaded = True
        except subprocess.CalledProcessError as e:
            print(f"✗ Failed to upload /prep-kit/ index: {e.stderr.strip()}")
            return None

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        page_count = 0
        for html_file in html_files:
            slug = html_file.stem
            pk_dir = tmpdir / slug / "prep-kit"
            pk_dir.mkdir(parents=True)
            shutil.copy2(html_file, pk_dir / "index.html")
            page_count += 1

        print(f"  Uploading {page_count} prep kit pages via tar+ssh...")

        try:
            items = [p.name for p in sorted(tmpdir.iterdir())]
            tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(tmpdir)] + items
            ssh_cmd = [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"tar -xf - -C {_quote_remote_path(remote_base)}",
            ]

            tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
            ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            tar_proc.stdout.close()
            stdout, stderr = ssh_proc.communicate(timeout=300)

            if ssh_proc.returncode != 0:
                print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
                return None
        except subprocess.TimeoutExpired:
            print("✗ Upload timed out (300s)")
            tar_proc.kill()
            ssh_proc.kill()
            return None
        except Exception as e:
            print(f"✗ Error uploading prep kit pages: {e}")
            return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} prep kit pages to {wp_url}/race/*/prep-kit/")
    if root_uploaded:
        print(f"✓ Uploaded prep kit index: {wp_url}/prep-kit/")
    return f"{wp_url}/race/"

def sync_plan_pages(plan_dir: str):
    """Upload training-plan pages to /race/{slug}/training-plan/ on SiteGround via tar+ssh.

    Converts flat {slug}.html files to {slug}/training-plan/index.html directory
    structure under /race/. Same tar+ssh pattern as sync_pages().
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    plan_path = Path(plan_dir)
    if not plan_path.exists():
        print(f"✗ Prep kit directory not found: {plan_path}")
        return None

    html_files = sorted(plan_path.glob("*.html"))
    if not html_files:
        print(f"✗ No .html files found in {plan_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        page_count = 0
        for html_file in html_files:
            slug = html_file.stem
            plan_dir_tmp = tmpdir / slug / "training-plan"
            plan_dir_tmp.mkdir(parents=True)
            shutil.copy2(html_file, plan_dir_tmp / "index.html")
            page_count += 1

        print(f"  Uploading {page_count} training-plan pages via tar+ssh...")

        try:
            items = [p.name for p in sorted(tmpdir.iterdir())]
            tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(tmpdir)] + items
            ssh_cmd = [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"tar -xf - -C {_quote_remote_path(remote_base)}",
            ]

            tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
            ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            tar_proc.stdout.close()
            stdout, stderr = ssh_proc.communicate(timeout=300)

            if ssh_proc.returncode != 0:
                print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
                return None
        except subprocess.TimeoutExpired:
            print("✗ Upload timed out (300s)")
            tar_proc.kill()
            ssh_proc.kill()
            return None
        except Exception as e:
            print(f"✗ Error uploading training-plan pages: {e}")
            return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} training-plan pages to {wp_url}/race/*/training-plan/")
    return f"{wp_url}/race/"


def sync_tire_guides(tire_guide_dir: str):
    """Upload tire guide pages to /race/{slug}/tires/ on SiteGround via tar+ssh.

    Converts flat {slug}.html files to {slug}/tires/index.html directory
    structure under /race/. Same tar+ssh pattern as sync_prep_kits().
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    tg_path = Path(tire_guide_dir)
    if not tg_path.exists():
        print(f"✗ Tire guide directory not found: {tg_path}")
        return None

    html_files = sorted(tg_path.glob("*.html"))
    if not html_files:
        print(f"✗ No .html files found in {tg_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        page_count = 0
        for html_file in html_files:
            slug = html_file.stem
            tg_dir = tmpdir / slug / "tires"
            tg_dir.mkdir(parents=True)
            shutil.copy2(html_file, tg_dir / "index.html")
            page_count += 1

        print(f"  Uploading {page_count} tire guide pages via tar+ssh...")

        try:
            items = [p.name for p in sorted(tmpdir.iterdir())]
            tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(tmpdir)] + items
            ssh_cmd = [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"tar -xf - -C {_quote_remote_path(remote_base)}",
            ]

            tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
            ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            tar_proc.stdout.close()
            stdout, stderr = ssh_proc.communicate(timeout=300)

            if ssh_proc.returncode != 0:
                print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
                return None
        except subprocess.TimeoutExpired:
            print("✗ Upload timed out (300s)")
            tar_proc.kill()
            ssh_proc.kill()
            return None
        except Exception as e:
            print(f"✗ Error uploading tire guide pages: {e}")
            return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} tire guide pages to {wp_url}/race/*/tires/")
    return f"{wp_url}/race/"


def sync_series(series_dir: str):
    """Upload series hub pages to /race/series/{slug}/ on SiteGround via tar+ssh.

    Each series hub is already structured as {slug}/index.html under the
    series output directory. Deploys to /race/series/ on the server.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    series_path = Path(series_dir)
    if not series_path.exists():
        print(f"✗ Series directory not found: {series_path}")
        return None

    # Find all series hub directories with index.html
    series_dirs = sorted([
        d for d in series_path.iterdir()
        if d.is_dir() and (d / "index.html").exists()
    ])
    if not series_dirs:
        print(f"✗ No series hub pages found in {series_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race/series"

    # Create remote directory with correct permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)} && chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    page_count = len(series_dirs)
    print(f"  Uploading {page_count} series hub pages via tar+ssh...")

    try:
        items = [d.name for d in series_dirs]
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(series_path)] + items
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)}",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=300)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (300s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading series hub pages: {e}")
        return None

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        print("⚠️  Warning: could not fix /race/series/ permissions — verify manually")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} series hub pages to {wp_url}/race/series/")
    return f"{wp_url}/race/series/"


def sync_blog_index(index_page: str, index_json: str):
    """Upload blog index page and JSON to /blog/ on SiteGround via SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    page_path = Path(index_page)
    json_path = Path(index_json)

    if not page_path.exists():
        print(f"✗ Blog index page not found: {page_path}")
        print("  Run: python wordpress/generate_blog_index_page.py first")
        return None
    if not json_path.exists():
        print(f"✗ Blog index JSON not found: {json_path}")
        print("  Run: python scripts/generate_blog_index.py first")
        return None

    remote_base = f"{REMOTE_BASE}/blog"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create /blog/ directory: {e.stderr.strip()}")
        return None

    # Upload index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(page_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        print("✓ Uploaded blog index.html")
    except Exception as e:
        print(f"✗ SCP failed for blog index.html: {e}")
        return None

    # Upload blog-index.json
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(json_path),
                f"{user}@{host}:{remote_base}/blog-index.json",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        print("✓ Uploaded blog-index.json")
    except Exception as e:
        print(f"✗ SCP failed for blog-index.json: {e}")
        return None

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except Exception:
        pass  # Non-critical

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Blog index live at {wp_url}/blog/")
    return f"{wp_url}/blog/"


def sync_blog(blog_dir: str):
    """Upload blog preview pages to /blog/{slug}/ on SiteGround via tar+ssh.

    Converts flat {slug}.html files to {slug}/index.html directory
    structure under /blog/. Same tar+ssh pattern as sync_prep_kits().
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    blog_path = Path(blog_dir)
    if not blog_path.exists():
        print(f"✗ Blog directory not found: {blog_path}")
        return None

    html_files = sorted(blog_path.glob("*.html"))
    if not html_files:
        print(f"✗ No .html files found in {blog_path}")
        return None

    remote_base = f"{REMOTE_BASE}/blog"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        page_count = 0
        for html_file in html_files:
            slug = html_file.stem
            slug_dir = tmpdir / slug
            slug_dir.mkdir(parents=True)
            shutil.copy2(html_file, slug_dir / "index.html")
            page_count += 1

        print(f"  Uploading {page_count} blog pages via tar+ssh...")

        try:
            items = [p.name for p in sorted(tmpdir.iterdir())]
            tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(tmpdir)] + items
            ssh_cmd = [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)} && tar -xf - -C {_quote_remote_path(remote_base)} && chmod 755 {_quote_remote_path(remote_base)}",
            ]

            tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
            ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            tar_proc.stdout.close()
            stdout, stderr = ssh_proc.communicate(timeout=300)

            if ssh_proc.returncode != 0:
                print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
                return None
        except subprocess.TimeoutExpired:
            print("✗ Upload timed out (300s)")
            tar_proc.kill()
            ssh_proc.kill()
            return None
        except Exception as e:
            print(f"✗ Error uploading blog pages: {e}")
            return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {page_count} blog pages to {wp_url}/blog/")
    return f"{wp_url}/blog/"


def sync_courses(course_dir: str):
    """Upload course pages to /course/ on SiteGround via tar+ssh.

    Course output is already structured as:
      course/index.html                            (course index)
      course/{slug}/index.html                     (landing page)
      course/{slug}/lesson/{lesson-id}/index.html  (lesson pages)

    Deploys entire directory tree to /course/ on the server.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    course_path = Path(course_dir)
    if not course_path.exists():
        print(f"✗ Course directory not found: {course_path}")
        return None

    # Count pages
    html_files = list(course_path.rglob("index.html"))
    if not html_files:
        print(f"✗ No index.html files found in {course_path}")
        return None

    remote_base = f"{REMOTE_BASE}/course"

    # Create remote directory with correct permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True, capture_output=True, text=True, timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    print(f"  Uploading {len(html_files)} course pages via tar+ssh...")

    try:
        items = [p.name for p in sorted(course_path.iterdir())]
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(course_path)] + items
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)} && find {_quote_remote_path(remote_base)} -type d -exec chmod 755 {{}} \\;",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=300)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (300s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading course pages: {e}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {len(html_files)} course pages to {wp_url}/course/")
    return f"{wp_url}/course/"


def sync_mission_control(mc_file: str):
    """Upload mission-control/index.html to /mission-control/ on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(mc_file)
    if not html_path.exists():
        print(f"✗ Mission Control HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_mission_control.py first")
        return None

    remote_base = f"{REMOTE_BASE}/mission-control"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload mission-control/index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for mission control: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading mission control: {e}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded mission control: {wp_url}/mission-control/")
    return f"{wp_url}/mission-control/"


def sync_courses_page(courses_page_file: str):
    """Upload courses/index.html to /courses/index.html on SiteGround via SSH+SCP.

    The /courses/ catalog page (generate_courses_page.py) had no deploy path:
    --sync-courses ships /course/ (the course pages themselves) and
    --sync-pages would only copy it to /race/courses/. Its shared CSS/JS live
    in /race/assets/ like every other page, so a missing or failed asset
    fails the sync rather than leaving a page whose hashed assets 404.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(courses_page_file)
    if not html_path.exists():
        print(f"✗ Courses page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_courses_page.py first")
        return None
    assets_dir = html_path.parent.parent / "assets"
    assets = [
        asset
        for pattern in ("rl-styles.*.css", "rl-scripts.*.js")
        for asset in assets_dir.glob(pattern)
    ]
    if len(assets) < 2:
        print(f"✗ Courses page shared assets missing in: {assets_dir}")
        return None

    remote_base = f"{REMOTE_BASE}/courses"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    steps = [
        ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
         f"mkdir -p {_quote_remote_path(remote_base)} {_quote_remote_path(remote_assets)}"],
        ["scp", "-i", str(SSH_KEY), "-P", port, str(html_path),
         f"{user}@{host}:{remote_base}/index.html"],
    ] + [
        ["scp", "-i", str(SSH_KEY), "-P", port, str(asset),
         f"{user}@{host}:{remote_assets}/{asset.name}"]
        for asset in assets
    ] + [
        ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
         f"chmod 755 {_quote_remote_path(remote_base)} && chmod 644 {_quote_remote_path(f'{remote_base}/index.html')}"],
    ]
    for cmd in steps:
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)
        except subprocess.CalledProcessError as e:
            print(f"✗ Courses page deploy incomplete at `{cmd[0]}`: {e.stderr.strip()}")
            return None
        except Exception as e:
            print(f"✗ Courses page deploy incomplete at `{cmd[0]}`: {e}")
            return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded courses page: {wp_url}/courses/")
    return f"{wp_url}/courses/"


def sync_insights(insights_file: str):
    """Upload insights.html to /insights/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(insights_file)
    if not html_path.exists():
        print(f"✗ Insights page HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_insights.py first")
        return None

    remote_base = f"{REMOTE_BASE}/insights"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload insights.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for insights page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading insights page: {e}")
        return None

    # Upload shared CSS/JS assets (insights page references them via /race/assets/).
    # A page with a new asset hash and an old asset directory is a broken page,
    # so treat any missing or failed asset as a failed sync rather than quietly
    # reporting a successful insights deployment.
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    assets = [
        asset
        for pattern in ("rl-styles.*.css", "rl-scripts.*.js")
        for asset in assets_dir.glob(pattern)
    ]
    if len(assets) < 2:
        print(f"✗ Insights shared assets missing in: {assets_dir}")
        return None
    uploaded_assets = 0
    for asset in assets:
        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(asset),
                    f"{user}@{host}:{remote_assets}/{asset.name}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            uploaded_assets += 1
        except subprocess.CalledProcessError as e:
            print(f"✗ SCP failed for insights asset {asset.name}: {e.stderr.strip()}")
        except Exception as e:
            print(f"✗ Error uploading insights asset {asset.name}: {e}")
    if uploaded_assets != len(assets):
        print(f"✗ Insights deploy incomplete: {uploaded_assets}/{len(assets)} shared assets uploaded")
        return None

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)} && chmod 644 {_quote_remote_path(f'{remote_base}/index.html')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        pass

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded insights page: {wp_url}/insights/")
    return f"{wp_url}/insights/"


def sync_whitepaper(whitepaper_file: str):
    """Upload whitepaper-fueling.html to /fueling-methodology/index.html on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    html_path = Path(whitepaper_file)
    if not html_path.exists():
        print(f"✗ White paper HTML not found: {html_path}")
        print("  Run: python3 wordpress/generate_whitepaper_fueling.py first")
        return None

    remote_base = f"{REMOTE_BASE}/fueling-methodology"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload whitepaper-fueling.html as index.html
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(html_path),
                f"{user}@{host}:{remote_base}/index.html",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for white paper page: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading white paper page: {e}")
        return None

    # Upload shared CSS/JS assets (white paper page references them via /race/assets/)
    assets_dir = html_path.parent / "assets"
    remote_assets = f"{REMOTE_BASE}/race/assets"
    for pattern in ("rl-styles.*.css", "rl-scripts.*.js"):
        for asset in assets_dir.glob(pattern):
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(asset),
                        f"{user}@{host}:{remote_assets}/{asset.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.CalledProcessError as e:
                print(f"⚠ Asset upload skipped ({asset.name}): {e}")

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)} && chmod 644 {_quote_remote_path(f'{remote_base}/index.html')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"⚠ Permission fix failed: {e}")

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded white paper page: {wp_url}/fueling-methodology/")
    return f"{wp_url}/fueling-methodology/"


def sync_embed():
    """Upload embed widget files (JS, data JSON, demo) to /embed/ on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    embed_dir = Path("web/embed")
    if not embed_dir.exists():
        print(f"✗ Embed directory not found: {embed_dir}")
        print("  Run: python3 scripts/generate_embed_widget.py first")
        return None

    remote_base = f"{REMOTE_BASE}/embed"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload all embed files
    files = list(embed_dir.glob("*"))
    for fpath in files:
        if fpath.is_file():
            try:
                subprocess.run(
                    [
                        "scp", "-i", str(SSH_KEY), "-P", port,
                        str(fpath),
                        f"{user}@{host}:{remote_base}/{fpath.name}",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                print(f"✓ Uploaded embed: /embed/{fpath.name}")
            except subprocess.CalledProcessError as e:
                print(f"✗ SCP failed for {fpath.name}: {e.stderr.strip()}")
            except Exception as e:
                print(f"✗ Error uploading {fpath.name}: {e}")

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)} && chmod 644 {_quote_remote_path(remote_base)}/*",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        pass

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Embed widget deployed: {wp_url}/embed/demo.html")
    return f"{wp_url}/embed/"


def sync_rss():
    """Upload RSS feed to /feed/ on SiteGround via SSH+SCP."""
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    feed_file = Path("web/feed/races.xml")
    if not feed_file.exists():
        print(f"✗ RSS feed not found: {feed_file}")
        print("  Run: python3 scripts/generate_rss_feed.py first")
        return None

    remote_base = f"{REMOTE_BASE}/feed"

    # Create remote directory
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"mkdir -p {_quote_remote_path(remote_base)}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to create remote directory: {e.stderr.strip()}")
        return None

    # Upload RSS feed
    try:
        subprocess.run(
            [
                "scp", "-i", str(SSH_KEY), "-P", port,
                str(feed_file),
                f"{user}@{host}:{remote_base}/races.xml",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ SCP failed for RSS feed: {e.stderr.strip()}")
        return None
    except Exception as e:
        print(f"✗ Error uploading RSS feed: {e}")
        return None

    # Fix permissions
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 755 {_quote_remote_path(remote_base)} && chmod 644 {_quote_remote_path(f'{remote_base}/races.xml')}",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        pass

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ RSS feed deployed: {wp_url}/feed/races.xml")
    return f"{wp_url}/feed/races.xml"


def sync_llms_txt():
    """Regenerate then upload llms.txt, llms-full.txt, and the IndexNow key
    file to site root on SiteGround via SCP.

    Regenerating here (rather than trusting whatever's on disk) keeps the
    "Last generated" date in llms.txt at deploy time instead of going stale
    between manual `generate_llms_txt.py` runs.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    try:
        subprocess.run(
            [sys.executable, "scripts/generate_llms_txt.py"],
            check=True, capture_output=True, text=True, timeout=60,
        )
        print("  Regenerated llms.txt + llms-full.txt")
    except subprocess.CalledProcessError as e:
        print(f"⚠ llms.txt regeneration failed, uploading existing files: {e.stderr.strip()}")
    except Exception as e:
        print(f"⚠ llms.txt regeneration failed, uploading existing files: {e}")

    remote_base = f"{REMOTE_BASE}"
    uploaded = 0

    filenames = ["llms.txt", "llms-full.txt"]
    try:
        import indexnow_ping
        filenames.append(f"{indexnow_ping.INDEXNOW_KEY}.txt")
    except Exception as e:
        print(f"⚠ Could not resolve IndexNow key filename, skipping: {e}")

    for filename in filenames:
        local_path = Path("web") / filename
        if not local_path.exists():
            print(f"✗ {filename} not found: {local_path}")
            if filename in ("llms.txt", "llms-full.txt"):
                print(f"  Run: python3 scripts/generate_llms_txt.py first")
            continue

        try:
            subprocess.run(
                [
                    "scp", "-i", str(SSH_KEY), "-P", port,
                    str(local_path),
                    f"{user}@{host}:{remote_base}/{filename}",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            uploaded += 1
        except subprocess.CalledProcessError as e:
            print(f"✗ SCP failed for {filename}: {e.stderr.strip()}")
        except Exception as e:
            print(f"✗ Error uploading {filename}: {e}")

    # Fix permissions (only the files this function targets, not the whole root)
    remote_targets = " ".join(_quote_remote_path(f"{remote_base}/{f}") for f in filenames)
    try:
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                f"chmod 644 {remote_targets} 2>/dev/null",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.CalledProcessError:
        pass

    sync_security_txt(host, user, port)

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {uploaded} text files to {wp_url}/")
    return f"{wp_url}/llms.txt"


def sync_security_txt(host: str, user: str, port: str):
    """Regenerate web/.well-known/security.txt (Expires one year out) and
    upload it to /.well-known/security.txt. Part of --sync-llms-txt.

    If regeneration fails nothing is uploaded: a stale Expires date must not
    replace the live file."""
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        import generate_security_txt
        local_path = generate_security_txt.write_security_txt()
    except Exception as e:
        print(f"✗ security.txt regeneration failed, not uploaded: {e}")
        return None

    remote_dir = f"{REMOTE_BASE}/.well-known"
    try:
        subprocess.run(
            ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
             f"mkdir -p {_quote_remote_path(remote_dir)} && chmod 755 {_quote_remote_path(remote_dir)}"],
            check=True, capture_output=True, text=True, timeout=15,
        )
        subprocess.run(
            ["scp", "-i", str(SSH_KEY), "-P", port, str(local_path),
             f"{user}@{host}:{remote_dir}/security.txt"],
            check=True, capture_output=True, text=True, timeout=30,
        )
        subprocess.run(
            ["ssh", "-i", str(SSH_KEY), "-p", port, f"{user}@{host}",
             f"chmod 644 {_quote_remote_path(f'{remote_dir}/security.txt')}"],
            check=True, capture_output=True, text=True, timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ security.txt upload failed: {(e.stderr or '').strip()}")
        return None
    print("  Uploaded /.well-known/security.txt")
    return f"{remote_dir}/security.txt"


FAVICON_FILES = ("favicon.ico", "favicon-32x32.png", "apple-touch-icon.png")


def sync_favicons(web_dir: str = "web"):
    """Upload favicon.ico, favicon-32x32.png and apple-touch-icon.png to the
    site root. Refuses unless all three exist (built by
    scripts/generate_favicons.py from web/rl-icon.svg)."""
    local = [Path(web_dir) / name for name in FAVICON_FILES]
    missing = [str(p) for p in local if not p.is_file()]
    if missing:
        print(f"✗ Favicon files missing: {', '.join(missing)}")
        print("  Run: python3 scripts/generate_favicons.py first")
        return None

    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    try:
        subprocess.run(
            ["scp", "-i", str(SSH_KEY), "-P", port]
            + [str(p) for p in local]
            + [f"{user}@{host}:{REMOTE_BASE}/"],
            check=True, capture_output=True, text=True, timeout=60,
        )
        subprocess.run(
            [
                "ssh", "-i", str(SSH_KEY), "-p", port,
                f"{user}@{host}",
                "chmod 644 " + " ".join(_quote_remote_path(f"{REMOTE_BASE}/{n}") for n in FAVICON_FILES),
            ],
            check=True, capture_output=True, text=True, timeout=15,
        )
    except subprocess.CalledProcessError as e:
        print(f"✗ Favicon upload failed: {e.stderr.strip()}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {len(local)} favicon files to {wp_url}/")
    return [f"{wp_url}/{n}" for n in FAVICON_FILES]


def sync_markdown(markdown_dir: str):
    """Upload markdown race profiles to /race/{slug}.md on SiteGround via tar+ssh.

    Files are already named {slug}.md in markdown_dir, so they upload as flat
    files straight into the existing /race/ directory tree (alongside the
    {slug}/ page directories) — this is what makes them resolvable at
    https://roadielabs.com/race/{slug}.md.

    Returns the list of uploaded .md URLs on success (for IndexNow pinging),
    or None on failure.
    """
    ssh = get_ssh_credentials()
    if not ssh:
        return None
    host, user, port = ssh

    md_path = Path(markdown_dir)
    if not md_path.exists():
        print(f"✗ Markdown directory not found: {md_path}")
        print("  Run: python3 scripts/generate_markdown_profiles.py first")
        return None

    md_files = sorted(md_path.glob("*.md"))
    if not md_files:
        print(f"✗ No .md files found in {md_path}")
        return None

    remote_base = f"{REMOTE_BASE}/race"

    print(f"  Uploading {len(md_files)} markdown profiles via tar+ssh...")

    try:
        items = [f.name for f in md_files]
        tar_cmd = ["tar", *TAR_NO_MAC_METADATA, "-cf", "-", "-C", str(md_path)] + items
        ssh_cmd = [
            "ssh", "-i", str(SSH_KEY), "-p", port,
            f"{user}@{host}",
            f"tar -xf - -C {_quote_remote_path(remote_base)}",
        ]

        tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        ssh_proc = subprocess.Popen(ssh_cmd, stdin=tar_proc.stdout,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        tar_proc.stdout.close()
        stdout, stderr = ssh_proc.communicate(timeout=300)

        if ssh_proc.returncode != 0:
            print(f"✗ tar+ssh failed: {stderr.decode().strip()}")
            return None
    except subprocess.TimeoutExpired:
        print("✗ Upload timed out (300s)")
        tar_proc.kill()
        ssh_proc.kill()
        return None
    except Exception as e:
        print(f"✗ Error uploading markdown profiles: {e}")
        return None

    wp_url = os.environ.get("WP_URL", "https://roadielabs.com")
    print(f"✓ Uploaded {len(md_files)} markdown profiles to {wp_url}/race/*.md")
    return [f"{wp_url}/race/{f.stem}.md" for f in md_files]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deploy Roadie Labs static-site content to SiteGround"
    )
    parser.add_argument(
        "--sync-index", action="store_true",
        help="Upload race-index.json to /search/ via SCP"
    )
    parser.add_argument(
        "--index-file", default="web/race-index.json",
        help="Path to index file (default: web/race-index.json)"
    )
    parser.add_argument(
        "--sync-widget", action="store_true",
        help="Deploy static search assets and page wrappers via SCP"
    )
    parser.add_argument(
        "--widget-file", default="web/road-labs-search.html",
        help="Path to widget file (default: web/road-labs-search.html)"
    )
    parser.add_argument(
        "--sync-guide", action="store_true",
        help="Upload training guide (monolith) to /guide/ via SCP"
    )
    parser.add_argument(
        "--guide-dir", default="wordpress/output",
        help="Path to guide output directory (default: wordpress/output)"
    )
    parser.add_argument(
        "--sync-guide-cluster", action="store_true",
        help="Upload guide cluster pages (pillar + 8 chapters) to /guide/ via tar+ssh"
    )
    parser.add_argument(
        "--guide-cluster-dir", default="wordpress/output/guide",
        help="Path to guide cluster directory (default: wordpress/output/guide)"
    )
    parser.add_argument(
        "--sync-og", action="store_true",
        help="Upload OG images to /og/ via tar+ssh"
    )
    parser.add_argument(
        "--og-dir", default="wordpress/output/og",
        help="Path to OG image directory (default: wordpress/output/og)"
    )
    parser.add_argument(
        "--sync-homepage", action="store_true",
        help="Upload homepage to /homepage/ via SCP"
    )
    parser.add_argument(
        "--homepage-file", default="wordpress/output/homepage.html",
        help="Path to homepage HTML (default: wordpress/output/homepage.html)"
    )
    parser.add_argument(
        "--sync-goals", action="store_true",
        help="Upload the 2027 goals page to /goals/ via SCP"
    )
    parser.add_argument(
        "--goals-file", default="wordpress/output/goals/index.html",
        help="Path to goals page HTML (default: wordpress/output/goals/index.html)"
    )
    parser.add_argument(
        "--sync-exit-interview", action="store_true",
        help="Upload the athlete exit interview to /coaching/exit/ via SCP"
    )
    parser.add_argument(
        "--exit-interview-file", default="wordpress/output/coaching-exit/index.html",
        help="Path to exit interview HTML"
    )
    parser.add_argument(
        "--sync-race-debrief", action="store_true",
        help="Upload the race debrief to /race-debrief/ via SCP (after MC and the worker)"
    )
    parser.add_argument(
        "--race-debrief-file", default="wordpress/output/race-debrief/index.html",
        help="Path to race debrief HTML (default: wordpress/output/race-debrief/index.html)"
    )
    parser.add_argument(
        "--sync-about", action="store_true",
        help="Upload about page to /about/ via SCP"
    )
    parser.add_argument(
        "--about-file", default="wordpress/output/about.html",
        help="Path to about page HTML (default: wordpress/output/about.html)"
    )
    parser.add_argument(
        "--sync-questionnaire", action="store_true",
        help="Upload questionnaire page + form JS to /questionnaire/ via SCP"
    )
    parser.add_argument(
        "--questionnaire-dir", default="wordpress/output/questionnaire",
        help="Path to questionnaire output dir (default: wordpress/output/questionnaire)"
    )
    parser.add_argument(
        "--sync-coaching", action="store_true",
        help="Upload coaching page to /coaching/ via SCP"
    )
    parser.add_argument(
        "--coaching-file", default="wordpress/output/coaching.html",
        help="Path to coaching page HTML (default: wordpress/output/coaching.html)"
    )
    parser.add_argument(
        "--sync-coaching-apply", action="store_true",
        help="Upload coaching apply page to /coaching/apply/ via SCP"
    )
    parser.add_argument(
        "--coaching-apply-file", default="wordpress/output/coaching-apply.html",
        help="Path to coaching apply HTML (default: wordpress/output/coaching-apply.html)"
    )
    parser.add_argument(
        "--sync-consulting", action="store_true",
        help="Upload consulting page to /consulting/ via SCP"
    )
    parser.add_argument(
        "--consulting-file", default="wordpress/output/consulting.html",
        help="Path to consulting page HTML (default: wordpress/output/consulting.html)"
    )
    parser.add_argument(
        "--sync-consult-intake", action="store_true",
        help="Upload consulting intake page to /consulting/intake/ via SCP"
    )
    parser.add_argument(
        "--consult-intake-file", default="wordpress/output/consult-intake.html",
        help="Path to consulting intake page HTML (default: wordpress/output/consult-intake.html)"
    )
    parser.add_argument(
        "--sync-legal", action="store_true",
        help="Upload legal pages (privacy, terms, cookies) via SCP"
    )
    parser.add_argument(
        "--sync-courses-page", action="store_true",
        help="Upload the courses catalog page to /courses/ via SCP"
    )
    parser.add_argument(
        "--courses-page-file", default="wordpress/output/courses/index.html",
        help="Path to courses catalog HTML (default: wordpress/output/courses/index.html)"
    )
    parser.add_argument(
        "--sync-insights", action="store_true",
        help="Upload insights page to /insights/ via SCP"
    )
    parser.add_argument(
        "--insights-file", default="wordpress/output/insights.html",
        help="Path to insights page HTML (default: wordpress/output/insights.html)"
    )
    parser.add_argument(
        "--sync-whitepaper", action="store_true",
        help="Upload white paper page to /fueling-methodology/ via SCP"
    )
    parser.add_argument(
        "--whitepaper-file", default="wordpress/output/whitepaper-fueling.html",
        help="Path to white paper HTML (default: wordpress/output/whitepaper-fueling.html)"
    )
    parser.add_argument(
        "--sync-training-plans", action="store_true",
        help="Upload training plans page to /training-plans/ via SCP"
    )
    parser.add_argument(
        "--training-plans-file", default="wordpress/output/training-plans/index.html",
        help="Path to training plans page HTML (default: wordpress/output/training-plans/index.html)"
    )
    parser.add_argument(
        "--sync-methodology", action="store_true",
        help="Upload methodology page to /methodology/ via SCP"
    )
    parser.add_argument(
        "--methodology-file", default="wordpress/output/methodology/index.html",
        help="Path to methodology page HTML (default: wordpress/output/methodology/index.html)"
    )
    parser.add_argument(
        "--sync-success", action="store_true",
        help="Upload success pages (training-plans/success, coaching/welcome, consulting/confirmed)"
    )
    parser.add_argument(
        "--success-dir", default="wordpress/output",
        help="Path to success pages output directory (default: wordpress/output)"
    )
    parser.add_argument(
        "--sync-pages", action="store_true",
        help="Upload race pages to /race/ via tar+ssh (with correct permissions). "
             "Refuses before pushing if any page's prep kit is missing from "
             "--prep-kit-dir; otherwise ships each page's kit in the same deploy"
    )
    parser.add_argument(
        "--pages-dir", default="wordpress/output",
        help="Path to race pages directory (default: wordpress/output)"
    )
    parser.add_argument(
        "--sync-sitemap", action="store_true",
        help="Deploy race-sitemap.xml + sitemap index to server"
    )
    parser.add_argument(
        "--sync-redirects", action="store_true",
        help="Deploy redirect rules to .htaccess"
    )
    parser.add_argument(
        "--sync-photos", action="store_true",
        help="Upload race photos to /race-photos/ via tar+ssh"
    )
    parser.add_argument(
        "--photos-dir", default="race-photos",
        help="Path to race photos directory (default: race-photos)"
    )
    parser.add_argument(
        "--sync-prep-kits", action="store_true",
        help="Upload prep kit pages to /race/{slug}/prep-kit/ via tar+ssh"
    )
    parser.add_argument(
        "--sync-plan-pages", action="store_true",
        help="Upload training-plan pages to /race/{slug}/training-plan/ via tar+ssh"
    )
    parser.add_argument(
        "--prep-kit-dir", default="wordpress/output/prep-kit",
        help="Path to prep kit directory, used by --sync-prep-kits and by the "
             "--sync-pages prep-kit gate (default: wordpress/output/prep-kit)"
    )
    parser.add_argument(
        "--plan-dir", default="wordpress/output/training-plan",
        help="Path to training-plan pages dir (default: wordpress/output/training-plan)"
    )
    parser.add_argument(
        "--sync-tire-guides", action="store_true",
        help="Upload tire guide pages to /race/{slug}/tires/ via tar+ssh"
    )
    parser.add_argument(
        "--tire-guide-dir", default="wordpress/output/tires",
        help="Path to tire guide directory (default: wordpress/output/tires)"
    )
    parser.add_argument(
        "--sync-series", action="store_true",
        help="Upload series hub pages to /race/series/{slug}/ via tar+ssh"
    )
    parser.add_argument(
        "--series-dir", default="wordpress/output/race/series",
        help="Path to series hub directory (default: wordpress/output/race/series)"
    )
    parser.add_argument(
        "--sync-blog", action="store_true",
        help="Upload blog preview pages to /blog/{slug}/ via tar+ssh"
    )
    parser.add_argument(
        "--blog-dir", default="wordpress/output/blog",
        help="Path to blog directory (default: wordpress/output/blog)"
    )
    parser.add_argument(
        "--sync-blog-index", action="store_true",
        help="Upload blog index page + JSON to /blog/ via SCP"
    )
    parser.add_argument(
        "--blog-index-page", default="wordpress/output/blog-index.html",
        help="Path to blog index HTML (default: wordpress/output/blog-index.html)"
    )
    parser.add_argument(
        "--blog-index-json", default="web/blog-index.json",
        help="Path to blog index JSON (default: web/blog-index.json)"
    )
    parser.add_argument(
        "--sync-courses", action="store_true",
        help="Upload course pages to /course/ via tar+ssh"
    )
    parser.add_argument(
        "--course-dir", default="wordpress/output/course",
        help="Path to course output directory (default: wordpress/output/course)"
    )
    parser.add_argument(
        "--sync-embed", action="store_true",
        help="Upload embed widget files (JS, data JSON, demo) to /embed/"
    )
    parser.add_argument(
        "--sync-rss", action="store_true",
        help="Upload RSS feed to /feed/"
    )
    parser.add_argument(
        "--sync-llms-txt", action="store_true",
        help="Upload llms.txt + llms-full.txt to site root and /.well-known/security.txt"
    )
    parser.add_argument(
        "--sync-favicons", action="store_true",
        help="Upload favicon.ico, favicon-32x32.png, apple-touch-icon.png to site root"
    )
    parser.add_argument(
        "--sync-markdown", action="store_true",
        help="Upload markdown race profiles to /race/{slug}.md via tar+ssh"
    )
    parser.add_argument(
        "--markdown-dir", default="web/markdown",
        help="Path to markdown profiles directory (default: web/markdown)"
    )
    parser.add_argument(
        "--ping-indexnow", action="store_true",
        help="After a successful --sync-markdown, POST the synced .md URLs to IndexNow "
             "(never fails the deploy — a ping failure only prints a warning)"
    )
    parser.add_argument(
        "--sync-ab", action="store_true",
        help="Deploy static A/B test assets (JS and config) to /ab/"
    )
    parser.add_argument(
        "--sync-mission-control", action="store_true",
        help="Upload mission control dashboard to /mission-control/ via SCP"
    )
    parser.add_argument(
        "--mission-control-file",
        default="wordpress/output/mission-control/index.html",
        help="Path to mission control HTML (default: wordpress/output/mission-control/index.html)"
    )
    parser.add_argument(
        "--purge-cache", action="store_true",
        help="Purge all SiteGround caches (static, dynamic, memcached, opcache)"
    )
    parser.add_argument(
        "--deploy-content", action="store_true",
        help="Shortcut: --sync-pages --sync-index --sync-widget --purge-cache"
    )
    parser.add_argument(
        "--deploy-all", action="store_true",
        help="Shortcut: all --sync-* flags + --purge-cache"
    )
    return parser


def has_sync_action(args) -> bool:
    """True when any --sync-* flag or --purge-cache is set.

    Derived from every `sync_*` attribute so a new --sync-* flag can never
    be silently rejected by a hand-maintained list (--sync-legal was).
    """
    return args.purge_cache or any(
        value is True
        for name, value in vars(args).items()
        if name.startswith("sync_")
    )


if __name__ == "__main__":
    parser = build_parser()
    args = parser.parse_args()

    # Expand composite flags
    if args.deploy_content:
        args.sync_pages = True
        args.sync_index = True
        args.sync_widget = True
        args.sync_llms_txt = True
        args.sync_markdown = True
        args.purge_cache = True
    if args.deploy_all:
        args.sync_pages = True
        args.sync_index = True
        args.sync_widget = True
        args.sync_og = True
        args.sync_homepage = True
        args.sync_exit_interview = True
        args.sync_about = True
        args.sync_coaching = True
        args.sync_coaching_apply = True
        args.sync_consulting = True
        args.sync_consult_intake = True
        args.sync_training_plans = True
        args.sync_methodology = True
        args.sync_success = True
        args.sync_sitemap = True
        args.sync_redirects = True
        args.sync_prep_kits = True
        args.sync_tire_guides = True
        args.sync_series = True
        args.sync_blog = True
        args.sync_blog_index = True
        args.sync_photos = True
        args.sync_ab = True
        args.sync_courses = True
        args.sync_courses_page = True
        args.sync_insights = True
        args.sync_whitepaper = True
        args.sync_embed = True
        args.sync_rss = True
        args.sync_llms_txt = True
        args.sync_markdown = True
        args.sync_guide_cluster = True
        args.sync_legal = True
        args.sync_favicons = True
        args.purge_cache = True

    has_action = has_sync_action(args)
    if not has_action:
        parser.error("Provide a sync flag (--sync-pages, --sync-index, etc.), --deploy-content, or --deploy-all")

    if args.sync_index:
        sync_index(args.index_file)
    if args.sync_widget:
        sync_widget(args.widget_file)
    if args.sync_guide:
        sync_guide(args.guide_dir)
    if args.sync_guide_cluster:
        sync_guide_cluster(args.guide_cluster_dir)
    if args.sync_og:
        sync_og(args.og_dir)
    if args.sync_homepage:
        sync_homepage(args.homepage_file)
    if args.sync_goals:
        sync_goals(args.goals_file)
    if args.sync_exit_interview:
        sync_exit_interview(args.exit_interview_file)
    if args.sync_race_debrief:
        sync_race_debrief(args.race_debrief_file)
    if args.sync_about:
        sync_about(args.about_file)
    if args.sync_questionnaire:
        sync_questionnaire(args.questionnaire_dir)
    if args.sync_coaching:
        sync_coaching(args.coaching_file)
    coaching_apply_failed = False
    if args.sync_coaching_apply:
        coaching_apply_failed = sync_coaching_apply(args.coaching_apply_file) is None
    if args.sync_consulting:
        sync_consulting(args.consulting_file)
    if args.sync_consult_intake:
        sync_consult_intake(args.consult_intake_file)
    if args.sync_legal:
        sync_legal("wordpress/output")
    if args.sync_training_plans:
        sync_training_plans(args.training_plans_file)
    if args.sync_methodology:
        sync_methodology(args.methodology_file)
    if args.sync_success:
        sync_success(args.success_dir)
    if args.sync_pages:
        sync_pages(args.pages_dir, prep_kit_dir=args.prep_kit_dir)
    if args.sync_sitemap:
        sync_sitemap()
    redirects_failed = False
    if args.sync_redirects:
        redirects_failed = not sync_redirects()
    if args.sync_photos:
        sync_photos(args.photos_dir)
    if args.sync_prep_kits:
        sync_prep_kits(args.prep_kit_dir)
    if args.sync_plan_pages:
        sync_plan_pages(args.plan_dir)
    if args.sync_tire_guides:
        sync_tire_guides(args.tire_guide_dir)
    if args.sync_series:
        sync_series(args.series_dir)
    if args.sync_blog:
        sync_blog(args.blog_dir)
    if args.sync_blog_index:
        sync_blog_index(args.blog_index_page, args.blog_index_json)
    if args.sync_ab:
        sync_ab()
    if args.sync_courses:
        sync_courses(args.course_dir)
    if args.sync_mission_control:
        sync_mission_control(args.mission_control_file)
    if args.sync_courses_page:
        sync_courses_page(args.courses_page_file)
    if args.sync_insights:
        sync_insights(args.insights_file)
    if args.sync_whitepaper:
        sync_whitepaper(args.whitepaper_file)
    if args.sync_embed:
        sync_embed()
    if args.sync_rss:
        sync_rss()
    if args.sync_llms_txt:
        sync_llms_txt()
    if args.sync_favicons:
        sync_favicons()
    synced_markdown_urls = None
    if args.sync_markdown:
        synced_markdown_urls = sync_markdown(args.markdown_dir)
    if args.ping_indexnow:
        if synced_markdown_urls:
            try:
                import indexnow_ping
                indexnow_ping.ping(synced_markdown_urls)
            except Exception as e:
                print(f"⚠ IndexNow ping failed (non-fatal): {e}")
        else:
            print("⚠ --ping-indexnow had no synced URLs to ping (did --sync-markdown succeed?)")
    if args.purge_cache:
        purge_cache()
    if coaching_apply_failed:
        # Other syncs still ran; fail the run so a refused/failed apply upload
        # can't pass unnoticed inside --deploy-all.
        sys.exit(1)
    if redirects_failed:
        # A refused or failed .htaccess write must fail the run, or a deploy
        # that wrote nothing reads back the old rules and passes.
        sys.exit(1)

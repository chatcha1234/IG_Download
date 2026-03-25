#!/usr/bin/env python3
"""Download public Instagram images using a real browser via Playwright."""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Optional, Sequence

from playwright.sync_api import sync_playwright, Page, BrowserContext

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._]+$")

logger = logging.getLogger("instagram_browser_downloader")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download only images from public Instagram accounts using a real browser."
    )
    parser.add_argument("--usernames-file", default="usernames.txt")
    parser.add_argument("--output-dir", default="downloads")
    parser.add_argument("--max-posts", type=int, default=50,
                        help="Maximum posts to scan per account.")
    parser.add_argument("--max-age-days", type=int, default=730,
                        help="Only download posts newer than this many days (default: 730 = ~2 years).")
    parser.add_argument("--scroll-delay", type=float, default=2.0,
                        help="Seconds between page scrolls.")
    parser.add_argument("--download-delay", type=float, default=1.0,
                        help="Seconds between image downloads.")
    parser.add_argument("--login-username", default=None)
    parser.add_argument("--login-password", default=None,
                        help="If omitted, will be prompted interactively.")
    parser.add_argument("--session-dir", default=".browser-session",
                        help="Directory to persist browser session/cookies.")
    parser.add_argument("--headless", action="store_true", default=True)
    parser.add_argument("--no-headless", dest="headless", action="store_false")
    parser.add_argument("--people-only", action="store_true", default=False,
                        help="Only download posts that contain people (uses IG alt text detection).")
    parser.add_argument("--face-check", action="store_true", default=False,
                        help="Post-download face detection filter using OpenCV (removes images without faces).")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args(argv)


def configure_logging(level_name: str) -> None:
    logging.basicConfig(level=getattr(logging, level_name), format=LOG_FORMAT)


def load_usernames(file_path: Path) -> List[str]:
    if not file_path.exists():
        raise FileNotFoundError(f"Usernames file not found: {file_path}")

    usernames: List[str] = []
    seen: set[str] = set()

    for line_number, raw_line in enumerate(
        file_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        content = raw_line.split("#", 1)[0].strip()
        if not content:
            continue
        username = content.lstrip("@").strip().lower()
        if not username:
            continue
        if not USERNAME_PATTERN.fullmatch(username):
            logger.warning("Skipping invalid username on line %d: %s", line_number, raw_line.strip())
            continue
        if username in seen:
            continue
        usernames.append(username)
        seen.add(username)

    return usernames


def do_login(page: Page, username: str, password: str) -> None:
    logger.info("Logging in as %s ...", username)
    page.goto("https://www.instagram.com/accounts/login/", timeout=60000)
    time.sleep(3)

    # Dismiss cookie banner if present
    for btn_text in ["Allow all cookies", "Allow", "Accept", "ยอมรับทั้งหมด"]:
        try:
            btn = page.get_by_role("button", name=btn_text)
            if btn.is_visible(timeout=2000):
                btn.click()
                time.sleep(1)
                break
        except Exception:
            continue

    # Wait for login form to appear (Instagram uses name="email" and name="pass")
    username_input = page.locator('input[name="username"], input[name="email"]')
    logger.debug("Waiting for login form...")
    username_input.first.wait_for(state="visible", timeout=30000)

    username_input.first.click()
    username_input.first.fill(username)
    time.sleep(0.5)

    password_input = page.locator('input[name="password"], input[name="pass"]')
    password_input.first.click()
    password_input.first.fill(password)
    time.sleep(0.5)

    password_input.first.press("Enter")
    logger.info("Submitted login form, waiting for redirect...")

    # Wait for navigation away from login page
    try:
        page.wait_for_url(re.compile(r"instagram\.com/(?!accounts/login)"), timeout=30000)
    except Exception:
        pass
    time.sleep(5)
    logger.debug("Post-login URL: %s", page.url)

    # Handle "Save Your Login Info?" and "Turn on Notifications?" prompts
    for _ in range(3):
        for btn_text in ["Not Now", "ไม่ใช่ตอนนี้", "Not now"]:
            try:
                btn = page.get_by_role("button", name=btn_text)
                if btn.is_visible(timeout=3000):
                    btn.click()
                    time.sleep(2)
                    break
            except Exception:
                continue

    logger.info("Login complete.")


def collect_post_links(page: Page, username: str, max_posts: int, scroll_delay: float) -> List[str]:
    logger.info("[%s] Loading profile page ...", username)
    page.goto(f"https://www.instagram.com/{username}/", wait_until="domcontentloaded", timeout=60000)
    time.sleep(5)

    # Check if profile exists / is accessible
    if "Sorry, this page isn't available" in page.content():
        logger.warning("[%s] Profile page not available.", username)
        return []

    post_links: list[str] = []
    seen_hrefs: set[str] = set()
    last_count = 0
    stale_rounds = 0

    while len(post_links) < max_posts:
        anchors = page.locator(f'a[href*="/{username}/p/"], a[href*="/{username}/reel/"]')
        count = anchors.count()

        for i in range(count):
            href = anchors.nth(i).get_attribute("href")
            if href and href not in seen_hrefs:
                # Skip reels
                if "/reel/" in href:
                    continue
                seen_hrefs.add(href)
                post_links.append(href)

        if len(post_links) >= max_posts:
            break

        if len(post_links) == last_count:
            stale_rounds += 1
            if stale_rounds >= 3:
                break
        else:
            stale_rounds = 0
            last_count = len(post_links)

        page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
        time.sleep(scroll_delay)

    post_links = post_links[:max_posts]
    logger.info("[%s] Found %d post links.", username, len(post_links))
    return post_links


def extract_post_date(page: Page) -> Optional[datetime]:
    """Extract the post date from a <time> element on the post page."""
    try:
        time_el = page.locator("time[datetime]")
        if time_el.count() > 0:
            dt_str = time_el.first.get_attribute("datetime")
            if dt_str:
                return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except Exception:
        pass
    return None


PEOPLE_KEYWORDS = [
    "people", "person", "selfie", "man", "woman", "boy", "girl",
    "child", "baby", "kid", "adult", "closeup", "close-up",
    "standing", "sitting", "posing",
]


def post_has_people(page: Page) -> bool:
    """Check if the current post page has people based on Instagram's auto-generated alt text."""
    imgs = page.locator("img")
    for i in range(imgs.count()):
        img = imgs.nth(i)
        parent_role = img.evaluate("el => el.closest('[role]')?.getAttribute('role')") or ""
        if parent_role != "presentation":
            continue
        alt = (img.get_attribute("alt") or "").lower()
        if any(kw in alt for kw in PEOPLE_KEYWORDS):
            return True
    return False


def check_face_in_image(filepath: Path, min_face_ratio: float = 0.05) -> bool:
    """Use OpenCV DNN face detector to check if an image contains a human face.

    Args:
        filepath: Path to image file.
        min_face_ratio: Minimum face width as fraction of image width (default 5%).
            Filters out tiny false-positive detections.
    """
    try:
        import cv2
        img = cv2.imread(str(filepath))
        if img is None:
            return False
        h, w = img.shape[:2]
        min_face_px = int(w * min_face_ratio)

        # Use DNN face detector (much more accurate than Haar cascade)
        script_dir = Path(__file__).resolve().parent
        model_path = str(script_dir / "models" / "res10_300x300_ssd_iter_140000_fp16.caffemodel")
        config_path = str(script_dir / "models" / "deploy.prototxt")

        try:
            net = cv2.dnn.readNetFromCaffe(config_path, model_path)
        except Exception:
            # Fallback to Haar cascade if DNN model not available
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=8, minSize=(min_face_px, min_face_px))
            return len(faces) > 0

        blob = cv2.dnn.blobFromImage(img, 1.0, (300, 300), (104.0, 177.0, 123.0))
        net.setInput(blob)
        detections = net.forward()

        for i in range(detections.shape[2]):
            confidence = detections[0, 0, i, 2]
            if confidence > 0.6:
                box = detections[0, 0, i, 3:7] * [w, h, w, h]
                x1, y1, x2, y2 = box.astype(int)
                face_w = x2 - x1
                if face_w >= min_face_px:
                    return True
        return False
    except ImportError:
        logger.warning("OpenCV not installed, skipping face check. Install with: pip install opencv-python")
        return True
    except Exception:
        return False


def extract_image_urls_from_post(page: Page, post_url: str) -> List[str]:
    full_url = post_url if post_url.startswith("http") else f"https://www.instagram.com{post_url}"
    page.goto(full_url, wait_until="domcontentloaded", timeout=60000)
    time.sleep(3)

    image_urls: list[str] = []
    seen: set[str] = set()

    def _collect_images():
        # Post content images have role="presentation" on their parent container.
        # This distinguishes them from profile pics (role="link", tiny) and
        # suggested posts below (role="link", medium).
        imgs = page.locator("img")
        for i in range(imgs.count()):
            img = imgs.nth(i)
            src = img.get_attribute("src") or ""
            alt = img.get_attribute("alt") or ""
            srcset = img.get_attribute("srcset") or ""

            # Get highest resolution from srcset if available
            if srcset:
                best_url = ""
                best_w = 0
                for part in srcset.split(","):
                    part = part.strip()
                    m = re.match(r'(\S+)\s+(\d+)w', part)
                    if m and int(m.group(2)) > best_w:
                        best_w = int(m.group(2))
                        best_url = m.group(1)
                if best_url:
                    src = best_url

            if not src or src in seen:
                continue

            # Filter: must be on a CDN host
            is_content_host = "fbcdn.net" in src or "cdninstagram" in src
            if not is_content_host:
                continue

            # Filter: skip profile pictures and tiny images
            if "profile picture" in alt.lower():
                continue

            # Filter: only accept images whose closest [role] ancestor is "presentation"
            # This is the key differentiator for actual post content images
            parent_role = img.evaluate("el => el.closest('[role]')?.getAttribute('role')") or ""
            if parent_role != "presentation":
                continue

            seen.add(src)
            image_urls.append(src)

    _collect_images()

    # Handle carousel: click "next" arrows
    for _ in range(20):
        next_btn = page.locator('button[aria-label="Next"], button[aria-label="ถัดไป"]')
        if next_btn.count() == 0:
            break
        try:
            next_btn.first.click()
            time.sleep(1)
            _collect_images()
        except Exception:
            break

    return image_urls


def download_image(url: str, filepath: Path) -> bool:
    if filepath.exists():
        logger.info("  Already exists: %s", filepath.name)
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            filepath.write_bytes(resp.read())
        logger.info("  Saved: %s", filepath.name)
        return True
    except Exception as exc:
        logger.error("  Failed to download %s: %s", filepath.name, exc)
        return False


def download_profile(
    page: Page,
    username: str,
    output_dir: Path,
    max_posts: int,
    scroll_delay: float,
    download_delay: float,
    max_age_days: int = 730,
    people_only: bool = False,
    face_check: bool = False,
) -> None:
    user_dir = output_dir / username
    user_dir.mkdir(parents=True, exist_ok=True)

    post_links = collect_post_links(page, username, max_posts, scroll_delay)

    downloaded = 0
    skipped = 0
    failed = 0

    cutoff_date = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    too_old_count = 0

    for post_index, link in enumerate(post_links, start=1):
        shortcode = link.rstrip("/").split("/")[-1]
        logger.info("[%s] Post %d/%d: %s", username, post_index, len(post_links), shortcode)

        try:
            image_urls = extract_image_urls_from_post(page, link)
        except Exception as exc:
            logger.error("[%s] Error loading post %s: %s", username, shortcode, exc)
            failed += 1
            continue

        # Check post age
        post_date = extract_post_date(page)
        if post_date and post_date < cutoff_date:
            logger.info("[%s] Skipping %s — too old (%s, cutoff %d days)",
                        username, shortcode, post_date.strftime("%Y-%m-%d"), max_age_days)
            too_old_count += 1
            if too_old_count >= 3:
                logger.info("[%s] 3 consecutive old posts, stopping.", username)
                break
            continue
        too_old_count = 0

        if not image_urls:
            logger.info("[%s] No images found in post %s (may be video)", username, shortcode)
            continue

        # People filter: check alt text before downloading
        if people_only and not post_has_people(page):
            logger.info("[%s] Skipping %s — no people detected in alt text", username, shortcode)
            continue

        # Build date prefix for filename
        date_prefix = post_date.strftime("%Y-%m-%d") + "_" if post_date else ""

        for img_index, img_url in enumerate(image_urls, start=1):
            ext = "jpg"
            url_ext_match = re.search(r'\.(jpg|jpeg|png|webp)', img_url, re.I)
            if url_ext_match:
                ext = url_ext_match.group(1).lower()
                if ext == "jpeg":
                    ext = "jpg"

            filename = f"{date_prefix}{shortcode}_{img_index:02d}.{ext}"
            filepath = user_dir / filename

            result = download_image(img_url, filepath)
            if result:
                # Post-download face check
                if face_check and not check_face_in_image(filepath):
                    logger.info("  No face detected, removing: %s", filepath.name)
                    filepath.unlink()
                    continue
                downloaded += 1
            elif filepath.exists():
                skipped += 1
            else:
                failed += 1

            if download_delay > 0:
                time.sleep(download_delay)

    logger.info(
        "[%s] Done: %d downloaded, %d skipped (exist), %d failed out of %d posts",
        username, downloaded, skipped, failed, len(post_links),
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.log_level)

    usernames_file = Path(args.usernames_file)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    session_dir = Path(args.session_dir)

    try:
        usernames = load_usernames(usernames_file)
    except FileNotFoundError as exc:
        logger.error(str(exc))
        return 1

    if not usernames:
        logger.error("No usernames found in %s", usernames_file)
        return 1

    logger.info("Loaded %d username(s)", len(usernames))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=args.headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )

        ctx_opts = {
            "viewport": {"width": 1280, "height": 900},
            "user_agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        if session_dir.exists() and (session_dir / "state.json").exists():
            logger.info("Loading saved browser session from %s", session_dir)
            ctx_opts["storage_state"] = str(session_dir / "state.json")

        context = browser.new_context(**ctx_opts)
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        page = context.new_page()

        # Login if credentials provided AND no saved session
        has_saved_session = "storage_state" in ctx_opts
        if args.login_username and not has_saved_session:
            password = args.login_password
            if not password:
                import getpass
                password = getpass.getpass(f"Instagram password for {args.login_username}: ")

            do_login(page, args.login_username, password)

            # Save session
            session_dir.mkdir(parents=True, exist_ok=True)
            context.storage_state(path=str(session_dir / "state.json"))
            logger.info("Browser session saved to %s", session_dir)
        elif has_saved_session:
            logger.info("Using saved session, skipping login.")

        for index, username in enumerate(usernames, start=1):
            logger.info("=== Processing %d/%d: %s ===", index, len(usernames), username)
            try:
                download_profile(
                    page, username, output_dir,
                    args.max_posts, args.scroll_delay, args.download_delay,
                    args.max_age_days, args.people_only, args.face_check,
                )
            except Exception as exc:
                logger.exception("[%s] Unexpected error: %s", username, exc)

            if index < len(usernames):
                time.sleep(3)

        browser.close()

    logger.info("All usernames processed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Upscale Instagram images using Remini Web via Playwright browser automation.

No API key required — automates the Remini web app (app.remini.ai) directly.
Uses session persistence so you only need to log in once.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import time
import urllib.request
from pathlib import Path
from typing import Iterable

from playwright.sync_api import (
    sync_playwright,
    Page,
    TimeoutError as PWTimeout,
    Error as PWError,
)

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"
DEFAULT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
REMINI_URL = "https://app.remini.ai/"

logger = logging.getLogger("remini_upscaler")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upscale images via Remini Web (Playwright, no API key)."
    )
    parser.add_argument(
        "--input-dir",
        default="downloads",
        help="Directory containing images to upscale.",
    )
    parser.add_argument(
        "--output-dir",
        default="upscaled",
        help="Directory to save upscaled images.",
    )
    parser.add_argument(
        "--session-dir",
        default=".remini-session",
        help="Directory for browser session persistence.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=3.0,
        help="Delay between uploads (seconds).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Max seconds to wait for enhancement to complete.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip already upscaled images.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only report what would be processed.",
    )
    parser.add_argument(
        "--headless", "--no-headless",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Run browser in headless mode (default: visible so you can log in).",
    )
    parser.add_argument(
        "--max-images",
        type=int,
        default=0,
        help="Limit total images to process (0 = unlimited).",
    )
    parser.add_argument(
        "--enhance-type",
        default="face-v1",
        help="Enhancement type: face-v1, face-v2, face-v3, enlarge, etc. (default: face-v1).",
    )
    parser.add_argument(
        "--manual-download",
        action="store_true",
        help="Wait for you to click Download manually in the browser, then press Enter in the terminal.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser.parse_args()


def configure_logging(level_name: str) -> None:
    logging.basicConfig(level=getattr(logging, level_name), format=LOG_FORMAT)


# ---------------------------------------------------------------------------
# Image discovery
# ---------------------------------------------------------------------------

def iter_image_files(
    root: Path,
    resume: bool = False,
    output_dir: Path | None = None,
) -> Iterable[Path]:
    """Yield image files, optionally skipping already-processed ones."""
    processed: set[str] = set()
    if resume and output_dir and output_dir.exists():
        for path in output_dir.rglob("*"):
            if path.is_file() and path.suffix.lower() in DEFAULT_EXTENSIONS:
                processed.add(path.name)

    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in DEFAULT_EXTENSIONS:
            if resume and path.name in processed:
                logger.debug("Skipping already processed: %s", path.name)
                continue
            yield path


# ---------------------------------------------------------------------------
# Remini browser automation
# ---------------------------------------------------------------------------

def wait_for_login(page: Page) -> None:
    """Wait until the user is logged in on Remini Web."""
    logger.info("Waiting for Remini login / home page to be ready ...")
    logger.info("If a login screen appears, please log in manually (Apple ID popup will open).")
    logger.info("Waiting up to 5 minutes for login ...")
    try:
        page.wait_for_selector(
            'input[type="file"], [data-testid="upload"], button:has-text("Enhance"), '
            'label:has-text("Upload"), div:has-text("Drop"), '
            'nav, header, [class*="sidebar"], [class*="dashboard"]',
            timeout=300_000,  # 5 minutes to log in
        )
        logger.info("Remini is ready.")
    except PWTimeout:
        logger.warning("Timed out waiting for Remini to be ready. Trying anyway ...")


def dismiss_overlays(page: Page) -> None:
    for _ in range(3):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        for sel in (
            'button[aria-label="Close"]',
            'button:has-text("Close")',
            'button:has-text("Got it")',
            'button:has-text("OK")',
            'button:has-text("Continue")',
        ):
            try:
                loc = page.locator(sel)
                if loc.count() > 0:
                    loc.first.click(timeout=1000)
            except Exception:
                pass
        try:
            page.wait_for_selector(
                'div.bg-overlay-black-60, div[class*="bg-overlay-black"], div[class*="overlay"]',
                state="detached",
                timeout=1500,
            )
            return
        except Exception:
            page.wait_for_timeout(250)


def safe_click(page: Page, selector: str, timeout_ms: int = 10_000) -> bool:
    loc = page.locator(selector)
    try:
        loc.first.wait_for(state="visible", timeout=timeout_ms)
    except PWTimeout:
        return False

    dismiss_overlays(page)

    try:
        loc.first.click(timeout=timeout_ms)
        return True
    except PWError as exc:
        msg = str(exc)
        if "intercepts pointer events" in msg or "Element is not attached" in msg:
            dismiss_overlays(page)
            try:
                loc.first.click(timeout=timeout_ms, force=True)
                return True
            except Exception:
                return False
        return False


def select_enhance_mode(page: Page, enhance_type: str) -> None:
    """Select enhancement mode and version after image upload.

    enhance_type examples: 'face-v1', 'face-v2', 'face-v3', 'enlarge', 'old-photo'
    """
    page.wait_for_timeout(1500)
    dismiss_overlays(page)

    # Map enhance_type prefix to button text candidates
    mode_part = enhance_type.split("-")[0].lower()  # e.g. 'face', 'enlarge'
    version_part = enhance_type.split("-")[1] if "-" in enhance_type else ""  # e.g. 'v1'

    mode_selectors: list[str] = []
    if mode_part == "face":
        mode_selectors = [
            'button:has-text("Face Enhance")',
            'button:has-text("Face Enhancement")',
            'div[class*="tab"]:has-text("Face")',
            'li:has-text("Face Enhance")',
            '[aria-label*="Face"]',
            '[data-type*="face"]',
        ]
    elif mode_part == "enlarge":
        mode_selectors = [
            'button:has-text("Enlarge")',
            'button:has-text("Upscale")',
        ]
    elif mode_part == "old":
        mode_selectors = [
            'button:has-text("Old Photo")',
            'button:has-text("Restore")',
        ]

    for sel in mode_selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible(timeout=2000):
                dismiss_overlays(page)
                loc.first.click(timeout=5000)
                logger.info("Selected enhance mode: %s", mode_part)
                page.wait_for_timeout(1000)
                break
        except Exception:
            pass

    if not version_part:
        return

    # Select version (v1/v2/v3)
    version_selectors = [
        f'button:has-text("{version_part}")',
        f'button:has-text("{version_part.upper()}")',
        f'[data-version="{version_part}"]',
        f'[aria-label*="{version_part}"]',
        f'[data-quality="{version_part[-1]}"]',
    ]
    for sel in version_selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible(timeout=2000):
                dismiss_overlays(page)
                loc.first.click(timeout=3000)
                logger.info("Selected version: %s", version_part)
                page.wait_for_timeout(500)
                break
        except Exception:
            pass


_DOWNLOAD_SEL = (
    'a[download], button:has-text("Download"), '
    'a:has-text("Download"), button:has-text("Save")'
)


def wait_for_result_ready(page: Page, timeout_ms: int) -> bool:
    try:
        page.wait_for_selector(_DOWNLOAD_SEL, timeout=timeout_ms)
        return True
    except PWTimeout:
        logger.error("Timed out waiting for enhancement result")
        return False


def download_result(page: Page, output_path: Path, timeout_ms: int) -> bool:
    """Wait for enhanced image and save using multiple download strategies."""
    if not wait_for_result_ready(page, timeout_ms):
        return False

    output_path.parent.mkdir(parents=True, exist_ok=True)
    loc = page.locator(_DOWNLOAD_SEL).first

    # Strategy 1: direct HTTP href (fastest, works when Remini gives a CDN URL)
    try:
        href = loc.get_attribute("href", timeout=2000)
        if href and href.startswith("http") and not href.startswith("blob:"):
            req = urllib.request.Request(href, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                output_path.write_bytes(resp.read())
            logger.info("Saved (href): %s", output_path)
            return True
    except Exception as exc:
        logger.debug("href strategy failed: %s", exc)

    # Strategy 2: expect_download browser event (standard download trigger)
    try:
        with page.expect_download(timeout=60_000) as dl_info:
            dismiss_overlays(page)
            try:
                loc.click(timeout=10_000)
            except PWError:
                page.locator(_DOWNLOAD_SEL).first.click(timeout=10_000, force=True)
        dl_info.value.save_as(str(output_path))
        logger.info("Saved (download event): %s", output_path)
        return True
    except Exception as exc:
        logger.debug("expect_download strategy failed: %s", exc)

    # Strategy 3: new tab / popup containing image
    try:
        with page.context.expect_page(timeout=15_000) as popup_info:
            dismiss_overlays(page)
            page.locator(_DOWNLOAD_SEL).first.click(timeout=10_000, force=True)
        popup = popup_info.value
        popup.wait_for_load_state("load", timeout=20_000)
        img_url = popup.url
        if img_url and img_url.startswith("http"):
            req = urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                output_path.write_bytes(resp.read())
            popup.close()
            logger.info("Saved (popup tab): %s", output_path)
            return True
        popup.close()
    except Exception as exc:
        logger.debug("popup strategy failed: %s", exc)

    logger.error("All download strategies failed for: %s", output_path.name)
    return False


def upload_and_enhance(
    page: Page,
    image_path: Path,
    output_path: Path,
    timeout_sec: int = 120,
    enhance_type: str = "face-v1",
    manual_download: bool = False,
) -> bool:
    """Upload a single image to Remini, wait for enhancement, and download."""
    logger.info("Uploading: %s", image_path.name)

    # Navigate to Remini app to reset state
    page.goto(REMINI_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    dismiss_overlays(page)

    # Find file input (may be hidden) and upload
    file_input = page.query_selector('input[type="file"]')
    if not file_input:
        safe_click(
            page,
            'button:has-text("Enhance"), label:has-text("Upload"), '
            '[data-testid="upload"], button:has-text("Upload")',
            timeout_ms=5000,
        )
        page.wait_for_timeout(1000)
        file_input = page.query_selector('input[type="file"]')

    if not file_input:
        logger.error("Cannot find file upload input on Remini page")
        return False

    file_input.set_input_files(str(image_path))
    logger.info("File selected. Selecting enhance mode: %s", enhance_type)

    # Select enhancement mode (Face Enhance v1, etc.)
    select_enhance_mode(page, enhance_type)

    # Click the main Enhance/Start/Generate button
    clicked = safe_click(
        page,
        'button:has-text("Enhance"), button:has-text("Start"), '
        'button:has-text("Upscale"), button:has-text("Generate"), '
        'button:has-text("Enhance Now")',
        timeout_ms=15_000,
    )
    if clicked:
        logger.info("Clicked Enhance button")
    else:
        logger.debug("Enhance button not found — may auto-start")

    if manual_download:
        if not wait_for_result_ready(page, timeout_ms=timeout_sec * 1000):
            return False
        logger.info("Result is ready for: %s", image_path.name)
        logger.info("Please click Download manually in the browser.")
        input(f"Press Enter after downloading {image_path.name} to continue...")
        return True

    # Wait for result and download
    return download_result(page, output_path, timeout_ms=timeout_sec * 1000)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    args = parse_args()
    configure_logging(args.log_level)

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    session_dir = Path(args.session_dir)

    if not input_dir.exists():
        logger.error("Input directory does not exist: %s", input_dir)
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)

    # Collect images
    image_paths = list(iter_image_files(input_dir, args.resume, output_dir))
    if args.max_images > 0:
        image_paths = image_paths[: args.max_images]

    if not image_paths:
        logger.info("No images to process.")
        return 0

    logger.info("Found %d images to upscale", len(image_paths))

    if args.dry_run:
        for p in image_paths:
            account = p.parent.name
            logger.info("[DRY-RUN] Would upscale: %s/%s", account, p.name)
        return 0

    # Launch browser
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=args.headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )

        ctx_opts: dict = {
            "viewport": {"width": 1280, "height": 900},
            "user_agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "accept_downloads": True,
        }
        if session_dir.exists() and (session_dir / "state.json").exists():
            logger.info("Loading saved Remini session from %s", session_dir)
            ctx_opts["storage_state"] = str(session_dir / "state.json")

        context = browser.new_context(**ctx_opts)
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        page = context.new_page()

        # Navigate and wait for login
        page.goto(REMINI_URL, wait_until="domcontentloaded")
        wait_for_login(page)

        # Save session after login
        session_dir.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(session_dir / "state.json"))
        logger.info("Session saved to %s", session_dir)

        # Process images
        processed = 0
        failed = 0
        skipped = 0

        for idx, image_path in enumerate(image_paths, start=1):
            account = image_path.parent.name
            output_path = output_dir / account / image_path.name

            if output_path.exists():
                logger.info("Skipping existing: %s/%s", account, image_path.name)
                skipped += 1
                continue

            logger.info(
                "=== [%d/%d] %s/%s ===", idx, len(image_paths), account, image_path.name
            )

            try:
                success = upload_and_enhance(
                    page, image_path, output_path,
                    timeout_sec=args.timeout,
                    enhance_type=args.enhance_type,
                    manual_download=args.manual_download,
                )
                if success:
                    processed += 1
                else:
                    failed += 1
            except Exception as exc:
                if "TargetClosedError" in str(type(exc)) or "Target page, context or browser has been closed" in str(exc):
                    try:
                        page = context.new_page()
                        page.goto(REMINI_URL, wait_until="domcontentloaded")
                        wait_for_login(page)
                    except Exception:
                        pass
                logger.exception("Error processing %s: %s", image_path.name, exc)
                failed += 1

            # Save session periodically
            if idx % 10 == 0:
                context.storage_state(path=str(session_dir / "state.json"))

            if args.delay > 0 and idx < len(image_paths):
                time.sleep(args.delay)

        browser.close()

    logger.info(
        "Upscaling complete. Processed=%d failed=%d skipped=%d total=%d",
        processed, failed, skipped, len(image_paths),
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

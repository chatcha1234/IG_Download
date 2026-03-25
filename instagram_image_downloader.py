#!/usr/bin/env python3
"""Download public Instagram images from usernames listed in usernames.txt."""

from __future__ import annotations

import argparse
import getpass
import logging
import re
import time
from pathlib import Path
from typing import List, Sequence

from instaloader import (
    ConnectionException,
    Instaloader,
    InstaloaderException,
    PrivateProfileNotFollowedException,
    Profile,
    ProfileNotExistsException,
    TooManyRequestsException,
)

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._]+$")

logger = logging.getLogger("instagram_image_downloader")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Download only image posts from public Instagram accounts listed in a text file."
        )
    )
    parser.add_argument(
        "--usernames-file",
        default="usernames.txt",
        help="Path to the text file containing one Instagram username per line.",
    )
    parser.add_argument(
        "--output-dir",
        default="downloads",
        help="Directory where per-user image folders will be created.",
    )
    parser.add_argument(
        "--media-delay",
        type=float,
        default=1.5,
        help="Seconds to wait after each image download attempt to reduce rate limiting.",
    )
    parser.add_argument(
        "--profile-delay",
        type=float,
        default=5.0,
        help="Seconds to wait between usernames.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity.",
    )
    parser.add_argument(
        "--login-username",
        default=None,
        help=(
            "Optional Instagram username for login. Using a saved session is recommended "
            "for bulk downloads across many accounts."
        ),
    )
    parser.add_argument(
        "--session-file",
        default=None,
        help=(
            "Path to an Instaloader session file. If omitted and --login-username is set, "
            "the script will use a local session file named instaloader-session-<username>.txt."
        ),
    )
    parser.add_argument(
        "--retry-attempts",
        type=int,
        default=4,
        help="How many times to retry a username when Instagram temporarily fails.",
    )
    parser.add_argument(
        "--retry-base-delay",
        type=float,
        default=15.0,
        help="Initial retry delay in seconds before exponential backoff.",
    )
    parser.add_argument(
        "--retry-max-delay",
        type=float,
        default=120.0,
        help="Maximum retry delay in seconds.",
    )
    return parser.parse_args(argv)


def configure_logging(level_name: str) -> None:
    logging.basicConfig(level=getattr(logging, level_name), format=LOG_FORMAT)


def load_usernames(file_path: Path) -> List[str]:
    if not file_path.exists():
        raise FileNotFoundError(f"Usernames file not found: {file_path}")

    usernames: List[str] = []
    seen: set[str] = set()

    for line_number, raw_line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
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
            logger.info("Skipping duplicate username on line %d: %s", line_number, username)
            continue

        usernames.append(username)
        seen.add(username)

    return usernames


def build_loader() -> Instaloader:
    return Instaloader(
        sleep=True,
        quiet=True,
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        max_connection_attempts=3,
        request_timeout=300.0,
        iphone_support=False,
    )


def configure_login(loader: Instaloader, login_username: str | None, session_file: Path | None) -> None:
    if not login_username:
        return

    session_path = session_file or Path(f"instaloader-session-{login_username}.txt")

    if session_path.exists():
        logger.info("Loading Instaloader session from %s", session_path)
        loader.load_session_from_file(login_username, str(session_path))
        return

    password = getpass.getpass(f"Instagram password for {login_username}: ")
    if not password:
        raise ValueError("Password is required when no saved session file exists.")

    logger.info("Logging in as %s", login_username)
    loader.login(login_username, password)
    loader.save_session_to_file(str(session_path))
    logger.info("Saved Instaloader session to %s", session_path)


def get_retry_delay(base_delay: float, attempt: int, max_delay: float) -> float:
    return min(base_delay * (2 ** max(0, attempt - 1)), max_delay)


def is_retryable_instagram_error(exc: Exception) -> bool:
    return isinstance(exc, (ConnectionException, TooManyRequestsException))


def iter_image_sources(post) -> List[tuple[str, int]]:
    if post.is_video:
        return []

    if post.typename == "GraphImage":
        return [(post.url, 1)]

    if post.typename == "GraphSidecar":
        sources: List[tuple[str, int]] = []
        for node_index, node in enumerate(post.get_sidecar_nodes(), start=1):
            if getattr(node, "is_video", False):
                continue
            sources.append((node.display_url, node_index))
        return sources

    return []


def download_profile_images(
    loader: Instaloader,
    username: str,
    output_dir: Path,
    media_delay: float,
    retry_attempts: int,
    retry_base_delay: float,
    retry_max_delay: float,
) -> None:
    user_dir = output_dir / username
    user_dir.mkdir(parents=True, exist_ok=True)

    downloaded = 0
    skipped = 0
    failed = 0
    processed_posts = 0

    attempt = 1
    while True:
        try:
            logger.info("[%s] Resolving profile (attempt %d/%d)", username, attempt, retry_attempts)
            profile = Profile.from_username(loader.context, username)

            for post in profile.get_posts():
                processed_posts += 1
                sources = iter_image_sources(post)

                if not sources:
                    if post.is_video:
                        logger.info("[%s] Skipping video/reel: %s", username, post.shortcode)
                    else:
                        logger.info("[%s] Skipping non-image post: %s (%s)", username, post.shortcode, post.typename)
                    continue

                logger.info(
                    "[%s] Post %s: downloading %d image%s",
                    username,
                    post.shortcode,
                    len(sources),
                    "s" if len(sources) != 1 else "",
                )

                for node_url, node_index in sources:
                    base_filename = user_dir / post.shortcode
                    suffix = f"{node_index:02d}"

                    try:
                        was_downloaded = loader.download_pic(
                            str(base_filename),
                            node_url,
                            post.date_utc,
                            filename_suffix=suffix,
                        )
                    except (ConnectionException, InstaloaderException) as exc:
                        if not is_retryable_instagram_error(exc):
                            failed += 1
                            logger.exception(
                                "[%s] Failed downloading %s image %s: %s",
                                username,
                                post.shortcode,
                                suffix,
                                exc,
                            )
                            continue
                        raise
                    else:
                        if was_downloaded:
                            downloaded += 1
                            logger.info("[%s] Saved %s image %s", username, post.shortcode, suffix)
                        else:
                            skipped += 1
                            logger.info("[%s] Already exists %s image %s", username, post.shortcode, suffix)

                    if media_delay > 0:
                        time.sleep(media_delay)

            logger.info(
                "[%s] Complete: %d posts scanned, %d images downloaded, %d skipped, %d failed",
                username,
                processed_posts,
                downloaded,
                skipped,
                failed,
            )
            return
        except (ConnectionException, TooManyRequestsException) as exc:
            if attempt >= retry_attempts:
                logger.error("[%s] Exhausted retries after %d attempt(s): %s", username, attempt, exc)
                raise

            delay = get_retry_delay(retry_base_delay, attempt, retry_max_delay)
            logger.warning(
                "[%s] Temporary Instagram error on attempt %d/%d. Retrying in %.1f seconds: %s",
                username,
                attempt,
                retry_attempts,
                delay,
                exc,
            )
            time.sleep(delay)
            attempt += 1


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.log_level)

    usernames_file = Path(args.usernames_file)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    session_file = Path(args.session_file) if args.session_file else None

    try:
        usernames = load_usernames(usernames_file)
    except FileNotFoundError as exc:
        logger.error(str(exc))
        return 1

    if not usernames:
        logger.error("No usernames found in %s", usernames_file)
        return 1

    loader = build_loader()
    try:
        configure_login(loader, args.login_username, session_file)
    except Exception as exc:
        logger.error("Login setup failed: %s", exc)
        return 1

    logger.info("Loaded %d username%s", len(usernames), "s" if len(usernames) != 1 else "")

    for index, username in enumerate(usernames, start=1):
        logger.info("Processing username %d/%d: %s", index, len(usernames), username)
        try:
            download_profile_images(
                loader,
                username,
                output_dir,
                args.media_delay,
                args.retry_attempts,
                args.retry_base_delay,
                args.retry_max_delay,
            )
        except (ProfileNotExistsException, PrivateProfileNotFollowedException) as exc:
            logger.warning("[%s] Profile unavailable or private: %s", username, exc)
        except TooManyRequestsException as exc:
            logger.error("[%s] Rate limit reached. Stop now and rerun later to resume: %s", username, exc)
            return 2
        except InstaloaderException as exc:
            logger.exception("[%s] Instagram error: %s", username, exc)
        except Exception as exc:  # pragma: no cover - defensive last resort
            logger.exception("[%s] Unexpected error: %s", username, exc)

        if index < len(usernames) and args.profile_delay > 0:
            time.sleep(args.profile_delay)

    logger.info("All usernames processed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

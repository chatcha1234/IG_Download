# Instagram Image Downloader

Download **only image posts** from public Instagram accounts — designed for preparing modeling comp cards.

## Two scripts included

| Script | Method | Best for |
|--------|--------|----------|
| `instagram_browser_downloader.py` | **Playwright (real browser)** | **Recommended** — works reliably |
| `instagram_image_downloader.py` | Instaloader API | Legacy — may fail due to Instagram API changes |

## Features

- Downloads only images, skips videos and reels
- Reads usernames from `usernames.txt`
- Saves each account into its own folder
- **Filters by post age** (`--max-age-days`, default 730 = 2 years) — ideal for comp cards
- Handles carousel posts (multiple images per post)
- Supports resume by skipping files that already exist
- Login with Instagram account for reliable access
- Saves browser session for reuse across runs

## Installation

```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Install Playwright browser engine
playwright install chromium
```

## Prepare the usernames file

Edit `usernames.txt` and add one public Instagram username per line.

```text
model_one
model_two
model_three
```

Blank lines and lines starting with `#` are ignored.

## Usage (Browser Downloader — Recommended)

Basic (with login, downloads posts from the last 2 years):

```bash
python instagram_browser_downloader.py \
  --login-username YOUR_IG_USERNAME
```

The script will prompt for your password once and save the session for future runs.

All options:

```bash
python instagram_browser_downloader.py \
  --login-username YOUR_IG_USERNAME \
  --usernames-file usernames.txt \
  --output-dir downloads \
  --max-posts 100 \
  --max-age-days 730 \
  --scroll-delay 2 \
  --download-delay 1
```

| Option | Default | Description |
|--------|---------|-------------|
| `--max-posts` | 50 | Max posts to scan per account |
| `--max-age-days` | 730 | Only download posts newer than N days (~2 years) |
| `--scroll-delay` | 2.0 | Seconds between page scrolls |
| `--download-delay` | 1.0 | Seconds between image downloads |
| `--session-dir` | `.browser-session` | Where to save browser cookies |
| `--no-headless` | — | Show the browser window |

## Usage (Instaloader — Legacy)

```bash
python instagram_image_downloader.py \
  --login-username YOUR_IG_USERNAME \
  --usernames-file usernames.txt \
  --output-dir downloads
```

> **Note:** Instaloader's API endpoints are currently broken for many users. Use the browser downloader instead.

## Output structure

```text
downloads/
  model_one/
    ABC123_01.jpg
    ABC123_02.jpg
  model_two/
    XYZ987_01.jpg
```

## Resume behavior

If the script is interrupted, run it again with the same inputs. It will skip images that already exist on disk and continue downloading the missing ones.

## Notes

- Designed for **public** accounts only.
- For comp cards, posts older than 2 years are skipped by default. Adjust with `--max-age-days`.
- If 3 consecutive posts are too old, the script stops early for that account (Instagram shows posts newest-first).
- If Instagram rate limits you, wait and rerun later; already-downloaded images are preserved.

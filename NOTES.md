# Instagram Image Downloader — Project Handoff Document

> **Purpose**: Download images from public Instagram profiles for modeling comp card preparation.
> **Status**: Production-ready, actively used. Last updated: March 2026.

---

## Architecture Overview

The project uses **Playwright** (headless Chromium) to simulate a real browser session on Instagram.
This approach was chosen because all Python Instagram API libraries (Instaloader, gallery-dl, yt-dlp) are broken as of March 2026 due to Instagram's API changes.

### Core Script: `instagram_browser_downloader.py`

Single-file Python script (~530 lines). Key functions:

| Function | Purpose |
|----------|---------|
| `main()` | Entry point: parse args, launch browser, loop usernames |
| `do_login()` | Login via web form, handle cookie/notification popups |
| `collect_post_links()` | Scroll profile page, collect `/p/` post URLs (skip reels) |
| `extract_image_urls_from_post()` | Navigate to post, extract image URLs from DOM |
| `_collect_images()` | Inner function: find `<img>` with `role="presentation"` ancestor |
| `download_image()` | Download single image via urllib, skip if exists |
| `download_profile()` | Orchestrate: collect links → filter age → filter people → download |
| `extract_post_date()` | Parse `<time datetime>` element for post date |
| `post_has_people()` | Check Instagram auto-generated alt text for people keywords |
| `check_face_in_image()` | OpenCV DNN face detection on downloaded image |

### Legacy Script: `instagram_image_downloader.py`

Uses Instaloader library (API-based). **Currently broken** — Instagram's GraphQL endpoint (`doc_id 26347858941511777`) returns `null`, iPhone API (`i.instagram.com`) blocked. Kept as backup.

---

## Key Technical Details

### Instagram DOM Selectors (critical — Instagram changes these)

- **Post content images**: `<img>` elements whose closest `[role]` ancestor has `role="presentation"`
- **Profile pics / comment avatars**: `role="link"`, small (24-32px), alt contains "profile picture"
- **Suggested posts below**: `role="link"`, medium (310px), appear after main content
- **Carousel next button**: `button[aria-label="Next"]` or `button[aria-label="ถัดไป"]` (Thai)
- **Post date**: `<time datetime="2025-03-15T12:00:00.000Z">`
- **Image URLs**: hosted on `fbcdn.net` or `cdninstagram.com`; use `srcset` for highest resolution
- **Login form**: `input[name="username"]` or `input[name="email"]` + `input[name="password"]` or `input[name="pass"]`; submit via Enter key (button is hidden)

### Anti-Bot Bypass

```python
# Override navigator.webdriver
context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
# Use domcontentloaded instead of networkidle (IG SPA never settles)
page.goto(url, wait_until="domcontentloaded", timeout=60000)
```

### Session Persistence

- Browser cookies saved to `.browser-session/state.json` after first login
- Subsequent runs skip login if session file exists
- Session may expire — if errors occur, delete `.browser-session/` and re-login

### Face Detection (DNN)

Uses OpenCV's SSD face detector (`models/` directory):
- `res10_300x300_ssd_iter_140000_fp16.caffemodel` (5.2MB)
- `deploy.prototxt` (28KB)
- Confidence threshold: 0.6, minimum face width: 5% of image width
- Falls back to Haar cascade (less accurate) if DNN model files are missing

---

## CLI Options

```bash
python instagram_browser_downloader.py [OPTIONS]
```

| Option | Default | Description |
|--------|---------|-------------|
| `--usernames-file` | `usernames.txt` | File with one username per line |
| `--output-dir` | `downloads` | Output directory for images |
| `--max-posts` | `50` | Max posts to scan per account |
| `--max-age-days` | `730` | Skip posts older than N days (~2 years for comp cards) |
| `--scroll-delay` | `2.0` | Seconds between profile page scrolls |
| `--download-delay` | `1.0` | Seconds between image downloads |
| `--login-username` | `None` | Instagram username for login |
| `--login-password` | `None` | Password (prompted if omitted) |
| `--session-dir` | `.browser-session` | Directory for browser session persistence |
| `--headless` / `--no-headless` | `True` | Show/hide browser window |
| `--people-only` | `False` | Pre-download filter: skip posts without people in alt text |
| `--face-check` | `False` | Post-download filter: remove images without detected faces |
| `--log-level` | `INFO` | Logging verbosity |

---

## Image Filtering Pipeline

```
1. Collect post links from profile page (skip reels)
         ↓
2. --max-age-days: skip posts older than N days (stops after 3 consecutive old posts)
         ↓
3. Extract images: only role="presentation" (skip suggested posts, profile pics)
         ↓
4. --people-only: check IG alt text for people keywords (pre-download, fast)
   ⚠️ Unreliable for some accounts — IG doesn't always tag people in alt text
         ↓
5. Download image to disk
         ↓
6. --face-check: OpenCV DNN face detection (post-download, accurate)
   Removes images without faces ≥ 5% of image width
```

### Filename Format

```
YYYY-MM-DD_SHORTCODE_NN.ext
Example: 2025-03-15_DUns_2yCSJC_01.jpg
```

Falls back to `SHORTCODE_NN.ext` if date extraction fails.

---

## Usage Examples

```bash
# Basic download (uses saved session)
python instagram_browser_downloader.py \
  --login-username chatcha28001 \
  --max-posts 50

# With face detection filter
python instagram_browser_downloader.py \
  --login-username chatcha28001 \
  --max-posts 50 \
  --face-check

# Single username from temp file
echo "username_here" > /tmp/u.txt
python instagram_browser_downloader.py \
  --usernames-file /tmp/u.txt \
  --output-dir downloads \
  --max-posts 50 \
  --max-age-days 730 \
  --face-check \
  --login-username chatcha28001
```

---

## File Structure

```
~/Coding/instaloader/
├── instagram_browser_downloader.py  ← Main script (Playwright, ~530 lines)
├── instagram_image_downloader.py    ← Legacy script (Instaloader, broken)
├── models/                          ← OpenCV DNN face detector
│   ├── deploy.prototxt
│   └── res10_300x300_ssd_iter_140000_fp16.caffemodel
├── usernames.txt                    ← IG usernames (one per line)
├── requirements.txt                 ← Python dependencies
├── README.md                        ← User documentation
├── NOTES.md                         ← This file (AI handoff doc)
├── .gitignore                       ← Excludes downloads/, sessions, cache
├── .browser-session/                ← Saved browser cookies (auto-generated)
│   └── state.json
└── downloads/                       ← Downloaded images (per-username folders)
    ├── nan.arnan/
    ├── ployptw/
    ├── pattysuperfreaky/
    └── thngchatromaas/
```

---

## Dependencies

```
playwright>=1.40       # Browser automation
opencv-python>=4.8     # Face detection (optional, for --face-check)
```

Setup:
```bash
pip install -r requirements.txt
playwright install chromium
```

---

## Known Issues & Caveats

1. **Instagram DOM changes frequently** — selectors may break. Key selector: `role="presentation"` for post images.
2. **`--people-only` is unreliable** — Instagram doesn't always include people keywords in alt text. Use `--face-check` instead for filtering.
3. **Must use residential IP** — cloud/VPN IPs are blocked by Instagram.
4. **Rate limiting** — don't download more than 5-10 accounts per session. Wait 30 min between batches.
5. **Session expiry** — if you get errors, delete `.browser-session/` and re-login.
6. **Videos/Reels are skipped** — only images are downloaded.
7. **Login credentials** — testing account: `chatcha28001`. User should change password after sharing.

## Test Results (March 2026)

| Account | Images | Posts | Features Used |
|---------|--------|-------|---------------|
| nan.arnan | 52 | 3 | Basic (no date prefix) |
| ployptw | ~200 | 50 | Basic (no date prefix) |
| pattysuperfreaky | 81 | 19 | Date prefix, max-age filter |
| thngchatromaas | 180 | 50 | Date prefix, face-check |

---

## Pending Improvements

- [ ] Batch cleanup script: run DNN face detection on existing downloads to remove scenery
- [ ] Google Drive upload integration
- [ ] Better `--people-only` using body detection (not just alt text)
- [ ] Retry failed downloads on next run
- [ ] Progress bar / ETA display

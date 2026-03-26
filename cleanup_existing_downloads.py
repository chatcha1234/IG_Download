#!/usr/bin/env python3
"""Re-scan existing Instagram downloads and remove images without detected faces."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Iterable

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"
DEFAULT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

logger = logging.getLogger("cleanup_existing_downloads")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cleanup existing Instagram downloads by removing images without detected faces."
    )
    parser.add_argument(
        "--downloads-dir",
        default="downloads",
        help="Root directory containing downloaded Instagram images.",
    )
    parser.add_argument(
        "--no-recursive",
        dest="recursive",
        action="store_false",
        help="Only scan the top-level downloads directory.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Only report files that would be removed.",
    )
    parser.add_argument(
        "--min-face-ratio",
        type=float,
        default=0.05,
        help="Minimum face width as a fraction of image width for DNN/Haar fallback checks.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    parser.set_defaults(recursive=True)
    return parser.parse_args()


def configure_logging(level_name: str) -> None:
    logging.basicConfig(level=getattr(logging, level_name), format=LOG_FORMAT)


def iter_image_files(root: Path, recursive: bool) -> Iterable[Path]:
    if recursive:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in DEFAULT_EXTENSIONS:
                yield path
    else:
        for path in root.iterdir():
            if path.is_file() and path.suffix.lower() in DEFAULT_EXTENSIONS:
                yield path


def check_face_in_image(filepath: Path, min_face_ratio: float = 0.05) -> bool:
    """Use OpenCV DNN face detector, with Haar fallback, to detect a face in an image."""
    try:
        import cv2

        img = cv2.imread(str(filepath))
        if img is None:
            return False

        h, w = img.shape[:2]
        min_face_px = max(1, int(w * min_face_ratio))

        script_dir = Path(__file__).resolve().parent
        model_path = str(script_dir / "models" / "res10_300x300_ssd_iter_140000_fp16.caffemodel")
        config_path = str(script_dir / "models" / "deploy.prototxt")

        try:
            net = cv2.dnn.readNetFromCaffe(config_path, model_path)
        except Exception:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            faces = cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=8,
                minSize=(min_face_px, min_face_px),
            )
            return len(faces) > 0

        blob = cv2.dnn.blobFromImage(img, 1.0, (300, 300), (104.0, 177.0, 123.0))
        net.setInput(blob)
        detections = net.forward()

        for i in range(detections.shape[2]):
            confidence = detections[0, 0, i, 2]
            if confidence > 0.6:
                box = detections[0, 0, i, 3:7] * [w, h, w, h]
                x1, y1, x2, y2 = box.astype(int)
                face_w = max(0, x2 - x1)
                if face_w >= min_face_px:
                    return True
        return False
    except ImportError:
        logger.warning("OpenCV not installed; skipping face cleanup for %s", filepath)
        return True
    except Exception as exc:
        logger.warning("Face check failed for %s: %s", filepath, exc)
        return False


def main() -> int:
    args = parse_args()
    configure_logging(args.log_level)

    downloads_dir = Path(args.downloads_dir)
    if not downloads_dir.exists():
        logger.error("Downloads directory does not exist: %s", downloads_dir)
        return 1

    scanned = 0
    kept = 0
    removed = 0
    unreadable = 0

    for filepath in iter_image_files(downloads_dir, args.recursive):
        scanned += 1
        logger.info("Checking: %s", filepath)

        try:
            has_face = check_face_in_image(filepath, min_face_ratio=args.min_face_ratio)
        except Exception as exc:
            unreadable += 1
            logger.warning("Skipping unreadable file %s: %s", filepath, exc)
            continue

        if has_face:
            kept += 1
            continue

        if args.dry_run:
            logger.info("Would remove: %s", filepath)
            removed += 1
            continue

        try:
            filepath.unlink()
            removed += 1
            logger.info("Removed: %s", filepath)
        except Exception as exc:
            unreadable += 1
            logger.warning("Failed to remove %s: %s", filepath, exc)

    logger.info(
        "Cleanup complete. Scanned=%d kept=%d removed=%d unreadable=%d",
        scanned,
        kept,
        removed,
        unreadable,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Upload Instagram images to Google Drive with folder structure per account."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Iterable

try:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from google.oauth2.service_account import Credentials
except ImportError as exc:
    raise ImportError(
        "Google Drive dependencies missing. Install with:\n"
        "pip install google-api-python-client google-auth google-auth-oauthlib"
    ) from exc

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"
DEFAULT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
DEFAULT_SCOPES = ["https://www.googleapis.com/auth/drive.file"]

logger = logging.getLogger("gdrive_uploader")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload Instagram images to Google Drive with per-account folders."
    )
    parser.add_argument(
        "--downloads-dir",
        default="downloads",
        help="Root directory containing downloaded Instagram images.",
    )
    parser.add_argument(
        "--service-account",
        required=True,
        help="Path to Google Service Account JSON credentials file.",
    )
    parser.add_argument(
        "--parent-folder-id",
        help="Google Drive folder ID to upload into (optional: uses root).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Only report what would be uploaded.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=False,
        help="Overwrite existing files in Drive.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser.parse_args()


def configure_logging(level_name: str) -> None:
    logging.basicConfig(level=getattr(logging, level_name), format=LOG_FORMAT)


def iter_image_files(root: Path) -> Iterable[tuple[Path, str]]:
    """Yield (filepath, relative_path) for all images under root."""
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in DEFAULT_EXTENSIONS:
            relative = path.relative_to(root)
            yield path, str(relative)


def authenticate_service_account(service_account_path: str) -> Credentials:
    """Authenticate using Service Account."""
    creds = Credentials.from_service_account_file(
        service_account_path, scopes=DEFAULT_SCOPES
    )
    return creds


def get_or_create_folder(service, parent_id: str | None, name: str) -> str:
    """Get folder ID by name or create if not exists."""
    query = f"name='{name}' and mimeType='application/vnd.google-apps.folder'"
    if parent_id:
        query += f" and '{parent_id}' in parents"
    
    response = service.files().list(q=query, spaces="drive", fields="files(id,name)").execute()
    folders = response.get("files", [])
    
    if folders:
        folder_id = folders[0]["id"]
        logger.debug("Found existing folder: %s (id=%s)", name, folder_id)
        return folder_id
    
    # Create new folder
    file_metadata = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        file_metadata["parents"] = [parent_id]
    
    folder = service.files().create(body=file_metadata, fields="id").execute()
    folder_id = folder["id"]
    logger.info("Created folder: %s (id=%s)", name, folder_id)
    return folder_id


def file_exists(service, parent_id: str, name: str) -> bool:
    """Check if file with given name exists in folder."""
    query = f"name='{name}' and '{parent_id}' in parents and trashed=false"
    response = service.files().list(q=query, spaces="drive", fields="files(id)").execute()
    return bool(response.get("files"))


def upload_file(
    service,
    local_path: Path,
    drive_parent_id: str,
    relative_path: str,
    overwrite: bool = False,
    dry_run: bool = False,
) -> bool:
    """Upload a single file to Google Drive."""
    if not overwrite and file_exists(service, drive_parent_id, local_path.name):
        logger.info("Skipping existing file: %s", relative_path)
        return False
    
    if dry_run:
        logger.info("[DRY-RUN] Would upload: %s", relative_path)
        return True
    
    media = MediaFileUpload(str(local_path), resumable=True)
    file_metadata = {"name": local_path.name, "parents": [drive_parent_id]}
    
    logger.info("Uploading: %s", relative_path)
    try:
        service.files().create(
            body=file_metadata, media_body=media, fields="id"
        ).execute()
        logger.info("Uploaded: %s", relative_path)
        return True
    except Exception as exc:
        logger.error("Failed to upload %s: %s", relative_path, exc)
        return False


def main() -> int:
    args = parse_args()
    configure_logging(args.log_level)

    downloads_dir = Path(args.downloads_dir)
    if not downloads_dir.exists():
        logger.error("Downloads directory does not exist: %s", downloads_dir)
        return 1

    service_account_path = Path(args.service_account)
    if not service_account_path.exists():
        logger.error("Service account file not found: %s", service_account_path)
        return 1

    try:
        creds = authenticate_service_account(str(service_account_path))
        service = build("drive", "v3", credentials=creds)
    except Exception as exc:
        logger.error("Failed to authenticate with Google Drive: %s", exc)
        return 1

    # Get or create parent folder if specified
    parent_folder_id = args.parent_folder_id
    if args.parent_folder_id:
        try:
            # Verify folder exists
            service.files().get(fileId=args.parent_folder_id, fields="id").execute()
            logger.info("Using parent folder: %s", args.parent_folder_id)
        except Exception:
            logger.error("Parent folder not found or inaccessible: %s", args.parent_folder_id)
            return 1

    uploaded = 0
    skipped = 0
    failed = 0

    # Process each account folder
    for account_dir in sorted(downloads_dir.iterdir()):
        if not account_dir.is_dir():
            continue
        
        account_name = account_dir.name
        logger.info("=== Processing account: %s ===", account_name)
        
        # Create/get folder for this account
        account_folder_id = get_or_create_folder(service, parent_folder_id, account_name)
        
        # Upload images in this account folder
        for img_path, relative_path in iter_image_files(account_dir):
            success = upload_file(
                service, img_path, account_folder_id, relative_path, args.overwrite, args.dry_run
            )
            if success:
                uploaded += 1
            else:
                skipped += 1

    logger.info(
        "Upload complete. Uploaded=%d skipped=%d failed=%d",
        uploaded,
        skipped,
        failed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

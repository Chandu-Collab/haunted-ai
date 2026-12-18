"""Pluggable upload storage (G6).

Defaults to local disk for development. To persist uploads on ephemeral hosts (e.g. Render),
configure an S3-compatible bucket (AWS S3, Cloudflare R2, or Supabase Storage) and set
STORAGE_BACKEND=s3 along with S3_BUCKET / S3_ENDPOINT_URL / S3_PUBLIC_BASE_URL.
"""

import asyncio
import secrets
from pathlib import Path

from app.core.config import Settings


async def save_room_wallpaper(settings: Settings, data: bytes, extension: str) -> str:
    """Save image bytes and return a public URL or path."""
    name = f"{secrets.token_hex(12)}{extension}"
    folder = Path(settings.upload_dir) / "room-wallpapers"
    folder.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread((folder / name).write_bytes, data)
    return f"/uploads/room-wallpapers/{name}"

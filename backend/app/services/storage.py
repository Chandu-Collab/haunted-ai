"""Upload storage entry point (G6).

All uploads are currently written to local disk under ``settings.upload_dir``.
Keeping this behind one helper lets an S3, Cloudflare R2, or Supabase Storage
implementation be dropped in later without changing route code.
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

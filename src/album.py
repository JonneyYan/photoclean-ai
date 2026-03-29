"""
Create albums and add photos/videos in Photos.app via AppleScript.
Uses UUID to locate media items, compatible with all macOS versions.
"""

import logging
import subprocess

logger = logging.getLogger(__name__)


def _run_applescript(script: str) -> tuple[bool, str]:
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return False, result.stderr.strip()
    return True, result.stdout.strip()


def create_album(album_name: str) -> bool:
    """Create an album in Photos.app (no-op if it already exists)."""
    script = f'''
tell application "Photos"
    if not (exists album "{album_name}") then
        make new album named "{album_name}"
    end if
end tell
'''
    ok, msg = _run_applescript(script)
    if ok:
        logger.info(f"Album ready: {album_name}")
    else:
        logger.error(f"Failed to create album: {msg}")
    return ok


def add_to_album(uuids: list[str], album_name: str, batch_size: int = 50) -> int:
    """
    Add photos/videos (by UUID) to the specified album.
    Processed in batches to avoid AppleScript timeouts.
    Returns the number of items successfully added.
    """
    if not uuids:
        return 0

    added = 0
    failed_uuids = []

    for i in range(0, len(uuids), batch_size):
        batch = uuids[i: i + batch_size]
        items_script = ", ".join([f'media item id "{u}"' for u in batch])
        script = f'''
tell application "Photos"
    set targetAlbum to album "{album_name}"
    add {{{items_script}}} to targetAlbum
end tell
'''
        ok, msg = _run_applescript(script)
        if ok:
            added += len(batch)
        else:
            # Batch failed (one bad UUID poisons the whole batch) — retry one by one
            failed_uuids.extend(batch)

    for uuid in failed_uuids:
        script = f'''
tell application "Photos"
    set targetAlbum to album "{album_name}"
    add {{media item id "{uuid}"}} to targetAlbum
end tell
'''
        ok, _ = _run_applescript(script)
        if ok:
            added += 1

    logger.info(f"Added {added}/{len(uuids)} items to album [{album_name}]")
    return added


def open_album(album_name: str):
    """Bring Photos.app to the foreground."""
    script = '''
tell application "Photos"
    activate
    delay 0.5
end tell
'''
    _run_applescript(script)

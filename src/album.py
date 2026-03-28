"""
通过 AppleScript 在 Photos.app 中创建相册并添加照片/视频。
使用 UUID 定位媒体项，兼容所有 macOS 版本。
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
    """在 Photos.app 中创建相册（如已存在则忽略）"""
    script = f'''
tell application "Photos"
    if not (exists album "{album_name}") then
        make new album named "{album_name}"
    end if
end tell
'''
    ok, msg = _run_applescript(script)
    if ok:
        logger.info(f"相册已就绪: {album_name}")
    else:
        logger.error(f"创建相册失败: {msg}")
    return ok


def add_to_album(uuids: list[str], album_name: str, batch_size: int = 50) -> int:
    """
    将照片/视频（通过 UUID）加入指定相册。
    分批处理避免 AppleScript 超时。
    返回成功添加的数量。
    """
    if not uuids:
        return 0

    added = 0
    for i in range(0, len(uuids), batch_size):
        batch = uuids[i: i + batch_size]
        # 构建 AppleScript 的媒体项引用列表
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
            logger.debug(f"已添加 {len(batch)} 项到相册（批次 {i // batch_size + 1}）")
        else:
            logger.warning(f"批次添加失败: {msg}")

    logger.info(f"共添加 {added}/{len(uuids)} 项到相册 [{album_name}]")
    return added


def open_album(album_name: str):
    """在 Photos.app 中打开指定相册"""
    script = f'''
tell application "Photos"
    activate
    delay 0.5
end tell
'''
    _run_applescript(script)

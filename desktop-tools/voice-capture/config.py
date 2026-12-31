r"""配置读写 — %APPDATA%\VoiceCapture\config.json"""

import json
import os
import logging

logger = logging.getLogger(__name__)

_APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
CONFIG_DIR = os.path.join(_APPDATA, "VoiceCapture")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

_DEFAULTS = {
    "ball_pos": None,
    "output_dir": "",
    "whisper_model": "small",
    "hotkeys_ok": True,
    "device": None,
}


def _resolve_documents_dir() -> str:
    """用 Shell API 解析系统「文档」真实路径，失败退回 %LOCALAPPDATA%。"""
    try:
        import ctypes
        from ctypes import wintypes

        CSIDL_PERSONAL = 0x0005
        SHGFP_TYPE_CURRENT = 0
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        hresult = ctypes.windll.shell32.SHGetFolderPathW(
            0, CSIDL_PERSONAL, 0, SHGFP_TYPE_CURRENT, buf
        )
        if hresult == 0 and buf.value:
            return os.path.join(buf.value, "VoiceCapture")
    except Exception as e:
        logger.warning(f"SHGetFolderPathW 失败: {e}")
    fallback = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "VoiceCapture"
    )
    logger.warning(f"退回 fallback 目录: {fallback}")
    return fallback


def load() -> dict:
    """读取配置，合并默认值。"""
    cfg = dict(_DEFAULTS)
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            cfg.update(saved)
    except Exception as e:
        logger.warning(f"读取配置失败，使用默认值: {e}")
    if not cfg.get("output_dir"):
        cfg["output_dir"] = _resolve_documents_dir()
    return cfg


def save(cfg: dict) -> None:
    """写入配置。"""
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"写入配置失败: {e}")

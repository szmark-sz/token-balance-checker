# -*- coding: utf-8 -*-
"""
storage.py — 本地配置读写。

配置文件位置：
  Windows: %APPDATA%\\TokenBalanceChecker\\config.json
  其他系统: ~/.token-balance-checker/config.json

注意：API Key 以明文保存在本地配置文件中，仅保存在你自己的电脑上，
不上传到任何地方。请勿把配置文件发给他人。
"""

import json
import os
import uuid

APP_NAME = "TokenBalanceChecker"


def config_path():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        folder = os.path.join(base, APP_NAME)
    else:
        folder = os.path.join(os.path.expanduser("~"), ".token-balance-checker")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "config.json")


def default_config():
    return {"accounts": [], "settings": {"auto_refresh_min": 0}}


def load_config():
    path = config_path()
    if not os.path.exists(path):
        return default_config()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return default_config()
    cfg = default_config()
    if isinstance(data, dict):
        if isinstance(data.get("accounts"), list):
            cfg["accounts"] = data["accounts"]
        if isinstance(data.get("settings"), dict):
            cfg["settings"].update(data["settings"])
    return cfg


def save_config(cfg):
    path = config_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def new_account(provider, label, api_key, base_url="", extra=None):
    return {
        "id": uuid.uuid4().hex,
        "provider": provider,
        "label": label,
        "api_key": api_key,
        "base_url": base_url,
        "extra": extra or {},
    }


def mask_key(api_key):
    """列表里展示用的脱敏密钥：sk-…abcd"""
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "****"
    return api_key[:3] + "…" + api_key[-4:]

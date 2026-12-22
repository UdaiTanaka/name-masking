"""対応表の保存。自分のPCの中だけに置き、同期フォルダには保存しない。"""
import ctypes
import json
import os
from pathlib import Path

from .masker import KINDS

DEFAULT_DIR = Path.home() / ".name-masking"
SYNC_WORDS = ("onedrive", "google drive", "googledrive", "マイドライブ", "my drive", "共有ドライブ",
              "shared drives", "dropbox", "icloud", "box sync", "nextcloud")


class SyncedFolder(ValueError):
    pass


def _volume_label(path):
    try:
        buf = ctypes.create_unicode_buffer(261)
        ctypes.windll.kernel32.GetVolumeInformationW(path.anchor, buf, 261, None, None, None, None, 0)
        return buf.value
    except (AttributeError, OSError):
        return ""


def check_local(folder):
    """同期フォルダらしければ SyncedFolder を出す。"""
    p = Path(folder).expanduser().resolve()
    names = [x.lower() for x in p.parts] + [_volume_label(p).lower()]
    synced = any(w in n for n in names for w in SYNC_WORDS) or "box" in names
    for key in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        root = os.environ.get(key)
        synced = synced or bool(root and p.is_relative_to(Path(root).resolve()))
    if synced or str(p).startswith("\\\\"):
        raise SyncedFolder(f"「{p}」は、ネットに同期・共有されるフォルダのようです。対応表は保存しません。")
    return p


class Store:
    def __init__(self, folder=DEFAULT_DIR):
        self.folder = check_local(folder)
        self.path = self.folder / "mapping.json"

    def load(self):
        if not self.path.exists():
            return {"next": {k: 1 for k in KINDS}, "entries": [], "ignore": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self, data):
        check_local(self.folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)  # 途中で止まっても、前の対応表が壊れない

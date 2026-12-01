"""Local paths: environment > config.local.json > portable defaults."""
import json
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = Path(os.environ.get("AOQI_CONFIG", ROOT / "config.local.json"))
CONFIG = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")) if CONFIG_FILE.exists() else {}
def data_path(key, default):
    value = os.environ.get("AOQI_" + key.upper(), CONFIG.get(key, default))
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p

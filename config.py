"""Read the server's local ILMU settings without requiring python-dotenv."""
import os
from pathlib import Path
from urllib.parse import urlsplit

def configure(path):
    vals = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ValueError("Expected NAME=value in .env")
            vals[key.strip()] = value.strip().strip("\"'")
    def setting(key, default=""):
        return os.environ.get(key, vals.get(key, default))
    token = setting("ILMU_API_KEY")
    if token:
        url = setting("ILMU_BASE_URL", "https://api.ilmu.ai/v1").rstrip("/").removesuffix("/chat/completions")
        parts = urlsplit(url)
        model = setting("ILMU_MODEL","ilmu-nemo-nano")
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or not model:
            raise ValueError("Set a valid HTTPS ILMU_BASE_URL and ILMU_MODEL in .env.")
        os.environ.update(KAWAN_MODEL_TOKEN=token,KAWAN_MODEL_URL=url,KAWAN_MODEL_NAME=model)


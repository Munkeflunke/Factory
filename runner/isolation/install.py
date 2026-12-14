"""Install the pinned official Linux x86_64 CLI without a package manager."""
import base64
import hashlib
import pathlib
import shutil
import tarfile
import urllib.request

url = "https://registry.npmjs.org/@openai/codex/-/codex-0.177.4-linux-x64.tgz"
digest = "DRvCCqRt4krDATyxcEYVHHniCshGkSlDOAyZXp0APe1y9F3ZFlDnNKZSnGVtQVUPhjR/h5t4GeT8jCp/kUnfFw=="
with urllib.request.urlopen(url, timeout=100) as response, open("/codex.tgz", "wb") as target:
    shutil.copyfileobj(response, target)
with open("/codex.tgz", "rb") as source:
    if hashlib.file_digest(source, "sha512").digest() != base64.b64decode(digest):
        raise SystemExit("CLI archive checksum mismatch")

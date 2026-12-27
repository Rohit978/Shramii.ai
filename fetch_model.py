from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen

URL = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"
DIGEST = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
target = Path("models/qwen.gguf")


def verify(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest() == DIGEST


def download(target):
    target.parent.mkdir(exist_ok=True)
    if not target.exists() or not verify(target):
        part = target.with_suffix(".part")
        try:
            with urlopen(URL, timeout=180) as response, part.open("wb") as f:
                copyfileobj(response, f)
            if not verify(part):
                raise SystemExit("Unexpected model checksum. Check the download before retrying.")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)


if __name__ == "__main__":
    download(target)
    print(f"Model verified at {target}")

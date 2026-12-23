"""Save or bring back a complete copy of the platform's code.

  python tools/snapshot.py save <name>      copy the code as it is now to ../rollback/<name>.zip
  python tools/snapshot.py restore <name>   put that copy back (the site must be restarted afterwards)
  python tools/snapshot.py list

Never touched in either direction: .env (your keys and passwords), backend/data (conversations, kept sounds),
node_modules and the Python environment.
"""
import hashlib
import json
import shutil
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT.parent / "rollback"     # one zip file per saved copy
FOLDERS = ["backend/app", "backend/tests", "backend/models", "frontend/src", "frontend/tests", "frontend/public", "frontend/dist", "tools", "docs"]
FILES = ["README.md", ".env.example", ".gitignore", "start.bat", "backend/requirements.txt",
         "frontend/index.html", "frontend/package.json", "frontend/package-lock.json", "frontend/tsconfig.json", "frontend/vite.config.ts"]


def current() -> dict:
    """Every code file as it is now: path -> bytes."""
    out = {}
    for rel in FOLDERS:
        for f in sorted((ROOT / rel).rglob("*")) if (ROOT / rel).exists() else []:
            if f.is_file() and "__pycache__" not in f.parts and ".pytest_cache" not in f.parts and f.suffix != ".pyc":
                out[f.relative_to(ROOT).as_posix()] = f.read_bytes()
    for rel in FILES:
        if (ROOT / rel).is_file():
            out[rel] = (ROOT / rel).read_bytes()
    return out


def sha(files: dict) -> dict:
    return {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}


def write(name: str) -> int:
    STORE.mkdir(exist_ok=True)
    files = current()
    with zipfile.ZipFile(STORE / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
        z.writestr("MANIFEST.json", json.dumps({"name": name, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "files": sha(files)}, indent=1))
    return len(files)


def read(name: str) -> tuple[dict, dict]:
    with zipfile.ZipFile(STORE / f"{name}.zip") as z:
        manifest = json.loads(z.read("MANIFEST.json"))
        return {k: z.read(k) for k in manifest["files"]}, manifest


def save(name: str):
    if (STORE / f"{name}.zip").exists():
        sys.exit(f"A copy named '{name}' already exists. Choose another name.")
    n = write(name)
    files, manifest = read(name)
    print(f"Saved '{name}': {n} files. Read back and identical to the live code: {sha(files) == manifest['files'] == sha(current())}")


def restore(name: str):
    if not (STORE / f"{name}.zip").exists():
        sys.exit(f"No copy named '{name}'.")
    files, manifest = read(name)
    if sha(files) != manifest["files"]:
        sys.exit("The saved copy is damaged. Nothing was restored.")
    before = "before-restore-" + time.strftime("%Y%m%d-%H%M%S")     # the current code is kept too, so a restore can itself be undone
    write(before)
    for rel in FOLDERS:
        if (ROOT / rel).exists():
            shutil.rmtree(ROOT / rel)
    for rel in FILES:
        if (ROOT / rel).is_file() and rel not in files:
            (ROOT / rel).unlink()
    for k, v in files.items():
        (ROOT / k).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / k).write_bytes(v)
    print(f"Restored '{name}'. Identical to the saved copy: {sha(current()) == manifest['files']}. The code from before is kept as '{before}'. Restart the site.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "save" and len(sys.argv) == 3:
        save(sys.argv[2])
    elif cmd == "restore" and len(sys.argv) == 3:
        restore(sys.argv[2])
    else:
        for f in sorted(STORE.glob("*.zip")):
            with zipfile.ZipFile(f) as z:
                m = json.loads(z.read("MANIFEST.json"))
            print(f"{m['name']:40} saved {m['saved']}  {len(m['files'])} files")

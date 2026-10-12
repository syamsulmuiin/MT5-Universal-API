"""Generate or rotate the MT5 API key without printing the secret.

Usage:
    python generate_api_key.py
    python generate_api_key.py --rotate
"""
import argparse
import os
import secrets
from pathlib import Path

ENV_FILE = Path(__file__).resolve().with_name(".env")
PLACEHOLDER = "replace-with-long-random-secret"


def provision(rotate=False):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    existing = None
    for line in lines:
        if line.strip().startswith("API_KEY="):
            existing = line.split("=", 1)[1].strip().strip('"').strip("'")
    if existing and existing != PLACEHOLDER and not rotate:
        return False

    key = secrets.token_hex(32)
    updated = []
    replaced = False
    for line in lines:
        if line.strip().startswith("API_KEY="):
            if not replaced:
                updated.append("API_KEY=" + key)
                replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append("API_KEY=" + key)
    ENV_FILE.write_text("\n".join(updated) + "\n", encoding="utf-8")
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Provision the MT5 gateway API key")
    parser.add_argument("--rotate", action="store_true", help="Replace an existing key")
    args = parser.parse_args()
    changed = provision(rotate=args.rotate)
    print("API key generated in .env." if changed else "Existing API key retained.")
    print("Keep .env private. Restart the server after rotation.")

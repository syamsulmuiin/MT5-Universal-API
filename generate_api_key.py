"""Provision REST API and MCP bearer secrets without printing them.

Usage:
    python generate_api_key.py
    python generate_api_key.py --rotate
    python generate_api_key.py --rotate-mcp
"""
import argparse
import os
import secrets
from pathlib import Path

ENV_FILE = Path(__file__).resolve().with_name(".env")
PLACEHOLDER = "replace-with-long-random-secret"
MCP_PLACEHOLDER = "replace-with-a-separate-random-token-at-least-32-characters"


def provision(rotate=False, rotate_mcp=False):
    """Create missing credentials and preserve existing custom values."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    values = {}
    for line in lines:
        stripped = line.strip()
        for name in ("API_KEY", "MCP_BEARER_TOKEN"):
            if stripped.startswith(name + "="):
                values[name] = stripped.split("=", 1)[1].strip().strip('"').strip("'")

    updates = {}
    if rotate or not values.get("API_KEY") or values["API_KEY"] == PLACEHOLDER:
        updates["API_KEY"] = secrets.token_hex(32)
    if rotate_mcp or not values.get("MCP_BEARER_TOKEN") or values["MCP_BEARER_TOKEN"] == MCP_PLACEHOLDER:
        updates["MCP_BEARER_TOKEN"] = secrets.token_urlsafe(48)
    if not updates:
        return False

    updated = []
    seen = set()
    for line in lines:
        name = line.split("=", 1)[0].strip() if "=" in line else ""
        if name in updates:
            if name not in seen:
                updated.append(name + "=" + updates[name])
                seen.add(name)
        else:
            updated.append(line)
    for name, value in updates.items():
        if name not in seen:
            updated.append(name + "=" + value)
    ENV_FILE.write_text("\n".join(updated) + "\n", encoding="utf-8")
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Provision REST and MCP credentials")
    parser.add_argument("--rotate", action="store_true", help="Rotate REST API key only")
    parser.add_argument("--rotate-mcp", action="store_true", help="Rotate MCP bearer token only")
    args = parser.parse_args()
    changed = provision(rotate=args.rotate, rotate_mcp=args.rotate_mcp)
    print("Credentials provisioned in .env." if changed else "Existing credentials retained.")
    print("Keep .env private. Restart affected services after rotation.")

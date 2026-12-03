"""
scripts/hash_password.py — One-time admin password hash generator.

Run this script ONCE to generate the bcrypt hash for your admin password:

    python scripts/hash_password.py

Copy the printed hash into your .env file as:

    ADMIN_PASSWORD_HASH="<paste hash here>"

NEVER store your plaintext password in .env, in code, or in chat.
"""

import getpass
import sys
from pathlib import Path

# Allow running from project root without installing the package
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.auth import hash_password  # noqa: E402


def main() -> None:
    print("=" * 60)
    print("CycloneGuard — Admin Password Hash Generator")
    print("=" * 60)
    print("This script generates a bcrypt hash of your chosen password.")
    print("Store the hash in .env as ADMIN_PASSWORD_HASH.")
    print("Your password is NOT stored or transmitted anywhere.")
    print()

    password = getpass.getpass("Enter admin password: ")
    if not password:
        print("Error: password cannot be empty.")
        sys.exit(1)

    confirm = getpass.getpass("Confirm admin password: ")
    if password != confirm:
        print("Error: passwords do not match.")
        sys.exit(1)

    hashed = hash_password(password)

    print()
    print("=" * 60)
    print("Add the following line to your .env file:")
    print()
    print(f'ADMIN_PASSWORD_HASH="{hashed}"')
    print()
    print("=" * 60)
    print("Done. Keep this hash private.")


if __name__ == "__main__":
    main()

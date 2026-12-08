"""Check or rotate intelligence mappings on a disposable SQLite copy."""

import argparse
from contextlib import closing
from pathlib import Path
from sqlite3 import connect

from cryptography.fernet import Fernet, InvalidToken

from backend.app.config import get_settings
from backend.app.services.customer_pii import CustomerPII, PIIUnavailableError


def rotate_copy(path: Path, *, apply: bool = False) -> tuple[int, int]:
    """Validate every mapping. A failure rolls back all writes."""
    if not path.is_file():
        raise ValueError("An existing SQLite copy is required.")
    try:
        current = Fernet(get_settings().sales_pii_key.get_secret_value().encode())
    except ValueError:
        raise ValueError("Set a valid SALES_PII_KEY for the copy.") from None

    mode = "rw" if apply else "ro"
    checked = rotated = 0
    with closing(connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True)) as connection, connection:
        if apply:
            connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT customer_id, pii_mapping FROM copilot_intelligence_heads ORDER BY customer_id"
        ).fetchall()
        for customer_id, ciphertext in rows:
            if not ciphertext:
                raise ValueError("At least one mapping could not be verified. No changes were saved.")
            try:
                pii = CustomerPII(ciphertext, customer_id=customer_id)
                # CustomerPII verifies matching customer scope before any write.
                current.decrypt(ciphertext.encode())
                needs_rotation = False
            except PIIUnavailableError:
                raise ValueError("At least one mapping could not be verified. No changes were saved.") from None
            except InvalidToken:
                needs_rotation = True

            checked += 1
            if needs_rotation:
                rotated += 1
                if apply:
                    connection.execute(
                        "UPDATE copilot_intelligence_heads SET pii_mapping = ?, revision = revision + 1 "
                        "WHERE customer_id = ?",
                        (pii.encrypt(), customer_id),
                    )
    return checked, rotated


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite-copy", type=Path, required=True, help="Disposable backup, never the live database")
    parser.add_argument("--apply", action="store_true", help="Write rotated ciphertext to the copy")
    args = parser.parse_args()
    if get_settings().app_env == "production":
        parser.error("This command is only for a disposable non-production copy.")
    try:
        checked, changed = rotate_copy(args.sqlite_copy, apply=args.apply)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Checked {checked}; {'rotated' if args.apply else 'would rotate'} {changed}.")


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import logging

from bot.services.relationship_service import RelationshipService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import active rows from legacy adoption_relationships into the new relationship graph schema."
    )
    parser.add_argument("legacy_db", help="Path to the legacy SQLite database.")
    parser.add_argument(
        "--target-db",
        default="relationships.sqlite3",
        help="Path to the target relationships SQLite database (default: relationships.sqlite3).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Log verbosity for import diagnostics (default: INFO).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s %(name)s: %(message)s")
    service = RelationshipService(db_path=args.target_db)
    result = service.import_legacy_adoption_relationships(legacy_db_path=args.legacy_db)
    print(
        "Legacy import complete: "
        f"scanned={result.scanned_rows} imported_pairs={result.imported_pairs} skipped={result.skipped_rows}"
    )


if __name__ == "__main__":
    main()

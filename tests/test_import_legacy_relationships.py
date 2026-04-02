import sys
from types import SimpleNamespace

import builtins

from bot.tools import import_legacy_relationships


def test_parse_args_minimal(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prog", "legacy.sqlite3"])
    args = import_legacy_relationships.parse_args()
    assert args.legacy_db == "legacy.sqlite3"
    assert args.target_db == "relationships.sqlite3"
    assert args.log_level == "INFO"


def test_main_calls_service_and_prints(monkeypatch, capsys):
    fake_result = SimpleNamespace(scanned_rows=10, imported_pairs=5, skipped_rows=3)

    class DummyService:
        def __init__(self, db_path):
            self.db_path = db_path

        def import_legacy_adoption_relationships(self, legacy_db_path):
            assert legacy_db_path == "legacy.sqlite3"
            return fake_result

    monkeypatch.setattr(import_legacy_relationships, "RelationshipService", DummyService)
    monkeypatch.setattr(import_legacy_relationships, "parse_args", lambda: SimpleNamespace(legacy_db="legacy.sqlite3", target_db="out.db", log_level="INFO"))

    import_legacy_relationships.main()

    captured = capsys.readouterr()
    assert "scanned=10" in captured.out
    assert "imported_pairs=5" in captured.out
    assert "skipped=3" in captured.out

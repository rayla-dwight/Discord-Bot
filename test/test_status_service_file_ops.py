import json
from types import SimpleNamespace

from bot.services.status_service import StatusService


def test_status_message_id_save_and_load(tmp_path):
    status_file = tmp_path / "status_id.txt"
    svc = StatusService(status_message_id_file=str(status_file), runtime_state_file=str(tmp_path / "state.json"), git_pull_log_file=str(tmp_path / "git.log"))

    assert svc._load_status_message_id() is None

    svc._save_status_message_id(123456789)
    assert status_file.exists()
    assert svc._load_status_message_id() == 123456789


def test_runtime_state_save_load_and_record_error(tmp_path):
    state_file = tmp_path / "state.json"
    svc = StatusService(status_message_id_file=str(tmp_path / "status_id.txt"), runtime_state_file=str(state_file), git_pull_log_file=str(tmp_path / "git.log"))

    svc.record_runtime_error("something-bad")

    assert state_file.exists()
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert data.get("last_error") == "something-bad"
    assert "last_error_at" in data


def test_last_successful_git_pull_parsing(tmp_path):
    git_log = tmp_path / "git.log"
    git_log.write_text("""==== 2026-03-30 12:00:00 ====
Some log
Git pull succeeded
==== 2026-03-29 11:00:00 ====
Git pull failed
""")

    svc = StatusService(status_message_id_file=str(tmp_path / "status_id.txt"), runtime_state_file=str(tmp_path / "state.json"), git_pull_log_file=str(git_log))
    assert svc._last_successful_git_pull() == "2026-03-30 12:00:00"


def test_build_online_status_content_updates_state(tmp_path):
    state_file = tmp_path / "state.json"
    svc = StatusService(status_message_id_file=str(tmp_path / "status_id.txt"), runtime_state_file=str(state_file), git_pull_log_file=str(tmp_path / "git.log"))

    content = svc._build_online_status_content()
    assert "Bot is online" in content

    # runtime state file should now exist and contain current_start_time
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert "current_start_time" in data
    assert "last_online_at" in data


def test_build_online_status_content_replaces_stale_start_time_with_current_boot(tmp_path):
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"current_start_time": "2026-04-01T00:00:00+00:00"}), encoding="utf-8")
    svc = StatusService(
        status_message_id_file=str(tmp_path / "status_id.txt"),
        runtime_state_file=str(state_file),
        git_pull_log_file=str(tmp_path / "git.log"),
    )
    svc._boot_started_at = "2026-04-05T23:59:59+00:00"

    content = svc._build_online_status_content()

    assert "2026-04-05T23:59:59+00:00" in content
    assert "2026-04-01T00:00:00+00:00" not in content
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert data["current_start_time"] == "2026-04-05T23:59:59+00:00"


def test_load_runtime_state_invalid_and_non_dict(tmp_path):
    state_file = tmp_path / "state.json"
    # write invalid json
    state_file.write_text("not-a-json", encoding="utf-8")
    svc = StatusService(status_message_id_file=str(tmp_path / "status_id.txt"), runtime_state_file=str(state_file), git_pull_log_file=str(tmp_path / "git.log"))
    assert svc._load_runtime_state() == {}

    # write valid json but not a dict
    state_file.write_text("[1,2,3]", encoding="utf-8")
    assert svc._load_runtime_state() == {}

from bot.utils.permissions import is_restart_admin


def test_restart_admin_by_user_id() -> None:
    assert is_restart_admin(
        user_id=123,
        role_ids={1, 2},
        allowed_users={123},
        allowed_roles={999},
    )


def test_restart_admin_by_role_id() -> None:
    assert is_restart_admin(
        user_id=555,
        role_ids={10, 20},
        allowed_users=set(),
        allowed_roles={20},
    )


def test_restart_admin_denied() -> None:
    assert not is_restart_admin(
        user_id=555,
        role_ids={10, 20},
        allowed_users={1},
        allowed_roles={2},
    )

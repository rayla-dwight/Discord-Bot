def is_restart_admin(*, user_id: int, role_ids: set[int], allowed_users: set[int], allowed_roles: set[int]) -> bool:
    if user_id in allowed_users:
        return True

    return bool(role_ids & allowed_roles)

def is_restart_admin(*, user_id: int, role_ids: set[int], allowed_users: set[int], allowed_roles: set[int]) -> bool:
    if user_id in allowed_users:
        return True

    return bool(role_ids & allowed_roles)


def has_relationship_action_permission(
    *, role_ids: set[int], required_roles: set[int] | None
) -> bool:
    """Check if user has required roles for a relationship action.
    
    Args:
        role_ids: User's role IDs from Discord
        required_roles: Required role IDs for the action (None = no restriction)
    
    Returns:
        True if user has required permission, False otherwise
    """
    # No restrictions = everyone allowed
    if required_roles is None:
        return True
    
    # Empty required_roles = no one allowed
    if not required_roles:
        return False
    
    # Check if user has any of the required roles
    return bool(role_ids & required_roles)


def check_relationship_create_permission(*, role_ids: set[int], required_roles: set[int] | None) -> bool:
    """Check if user can create relationship requests."""
    return has_relationship_action_permission(role_ids=role_ids, required_roles=required_roles)


def check_relationship_accept_permission(*, role_ids: set[int], required_roles: set[int] | None) -> bool:
    """Check if user can accept relationship requests."""
    return has_relationship_action_permission(role_ids=role_ids, required_roles=required_roles)


def check_relationship_end_permission(*, role_ids: set[int], required_roles: set[int] | None) -> bool:
    """Check if user can end relationships."""
    return has_relationship_action_permission(role_ids=role_ids, required_roles=required_roles)

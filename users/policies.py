def account_capabilities(user):
    is_moderator = user.is_moderator
    return {
        "can_apply_as_artist": user.role == user.Role.CLIENT,
        "can_manage_artist_profile": user.role == user.Role.ARTIST,
        "can_moderate": is_moderator,
        "can_access_admin": bool(user.is_staff),
    }


def is_publicly_visible(user):
    if (
        not user.is_active
        or not user.is_verified
        or user.is_deactivated
        or user.is_suspended
        or user.is_staff
    ):
        return False
    profile = getattr(user, "profile", None)
    return bool(profile and profile.visibility == profile.Visibility.PUBLIC)

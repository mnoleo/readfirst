def load_profile(user):
    if not user.is_authenticated:
        raise PermissionError("login required")
    return user.profile

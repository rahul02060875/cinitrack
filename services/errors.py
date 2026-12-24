class AppError(Exception):
    """A problem that is safe to show to the user as-is."""


class AccessDenied(AppError):
    """The signed-in user is not allowed to do this."""

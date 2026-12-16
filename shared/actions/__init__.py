from functools import wraps

from shared.access.models import Person

KINDS = ("read", "propose", "change")
LEVELS = ("owner", "view")

ACTIONS = []


class NotAllowed(Exception):
    pass


def action(kind, level):
    """Label a plain function as an action; check the person's level when it is called.

    The first argument of an action is always the Person doing it.
    """
    if kind not in KINDS or level not in LEVELS:
        raise ValueError(f"Unknown kind {kind!r} or level {level!r}")

    def decorate(func):
        @wraps(func)
        def wrapped(person, *args, **kwargs):
            if not person.active or (
                level == "owner" and person.level != Person.Level.OWNER
            ):
                raise NotAllowed(f"{func.__name__} needs {level} access")
            return func(person, *args, **kwargs)

        wrapped.kind = kind
        wrapped.level = level
        wrapped.description = (func.__doc__ or "").strip()
        ACTIONS.append(wrapped)
        return wrapped

    return decorate

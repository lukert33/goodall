"""The one rule for telling that a value is meant as a secret reference.

Called by the eval config reader (`core/eval_config.py`), which refuses a
reference written into the shared config, and by `setup/` (the secrets
manager module, the answers file and the secrets checks), which re-export
it under the names they always had. It lives in `core/` because `core/`
imports no other directory (ADR 0033) and the config reader needs it.
Whether a reference is well formed, or its item exists, is `setup/`'s
business (`secrets_manager.py`); this file only recognizes the scheme.
"""

# The scheme that starts each secrets manager's references, in lower case.
# 1Password's op:// is the one kind supported today (ADR 0006).
SECRET_REFERENCE_SCHEMES = ["op://"]


def looks_like_a_secret_reference(value: str) -> bool:
    """True when `value` looks like it is meant as a secret reference for any secrets manager goodall knows.

    Used to catch a reference in the shared env file, where it would be
    handed to a program as plain text instead of being resolved, and in the
    eval config; either would reveal vault and item names in a repository
    that may be published. Deliberately loose: a manager's scheme anywhere
    in the value counts, in any case, well formed or not. This is the one
    definition; add a manager's scheme to SECRET_REFERENCE_SCHEMES.
    """
    lower_case_value = value.lower()
    for scheme in SECRET_REFERENCE_SCHEMES:
        if scheme in lower_case_value:
            return True
    return False

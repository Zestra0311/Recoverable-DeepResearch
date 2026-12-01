"""Only explicit transient failures can opt into retries."""


class TransientToolError(Exception):
    """A temporary failure; retry also requires a retry-safe tool policy."""

"""Explicit model boundary failures; no provider details in public messages."""


class LLMError(Exception):
    """A model request could not complete."""


class LLMProtocolError(LLMError):
    """A response cannot safely participate in the message protocol."""

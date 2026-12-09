from citewise.providers.base import Conversation, Provider
from citewise.providers.fake import FakeProvider

__all__ = ["Conversation", "Provider", "FakeProvider", "get_provider"]


def get_provider(name: str, **kwargs) -> Provider:
    """Build a provider by name. Imports are lazy so unused SDKs need not be installed."""
    if name == "claude":
        from citewise.providers.claude import ClaudeProvider

        return ClaudeProvider(**kwargs)
    if name == "gemini":
        from citewise.providers.gemini import GeminiProvider

        return GeminiProvider(**kwargs)
    raise ValueError(f"unknown provider {name!r} (available: claude, gemini)")

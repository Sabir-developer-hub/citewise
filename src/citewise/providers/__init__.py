from citewise.providers.base import Conversation, Provider
from citewise.providers.fake import FakeProvider

__all__ = ["Conversation", "Provider", "FakeProvider", "PROVIDERS", "get_provider"]

PROVIDERS = ("claude", "gemini", "openai", "ollama")


def get_provider(name: str, **kwargs) -> Provider:
    """Build a provider by name. Imports are lazy so unused SDKs need not be installed."""
    if name == "claude":
        from citewise.providers.claude import ClaudeProvider

        return ClaudeProvider(**kwargs)
    if name == "gemini":
        from citewise.providers.gemini import GeminiProvider

        return GeminiProvider(**kwargs)
    if name in ("openai", "ollama"):
        from citewise.providers.openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(preset=name, **kwargs)
    raise ValueError(f"unknown provider {name!r} (available: {', '.join(PROVIDERS)})")

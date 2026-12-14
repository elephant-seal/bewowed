"""Direct API suite snapshot, verified against provider catalogs 2026-12-14."""

SUITE_MODELS = {
    # https://developers.openai.com/api/docs/models
    "openai": ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"),
    # https://platform.claude.com/docs/en/about-claude/models/overview
    "anthropic": ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"),
    # https://aistudio.google.com/docs/thinking
    "google": ("gemini-4-hydrogen", "gemini-4-neon", "gemini-4-argon", "gemini-4-carbon"),
}

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class PreferencesWrite(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    source: Literal['environment', 'home'] = 'home'
    provider: Literal['openai', 'openrouter'] = 'openai'
    model: str = Field(default='gpt-4o-mini', min_length=1, max_length=160, pattern=r'^[A-Za-z0-9][A-Za-z0-9._:/-]*$')
    api_key: SecretStr | None = Field(default=None, max_length=512)
    remove_key: bool = False


class CompletionInput(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    model: str = 'home-configured'  # Ignored: the authenticated home's configuration wins.
    messages: list[dict] = Field(min_length=1, max_length=500)
    tools: list[dict] = Field(default_factory=list, max_length=64)
    tool_choice: str | dict | None = None
    parallel_tool_calls: bool = False
    max_completion_tokens: int = Field(default=1200, ge=1, le=4000)
    stream: bool = False

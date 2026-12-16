"""Home speech preference validation and delivery from explicit context."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, SecretStr

VOICES = ('Kore', 'Aoede', 'Puck', 'Charon', 'Fenrir')
STYLES = {'natural': 'Natural, conversational and relaxed.',
          'friendly': 'Warm and friendly, without exaggerated enthusiasm.',
          'calm': 'Gentle, calm and reassuring.'}
CONTEXTS = {
    'neutral': 'Use a natural conversational delivery.',
    'greeting': 'Greet warmly and lightly, like a helpful companion.',
    'success': 'Brief, reassuring acknowledgement; do not sound celebratory.',
    'clarification': 'Patient and clear, with a gentle questioning intonation.',
    'confirmation': 'Neutral and clear; make the question easy to understand.',
    'error': 'Calm, serious and empathetic; no cheerful or playful tone.',
    'guidance': 'Explain clearly with measured pacing and short pauses.',
}


class PreferencesWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Literal['local', 'gemini'] = 'local'
    voice: Literal['Kore', 'Aoede', 'Puck', 'Charon', 'Fenrir'] = 'Kore'
    style: Literal['natural', 'friendly', 'calm'] = 'friendly'
    contextual: bool = True
    api_key: SecretStr | None = Field(default=None, max_length=512)
    remove_key: bool = False


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=600)
    context: Literal['neutral', 'greeting', 'success', 'clarification', 'confirmation', 'error', 'guidance'] = 'neutral'


class SynthesisRequest(PreviewRequest):
    text: str = Field(min_length=1, max_length=4000)


def delivery(style, context, contextual=True):
    return ('Speak Vietnamese clearly and naturally. Read only the supplied transcript verbatim; '
            'do not add, omit or paraphrase words. ' + STYLES[style] + ' ' +
            (CONTEXTS[context] if contextual else CONTEXTS['neutral']))

"""Sentence-sized TTS chunks, preserving every word of the approved reply."""
import re


def speech_chunks(text, limit=180):
    result = []
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', text.strip()):
        words, current = sentence.split(), ''
        for word in words:
            if current and len(current) + len(word) + 1 > limit:
                result.append(current); current = ''
            current = f'{current} {word}'.strip()
        if current: result.append(current)
    return result or [text]

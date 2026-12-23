"""Compatibility entry point for direct Gemini text generation."""
from pathlib import Path

from dotenv import load_dotenv

from .research.ai import generate_content as _generate_content


def generate_content(prompt):
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    return _generate_content(prompt)

__all__ = ["generate_content"]

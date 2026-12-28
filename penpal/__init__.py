"""PenPal – turns photos of handwriting into text, entirely on your own computer."""

APP_NAME = "PenPal"
VERSION = "0.1.0"

# Shown in "About". Change in exactly one place.
AUTHOR_NAME = "Maik Nowak"
BUILT_WITH = "Claude (Anthropic)"
LICENSE = "EUPL-1.2"

# Ollama listens only on this machine. PenPal never talks to anything else
# after setup (setup itself downloads Ollama and the model once).
import os as _os

OLLAMA_URL = _os.environ.get("PENPAL_OLLAMA_URL", "http://127.0.0.1:11434")  # override only for testing

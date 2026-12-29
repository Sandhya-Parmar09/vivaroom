"""Everything that talks to Gemini.

Without an API key the app runs in practice mode: search is keyword-only and
the functions in offline.py stand in for the model.
"""
import logging
import time

import httpx
import numpy as np
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from .settings import settings

log = logging.getLogger(__name__)
EMBED_BATCH = 50
BUSY_SECONDS = 300
IMPATIENT = types.HttpOptions(timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1))


class ModelUnavailable(Exception):
    """Gemini failed or refused; the message is safe to show to the user."""


def online() -> bool:
    return bool(settings.gemini_api_key)


_client = None
_busy_until = 0.0  # skip the main model until then


def client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=60_000,
                retry_options=types.HttpRetryOptions(
                    attempts=4, initial_delay=2, max_delay=30,
                    http_status_codes=[429, 500, 502, 503, 504],
                ),
            ),
        )
    return _client


def _explain(error: Exception) -> ModelUnavailable:
    log.warning("Gemini call failed: %s", error)
    code = getattr(error, "code", None)
    if code == 429:
        return ModelUnavailable("The Gemini quota is used up for now. Wait a minute and try again.")
    if code in (400, 401, 403, 404):
        return ModelUnavailable("Gemini rejected the request. Check the API key and model name.")
    return ModelUnavailable("Gemini did not respond. Try again in a moment.")


def _is_busy(error: Exception) -> bool:
    return isinstance(error, httpx.HTTPError) or error.code == 429 or error.code >= 500


def ask_model[T: BaseModel](system: str, prompt: str, shape: type[T], temperature: float = 0.4) -> T:
    global _busy_until
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=shape,
    )
    main, spare = settings.gemini_model, settings.gemini_fallback_model
    if spare and time.monotonic() < _busy_until:
        main = spare
    try:
        try:
            # With a spare model to turn to, waiting on a busy one is wasted time.
            has_spare = spare and spare != main
            first = config.model_copy(update={"http_options": IMPATIENT}) if has_spare else config
            reply = client().models.generate_content(model=main, contents=prompt, config=first)
        except (errors.APIError, httpx.HTTPError) as error:
            if not has_spare or not _is_busy(error):
                raise
            _busy_until = time.monotonic() + BUSY_SECONDS
            log.warning("%s is busy, using %s instead", main, spare)
            reply = client().models.generate_content(model=spare, contents=prompt, config=config)
    except (errors.APIError, httpx.HTTPError) as error:
        raise _explain(error) from error
    if not isinstance(reply.parsed, shape):
        raise ModelUnavailable("Gemini sent back an unreadable answer. Try again.")
    return reply.parsed


def embed(texts: list[str], *, query: bool = False) -> np.ndarray:
    rows: list[list[float]] = []
    config = types.EmbedContentConfig(
        task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
        output_dimensionality=settings.embedding_size,
    )
    try:
        for start in range(0, len(texts), EMBED_BATCH):
            batch = texts[start : start + EMBED_BATCH]
            reply = client().models.embed_content(
                model=settings.embedding_model, contents=batch, config=config
            )
            if len(reply.embeddings) != len(batch):
                raise ModelUnavailable(
                    f"{settings.embedding_model} did not return one vector per passage."
                )
            rows += [e.values for e in reply.embeddings]
    except (errors.APIError, httpx.HTTPError) as error:
        raise _explain(error) from error
    vectors = np.array(rows, dtype=np.float32)
    # Shortened vectors are not unit length, and search relies on that.
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

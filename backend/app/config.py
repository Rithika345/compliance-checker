"""Environment loading and shared constants.

Reads secrets and model names from `.env` (never from a committed file) and
holds the tunable thresholds used by retrieval and verification, each with a
comment on how the number was chosen.
"""

import os

from dotenv import load_dotenv

load_dotenv()

try:
    OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
except KeyError as exc:
    raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env and fill it in.") from exc
LLM_BASE_URL = os.environ.get("LLM_BASE_URL") or None
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4.1")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-ada-002")
EMBED_DIMS = 1536

# Network behavior for the gateway. Rate limits are unknown, so we start
# conservative: one retry on 429/5xx with a fixed backoff, not exponential.
REQUEST_TIMEOUT_SECONDS = 60
RETRY_BACKOFF_SECONDS = 2
MAX_PARALLEL_WORKERS = 4  # drop to 1 and report if 429s appear

# Set from tests/print_scores.py output on the three test inputs. With only
# three samples this is an empirical value, not a precise one. See DECISIONS.md.
# compliant_procedure.md top score   = 0.8901 (must pass)
# violations_procedure.md top score  = 0.8650 (must pass)
# unrelated_document.md top score    = 0.8553 (must fail)
# Threshold sits at the midpoint of the one gap that matters: between the
# lowest score that must pass (0.8650) and the highest that must fail (0.8553).
MATCH_THRESHOLD: float = 0.86

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB upload limit
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024  # read uploads in 1 MB chunks so an oversized file is rejected before it is fully buffered
MIN_EXTRACTED_CHARS = 200  # below this, likely empty or a scanned image

# Chunks are paragraph groups of roughly this many words, sized for retrieval.
CHUNK_TARGET_WORDS = 300

# Hard upper bound on any single chunk, independent of CHUNK_TARGET_WORDS.
# Without this, a document with few paragraph breaks (a wall-of-text PDF)
# can produce one huge chunk that, for token-dense scripts, exceeds the
# embedding model's context window outright -- observed with a diacritic-
# heavy Sanskrit transliteration document (23.7k chars = 16.1k tokens vs.
# ada-002's 8192-token limit, all in one un-split chunk).
CHUNK_HARD_CAP_WORDS = 400

# Requirements per LLM verification call. Small enough that one bad batch
# (validation failure, timeout) only degrades a handful of findings.
VERIFY_BATCH_SIZE = 8

# Retrieval pool sizes.
CANDIDATE_POOL_SIZE = 5  # top N reported in the API response for explainability
GATE2_POOL_SIZE = 3  # top N shown to the LLM for gate 2 candidate selection
TOP_K_CHUNKS_PER_STANDARD = 3  # "sustained overlap," not one lucky sentence
PLAUSIBILITY_EXCERPT_CHARS = 1500  # chars of the document shown to gate 2

# Ingest-time embedding batch size; keeps each embeddings call well under
# gateway request-size limits.
EMBED_BATCH_SIZE = 200

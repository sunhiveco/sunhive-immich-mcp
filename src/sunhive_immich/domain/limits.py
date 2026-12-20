"""Shared resource policy. Enforce it again at each independent trust boundary."""

PREVIEW_BYTES = 1_500_000
CHUNK_BYTES = 192 * 1024
BASE64_CHUNK_CHARS = 4 * ((CHUNK_BYTES + 2) // 3)
MAX_STEPS = 4
MAX_DRAFTS = 32

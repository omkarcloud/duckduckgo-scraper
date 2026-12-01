"""Configuration for the DuckDuckGo Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

DuckDuckGo answers your own connection: no proxy needed. Web results past page 1
also need Node.js installed (it runs DuckDuckGo's small JavaScript check).

    PORT               port the API listens on (default 8000)
    DUCKDUCKGO_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                       (default: none, requests go out from your own connection)
    CACHE              0 fetches anew on every call (default 1: an answer is kept in memory for
                       a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

DUCKDUCKGO_PROXY = os.environ.get("DUCKDUCKGO_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
DUCKDUCKGO_EXIT = DUCKDUCKGO_PROXY      # the exit every session leaves through: your proxy, or direct
DUCKDUCKGO_FALLBACK_EXIT = None
DUCKDUCKGO_TOKEN_TTL_S = 900
MAX_RETRIES = 3
RETRY_BACKOFF = 2

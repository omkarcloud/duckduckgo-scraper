"""Cache TTL per /duckduckgo/* endpoint (cache.py, keyed on the validated
params). A search engine's answer moves with the news cycle, so nothing is
kept for long; the caches mostly absorb repeated calls and page walks.
"""
from datetime import timedelta

# web/search (and the old /duckduckgo/search): organic results are stable
# for hours, but the page also carries a news strip and ads
WEB_CACHE = timedelta(minutes=30)
# news/search: a fresh article shows up within minutes
NEWS_CACHE = timedelta(minutes=10)
# images/search, videos/search: the image and video indexes move slowly
IMAGES_CACHE = timedelta(hours=6)
VIDEOS_CACHE = timedelta(hours=3)
# places/search: ratings and addresses are stable, but each row says
# whether the place is open right now
PLACES_CACHE = timedelta(minutes=30)
# search/suggestions: the suggestion list follows search trends over days
SUGGESTIONS_CACHE = timedelta(hours=12)
# whether a page of images or news has a next page (read before a later
# page is asked: past its last page the site answers unrelated rows)
NEXT_PAGE_CACHE = timedelta(hours=1)

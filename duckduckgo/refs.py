"""What the /duckduckgo/* request params mean upstream: the region codes,
and per tab the token the site's own page sends for a safe-search level, a
time range and each filter value. Every token here was sent to the site
and seen to change the answer (2026-12-01); the site ignores a value it
does not know and answers unfiltered, so the schemas accept only these.
"""
import calendar
import re

SITE = "https://duckduckgo.com"
LINKS_SITE = "https://links.duckduckgo.com"

# The regions of the site's own region menu (its `kl` codes, country-language).
# "wt-wt" (no region) is left out on purpose: the site then answers for the
# country of the address that asks, which here is the server's.
REGIONS = (
    "ar-es", "at-de", "au-en", "be-fr", "be-nl", "bg-bg", "br-pt", "ca-en", "ca-fr", "ch-de", "ch-fr", "cl-es",
    "cn-zh", "co-es", "ct-ca", "cz-cs", "de-de", "dk-da", "ee-et", "es-ca", "es-es", "fi-fi", "fr-fr", "gr-el",
    "hk-tzh", "hr-hr", "hu-hu", "id-en", "ie-en", "il-en", "in-en", "is-is", "it-it", "jp-jp", "kr-kr", "lt-lt",
    "lv-lv", "mx-es", "my-en", "nl-nl", "no-no", "nz-en", "pe-es", "ph-en", "pk-en", "pl-pl", "pt-pt", "ro-ro",
    "ru-ru", "se-sv", "sg-en", "sk-sk", "sl-sl", "th-en", "tr-tr", "tw-tzh", "ua-uk", "uk-en", "us-en", "us-es",
    "vn-en", "xa-ar", "za-en",
)
DEFAULT_REGION = "us-en"

# ---- safe search: the same three levels, a different token per tab ------------------

WEB_SAFE_SEARCH = {"strict": "1", "moderate": "-1", "off": "-2"}        # the page's `kp`
VIDEO_SAFE_SEARCH = {"strict": "1", "moderate": "-1", "off": "-2"}      # v.js `p`
NEWS_SAFE_SEARCH = {"strict": "1", "moderate": "-1", "off": "-2"}       # news.js `p`
# i.js has two levels: the page sends p=1 for strict AND moderate, p=-1 for off
IMAGE_SAFE_SEARCH = {"on": "1", "off": "-1"}

# ---- time ranges ---------------------------------------------------------------------

WEB_TIMES = {"day": "d", "week": "w", "month": "m", "year": "y"}        # the page's `df`
NEWS_TIMES = {"day": "d", "week": "w", "month": "m"}                    # news.js `df` ("y" is not a year: it answered an 805-day-old article)
VIDEO_TIMES = {"day": "d", "week": "w", "month": "m"}                   # v.js f=publishedAfter:<token>
IMAGE_TIMES = {"day": "Day", "week": "Week", "month": "Month", "year": "Year"}      # i.js f=time:<token>

DATE_RANGE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$")

# ---- image filters (i.js f=<name>:<token>,<name>:<token>) -----------------------------

IMAGE_SIZES = {"small": "Small", "medium": "Medium", "large": "Large", "wallpaper": "Wallpaper"}
IMAGE_COLORS = {
    "color": "color", "monochrome": "Monochrome", "red": "Red", "orange": "Orange", "yellow": "Yellow",
    "green": "Green", "blue": "Blue", "purple": "Purple", "pink": "Pink", "brown": "Brown", "black": "Black",
    "gray": "Gray", "teal": "Teal", "white": "White",
}
IMAGE_TYPES = {"photo": "photo", "clipart": "clipart", "gif": "gif", "transparent": "transparent", "line_drawing": "line"}
IMAGE_LAYOUTS = {"square": "Square", "tall": "Tall", "wide": "Wide"}
IMAGE_LICENSES = {
    "any": "Any", "public_domain": "Public", "share": "Share", "share_commercially": "ShareCommercially",
    "modify": "Modify", "modify_commercially": "ModifyCommercially",
}

# ---- video filters (v.js f=videoDuration:<token>) --------------------------------------

VIDEO_DURATIONS = {"short": "short", "medium": "medium", "long": "long"}

# ---- suggestions: the tab the search box is on (/ac/ `vertical`) -----------------------

SUGGESTION_TYPES = {"web": None, "images": "images", "videos": "videos", "maps": "maps"}

# ---- page sizes the site serves (it takes no size param) -------------------------------

WEB_FIRST_PAGE = 10         # the first result page
WEB_NEXT_PAGE = 15          # every "More results" page
IMAGES_PAGE = 100
VIDEOS_PAGE = 60
NEWS_PAGE = 30
PLACES_MAX = 20


def web_offset(page):
    """The site's `s` offset of a 1-based result page: 0, 10, 25, 40, ..."""
    return 0 if page <= 1 else WEB_FIRST_PAGE + WEB_NEXT_PAGE * (page - 2)


def web_time_token(value):
    """`time` -> the page's `df`: a named range, or "YYYY-MM-DD..YYYY-MM-DD"
    as it is. None for None; ValueError (the caller's message) otherwise."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in WEB_TIMES:
        return WEB_TIMES[text]
    match = DATE_RANGE_RE.match(text)
    if not match:
        raise ValueError("time is day, week, month, year, or a range of dates written 2024-01-01..2024-03-31.")
    start, end = match.groups()
    for day in (start, end):
        year, month, date = (int(part) for part in day.split("-"))
        if not (year >= 1990 and 1 <= month <= 12 and 1 <= date <= calendar.monthrange(year, month)[1]):
            raise ValueError(f"time: {day} is not a date.")
    if start > end:
        raise ValueError("time: the range starts after it ends.")
    return f"{start}..{end}"


def web_time_name(token):
    """The public name of a `df` token ("w" -> "week"; a date range stays)."""
    for name, value in WEB_TIMES.items():
        if value == token:
            return name
    return token


def image_filters(size=None, color=None, type=None, layout=None, license=None, time=None):
    """The i.js `f` value of the chosen filters ("size:Large,color:Blue"),
    in the order the page writes them; None when none is set. Each argument
    is the site's token already (the schema maps the public value)."""
    parts = [f"{name}:{token}" for name, token in (("time", time), ("size", size), ("color", color), ("type", type),
                                                   ("layout", layout), ("license", license)) if token]
    return ",".join(parts) or None


def video_filters(duration=None, time=None):
    """The v.js `f` value ("publishedAfter:w,videoDuration:short"); None when none is set."""
    parts = [f"{name}:{token}" for name, token in (("publishedAfter", time), ("videoDuration", duration)) if token]
    return ",".join(parts) or None

"""Offline tests for the DuckDuckGo parsers and value helpers: every parser
against every fixture (a full answer, a sparse one, an empty one, a refusal).

    python -m pytest duckduckgo/test_parsers.py -q
"""
import gzip
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duckduckgo import parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def text(name):
    path = os.path.join(FIXTURES, name)
    opener = gzip.open if name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return handle.read()


def load(name):
    return json.loads(text(name))


def every_value(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from every_value(value)
    elif isinstance(node, list):
        for value in node:
            yield from every_value(value)
    else:
        yield node


def assert_clean(answer):
    """No empty text, no HTML tag or entity left in any value."""
    for value in every_value(answer):
        if isinstance(value, str):
            assert value != "" and value == value.strip()
            if not value.startswith("http"):
                assert not re.search(r"</?(b|a|span|div|br)\b[^>]*>|&(amp|quot|#x?\d+);", value), value


# ---- the result page -------------------------------------------------------------------

def test_page_token_and_results_link():
    html = text("page_web_tesla.html")
    assert parsers.page_token(html) == "4-153313027773133985433600337549712918488"
    link = parsers.page_results_link(html)
    assert link.startswith("https://links.duckduckgo.com/d.js?q=tesla&") and "&amp;" not in link
    assert "vqd=4-153313027773133985433600337549712918488" in link and "&dp=" in link and "&s=0&" in link


def test_a_page_without_them():
    assert parsers.page_token("<html></html>") is None and parsers.page_token(None) is None
    assert parsers.page_results_link("<html></html>") is None


# ---- the result script -----------------------------------------------------------------

def test_script_calls_reads_json_arguments():
    calls = parsers.script_calls("DDG.a.b('x', [{\"k\": 1}]);DDG.c = {\"n\": 2};DDG.d(notjson);DDG.a.b('y', []);")
    assert calls == {"DDG.a.b": [["x", [{"k": 1}]], ["y", []]], "DDG.c": [{"n": 2}]}
    assert parsers.script_calls(None) == {} and parsers.script_calls("let jsa = 1;") == {}


def test_web_first_page():
    answer = parsers.parse_web(text("web_tesla.d.js"), 1)
    assert [key for key in answer] == ["results", "ads", "product_ads", "knowledge_panel", "ai_answer", "news",
                                       "videos", "images", "related_searches", "pagination"]
    results = answer["results"]
    assert len(results) == 10 and [row["rank"] for row in results] == list(range(1, 11))
    first = results[0]
    assert first["title"] == "Electric Cars, Solar & Clean Energy | Tesla" and first["link"] == "https://www.tesla.com/"
    assert first["domain"] == "www.tesla.com" and first["site_name"] == "Tesla"
    assert first["description"].startswith("Tesla is building a world of amazing abundance")
    assert first["sitelinks"][0] == {"title": "Design Your Model Y", "link": "https://www.tesla.com/modely/design",
                                     "description": "Design and order your Tesla Model Y, the car of the future."}
    assert first["rich_snippet"][0]["title"] == "Trending on Tesla"
    assert first["rich_snippet"][0]["items"][0]["link"] == "https://www.tesla.com/modely"
    wikipedia = next(row for row in results if row["domain"] == "en.wikipedia.org")
    assert wikipedia["rich_snippet"][0]["text"].startswith("Tesla, Inc.") and wikipedia["rich_snippet"][0]["image"]
    assert answer["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": None, "total_count": None,
                                    "has_next": True}
    assert answer["related_searches"][0] == {"query": "tesla login"} and len(answer["related_searches"]) == 10
    assert_clean(answer)


def test_web_ads():
    ads = parsers.parse_web(text("web_tesla.d.js"))["ads"]
    assert len(ads) == 2
    ad = ads[0]
    assert ad["rank"] == 1 and ad["title"] == "2026 Ford Electric Vehicles - Skip the Pumps in a Ford EV"
    assert ad["domain"] == "ford.ca" and ad["advertiser"] == "Ford" and ad["position"] == "mainline"
    assert ad["link"].startswith("https://duckduckgo.com/y.js?ad_domain=ford.ca") and ad["logo"].startswith("https://")
    assert "<b>" not in (ad["displayed_link"] or "")


def test_web_ad_extensions_and_product_ads():
    answer = parsers.parse_web(text("web_nike_running_shoes.d.js.gz"))
    ads = answer["ads"]
    assert len(ads) == 3 and ads[0]["advertiser"] == "Nike" and ads[0]["domain"] == "nike.com"
    assert ads[0]["sitelinks"][0]["title"] == "Nike Men's Shoes"
    assert ads[0]["displayed_link"] == "www.nike.com/shop/running-shoes"
    with_callouts = next(ad for ad in ads if ad["callouts"])
    assert all(callout and "·" not in callout for callout in with_callouts["callouts"]) and with_callouts["highlight"]
    promoted = next(ad for ad in ads if ad["promotion"])
    assert promoted["promotion"]["text"] == "20% off In Stores & Online" and promoted["promotion"]["code"] == "Code SHOP20"
    products = answer["product_ads"]
    assert len(products) == 36
    assert products[0]["title"].startswith("Nike Vomero 18") and products[0]["seller"] == "Nike.com"
    assert products[0]["price"] == 155 and products[0]["currency"] == "USD"
    assert products[0]["rating"] == 5 and products[0]["review_count"] == 551
    assert answer["knowledge_panel"] is None and len(answer["news"]) == 4
    cut = next(product for product in products if product["low_price"])
    assert cut["low_price"] < cut["price"] and sum(product["has_free_shipping"] for product in products) == 8
    assert any(product["promotion"] and product["promotion"]["code"] for product in products)
    pictures = [item for row in answer["results"] for section in row["rich_snippet"] for item in section["items"]]
    assert pictures and pictures[0] == {"title": None, "link": None, "image": pictures[0]["image"]}
    assert pictures[0]["image"].startswith("https://static.nike.com/")
    assert_clean(answer)


def test_ad_price_extension():
    row = {"t": "Coffee", "c": "https://duckduckgo.com/y.js?ad_domain=example.com&x=1", "adext": {"price": {"price_items": [
        {"description": "Medium Roast", "price": "$24.95", "text": "Whole Beans", "url": "https://duckduckgo.com/y.js?p=1"}]}}}
    ad = parsers.parse_ad(row, 3)
    assert ad["rank"] == 3 and ad["domain"] == "example.com"
    assert ad["prices"] == [{"title": "Whole Beans", "description": "Medium Roast", "price": 24.95, "currency": "USD",
                             "link": "https://duckduckgo.com/y.js?p=1"}]
    assert ad["promotion"] is None and ad["sitelinks"] == [] and ad["callouts"] == []


def test_web_knowledge_panel():
    panel = parsers.parse_web(text("web_tesla.d.js"))["knowledge_panel"]
    assert panel["title"] == "Tesla, Inc." and panel["type"] == "company"
    assert panel["subtitle"] == "American automotive and clean energy company"
    assert panel["description"].startswith("Tesla, Inc. is an American multinational")
    assert panel["source"] == "Wikipedia" and panel["source_link"].startswith("https://en.wikipedia.org/wiki/Tesla")
    assert panel["image"] == "https://duckduckgo.com/i/725076302fa2b59b.png"
    assert panel["wikidata_id"] == "Q478214" and panel["aliases"] == ["Tesla"]
    assert {"name": "Type", "value": "Public"} in panel["attributes"]
    profiles = {profile["name"]: profile for profile in panel["profiles"]}
    assert profiles["twitter"] == {"name": "twitter", "id": "Tesla", "link": "https://twitter.com/Tesla"}
    assert profiles["youtube"]["link"] == "https://www.youtube.com/channel/UC5WjFrtBdufl6CZojX3D8dQ"
    assert panel["related_topics"] and panel["related_topics"][0]["link"].startswith("https://duckduckgo.com/")


def test_knowledge_panel_with_official_website_and_without_data():
    panel = parsers.parse_knowledge_panel({"Heading": "Microsoft", "OfficialWebsite": "https://www.microsoft.com/",
                                           "Infobox": "", "RelatedTopics": [{"Name": "Companies", "Topics": [
                                               {"FirstURL": "https://duckduckgo.com/x", "Text": "X - a company"}]}]})
    assert panel["official_website"] == "https://www.microsoft.com/" and panel["attributes"] == []
    assert panel["related_topics"] == [{"text": "X - a company", "link": "https://duckduckgo.com/x",
                                        "category": "Companies", "icon": None}]
    assert parsers.parse_knowledge_panel({}) is None and parsers.parse_knowledge_panel(None) is None


def test_web_ai_answer_and_news_strip():
    answer = parsers.parse_web(text("web_tesla.d.js"))
    ai = answer["ai_answer"]
    assert ai["text"].startswith("Tesla, Inc. is an American multinational") and "**" not in ai["text"]
    assert ai["details_markdown"].startswith("## Overview of Tesla, Inc.") and ai["language"] == "en"
    assert ai["sources"] == [{"title": "Tesla, Inc.", "site": "Wikipedia", "link": "https://en.wikipedia.org/wiki/Tesla,_Inc."}]
    assert len(ai["follow_up_questions"]) == 3 and ai["generated_at"] == "2026-11-05T05:57:41Z"
    news = answer["news"]
    assert len(news) == 5 and news[0]["source"] == "Fortune" and news[0]["published_at"] == "2026-11-30T18:58:44Z"
    assert parsers.parse_ai_answer({"instantAnswers": [{"data": {"url": "x"}}]}) is None
    assert parsers.parse_ai_answer(None) is None


def test_web_later_page():
    answer = parsers.parse_web(text("web_coffee_page_2.d.js"), 2)
    assert len(answer["results"]) == 15 and answer["results"][0]["rank"] == 11 and answer["results"][-1]["rank"] == 25
    assert answer["pagination"]["items_per_page"] == 15 and answer["pagination"]["has_next"] is True
    assert answer["knowledge_panel"] is None
    dated = [row["date"] for row in answer["results"] if row["date"]]
    assert dated and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) for day in dated)
    assert_clean(answer)


def test_web_video_results():
    answer = parsers.parse_web(text("web_python_tutorial_page_8.d.js"), 8)
    assert answer["results"][0]["rank"] == 101
    video = next(row for row in answer["results"] if row["video"])
    assert video["link"] == "https://www.youtube.com/watch?v=XKHEtdqhLK8"
    assert video["video"] == {"duration": "12:00:00", "views": 22278155,
                              "thumbnail": "https://www.bing.com/th/id/OVP.Rs973Z71tj5mHR4vsOjWdQHgFo?w=480&h=270&c=4&rs=1&pid=6.1"}
    assert {"name": "Author", "value": "Bro Code"} in video["facts"]


@pytest.mark.parametrize("name", ["web_no_result.d.js", "web_past_end.d.js"])
def test_web_without_results(name):
    answer = parsers.parse_web(text(name), 1)
    assert answer["results"] == [] and answer["ads"] == [] and answer["pagination"]["has_next"] is False
    assert not parsers.is_block_page(text(name)) and not parsers.is_thin_answer(text(name))


def test_block_page_and_thin_answer_are_told_apart():
    assert parsers.is_block_page(text("web_block_page.d.js")) and not parsers.is_block_page(text("web_tesla.d.js"))
    assert parsers.is_thin_answer(text("web_thin_answer.d.js"))
    for real in ("web_tesla.d.js", "web_coffee_page_2.d.js", "web_python_tutorial_page_8.d.js"):
        assert not parsers.is_thin_answer(text(real))
    assert not parsers.is_block_page(None) and not parsers.is_thin_answer("")


def test_web_deep_page_has_no_site_names():
    answer = parsers.parse_web(text("web_python_tutorial_page_14.d.js"), 14)
    assert len(answer["results"]) == 15 and answer["results"][0]["rank"] == 191 and answer["pagination"]["has_next"] is True
    assert all(row["site_name"] is None and row["link"] and row["title"] for row in answer["results"])
    assert parsers.is_thin_answer(text("web_python_tutorial_page_14.d.js"))       # the form alone says nothing on a deep page


def test_result_rating():
    row = parsers.parse_result({"t": "A <b>book</b> &amp; more", "u": "https://example.com/a", "i": "example.com",
                                "ar": [{"aggregateRating": {"bestRating": 5, "ratingValue": 3.8, "reviewCount": 44}}]}, 7)
    assert row["title"] == "A book & more" and row["rating"] == {"value": 3.8, "best": 5, "review_count": 44}
    assert row["site_name"] is None and row["sitelinks"] == [] and row["video"] is None and row["date"] is None


# ---- images ----------------------------------------------------------------------------

def test_images():
    answer = parsers.parse_images(load("images_mountain_lake_day.json"), 1)
    assert len(answer["images"]) == 9 and answer["pagination"]["has_next"] is True      # the site names a next page
    image = answer["images"][0]
    assert list(image) == ["title", "image", "thumbnail", "link", "width", "height", "format", "discovered_at"]
    assert image["image"].startswith("http") and image["thumbnail"].startswith("https://tse")
    assert isinstance(image["width"], int) and isinstance(image["height"], int)
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", row["discovered_at"]) for row in answer["images"]
               if row["discovered_at"])
    assert_clean(answer)


def test_images_with_a_next_page_and_related_searches():
    answer = parsers.parse_images(load("images_mountain_lake_week.json"), 2)
    assert len(answer["images"]) == 30
    assert answer["pagination"] == {"page": 2, "items_per_page": 100, "total_pages": None, "total_count": None,
                                    "has_next": bool(load("images_mountain_lake_week.json").get("next"))}
    for related in answer["related_searches"]:
        assert related["query"] and set(related) == {"query", "label", "thumbnail"}


def test_images_no_result():
    answer = parsers.parse_images(load("images_no_result.json"), 1)
    assert answer["images"] == [] and answer["pagination"]["has_next"] is False
    assert parsers.parse_images(None)["images"] == []


# ---- videos ----------------------------------------------------------------------------

def test_videos():
    answer = parsers.parse_videos(load("videos_guitar_lesson_day.json"), 1)
    assert len(answer["videos"]) == 7 and answer["pagination"]["has_next"] is False
    video = answer["videos"][0]
    assert list(video) == ["title", "link", "description", "duration", "duration_seconds", "publisher", "uploader",
                           "published_at", "views", "embed_link", "thumbnails"]
    assert video["link"].startswith("https://") and video["publisher"] == "YouTube"
    assert video["published_at"].startswith("2026-11-30T") and video["published_at"].endswith("Z")
    assert video["duration_seconds"] == parsers.duration_seconds(video["duration"])
    assert set(video["thumbnails"]) == {"small", "medium", "large", "motion", "width", "height"}
    assert_clean(answer)


def test_videos_with_a_next_page_and_no_result():
    answer = parsers.parse_videos(load("videos_guitar_lesson_week.json"), 1)
    assert len(answer["videos"]) == 60 and answer["pagination"]["has_next"] is True
    assert answer["pagination"]["items_per_page"] == 60
    empty = parsers.parse_videos(load("videos_no_result.json"), 1)
    assert empty["videos"] == [] and empty["pagination"]["has_next"] is False


@pytest.mark.parametrize("value, seconds", [("27:47", 1667), ("12:00:00", 43200), ("0:07", 7), ("", None), (None, None),
                                            ("abc", None), ("5", None)])
def test_duration_seconds(value, seconds):
    assert parsers.duration_seconds(value) == seconds


# ---- news ------------------------------------------------------------------------------

def test_news():
    answer = parsers.parse_news(load("news_voyager_day.json"), 1)
    assert len(answer["articles"]) == 5
    article = answer["articles"][0]
    assert list(article) == ["title", "link", "source", "excerpt", "published_at", "published_ago", "image", "preview_video"]
    assert article["link"].startswith("https://") and article["source"]
    assert re.fullmatch(r"2026-1[12]-\d{2}T\d{2}:\d{2}:\d{2}Z", article["published_at"])
    assert_clean(answer)


def test_news_with_a_next_page_and_no_result():
    answer = parsers.parse_news(load("news_voyager_week.json"), 1)
    assert len(answer["articles"]) == 30 and answer["pagination"]["has_next"] is True
    assert answer["pagination"]["items_per_page"] == 30
    assert parsers.parse_news(load("news_no_result.json"), 1)["articles"] == []


# ---- places ----------------------------------------------------------------------------

def test_places_yelp_rows():
    answer = parsers.parse_places(load("places_pizza_new_york.json"))
    assert answer["what"] == "pizza" and answer["where"] == "New York" and answer["more_source"] == "Yelp"
    assert answer["more_link"].startswith("http://www.yelp.com/search")
    assert len(answer["places"]) == 20
    place = answer["places"][0]
    assert place["id"] == "julianas-brooklyn-3" and place["name"] == "Juliana's" and place["source"] == "Yelp"
    assert place["category"] == "Pizza" and place["rating"] == 4.5 and place["review_count"] == 3004
    assert place["price_level"] == 2 and place["is_closed"] is False
    assert place["address"] == "19 Old Fulton St, Brooklyn, NY 11201" and place["city"] == "Brooklyn"
    assert place["coordinates"] == {"latitude": 40.702736, "longitude": -73.993462}
    assert place["phone"] == "+17185966700" and place["website"] == "https://www.julianaspizza.com"
    assert place["distance_meters"] is None            # measured from the requester unless the caller gave a point
    assert place["hours"]["is_open_now"] is False and place["hours"]["week"][0] == {
        "day": "monday", "hours": "11:30-15:15, 16:00-21:00"}
    assert place["amenities"] == ["outdoor_seating", "restaurant_takeout", "wheelchair_accessible"]
    assert place["social"] == {"facebook": None, "instagram": None, "twitter": None}
    review = place["reviews"][0]
    assert review["id"] == "7WpptIpVNE-vfOiiN8yYag" and review["rating"] == 5 and review["author"]["name"] == "Felix B."
    assert review["published_at"] == "2026-10-27T09:48:46Z"        # time_created 1793094526
    assert len(place["photos"]) == 4 and place["menu_link"].startswith("https://www.yelp.com/menu/")
    assert place["yelp_id"] == "ysqgdbSrezXgVwER2kQWKA"
    assert place["full_address"] == "19 Old Fulton Street, Brooklyn, NY 11201, United States"
    assert {"name": "Yelp", "place_id": "julianas-brooklyn-3"} in place["providers"]
    keys = list(place)
    assert keys.index("website") + 1 == keys.index("social")        # the contact block ends with social
    assert_clean(answer)


def test_places_apple_rows_are_sparse():
    answer = parsers.parse_places(load("places_dentist_london.json"), with_distance=True)
    assert answer["where"] is None and len(answer["places"]) == 20
    place = answer["places"][0]
    assert place["name"] == "The Dentist Gallery" and place["source"] == "Apple Maps" and place["country_code"] == "GB"
    assert place["rating"] is None and place["review_count"] is None and place["reviews"] == [] and place["photos"] == []
    assert place["city"] is None and place["neighborhood"] == "City of Westminster"
    assert place["website"] == "http://thedentistgallery.com/" and place["distance_meters"] == 1172
    assert place["providers"] == [{"name": "Apple Maps", "place_id": "2546270290331928928"},
                                  {"name": "Dataplor", "place_id": "fa514518-dd76-468c-a4fd-283dd1af1762"}]
    assert sorted({row["listed_by"] for row in answer["places"] if row["listed_by"]}) == ["Yell", "Yelp"]
    assert place["hours"]["week"][0] == {"day": "monday", "hours": "09:00-19:00"} and len(place["hours"]["week"]) == 5
    assert place["is_closed"] is None and place["amenities"] == [] and place["price_level"] is None


def test_places_tripadvisor_rows():
    answer = parsers.parse_places(load("places_hotels_paris.json"))
    place = answer["places"][0]
    assert place["source"] == "Tripadvisor" and place["hotel_id"] == "23920527" and place["id"] == "23920527"
    assert place["categories"] == ["Hotel"] and place["hours"] is None and place["rating"] == 4.8
    assert place["reviews"][0]["id"] == "1051609795" and place["is_closed"] is False
    assert "parking" in place["amenities"]


def test_one_place_and_none():
    one = parsers.parse_places(load("places_eiffel_tower.json"))
    assert [place["name"] for place in one["places"]] == ["Eiffel Tower"] and one["places"][0]["country_code"] == "FR"
    none = parsers.parse_places(load("places_no_result.json"))
    assert none["places"] == [] and none["where"] == "zzqqxxjjkkww"
    assert parsers.parse_places(None)["places"] == []


def test_a_query_without_a_place():
    payload = load("places_no_place_in_query.json")
    assert parsers.parse_places(payload)["where"] is None and parsers.parse_places(payload)["what"] == "starbucks"
    latitude, longitude = parsers.requester_location(payload)
    assert isinstance(latitude, float) and isinstance(longitude, float)
    assert parsers.requester_location(None) == (None, None)


# ---- suggestions -----------------------------------------------------------------------

def test_suggestions():
    assert parsers.parse_suggestions(load("suggestions_coffee_ma.json"))[:2] == ["coffee machine", "coffee manga"]
    assert len(parsers.parse_suggestions(load("suggestions_coffee_ma.json"))) == 8
    assert parsers.parse_suggestions(load("suggestions_no_result.json")) == []
    assert parsers.parse_suggestions([{"phrase": " a "}, {"phrase": "a"}, {"x": 1}, "junk"]) == ["a"]
    assert parsers.parse_suggestions(None) == []


# ---- refusals --------------------------------------------------------------------------

def test_refusal_fixtures_are_what_fetch_expects():
    assert load("refused_botnet_challenge.json")["response_type"] == "botnet_challenge"
    assert "ops@duckduckgo.com" in text("refused_wrong_token.txt")


# ---- refs ------------------------------------------------------------------------------

@pytest.mark.parametrize("page, offset", [(1, 0), (2, 10), (3, 25), (4, 40), (100, 1480)])
def test_web_offset(page, offset):
    assert refs.web_offset(page) == offset


@pytest.mark.parametrize("value, token", [(None, None), ("day", "d"), ("WEEK", "w"), ("month", "m"), ("year", "y"),
                                          ("2024-01-01..2024-03-31", "2024-01-01..2024-03-31"),
                                          ("2024-02-29..2024-02-29", "2024-02-29..2024-02-29")])
def test_web_time_token(value, token):
    assert refs.web_time_token(value) == token


@pytest.mark.parametrize("value", ["decade", "2024-01-01", "2024-03-31..2024-01-01", "2024-13-01..2024-12-31", "z",
                                   "2024-02-30..2024-03-05", "2023-02-29..2023-03-05", "2024-04-01..2024-04-31"])
def test_web_time_token_rejects(value):
    with pytest.raises(ValueError):
        refs.web_time_token(value)


def test_filter_values():
    assert refs.image_filters() is None and refs.video_filters() is None
    assert refs.image_filters(size="Large", color="Blue", layout="Tall") == "size:Large,color:Blue,layout:Tall"
    assert refs.image_filters(time="Week", license="Share", type="photo") == "time:Week,type:photo,license:Share"
    assert refs.video_filters(duration="short", time="m") == "publishedAfter:m,videoDuration:short"
    assert refs.web_time_name("w") == "week" and refs.web_time_name("2024-01-01..2024-03-31") == "2024-01-01..2024-03-31"
    assert "wt-wt" not in refs.REGIONS and refs.DEFAULT_REGION in refs.REGIONS and len(set(refs.REGIONS)) == len(refs.REGIONS)

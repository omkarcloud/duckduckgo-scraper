"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from duckduckgo import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # The full results page: results with sitelinks, ads, product ads, the knowledge panel and the AI answer
    save("search.json", run(schemas.WebSearchSchema, api.web_search, query='macbook air'))

    # What DuckDuckGo's search box suggests for the text typed so far (up to 8)
    save("search_suggestions.json", run(schemas.SuggestionsSchema, api.search_suggestions, query='raspberry pi'))

    # One page of images (about 100): full-size link, thumbnail, width, height, format and source page
    save("images_search.json", run(schemas.ImagesSearchSchema, api.images_search, query='golden gate bridge'))

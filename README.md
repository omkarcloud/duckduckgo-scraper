# 🚀 DuckDuckGo Scraper

DuckDuckGo Scraper is a **free and open-source** scraper that gets you **unlimited** detailed DuckDuckGo data for free.

## ✨ What Can I Get?

- 🔎 **Up to 1,495 web results per search** — title, link, description, site name, date, sitelinks and rich snippets, plus the ads, product ads, knowledge panel and AI answer DuckDuckGo shows beside them
- 🖼️ **500+ images per search** — full-size link, thumbnail, width, height, format and source page, with size, color, type, layout, license and date filters
- 🎬 **200+ videos & 100+ news articles per search** — duration, views, publisher and publish date for videos; source, excerpt and publish time for news
- 📍 **20 local businesses per search** — name, address, phone, website, rating, reviews, opening hours and coordinates, plus search suggestions as you type

## 🔎 Example: A Full DuckDuckGo Search

```json
{
  "query": "macbook air",
  "results": [
    {
      "rank": 1,
      "title": "MacBook Air 13-inch and MacBook Air 15-inch - Apple",
      "link": "https://www.apple.com/macbook-air/",
      "site_name": "Apple",
      "description": "MacBook Air laptop with the superfast M5 chip. Lightweight, with all-day battery life. Built for AI and Apple Intelligence.",
      "sitelinks": [
        { "title": "Tech Specs", "link": "https://www.apple.com/macbook-air/specs/" },
        { "title": "Compare", "link": "https://www.apple.com/macbook-air/compare/" }
      ]
    }
  ],
  "ads": [
    { "rank": 1, "title": "MacBook Air - Apple Official Site - 13\" and 15\" models", "domain": "apple.com", "advertiser": "Apple" }
  ],
  "product_ads": [
    { "title": "13-Inch Macbook Air - Midnight - Apple", "seller": "Apple Store", "price": 1299, "currency": "USD" }
  ],
  "knowledge_panel": { "title": "MacBook Air", "type": "computing device", "source": "Wikipedia", "official_website": "https://www.apple.com/macbook-air/" },
  "ai_answer": {
    "text": "MacBook Air is Apple’s thin, lightweight laptop line, designed for everyday work, school, and travel.…",
    "sources": [{ "site": "AppleInsider", "link": "https://appleinsider.com/inside/macbook-air" }]
  },
  "related_searches": [{ "query": "macbook air m5" }, { "query": "macbook air price" }]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free DuckDuckGo Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/duckduckgo-scraper
cd duckduckgo-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No browser and no proxy needed: your own connection is all it takes. Web results past page 1 also need [Node.js](https://nodejs.org) installed, to run DuckDuckGo's small JavaScript check.

Running thousands of searches from one IP? DuckDuckGo can block that IP for a while. Set `DUCKDUCKGO_PROXY=http://user:pass@host:port` and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/search?query=macbook%20air"
```

```json
{
  "query": "macbook air",
  "region": "us-en",
  "results": [
    {
      "rank": 1,
      "title": "MacBook Air 13-inch and MacBook Air 15-inch - Apple",
      "link": "https://www.apple.com/macbook-air/",
      "domain": "www.apple.com",
      "site_name": "Apple",
      "description": "MacBook Air laptop with the superfast M5 chip. Lightweight, with all-day battery life. Built for AI and Apple Intelligence.",
      "sitelinks": [
        { "title": "Buy Macbook Air", "link": "https://www.apple.com/shop/buy-mac/macbook-air" }
      ]
    }
  ],
  "ads": [
    { "rank": 1, "title": "Macbook Air at Walmart® - Save on Apple Macbook Air", "domain": "walmart.com", "advertiser": "Walmart" }
  ],
  "knowledge_panel": { "title": "MacBook Air", "type": "computing device", "official_website": "https://www.apple.com/macbook-air/" }
}
```

All 6 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

6 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Web Search | `/search` | Results with sitelinks, ads, product ads, knowledge panel and AI answer |
| Search Suggestions | `/search/suggestions` | Up to 8 suggestions from DuckDuckGo's search box as you type |
| Image Search | `/images/search` | 100 images a page with size, color, type, layout and license filters |
| Video Search | `/videos/search` | 60 videos a page with duration, views, publisher and date |
| News Search | `/news/search` | 30 articles a page with source, excerpt and publish time |
| Places Search | `/places/search` | Up to 20 businesses with phone, website, rating, reviews and hours |

Every search takes a `region` (63 DuckDuckGo regions) and a `safe_search` level. Reading each place's own website for emails and socials (`website_contacts_crawl_mode`) runs on the hosted API only.

## 🔍 Exploring Parameters

The same API is published on RapidAPI, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Subscribe to the free plan](https://rapidapi.com/OmkarCloud/api/duckduckgo-scraper/pricing) — 1,000 calls/month, no credit card.
2. [Try the endpoints in the playground](https://rapidapi.com/OmkarCloud/api/duckduckgo-scraper/playground) — every param is pre-filled, so you see real data in one click.
3. Copy the generated code and replace `https://duckduckgo-scraper.p.rapidapi.com` with `http://localhost:8000`. It will now run against your local API.

```python
import requests

# generated by the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/places/search",
    params={"query": "coffee shops in san francisco"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about DuckDuckGo Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/duckduckgo-scraper-github-whatsapp)

[![Ask Us by Email about DuckDuckGo Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20DuckDuckGo%20Scraper%20API&body=I%20need%20help%20using%20the%20DuckDuckGo%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/duckduckgo-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/duckduckgo-scraper)

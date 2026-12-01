FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

# Node.js runs the small JavaScript check DuckDuckGo puts in front of web results
# past page 1 (duckduckgo/challenge.py).
RUN apt-get update && apt-get install -y --no-install-recommends nodejs && rm -rf /var/lib/apt/lists/*

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# No browser needed: the scraper reads DuckDuckGo over plain HTTP, from your own connection.
CMD ["python", "run.py"]

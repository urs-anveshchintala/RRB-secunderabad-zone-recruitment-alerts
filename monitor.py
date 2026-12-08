import os, re, json, time, hashlib, logging
from urllib.parse import urljoin, urlparse
from datetime import datetime

import requests
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()

if not BOT_TOKEN or not CHAT_ID:
    raise RuntimeError("Missing BOT_TOKEN or CHAT_ID GitHub Secret")
STATE_FILE = "seen_items.json"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (compatible; RRBNoticeMonitor/1.0)"})

START_URLS = [
    "https://rrbsecunderabad.gov.in/",
    "https://rrb.indianrailways.gov.in/",
]
KEYWORDS = [
    "notification", "corrigendum", "addendum", "result", "merit",
    "selection", "panel", "document verification", "dv", "medical",
    "cut off", "cutoff", "score card", "scorecard", "shortlisted",
    "provisional", "final empanelment", "recruitment", "cen",
    "junior engineer", "ntpc", "alp", "technician", "level 1",
    "group d", "paramedical", "ministerial", "isolated"
]

def telegram(message):
    r = S.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": True},
        timeout=25
    )
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram send failed"))

def official(url):
    host = (urlparse(url).hostname or "").lower()
    return host == "rrbsecunderabad.gov.in" or host == "rrb.indianrailways.gov.in" or host.endswith(".rrb.indianrailways.gov.in")

def relevant(text, url):
    value = (text + " " + url).lower()
    return any(k in value for k in KEYWORDS)

def read_seen():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()

def write_seen(items):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(items), f, indent=2)

def main():
    seen = read_seen()
    first_run = "__BASELINE_INITIALIZED__" not in seen
    queue = list(START_URLS)
    visited, found = set(), {}

    while queue and len(visited) < 40:
        page = queue.pop(0)
        if page in visited or not official(page):
            continue
        visited.add(page)
        try:
            res = S.get(page, timeout=25)
            res.raise_for_status()
            if "html" not in res.headers.get("Content-Type", "").lower() and not res.text.lstrip().startswith("<"):
                continue
            final_url = res.url
            soup = BeautifulSoup(res.text, "html.parser")
            for a in soup.find_all("a", href=True):
                title = " ".join(a.get_text(" ", strip=True).split())
                link = urljoin(final_url, a["href"].strip())
                if not official(link) or link.startswith(("mailto:", "javascript:", "tel:")):
                    continue
                if not title:
                    title = urlparse(link).path.rsplit("/", 1)[-1] or link
                if relevant(title, link):
                    key = hashlib.sha256((link + "|" + title).encode()).hexdigest()
                    found[key] = (title[:300], link)
                    if link not in visited and link not in queue and len(queue) < 40:
                        queue.append(link)
        except Exception as e:
            logging.warning("Failed %s: %s", page, e)

    if first_run:
        seen.update(found.keys())
        seen.add("__BASELINE_INITIALIZED__")
        write_seen(seen)
        telegram(
            "✅ RRB Secunderabad monitor connected.\n"
            "Initial baseline saved; older matching links will not be sent as alerts. "
            "Newly detected matching links will be sent in future scheduled checks."
        )
        logging.info("Baseline stored: %d links", len(found))
        return

    new_count = 0
    for key, (title, link) in found.items():
        if key in seen:
            continue
        telegram(
            "🚨 RRB RECRUITMENT UPDATE\n\n"
            f"{title}\n\nOfficial link:\n{link}\n\n"
            f"Detected: {datetime.now().astimezone().strftime('%d-%m-%Y %I:%M %p')}"
        )
        seen.add(key)
        new_count += 1

    write_seen(seen)
    logging.info("Checked %d pages; %d new links", len(visited), new_count)

if __name__ == "__main__":
    main()

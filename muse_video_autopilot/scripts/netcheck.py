"""Touch every website the skill uses, once, so Muse's network approvals happen at setup.

  python3 netcheck.py            -> {"ok": true|false, "reachable": [...], "blocked": [...]}

Muse asks the user to approve each new website a program contacts (the card "Allow Muse to share
information with <site>?"). The Browser settings do not cover this. A scheduled run has nobody to
click it and waits. Run this during Setup while the user is there: each new site shows its card,
the user picks "Always allow this site" (it covers the site and its subdomains), and every later run
goes through. Any HTTP answer, even an error page, means the site is reachable; only a failed
connection counts as blocked.
"""
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SSL_CTX, USER_AGENT, main_wrap  # noqa: E402

# (site to allow, a URL on it that answers quickly, what it is for)
SITES = [
    ("ai33.pro", "https://api.ai33.pro/v1/health-check", "AI33 voice, speech-to-text, music (API)"),
    ("ai33.pro", "https://cdn.ai33.pro/", "AI33 audio downloads"),
    ("pexels.com", "https://api.pexels.com/", "Pexels search"),
    ("pexels.com", "https://videos.pexels.com/", "Pexels video files"),
    ("pexels.com", "https://images.pexels.com/", "Pexels photo files"),
    ("pixabay.com", "https://pixabay.com/api/", "Pixabay search"),
    ("pixabay.com", "https://cdn.pixabay.com/", "Pixabay files"),
    ("wikimedia.org", "https://commons.wikimedia.org/w/api.php", "Wikimedia Commons search"),
    ("wikimedia.org", "https://upload.wikimedia.org/", "Wikimedia files"),
    ("openverse.org", "https://api.openverse.org/v1/", "Openverse search"),
    ("staticflickr.com", "https://live.staticflickr.com/", "Flickr photo files (via Openverse)"),
    ("archive.org", "https://archive.org/advancedsearch.php", "Internet Archive search and films"),
    ("nasa.gov", "https://images-api.nasa.gov/search?q=moon&page_size=1", "NASA search"),
    ("nasa.gov", "https://images-assets.nasa.gov/", "NASA files"),
    ("github.com", "https://github.com/", "skill updates"),
    ("github.com", "https://codeload.github.com/", "skill update downloads"),
    ("npmjs.org", "https://registry.npmjs.org/", "motion graphics packages"),
    ("googleapis.com", "https://storage.googleapis.com/chrome-for-testing-public/", "Chrome for motion graphics"),
    ("pypi.org", "https://pypi.org/simple/yt-dlp/", "yt-dlp install (Footage Links)"),
    ("pythonhosted.org", "https://files.pythonhosted.org/", "Python package files"),
    ("nodesource.com", "https://deb.nodesource.com/", "system package list (Node.js)"),
    ("ubuntu.com", "http://archive.ubuntu.com/ubuntu/", "system packages (libraries for Chrome)"),
    ("ubuntu.com", "http://security.ubuntu.com/ubuntu/", "system package updates"),
]


def touch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as r:
            return True, f"HTTP {r.status}"
    except urllib.error.HTTPError as e:   # the site answered: reachable
        return True, f"HTTP {e.code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:120]}"


def main():
    reachable, blocked = [], []
    for site, url, what in SITES:
        ok, how = touch(url)
        (reachable if ok else blocked).append({"site": site, "url": url, "for": what, "result": how})
    res = {"reachable": len(reachable), "blocked": blocked,
           "sites_to_always_allow": sorted({s for s, _, _ in SITES})}
    if blocked:
        res["next"] = "approve each blocked site ('Always allow this site'), then run netcheck.py again"
    return res if not blocked else _fail(res)


def _fail(res):
    from common import StepError
    raise StepError("netcheck", f"{len(res['blocked'])} site(s) not reachable: "
                    + ", ".join(sorted({b['site'] for b in res['blocked']})), retry=True)


if __name__ == "__main__":
    main_wrap(main)

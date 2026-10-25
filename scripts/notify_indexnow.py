#!/usr/bin/env python3
"""Tell IndexNow the published pages changed, so Bing, Yandex and the engines
that use their results recrawl them.

Run it after a deploy. The URL list is read from the sitemap this build
produces, so a page added to the site is announced with nothing here to touch.
The key file the notification points at is published by build_site.py; an
IndexNow key is public by design, because a search engine fetches it to confirm
the notification came from the owner of the site.

    python3 scripts/notify_indexnow.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any, Dict
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from build_site import (INDEXNOW_KEY, SITE_URL,  # noqa: E402
                        build_sitemap)

ENDPOINT = "https://api.indexnow.org/indexnow"
TIMEOUT = 15


def notification() -> Dict[str, Any]:
    return {
        "host": urlparse(SITE_URL).netloc,
        "key": INDEXNOW_KEY,
        # The key file sits under the project path, which scopes the
        # notification to URLs beneath it.
        "keyLocation": f"{SITE_URL}{INDEXNOW_KEY}.txt",
        "urlList": re.findall(r"<loc>([^<]+)</loc>", build_sitemap()),
    }


def main() -> int:
    body = notification()
    if "--dry-run" in sys.argv:
        print(json.dumps(body, indent=2))
        return 0

    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    except Exception as error:                  # noqa: BLE001 - reported, not raised
        print(f"IndexNow notification failed: {error}", file=sys.stderr)
        return 1

    # 200 and 202 both mean accepted; 202 means the key is still being verified.
    print(f"IndexNow responded {status} for {len(body['urlList'])} URLs")
    return 0 if status in (200, 202) else 1


if __name__ == "__main__":
    raise SystemExit(main())

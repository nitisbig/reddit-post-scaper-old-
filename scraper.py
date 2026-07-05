#!/usr/bin/env python3
"""Entry point: python scraper.py [options]"""

import sys

from reddit_scraper.cli import main

if __name__ == "__main__":
    sys.exit(main())

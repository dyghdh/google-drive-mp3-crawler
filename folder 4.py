"""Legacy wrapper (recursive mode). Prefer running `python crawler.py`."""

from crawler import main

if __name__ == "__main__":
    main(default_recursive=True)

"""Legacy wrapper (single-folder mode). Prefer running `python crawler.py --no-recursive`."""

from crawler import main

if __name__ == "__main__":
    main(default_recursive=False)
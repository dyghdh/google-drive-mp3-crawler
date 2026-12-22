"""Google Drive folder MP3 crawler CLI.

Fixes the recursive sys.stdout overwrite bug, str.strip(".mp3") truncation bug,
URL parsing bug, and adds safe filename handling, cycle detection, JSON/M3U/JS
output formats, and optional Google Drive API v3 support.
"""

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Set
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
}

FOLDER_ID_RE = re.compile(r"/folders/([a-zA-Z0-9_-]+)")
BRACKETS_RE = re.compile(r"\[.*?\]")
INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
DRIVE_API_FILES_URL = "https://www.googleapis.com/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"


@dataclass
class Track:
    title: str
    file_id: str
    url: str
    folder: str


def extract_folder_id(url_or_id: str) -> str:
    """Extract a Google Drive folder ID from a URL or return a bare ID."""
    value = url_or_id.strip()
    if not value:
        raise ValueError("폴더 URL 또는 ID가 비어 있습니다.")

    match = FOLDER_ID_RE.search(value)
    if match:
        return match.group(1)

    parsed = urlparse(value)
    if parsed.scheme in ("http", "https"):
        qs_id = parse_qs(parsed.query).get("id")
        if qs_id and qs_id[0]:
            return qs_id[0]
        raise ValueError(f"구글 드라이브 폴더 ID를 찾을 수 없습니다: {value}")

    if re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        return value

    raise ValueError(f"유효하지 않은 폴더 URL 또는 ID입니다: {value}")


def clean_title(raw_name: str, strip_brackets: bool = True) -> str:
    """Safely remove .mp3 suffix (without str.strip bug) and optional [tags]."""
    name = raw_name.strip()
    if name.lower().endswith(".mp3"):
        name = name[:-4]
    if strip_brackets:
        name = BRACKETS_RE.sub("", name)
    return " ".join(name.split())


def sanitize_filename(name: str, fallback: str = "output") -> str:
    cleaned = INVALID_FILENAME_RE.sub("_", name).strip(" .")
    return cleaned or fallback


def build_download_url(file_id: str) -> str:
    return f"https://docs.google.com/uc?id={file_id}"


def parse_folder_html(html: str, strip_brackets: bool = True):
    """Parse legacy Drive folder HTML into (subfolders, files, custom_txt_name).

    Returns:
        subfolders: list of (folder_id, name)
        files: list of (file_id, title)
        txt_title: optional .txt filename found in the folder (legacy behavior)
    """
    soup = BeautifulSoup(html, "html.parser")
    subfolders = []
    files = []
    txt_title = None

    for item in soup.find_all("c-wiz", {"class": "pmHCK"}):
        id_node = item.find("div", {"class": "WYuW0e"})
        title_node = item.find("div", {"class": "Q5txwe"})
        if not id_node or not title_node:
            continue

        item_id = id_node.get("data-id")
        if not item_id:
            continue

        raw_title = title_node.get_text(strip=True)
        if ".txt" in raw_title.lower():
            txt_title = raw_title
            continue

        title = clean_title(raw_title, strip_brackets=strip_brackets)
        is_file = item.find("div", {"class": "a-c"}) is not None
        if is_file:
            files.append((item_id, title))
        else:
            subfolders.append((item_id, title or item_id))

    return subfolders, files, txt_title


def fetch_folder_via_html(
    folder_id: str,
    session: requests.Session,
    strip_brackets: bool = True,
    timeout: int = 20,
):
    url = f"https://drive.google.com/drive/folders/{folder_id}"
    resp = session.get(url, headers=DEFAULT_HEADERS, timeout=timeout)
    resp.raise_for_status()
    return parse_folder_html(resp.text, strip_brackets=strip_brackets)


def fetch_folder_via_api(
    folder_id: str,
    api_key: str,
    session: requests.Session,
    strip_brackets: bool = True,
    timeout: int = 20,
):
    """Fetch public folder contents via Google Drive API v3."""
    subfolders = []
    files = []
    txt_title = None
    page_token = None

    while True:
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "nextPageToken, files(id, name, mimeType)",
            "pageSize": 1000,
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token

        resp = session.get(DRIVE_API_FILES_URL, params=params, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()

        for entry in payload.get("files", []):
            item_id = entry["id"]
            raw_name = entry.get("name", item_id)
            mime_type = entry.get("mimeType", "")
            if mime_type == FOLDER_MIME:
                subfolders.append((item_id, raw_name))
            elif raw_name.lower().endswith(".txt"):
                txt_title = raw_name
            else:
                files.append(
                    (item_id, clean_title(raw_name, strip_brackets=strip_brackets))
                )

        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return subfolders, files, txt_title


def format_tracks(tracks: Iterable[Track], fmt: str = "js") -> str:
    items = list(tracks)
    if fmt == "json":
        return json.dumps([asdict(t) for t in items], ensure_ascii=False, indent=2) + "\n"
    if fmt == "m3u":
        lines = ["#EXTM3U"]
        for t in items:
            lines.append(f"#EXTINF:-1,{t.title}")
            lines.append(t.url)
        return "\n".join(lines) + "\n"
    if fmt == "txt":
        return "\n".join(f"{t.title}\t{t.url}" for t in items) + "\n"

    # Default 'js' format keeps compatibility with original output style while
    # escaping quotes properly via json.dumps.
    lines = []
    for t in items:
        title_js = json.dumps(t.title, ensure_ascii=False)
        url_js = json.dumps(t.url, ensure_ascii=False)
        lines.append(f"{{ 'icon': iconImage, 'title': {title_js}, 'file': {url_js} }},")
    return "\n".join(lines) + "\n"


def crawl_folder(
    folder_id: str,
    output_dir: Path,
    recursive: bool = True,
    strip_brackets: bool = True,
    fmt: str = "js",
    api_key: Optional[str] = None,
    session: Optional[requests.Session] = None,
    visited: Optional[Set[str]] = None,
    folder_label: Optional[str] = None,
) -> List[Path]:
    visited = visited if visited is not None else set()
    if folder_id in visited:
        return []
    visited.add(folder_id)

    own_session = session is None
    sess = session or requests.Session()
    written_files: List[Path] = []

    try:
        if api_key:
            subfolders, files, txt_title = fetch_folder_via_api(
                folder_id, api_key, sess, strip_brackets=strip_brackets
            )
        else:
            subfolders, files, txt_title = fetch_folder_via_html(
                folder_id, sess, strip_brackets=strip_brackets
            )

        label = folder_label or folder_id
        tracks = [
            Track(
                title=title,
                file_id=file_id,
                url=build_download_url(file_id),
                folder=label,
            )
            for file_id, title in files
        ]

        if tracks:
            output_dir.mkdir(parents=True, exist_ok=True)
            ext = fmt if fmt in ("json", "m3u") else "txt"
            base_name = txt_title if txt_title else f"{label}.{ext}"
            if ext != "txt" and base_name.lower().endswith(".txt"):
                base_name = base_name[:-4] + f".{ext}"
            target = output_dir / sanitize_filename(base_name, fallback=f"{folder_id}.{ext}")
            target.write_text(format_tracks(tracks, fmt=fmt), encoding="utf-8")
            written_files.append(target)

        if recursive:
            for sub_id, sub_name in subfolders:
                written_files.extend(
                    crawl_folder(
                        sub_id,
                        output_dir=output_dir,
                        recursive=True,
                        strip_brackets=strip_brackets,
                        fmt=fmt,
                        api_key=api_key,
                        session=sess,
                        visited=visited,
                        folder_label=sub_name,
                    )
                )
    finally:
        if own_session:
            sess.close()

    return written_files


def main(argv=None, default_recursive: bool = True):
    parser = argparse.ArgumentParser(description="구글 드라이브 폴더 MP3 목록 추출기")
    parser.add_argument("url", nargs="?", help="구글 드라이브 폴더 URL 또는 ID")
    parser.add_argument(
        "-o", "--output", default="output", help="출력 디렉터리 (기본값: output)"
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("js", "json", "m3u", "txt"),
        default="js",
        help="출력 형식 (기본값: js)",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        default=not default_recursive,
        help="하위 폴더를 탐색하지 않습니다.",
    )
    parser.add_argument(
        "--keep-brackets",
        action="store_true",
        help="파일명의 [대괄호] 태그를 제거하지 않습니다.",
    )
    parser.add_argument(
        "--api-key",
        help="Google Drive API v3 키 (설정 시 HTML 파싱 대신 공식 API 사용)",
    )
    args = parser.parse_args(argv)

    raw_url = args.url or input("URL: ").strip()
    folder_id = extract_folder_id(raw_url)
    files = crawl_folder(
        folder_id=folder_id,
        output_dir=Path(args.output),
        recursive=not args.no_recursive,
        strip_brackets=not args.keep_brackets,
        fmt=args.format,
        api_key=args.api_key,
    )

    if files:
        print(f"{len(files)}개 파일을 생성했습니다:")
        for path in files:
            print(f" - {path}")
    else:
        print(
            "추출된 항목이 없습니다. 폴더가 비어 있거나 Google Drive HTML 구조가 "
            "변경되었을 수 있습니다 (--api-key 옵션 권장)."
        )


if __name__ == "__main__":
    main()

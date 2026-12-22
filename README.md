# Google Drive MP3 Crawler

구글 드라이브 폴더 URL(또는 폴더 ID)을 입력해 하위 폴더를 포함한 MP3 목록을 파일로 추출하는 CLI 도구입니다.

## 주요 개선 사항

- `sys.stdout` 재귀 덮어쓰기/닫힘 버그 제거 (`Path.write_text` 사용)
- `str.strip(".mp3")` / `str.strip(url)` 오삭제 버그 수정
- 순환 참조 방지(`visited` 집합) 및 파일명 안전 정제
- `js`(기본 호환), `json`, `m3u`, `txt` 출력 형식 지원
- Google Drive HTML 구조 변경에 대비한 공식 Drive API v3(`--api-key`) 옵션 지원

## 설치

```bash
pip install -r requirements.txt
```

## 사용법

```bash
# 기본 실행 (하위 폴더 재귀 탐색, JS 객체 형식)
python crawler.py "https://drive.google.com/drive/folders/<FOLDER_ID>"

# JSON 형식으로 현재 폴더만 추출
python crawler.py "<FOLDER_ID>" --no-recursive --format json -o output

# Google Drive API v3 사용 (권장)
python crawler.py "<FOLDER_ID>" --api-key "$GOOGLE_API_KEY" --format m3u
```

기존 스크립트(`folder2.py`, `folder 4.py`)도 내부적으로 `crawler.py`를 호출하는 호환 래퍼로 유지됩니다.

## 테스트

```bash
python -m unittest discover -s tests
```

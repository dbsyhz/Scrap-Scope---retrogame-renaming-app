icon.filename = %(source.dir)s/asset/crosshair.png



# Scrap Scope

ROM 파일 이름을 ScreenScraper가 정확하게 인식할 수 있는 표준 게임명으로 정리해 주는 리네이머 앱입니다.

## 주요 기능
- **DAT 해시 매칭 (기본)**: No-Intro / Redump / [Libretro Database](https://github.com/libretro/libretro-database) `.dat` 자동 다운로드 및 CRC32/MD5/SHA1 기반 이름 매칭
- **오프라인 이름 정리**: 번호 접두사, 덤프 태그, 불필요한 부가 태그 제거 및 국가명 표준화 (`(Japan)`, `(Korea)`, `(USA)` 등)
- **국가 선호도 정렬**: 20개 지원 국가의 우선순위를 직접 지정해 중복 후보 및 다국어 타이틀 선택 기준 설정
- **하위 폴더 및 압축 파일 지원**: 하위 폴더 재귀 스캔, `.zip` 헤더 고속 CRC32 조회(압축 해제 없음)
- **아케이드 폴더 보호**: `fbneo`, `mame2003p`, `mame`, `arcade`, `neogeo` 폴더는 기본 제외
- **안전한 실행**: 변경 예정 항목 미리보기, 개별 항목 제외, 되돌리기(Undo) 지원

## 프로젝트 구성
- `main.py` — Android(Kivy) 다크 테마 UI
- `renamer_core.py` — 핵심 리네이머 엔진
- `assets

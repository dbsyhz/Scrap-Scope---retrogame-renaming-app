# Scrap Scope (Android APK 빌드 패키지)

PC에 Android SDK를 설치하지 않고 **GitHub Actions에서 무료로 `ScrapScope.apk`를 자동 빌드**할 수 있는 프로젝트 패키지입니다.

## 포함된 파일
- `main.py` — Android 다크 테마 GUI (터치 다중 선택·제외, 국가 선호도 정렬, 저장소 권한 요청)
- `renamer_core.py` — 검증된 핵심 리네이머 엔진 (GitHub 자동 DAT 다운로드, ZIP 헤더 고속 해시, 아케이드 보호, Undo)
- `assets/crosshair.png` — 크로스헤어 앱 아이콘 (512×512)
- `buildozer.spec` — Android APK 빌드 설정 (`arm64-v8a`, `armeabi-v7a`)
- `.github/workflows/build_apk.yml` — GitHub Actions 자동 APK 빌드 워크플로우

## GitHub에서 무료로 APK 빌드하는 방법 (3단계)
1. GitHub에 새 저장소(Public 또는 Private)를 만들고, 이 압축 파일의 내용물 전체(`.github` 폴더 포함)를 업로드합니다.
2. 저장소 상단의 **Actions** 탭 → 왼쪽 **Build Scrap Scope APK** → **Run workflow** 버튼을 클릭합니다.
3. 약 8~12분 후 빌드가 완료되면 작업 페이지 하단의 **Artifacts → `ScrapScope-APK`**를 클릭해 `.apk` 파일을 다운로드하고 Android 기기에 설치합니다.

## Android 기기 첫 실행 안내
- Android 11 이상에서는 상단의 **`저장소 권한`** 버튼을 눌러 **모든 파일에 대한 액세스 허용**을 켜야 `/storage/emulated/0/ROMs` 폴더의 파일 이름을 변경할 수 있습니다.

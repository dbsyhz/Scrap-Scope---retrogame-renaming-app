#!/usr/bin/env python3
"""
Scrap Scope — Android (Kivy) Modern Responsive UI
- 첫 실행 시 Android 11+ '모든 파일에 대한 액세스' 권한 자동 안내 팝업
- '경로지정' 내장 폴더 탐색기 (내장 메모리 / 외장 SD 자동 감지)
- 모던 다크 카드 UI + 해상도/회전 자동 반응형 레이아웃
- 터치 시 부드러운 스프링(뽀잉) 애니메이션 버튼
"""

from __future__ import annotations

import os
import threading
import traceback
import urllib.parse
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, Line, PopMatrix, PushMatrix, RoundedRectangle, Scale
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform

_CORE_IMPORT_ERROR: Optional[str] = None
try:
    import renamer_core as core
except Exception:  # noqa: BLE001
    core = None  # type: ignore[assignment]
    _CORE_IMPORT_ERROR = traceback.format_exc()

# 모던 다크 팔레트 (Slate / Electric Blue / Emerald)
BG_COLOR = (0.051, 0.067, 0.090, 1)        # #0D1117
SURFACE = (0.086, 0.106, 0.133, 1)         # #161B22
SURFACE_ALT = (0.125, 0.153, 0.200, 1)     # #202733
SURFACE_HOVER = (0.165, 0.204, 0.267, 1)   # #2A3444
INPUT_BG = (0.063, 0.078, 0.106, 1)        # #10141B
BORDER_SUBTLE = (0.180, 0.220, 0.286, 1)   # #2E3849
ACCENT = (0.231, 0.510, 0.965, 1)          # #3B82F6
ACCENT_SOFT = (0.133, 0.243, 0.435, 1)     # #223E6F
SUCCESS = (0.063, 0.725, 0.506, 1)         # #10B981
DANGER = (0.863, 0.278, 0.278, 1)          # #DC4747
TEXT_MAIN = (0.933, 0.949, 0.976, 1)       # #EEF2F9
TEXT_MUTED = (0.580, 0.635, 0.722, 1)      # #94A2B8
ROW_SELECTED = (0.125, 0.220, 0.380, 1)    # #203861


def _configure_ssl_certs() -> None:
    """Android 환경에서 urllib HTTPS(GitHub DAT 다운로드) 인증서 오류를 방지합니다."""
    try:
        import certifi  # type: ignore

        ca_path = certifi.where()
        if ca_path and os.path.isfile(ca_path):
            os.environ["SSL_CERT_FILE"] = ca_path
            os.environ["REQUESTS_CA_BUNDLE"] = ca_path
    except Exception:  # noqa: BLE001
        pass


def _register_korean_font() -> None:
    """Android(삼성 One UI 포함) / Linux / Windows / macOS 한글 폰트를 자동 등록합니다."""
    candidates = [
        "/system/fonts/NotoSansCJK-Regular.ttc",
        "/system/fonts/NotoSansKR-VF.ttf",
        "/system/fonts/NotoSansKR-Regular.otf",
        "/system/fonts/NotoSansKR-Regular.ttf",
        "/system/fonts/SecKorean.ttf",
        "/system/fonts/SamsungOneKorean-400.ttf",
        "/system/fonts/SamsungOneKorean-Regular.ttf",
        "/system/fonts/SamsungKorean-Regular.ttf",
        "/system/fonts/NanumGothic.ttf",
        "/system/fonts/NotoSerifCJK-Regular.ttc",
        "/system/fonts/DroidSansFallback.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/malgun.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ]
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                LabelBase.register(name="Roboto", fn_regular=fp)
                return
            except Exception:  # noqa: BLE001
                continue

    sys_fonts = Path("/system/fonts")
    if sys_fonts.is_dir():
        try:
            for p in sorted(sys_fonts.iterdir()):
                if not p.is_file():
                    continue
                low = p.name.lower()
                if p.suffix.lower() in {".ttf", ".otf", ".ttc"} and any(
                    k in low for k in ("korean", "cjk", "nanum", "hangul", "notosanskr")
                ):
                    try:
                        LabelBase.register(name="Roboto", fn_regular=str(p))
                        return
                    except Exception:  # noqa: BLE001
                        continue
        except OSError:
            pass


def has_android_all_files_permission() -> bool:
    """Android 11+ 전체 파일 접근 권한 허용 여부를 반환합니다."""
    if platform != "android":
        return True
    try:
        from jnius import autoclass

        Build = autoclass("android.os.Build")
        if Build.VERSION.SDK_INT >= 30:
            Environment = autoclass("android.os.Environment")
            return bool(Environment.isExternalStorageManager())
        return True
    except Exception:  # noqa: BLE001
        return True


def request_android_legacy_permissions() -> None:
    """Android 10 이하용 기본 저장소 권한을 요청합니다."""
    if platform != "android":
        return
    try:
        from android.permissions import Permission, request_permissions

        request_permissions([
            Permission.READ_EXTERNAL_STORAGE,
            Permission.WRITE_EXTERNAL_STORAGE,
        ])
    except Exception:  # noqa: BLE001
        pass


def open_android_all_files_settings() -> None:
    """Android 11 이상 '모든 파일에 대한 액세스' 설정 화면을 엽니다."""
    if platform != "android":
        return
    try:
        from jnius import autoclass

        Build = autoclass("android.os.Build")
        if Build.VERSION.SDK_INT >= 30:
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            Uri = autoclass("android.net.Uri")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity
            uri = Uri.parse(f"package:{activity.getPackageName()}")
            try:
                intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, uri)
                activity.startActivity(intent)
            except Exception:  # noqa: BLE001
                intent = Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)
                activity.startActivity(intent)
        else:
            request_android_legacy_permissions()
    except Exception:  # noqa: BLE001
        pass




REQUEST_CODE_OPEN_TREE = 4201


def _tree_uri_to_local_path(uri_str: str) -> Optional[Path]:
    """Android SAF ACTION_OPEN_DOCUMENT_TREE URI를 실제 로컬 경로로 변환합니다."""
    if not uri_str:
        return None
    if uri_str.startswith("file://"):
        return Path(urllib.parse.unquote(uri_str[7:]))
    if "/tree/" not in uri_str:
        return None
    tree_part = uri_str.split("/tree/", 1)[1]
    if "/document/" in tree_part:
        tree_part = tree_part.split("/document/", 1)[0]
    tree_id = urllib.parse.unquote(tree_part)
    if ":" not in tree_id:
        return None
    vol_id, rel_path = tree_id.split(":", 1)
    rel_path = rel_path.strip("/")
    if vol_id == "primary":
        base = Path("/storage/emulated/0")
    elif vol_id == "home":
        base = Path("/storage/emulated/0/Documents")
    else:
        base = Path("/storage") / vol_id
    return base / rel_path if rel_path else base


def detect_storage_roots() -> List[Tuple[str, Path]]:
    """Android 내장 메모리 및 외장 SD카드(또는 데스크톱 홈) 루트 목록을 반환합니다."""
    roots: List[Tuple[str, Path]] = []
    if platform == "android":
        internal = Path("/storage/emulated/0")
        if internal.exists():
            roots.append(("내장 메모리", internal))
        storage_dir = Path("/storage")
        if storage_dir.is_dir():
            try:
                for p in sorted(storage_dir.iterdir()):
                    if p.name in ("emulated", "self"):
                        continue
                    if p.is_dir():
                        roots.append((f"SD ({p.name})", p))
            except OSError:
                pass
        if not roots:
            roots.append(("내장 메모리", Path("/storage/emulated/0")))
    else:
        roots.append(("홈 폴더", Path.home()))
        roots.append(("루트", Path("/")))
    return roots


class CardBox(BoxLayout):
    """모던 둥근 모서리 + 은은한 테두리 카드 컨테이너."""

    bg_color = ListProperty(SURFACE)
    border_color = ListProperty(BORDER_SUBTLE)
    radius_dp = NumericProperty(14)

    def __init__(self, bg=SURFACE, border=BORDER_SUBTLE, radius=14, **kwargs):
        super().__init__(**kwargs)
        self.bg_color = list(bg)
        self.border_color = list(border)
        self.radius_dp = radius
        with self.canvas.before:
            self._bg_col = Color(*self.bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(self.radius_dp)])
            self._bd_col = Color(*self.border_color)
            self._border = Line(
                rounded_rectangle=(self.x, self.y, self.width, self.height, dp(self.radius_dp)),
                width=1.05,
            )
        self.bind(pos=self._sync_bg, size=self._sync_bg, bg_color=self._sync_col, border_color=self._sync_col)

    def _sync_col(self, *_args):
        self._bg_col.rgba = self.bg_color
        self._bd_col.rgba = self.border_color

    def _sync_bg(self, *_args):
        r = dp(self.radius_dp)
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._rect.radius = [r]
        self._border.rounded_rectangle = (self.x, self.y, self.width, self.height, r)


class BouncyButton(Button):
    """누를 때 살짝 줄어들고 뗄 때 뽀잉 탄성으로 복귀하는 모던 둥근 버튼."""

    bg_color = ListProperty(SURFACE_ALT)
    border_color = ListProperty((0, 0, 0, 0))
    radius_dp = NumericProperty(11)
    anim_scale = NumericProperty(1.0)

    def __init__(
        self,
        bg=SURFACE_ALT,
        fg=TEXT_MAIN,
        border=(0, 0, 0, 0),
        radius=11,
        bold=True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.background_normal = ""
        self.background_down = ""
        self.background_disabled_normal = ""
        self.background_color = (0, 0, 0, 0)  # 기본 사각형 배경 투명 처리
        self.color = fg
        self.bold = bold
        self.bg_color = list(bg)
        self.border_color = list(border)
        self.radius_dp = radius
        self._anim: Optional[Animation] = None

        with self.canvas.before:
            PushMatrix()
            self._scale_instr = Scale(x=1.0, y=1.0, z=1.0, origin=self.center)
            self._bg_col = Color(*self.bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(self.radius_dp)])
            self._bd_col = Color(*self.border_color)
            self._border = Line(
                rounded_rectangle=(self.x, self.y, self.width, self.height, dp(self.radius_dp)),
                width=1.05,
            )
        with self.canvas.after:
            PopMatrix()

        self.bind(
            pos=self._sync_canvas,
            size=self._sync_canvas,
            bg_color=self._sync_color,
            border_color=self._sync_color,
            disabled=self._sync_disabled,
            anim_scale=self._sync_scale,
        )
        self._sync_disabled()

    def _sync_canvas(self, *_args):
        r = dp(self.radius_dp)
        self._scale_instr.origin = self.center
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._rect.radius = [r]
        self._border.rounded_rectangle = (self.x, self.y, self.width, self.height, r)

    def _sync_color(self, *_args):
        self._bg_col.rgba = self.bg_color
        self._bd_col.rgba = self.border_color

    def _sync_disabled(self, *_args):
        self.opacity = 0.42 if self.disabled else 1.0

    def _sync_scale(self, *_args):
        self._scale_instr.x = self.anim_scale
        self._scale_instr.y = self.anim_scale

    def on_press(self):
        if self.disabled:
            return
        if self._anim is not None:
            self._anim.cancel(self)
        self._anim = Animation(anim_scale=0.93, duration=0.06, t="out_quad")
        self._anim.start(self)

    def on_release(self):
        if self.disabled:
            return
        if self._anim is not None:
            self._anim.cancel(self)
        self._anim = (
            Animation(anim_scale=1.035, duration=0.09, t="out_quad")
            + Animation(anim_scale=1.0, duration=0.14, t="out_back")
        )
        self._anim.start(self)

    def on_touch_up(self, touch):
        # 버튼 밖에서 손을 떼도 원래 크기로 부드럽게 복귀
        was_grabbed = touch.grab_current is self
        res = super().on_touch_up(touch)
        if was_grabbed and not self.collide_point(*touch.pos) and self.anim_scale != 1.0:
            if self._anim is not None:
                self._anim.cancel(self)
            self._anim = Animation(anim_scale=1.0, duration=0.12, t="out_quad")
            self._anim.start(self)
        return res


class ToggleChip(BouncyButton):
    """전체 영역 터치 가능한 모던 온/오프 토글 칩."""

    active = BooleanProperty(False)

    def __init__(self, label_text: str, active: bool = False, **kwargs):
        self._label_text = label_text
        super().__init__(
            bg=ACCENT_SOFT if active else INPUT_BG,
            fg=TEXT_MAIN if active else TEXT_MUTED,
            border=ACCENT if active else BORDER_SUBTLE,
            radius=10,
            bold=False,
            **kwargs,
        )
        self.halign = "left"
        self.valign = "middle"
        self.padding = (dp(10), dp(4))
        self.active = active
        self._refresh_visual()
        self.bind(width=lambda w, *_: setattr(w, "text_size", (max(dp(40), w.width - dp(20)), None)))
        self.bind(active=lambda *_: self._refresh_visual())

    def _refresh_visual(self) -> None:
        mark = "●" if self.active else "○"
        self.text = f"{mark}  {self._label_text}"
        self.bg_color = list(ACCENT_SOFT if self.active else INPUT_BG)
        self.border_color = list(ACCENT if self.active else BORDER_SUBTLE)
        self.color = TEXT_MAIN if self.active else TEXT_MUTED

    def on_release(self):
        self.active = not self.active
        super().on_release()


class PreviewRow(BouncyButton):
    """변경 예정 ROM 항목 카드 (터치 시 뽀잉 효과와 함께 다중 선택 토글)."""

    def __init__(self, plan: core.RenamePlan, rel_folder: str, on_toggle: Callable[[], None], font_sp: float = 12.5, **kwargs):
        super().__init__(
            bg=INPUT_BG,
            fg=TEXT_MAIN,
            border=BORDER_SUBTLE,
            radius=10,
            bold=False,
            **kwargs,
        )
        self.plan = plan
        self.selected = False
        self._on_toggle = on_toggle
        self.size_hint_y = None
        self.height = dp(64)
        self.halign = "left"
        self.valign = "middle"
        self.padding = (dp(12), dp(8))
        self.font_size = f"{font_sp}sp"
        self.text = f"[{rel_folder}] {plan.src.name}\n→ {plan.dst.name}  ({plan.reason})"
        self.bind(width=self._update_text_size, texture_size=self._update_height)

    def _update_text_size(self, *_args):
        self.text_size = (max(dp(100), self.width - dp(24)), None)

    def _update_height(self, *_args):
        self.height = max(dp(64), self.texture_size[1] + dp(18))

    def on_release(self):
        self.selected = not self.selected
        self.bg_color = list(ROW_SELECTED if self.selected else INPUT_BG)
        self.border_color = list(ACCENT if self.selected else BORDER_SUBTLE)
        super().on_release()
        self._on_toggle()


class FolderBrowserModal(ModalView):
    """모던 다크 테마 내장 폴더 탐색기 팝업."""

    def __init__(self, initial_path: Path, on_select: Callable[[Path], None], scale: float = 1.0, **kwargs):
        super().__init__(
            size_hint=(0.94, 0.84),
            background="",
            background_color=(0, 0, 0, 0),
            overlay_color=(0, 0, 0, 0.72),
            auto_dismiss=True,
            **kwargs,
        )
        self._on_select = on_select
        self._scale = scale
        roots = detect_storage_roots()
        self.current_dir = initial_path if initial_path.is_dir() else roots[0][1]

        card = CardBox(
            orientation="vertical",
            bg=SURFACE,
            border=BORDER_SUBTLE,
            radius=16,
            padding=dp(14 * scale),
            spacing=dp(8 * scale),
        )

        # 헤더
        title_lbl = Label(
            text="ROM 폴더 선택",
            size_hint_y=None,
            height=dp(28 * scale),
            color=TEXT_MAIN,
            font_size=f"{16 * scale:.1f}sp",
            bold=True,
            halign="left",
            valign="middle",
        )
        title_lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        card.add_widget(title_lbl)

        # 저장소 루트 선택 버튼 (내장 메모리 / SD카드)
        if len(roots) > 0:
            root_bar = BoxLayout(size_hint_y=None, height=dp(36 * scale), spacing=dp(6 * scale))
            for r_label, r_path in roots[:3]:
                rb = BouncyButton(
                    text=r_label,
                    bg=SURFACE_ALT,
                    border=BORDER_SUBTLE,
                    font_size=f"{12 * scale:.1f}sp",
                )
                rb.bind(on_release=lambda _b, rp=r_path: self._navigate(rp))
                root_bar.add_widget(rb)
            btn_up = BouncyButton(
                text="▲ 상위 폴더",
                bg=SURFACE_ALT,
                border=BORDER_SUBTLE,
                font_size=f"{12 * scale:.1f}sp",
            )
            btn_up.bind(on_release=lambda *_: self._go_up())
            root_bar.add_widget(btn_up)
            card.add_widget(root_bar)

        # 현재 경로 표시줄
        self.path_lbl = Label(
            text=str(self.current_dir),
            size_hint_y=None,
            height=dp(30 * scale),
            color=ACCENT,
            font_size=f"{12 * scale:.1f}sp",
            halign="left",
            valign="middle",
        )
        self.path_lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        card.add_widget(self.path_lbl)

        # 하위 폴더 목록
        sv = ScrollView(do_scroll_x=False)
        self.dir_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5 * scale))
        self.dir_box.bind(minimum_height=self.dir_box.setter("height"))
        sv.add_widget(self.dir_box)
        card.add_widget(sv)

        # 하단 확인/취소 버튼
        footer = BoxLayout(size_hint_y=None, height=dp(44 * scale), spacing=dp(8 * scale))
        btn_cancel = BouncyButton(text="취소", bg=SURFACE_ALT, border=BORDER_SUBTLE, font_size=f"{13 * scale:.1f}sp")
        btn_ok = BouncyButton(text="이 폴더 선택", bg=SUCCESS, font_size=f"{13 * scale:.1f}sp")
        btn_cancel.bind(on_release=lambda *_: self.dismiss())
        btn_ok.bind(on_release=lambda *_: self._confirm())
        footer.add_widget(btn_cancel)
        footer.add_widget(btn_ok)
        card.add_widget(footer)

        self.add_widget(card)
        self._render_dirs()

    def _navigate(self, target: Path) -> None:
        if target.is_dir():
            self.current_dir = target
            self._render_dirs()

    def _go_up(self) -> None:
        parent = self.current_dir.parent
        if parent != self.current_dir and parent.exists():
            self.current_dir = parent
            self._render_dirs()

    def _render_dirs(self) -> None:
        self.path_lbl.text = str(self.current_dir)
        self.dir_box.clear_widgets()
        try:
            subdirs = sorted(
                [p for p in self.current_dir.iterdir() if p.is_dir() and not p.name.startswith(".")],
                key=lambda p: p.name.lower(),
            )
        except PermissionError:
            lbl = Label(
                text="이 폴더에 접근할 권한이 없습니다.\n'모든 파일에 대한 액세스' 권한을 허용해 주세요.",
                size_hint_y=None,
                height=dp(60 * self._scale),
                color=DANGER,
                font_size=f"{12.5 * self._scale:.1f}sp",
            )
            self.dir_box.add_widget(lbl)
            return
        except OSError as exc:
            lbl = Label(
                text=f"폴더를 읽을 수 없습니다: {exc}",
                size_hint_y=None,
                height=dp(48 * self._scale),
                color=DANGER,
                font_size=f"{12.5 * self._scale:.1f}sp",
            )
            self.dir_box.add_widget(lbl)
            return

        if not subdirs:
            lbl = Label(
                text="하위 폴더가 없습니다. 아래 [이 폴더 선택]을 눌러주세요.",
                size_hint_y=None,
                height=dp(44 * self._scale),
                color=TEXT_MUTED,
                font_size=f"{12 * self._scale:.1f}sp",
            )
            self.dir_box.add_widget(lbl)
            return

        for sd in subdirs:
            row = BouncyButton(
                text=f"  ▸  {sd.name}",
                bg=INPUT_BG,
                border=BORDER_SUBTLE,
                radius=9,
                bold=False,
                size_hint_y=None,
                height=dp(42 * self._scale),
                halign="left",
                valign="middle",
                font_size=f"{13 * self._scale:.1f}sp",
            )
            row.bind(width=lambda w, *_: setattr(w, "text_size", (max(dp(80), w.width - dp(16)), None)))
            row.bind(on_release=lambda _b, d=sd: self._navigate(d))
            self.dir_box.add_widget(row)

    def _confirm(self) -> None:
        self._on_select(self.current_dir)
        self.dismiss()


class ScrapScopeApp(App):
    title = "Scrap Scope"

    def build(self):
        Window.clearcolor = BG_COLOR
        Window.softinput_mode = "below_target"
        _configure_ssl_certs()
        _register_korean_font()
        if _CORE_IMPORT_ERROR is not None:
            return self._build_error_view(_CORE_IMPORT_ERROR)
        try:
            return self._build_main_ui()
        except Exception:  # noqa: BLE001
            return self._build_error_view(traceback.format_exc())

    def _build_error_view(self, err_text: str):
        box = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(8))
        box.add_widget(Label(
            text="Scrap Scope 시작 오류 (아래 내용을 캡처해 주세요)",
            size_hint_y=None,
            height=dp(36),
            color=DANGER,
            bold=True,
        ))
        sv = ScrollView()
        lbl = Label(
            text=err_text,
            color=TEXT_MAIN,
            font_size="12sp",
            size_hint_y=None,
            halign="left",
            valign="top",
        )
        lbl.bind(width=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        lbl.bind(texture_size=lambda w, s: setattr(w, "height", s[1] + dp(20)))
        sv.add_widget(lbl)
        box.add_widget(sv)
        return box

    def _compute_ui_scale(self) -> float:
        """현재 창 해상도(dp 기준)에 맞춰 UI 스케일 계수를 계산합니다."""
        w_dp = Window.width / max(dp(1), 1.0)
        h_dp = Window.height / max(dp(1), 1.0)
        short_side = min(w_dp, h_dp)
        # 일반 스마트폰 폭(~360~412dp)을 1.0 기준으로 0.85 ~ 1.25 범위 자동 보정
        return max(0.85, min(1.25, short_side / 390.0))

    def _build_main_ui(self):
        self.plans: List[core.RenamePlan] = []
        self.row_widgets: List[PreviewRow] = []
        self.excluded_count: int = 0
        self.region_priority: List[str] = list(core.DEFAULT_REGION_PRIORITY)
        self.stop_event = threading.Event()
        self.current_folder: Optional[Path] = None
        self.mode: str = "dat"
        self.ui_scale: float = self._compute_ui_scale()
        self._perm_popup: Optional[ModalView] = None
        self._saf_bound: bool = False

        self.root_box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))

        # 1. ROM 폴더 경로 카드 ('경로지정' 버튼 배치, 하단 프리셋 제거)
        self.folder_card = CardBox(orientation="vertical", size_hint_y=None, height=dp(68), padding=dp(10), spacing=dp(6))
        self.folder_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        default_dir = "/storage/emulated/0/ROMs" if platform == "android" else str(Path.home())
        self.folder_input = TextInput(
            text=default_dir,
            multiline=False,
            background_normal="",
            background_active="",
            background_color=INPUT_BG,
            foreground_color=TEXT_MAIN,
            cursor_color=ACCENT,
            hint_text="ROM 폴더 경로",
            hint_text_color=TEXT_MUTED,
            padding=(dp(12), dp(11)),
        )
        self.btn_browse = BouncyButton(text="경로지정", bg=ACCENT, size_hint_x=None, width=dp(96))
        self.btn_browse.bind(on_release=lambda *_: self._on_browse_folder())
        self.folder_row.add_widget(self.folder_input)
        self.folder_row.add_widget(self.btn_browse)
        self.folder_card.add_widget(self.folder_row)
        self.root_box.add_widget(self.folder_card)

        # 2. 모드 & 옵션 카드
        self.opt_card = CardBox(orientation="vertical", size_hint_y=None, height=dp(178), padding=dp(10), spacing=dp(8))

        # 세그먼트 스타일 모드 선택 바
        self.mode_bar = CardBox(
            bg=INPUT_BG,
            border=BORDER_SUBTLE,
            radius=12,
            size_hint_y=None,
            height=dp(42),
            padding=dp(3),
            spacing=dp(4),
        )
        self.btn_mode_dat = BouncyButton(text="DAT 해시 매칭", bg=ACCENT, radius=9)
        self.btn_mode_clean = BouncyButton(text="오프라인 정리", bg=INPUT_BG, fg=TEXT_MUTED, radius=9)
        self.btn_mode_dat.bind(on_release=lambda *_: self._set_mode("dat"))
        self.btn_mode_clean.bind(on_release=lambda *_: self._set_mode("clean"))
        self.mode_bar.add_widget(self.btn_mode_dat)
        self.mode_bar.add_widget(self.btn_mode_clean)
        self.opt_card.add_widget(self.mode_bar)

        # 모던 토글 칩 그리드 (세로 2x2 / 가로 4x1 자동 전환)
        self.chk_grid = GridLayout(cols=2, size_hint_y=None, height=dp(74), spacing=dp(6))
        self.chk_recursive = ToggleChip("하위 폴더 포함", True)
        self.chk_arcade = ToggleChip("아케이드 보호", True)
        self.chk_extra = ToggleChip("부가 태그 유지", False)
        self.chk_fallback = ToggleChip("실패 시 clean", True)
        for chip in (self.chk_recursive, self.chk_arcade, self.chk_extra, self.chk_fallback):
            self.chk_grid.add_widget(chip)
        self.opt_card.add_widget(self.chk_grid)

        # 국가 우선순위 줄
        self.prio_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        self.lbl_prio = Label(
            text=self._prio_summary(),
            color=TEXT_MUTED,
            halign="left",
            valign="middle",
        )
        self.lbl_prio.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        self.btn_prio = BouncyButton(text="국가 순서", bg=SURFACE_ALT, border=BORDER_SUBTLE, size_hint_x=None, width=dp(90))
        self.btn_prio.bind(on_release=lambda *_: self._open_region_popup())
        self.prio_row.add_widget(self.lbl_prio)
        self.prio_row.add_widget(self.btn_prio)
        self.opt_card.add_widget(self.prio_row)
        self.root_box.add_widget(self.opt_card)

        # 3. 변경 미리보기 카드
        self.list_card = CardBox(orientation="vertical", padding=dp(10), spacing=dp(6))
        self.list_header = Label(
            text="변경 미리보기  ·  터치로 선택 후 [제외] 가능",
            size_hint_y=None,
            height=dp(22),
            color=TEXT_MUTED,
            halign="left",
            valign="middle",
        )
        self.list_header.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        self.list_card.add_widget(self.list_header)

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4), bar_color=ACCENT)
        self.list_layout = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.list_layout.bind(minimum_height=self.list_layout.setter("height"))
        scroll.add_widget(self.list_layout)
        self.list_card.add_widget(scroll)
        self.root_box.add_widget(self.list_card)

        # 4. 상태 표시줄
        self.status_label = Label(
            text="폴더를 지정한 뒤 [미리보기]를 눌러주세요.",
            size_hint_y=None,
            height=dp(24),
            color=TEXT_MUTED,
            halign="left",
            valign="middle",
        )
        self.status_label.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        self.root_box.add_widget(self.status_label)

        # 5. 하단 액션 바: 미리보기 - 되돌리기 - 적용하기 - 제외 - 중단
        self.btn_row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
        self.btn_preview = BouncyButton(text="미리보기", bg=ACCENT)
        self.btn_undo = BouncyButton(text="되돌리기", bg=SURFACE_ALT, border=BORDER_SUBTLE)
        self.btn_apply = BouncyButton(text="적용하기", bg=SUCCESS, disabled=True)
        self.btn_exclude = BouncyButton(text="제외", bg=SURFACE_ALT, border=BORDER_SUBTLE, disabled=True)
        self.btn_stop = BouncyButton(text="중단", bg=DANGER, disabled=True)

        self.btn_preview.bind(on_release=lambda *_: self._on_preview())
        self.btn_undo.bind(on_release=lambda *_: self._on_undo())
        self.btn_apply.bind(on_release=lambda *_: self._on_apply())
        self.btn_exclude.bind(on_release=lambda *_: self._on_exclude())
        self.btn_stop.bind(on_release=lambda *_: self._on_stop())

        for b in (self.btn_preview, self.btn_undo, self.btn_apply, self.btn_exclude, self.btn_stop):
            self.btn_row.add_widget(b)
        self.root_box.add_widget(self.btn_row)

        # 해상도/화면 회전 반응형 리사이즈 바인딩
        Window.bind(size=self._apply_responsive_layout)
        self._apply_responsive_layout()

        # 첫 실행 시 저장소 권한 자동 확인 및 팝업 요청
        Clock.schedule_once(lambda *_: self._check_storage_permission_on_start(), 0.35)

        return self.root_box

    def _apply_responsive_layout(self, *_args) -> None:
        """화면 해상도와 가로/세로 비율에 맞춰 모든 위젯 크기와 글꼴을 자동 조절합니다."""
        s = self._compute_ui_scale()
        self.ui_scale = s
        is_landscape = Window.width > Window.height * 1.15

        pad = dp(12 * s)
        self.root_box.padding = (pad, dp(10 * s), pad, dp(12 * s))
        self.root_box.spacing = dp(8 * s)

        # 1. 폴더 카드
        row_h = dp(44 * s)
        self.folder_row.height = row_h
        self.folder_card.padding = dp(10 * s)
        self.folder_card.height = row_h + dp(20 * s)
        self.folder_input.font_size = f"{13.5 * s:.1f}sp"
        self.btn_browse.width = dp(92 * s)
        self.btn_browse.font_size = f"{13 * s:.1f}sp"

        # 2. 모드/옵션 카드 (가로 모드에서는 칩 4개를 1줄로 배치해 미리보기 영역 극대화)
        mode_h = dp(40 * s)
        self.mode_bar.height = mode_h
        self.btn_mode_dat.font_size = f"{13 * s:.1f}sp"
        self.btn_mode_clean.font_size = f"{13 * s:.1f}sp"

        if is_landscape:
            self.chk_grid.cols = 4
            chip_h = dp(34 * s)
            self.chk_grid.height = chip_h
        else:
            self.chk_grid.cols = 2
            chip_h = dp(34 * s)
            self.chk_grid.height = chip_h * 2 + dp(6 * s)

        for chip in (self.chk_recursive, self.chk_arcade, self.chk_extra, self.chk_fallback):
            chip.font_size = f"{12 * s:.1f}sp"

        prio_h = dp(34 * s)
        self.prio_row.height = prio_h
        self.lbl_prio.font_size = f"{12 * s:.1f}sp"
        self.btn_prio.width = dp(86 * s)
        self.btn_prio.font_size = f"{12 * s:.1f}sp"

        self.opt_card.padding = dp(10 * s)
        self.opt_card.spacing = dp(7 * s)
        self.opt_card.height = mode_h + self.chk_grid.height + prio_h + dp(34 * s)

        # 3. 미리보기 헤더 & 상태줄
        self.list_header.height = dp(20 * s)
        self.list_header.font_size = f"{11.5 * s:.1f}sp"
        self.status_label.height = dp(24 * s)
        self.status_label.font_size = f"{12 * s:.1f}sp"

        # 4. 하단 버튼 바
        self.btn_row.height = dp(46 * s)
        btn_fs = f"{(12.2 if Window.width / max(dp(1), 1.0) < 370 else 13.0) * s:.1f}sp"
        for b in (self.btn_preview, self.btn_undo, self.btn_apply, self.btn_exclude, self.btn_stop):
            b.font_size = btn_fs

    def _check_storage_permission_on_start(self) -> None:
        if platform != "android":
            return
        request_android_legacy_permissions()
        if not has_android_all_files_permission():
            self._show_permission_popup()

    def _show_permission_popup(self) -> None:
        if self._perm_popup is not None:
            return
        s = self.ui_scale
        modal = ModalView(
            size_hint=(0.88, None),
            height=dp(230 * s),
            background="",
            background_color=(0, 0, 0, 0),
            overlay_color=(0, 0, 0, 0.72),
            auto_dismiss=True,
        )
        card = CardBox(
            orientation="vertical",
            bg=SURFACE,
            border=ACCENT,
            radius=16,
            padding=dp(18 * s),
            spacing=dp(12 * s),
        )
        title = Label(
            text="모든 파일 접근 권한 필요",
            size_hint_y=None,
            height=dp(28 * s),
            color=TEXT_MAIN,
            font_size=f"{16 * s:.1f}sp",
            bold=True,
            halign="left",
            valign="middle",
        )
        title.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        desc = Label(
            text="ROM 폴더를 탐색하고 파일 이름을 변경하려면 Android 설정에서 '모든 파일에 대한 액세스'를 허용해야 합니다.",
            color=TEXT_MUTED,
            font_size=f"{13 * s:.1f}sp",
            halign="left",
            valign="middle",
        )
        desc.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))

        btns = BoxLayout(size_hint_y=None, height=dp(44 * s), spacing=dp(8 * s))
        btn_later = BouncyButton(text="나중에", bg=SURFACE_ALT, border=BORDER_SUBTLE, font_size=f"{13 * s:.1f}sp")
        btn_allow = BouncyButton(text="권한 허용하기", bg=ACCENT, font_size=f"{13 * s:.1f}sp")

        def _close(*_):
            modal.dismiss()

        def _open_settings(*_):
            modal.dismiss()
            open_android_all_files_settings()

        btn_later.bind(on_release=_close)
        btn_allow.bind(on_release=_open_settings)
        btns.add_widget(btn_later)
        btns.add_widget(btn_allow)

        card.add_widget(title)
        card.add_widget(desc)
        card.add_widget(btns)
        modal.add_widget(card)
        modal.bind(on_dismiss=lambda *_: setattr(self, "_perm_popup", None))
        self._perm_popup = modal
        modal.open()

    def _on_browse_folder(self) -> None:
        if platform == "android":
            if not has_android_all_files_permission():
                self._show_permission_popup()
                return
            self._launch_android_folder_picker()
            return
        cur = Path(self.folder_input.text.strip())
        modal = FolderBrowserModal(
            initial_path=cur,
            on_select=self._on_folder_picked,
            scale=self.ui_scale,
        )
        modal.open()

    def _launch_android_folder_picker(self) -> bool:
        """Android 기본 시스템 파일 관리자(ACTION_OPEN_DOCUMENT_TREE)를 UI 스레드에서 실행합니다."""
        try:
            from android import activity as android_activity
            from jnius import autoclass

            if not self._saf_bound:
                android_activity.bind(on_activity_result=self._on_android_activity_result)
                self._saf_bound = True

            Intent = autoclass("android.content.Intent")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            m_activity = PythonActivity.mActivity

            intent = Intent()
            intent.setAction("android.intent.action.OPEN_DOCUMENT_TREE")
            intent.addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION
                | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            )

            def _start_picker():
                try:
                    m_activity.startActivityForResult(intent, REQUEST_CODE_OPEN_TREE)
                except Exception as inner_exc:  # noqa: BLE001
                    msg = str(inner_exc)
                    Clock.schedule_once(lambda *_: setattr(self.status_label, "text", f"파일 관리자 실행 오류: {msg}"))

            try:
                from android.runnable import run_on_ui_thread

                run_on_ui_thread(_start_picker)()
            except Exception:  # noqa: BLE001
                _start_picker()

            self.status_label.text = "안드로이드 기본 파일 관리자를 여는 중..."
            return True
        except Exception as exc:  # noqa: BLE001
            self.status_label.text = f"기본 파일 관리자 열기 실패: {exc}"
            return False

    def _on_android_activity_result(self, request_code: int, result_code: int, intent) -> None:
        if request_code != REQUEST_CODE_OPEN_TREE:
            return
        # Activity.RESULT_OK == -1
        if result_code != -1 or intent is None:
            return
        try:
            data_uri = intent.getData()
            if data_uri is None:
                return
            uri_str = str(data_uri.toString())
            picked = _tree_uri_to_local_path(uri_str)
            if picked is not None:
                Clock.schedule_once(lambda *_: self._on_folder_picked(picked))
            else:
                Clock.schedule_once(
                    lambda *_: setattr(
                        self.status_label,
                        "text",
                        "로컬 저장소(내장 메모리 또는 SD카드)의 폴더를 선택해 주세요.",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            err_msg = str(exc)
            Clock.schedule_once(lambda *_: setattr(self.status_label, "text", f"폴더 경로 변환 오류: {err_msg}"))

    def _on_folder_picked(self, selected: Path) -> None:
        self.folder_input.text = str(selected)
        self.status_label.text = f"폴더 지정됨: {selected}"

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        if mode == "dat":
            self.btn_mode_dat.bg_color = list(ACCENT)
            self.btn_mode_dat.color = TEXT_MAIN
            self.btn_mode_clean.bg_color = list(INPUT_BG)
            self.btn_mode_clean.color = TEXT_MUTED
        else:
            self.btn_mode_dat.bg_color = list(INPUT_BG)
            self.btn_mode_dat.color = TEXT_MUTED
            self.btn_mode_clean.bg_color = list(ACCENT)
            self.btn_mode_clean.color = TEXT_MAIN

    def _prio_summary(self) -> str:
        return "선호 국가: " + " > ".join(self.region_priority[:5]) + " ..."

    def _open_region_popup(self) -> None:
        working = list(self.region_priority)
        selected_idx = [0]
        s = self.ui_scale

        modal = ModalView(
            size_hint=(0.92, 0.82),
            background="",
            background_color=(0, 0, 0, 0),
            overlay_color=(0, 0, 0, 0.72),
        )
        card = CardBox(
            orientation="vertical",
            bg=SURFACE,
            border=BORDER_SUBTLE,
            radius=16,
            padding=dp(14 * s),
            spacing=dp(8 * s),
        )
        title = Label(
            text="국가/지역 선호도 정렬",
            size_hint_y=None,
            height=dp(28 * s),
            color=TEXT_MAIN,
            font_size=f"{15.5 * s:.1f}sp",
            bold=True,
            halign="left",
            valign="middle",
        )
        title.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        card.add_widget(title)

        scroll = ScrollView(do_scroll_x=False)
        rows_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5 * s))
        rows_box.bind(minimum_height=rows_box.setter("height"))
        scroll.add_widget(rows_box)
        card.add_widget(scroll)

        def _render():
            rows_box.clear_widgets()
            for idx, reg in enumerate(working):
                is_sel = idx == selected_idx[0]
                btn = BouncyButton(
                    text=f"{idx + 1}.  {reg}",
                    bg=ACCENT_SOFT if is_sel else INPUT_BG,
                    border=ACCENT if is_sel else BORDER_SUBTLE,
                    radius=9,
                    size_hint_y=None,
                    height=dp(38 * s),
                    font_size=f"{13 * s:.1f}sp",
                )
                btn.bind(on_release=lambda _b, i=idx: _select(i))
                rows_box.add_widget(btn)

        def _select(i: int):
            selected_idx[0] = i
            _render()

        def _move(delta: int):
            i = selected_idx[0]
            t = i + delta
            if 0 <= t < len(working):
                working[i], working[t] = working[t], working[i]
                selected_idx[0] = t
                _render()

        ctrl = BoxLayout(size_hint_y=None, height=dp(44 * s), spacing=dp(6 * s))
        btn_up = BouncyButton(text="▲ 위로", bg=SURFACE_ALT, border=BORDER_SUBTLE, font_size=f"{13 * s:.1f}sp")
        btn_dn = BouncyButton(text="▼ 아래로", bg=SURFACE_ALT, border=BORDER_SUBTLE, font_size=f"{13 * s:.1f}sp")
        btn_ok = BouncyButton(text="적용", bg=SUCCESS, font_size=f"{13 * s:.1f}sp")
        btn_up.bind(on_release=lambda *_: _move(-1))
        btn_dn.bind(on_release=lambda *_: _move(1))

        def _save(*_):
            self.region_priority = list(working)
            self.lbl_prio.text = self._prio_summary()
            modal.dismiss()

        btn_ok.bind(on_release=_save)
        for b in (btn_up, btn_dn, btn_ok):
            ctrl.add_widget(b)
        card.add_widget(ctrl)
        modal.add_widget(card)
        _render()
        modal.open()

    def _set_busy(self, busy: bool) -> None:
        self.btn_preview.disabled = busy
        self.btn_undo.disabled = busy
        self.btn_browse.disabled = busy
        self.btn_stop.disabled = not busy
        if busy:
            self.btn_apply.disabled = True
            self.btn_exclude.disabled = True

    def _on_stop(self) -> None:
        self.stop_event.set()
        self.status_label.text = "작업 중단 요청 중..."

    def _on_preview(self) -> None:
        if platform == "android" and not has_android_all_files_permission():
            self._show_permission_popup()
            return
        folder = Path(self.folder_input.text.strip())
        if not folder.is_dir():
            self.status_label.text = f"오류: 폴더를 찾을 수 없습니다 ({folder})"
            return

        files = core.collect_target_files(
            folder,
            recursive=self.chk_recursive.active,
            extensions=core.DEFAULT_ROM_EXTENSIONS,
            all_files=False,
        )
        if not files:
            self.status_label.text = "대상 ROM 파일이 없습니다. 폴더 경로를 확인해 주세요."
            return

        self.list_layout.clear_widgets()
        self.row_widgets = []
        self.plans = []
        self.excluded_count = 0
        self.current_folder = folder
        self.stop_event.clear()
        self._set_busy(True)
        self.btn_exclude.text = "제외"
        self.status_label.text = f"분석 시작... (총 {len(files)}개 파일)"

        mode = self.mode
        skip_arcade = self.chk_arcade.active
        keep_extra = self.chk_extra.active
        fallback_clean = self.chk_fallback.active
        region_prio = list(self.region_priority)

        def _worker():
            try:
                dat_index: Optional[core.DatIndex] = None
                if mode == "dat":
                    cache_dir = Path(self.user_data_dir) / "dat_cache"
                    mgr = core.GitHubDatManager(cache_dir=cache_dir)
                    auto_paths = mgr.prepare_dats_for_files(
                        files=files,
                        root_folder=folder,
                        skip_arcade=skip_arcade,
                        status_callback=lambda m: Clock.schedule_once(lambda *_: setattr(self.status_label, "text", m)),
                    )
                    dat_index = core.DatIndex()
                    if auto_paths:
                        Clock.schedule_once(
                            lambda *_: setattr(self.status_label, "text", f"DAT {len(auto_paths)}개 색인 중...")
                        )
                        dat_index.load(auto_paths)

                plans = core.build_plans(
                    files=files,
                    mode=mode,
                    dat_index=dat_index,
                    regions=region_prio,
                    keep_extra_tags=keep_extra,
                    fallback_clean=fallback_clean,
                    root_folder=folder,
                    skip_arcade=skip_arcade,
                    progress_callback=lambda i, t, n: Clock.schedule_once(
                        lambda *_: setattr(self.status_label, "text", f"[{i}/{t}] {n}")
                    ),
                    stop_event=self.stop_event,
                )
                Clock.schedule_once(lambda *_: self._finish_preview(plans, None))
            except Exception as exc:  # noqa: BLE001
                Clock.schedule_once(lambda *_dt, err=exc: self._finish_preview([], err))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_preview(self, plans: List[core.RenamePlan], error: Optional[Exception]) -> None:
        self._set_busy(False)
        if error is not None:
            self.status_label.text = f"오류: {error}"
            return

        self.plans = plans
        assert self.current_folder is not None
        changed_plans = [p for p in plans if p.changed]
        fs = round(12.5 * self.ui_scale, 1)
        for p in changed_plans:
            rel_parent = str(p.src.parent.relative_to(self.current_folder))
            row = PreviewRow(p, rel_parent, on_toggle=self._sync_selection_buttons, font_sp=fs)
            self.row_widgets.append(row)
            self.list_layout.add_widget(row)

        has_changes = len(changed_plans) > 0
        self.btn_apply.disabled = not has_changes
        self.btn_exclude.disabled = not has_changes
        self.btn_exclude.text = "제외"
        self.status_label.text = f"미리보기 완료: 총 {len(plans)}개 중 {len(changed_plans)}개 변경 예정"

    def _sync_selection_buttons(self) -> None:
        sel_count = sum(1 for r in self.row_widgets if r.selected)
        self.btn_exclude.text = f"제외({sel_count})" if sel_count else "제외"

    def _on_exclude(self) -> None:
        to_remove = [r for r in self.row_widgets if r.selected]
        if not to_remove:
            self.status_label.text = "제외할 항목을 먼저 터치해 선택해 주세요."
            return
        removed_ids = {id(r.plan) for r in to_remove}
        for r in to_remove:
            self.list_layout.remove_widget(r)
            self.row_widgets.remove(r)
        self.plans = [p for p in self.plans if id(p) not in removed_ids]
        self.excluded_count += len(removed_ids)
        remaining = sum(1 for p in self.plans if p.changed)
        self.btn_apply.disabled = remaining == 0
        self.btn_exclude.disabled = remaining == 0
        self.btn_exclude.text = "제외"
        self.status_label.text = f"{len(to_remove)}개 제외됨 — 남은 변경 예정: {remaining}개"

    def _on_apply(self) -> None:
        if not self.plans or self.current_folder is None:
            return
        try:
            log_path = core.execute_plans(self.plans, log_dir=self.current_folder)
        except Exception as exc:  # noqa: BLE001
            self.status_label.text = f"변경 실패: {exc}"
            return
        changed = sum(1 for p in self.plans if p.changed)
        self.plans = []
        self.row_widgets = []
        self.list_layout.clear_widgets()
        self.btn_apply.disabled = True
        self.btn_exclude.disabled = True
        self.btn_exclude.text = "제외"
        self.status_label.text = f"완료! {changed}개 변경됨 (복구 로그: {log_path.name if log_path else '-'})"

    def _on_undo(self) -> None:
        if platform == "android" and not has_android_all_files_permission():
            self._show_permission_popup()
            return
        folder = Path(self.folder_input.text.strip())
        if not folder.is_dir():
            self.status_label.text = "먼저 대상 폴더 경로를 지정해 주세요."
            return
        logs = sorted(folder.glob("rename_log_*.json"), reverse=True)
        if not logs:
            self.status_label.text = "해당 폴더에 복구 로그(rename_log_*.json)가 없습니다."
            return
        try:
            restored = core.undo_renames(logs[0], apply=True)
        except Exception as exc:  # noqa: BLE001
            self.status_label.text = f"복구 실패: {exc}"
            return
        self.status_label.text = f"최근 로그({logs[0].name})로 {restored}개 파일명 복구 완료!"


if __name__ == "__main__":
    ScrapScopeApp().run()

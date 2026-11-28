#!/usr/bin/env python3
"""
Scrap Scope — Android (Kivy) UI
GitHub 자동 DAT 다운로드, ZIP 헤더 고속 해시 매칭, 국가별 이름 정리,
국가 선호도 정렬, 다중 선택 제외 및 되돌리기(Undo)를 지원합니다.
"""

from __future__ import annotations

import os
import threading
import traceback
from pathlib import Path
from typing import List, Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform

_CORE_IMPORT_ERROR: Optional[str] = None
try:
    import renamer_core as core
except Exception:
    core = None  # type: ignore[assignment]
    _CORE_IMPORT_ERROR = traceback.format_exc()

# 다크 테마 색상
BG_COLOR = (0.071, 0.082, 0.110, 1)       # #12151C
SURFACE = (0.106, 0.125, 0.169, 1)        # #1B202B
SURFACE_ALT = (0.133, 0.157, 0.212, 1)    # #222836
INPUT_BG = (0.078, 0.094, 0.129, 1)       # #141821
ACCENT = (0.231, 0.510, 0.965, 1)         # #3B82F6
SUCCESS = (0.063, 0.725, 0.506, 1)        # #10B981
DANGER = (0.863, 0.278, 0.278, 1)         # #DC4747
TEXT_MAIN = (0.902, 0.925, 0.961, 1)      # #E6ECF5
TEXT_MUTED = (0.604, 0.647, 0.722, 1)     # #9AA5B8
ROW_SELECTED = (0.153, 0.231, 0.369, 1)   # #273B5E

Window.clearcolor = BG_COLOR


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
        # Android / Samsung One UI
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
        # Linux / Desktop fallback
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

    # 고정 경로에 없을 경우 /system/fonts 내 한글/CJK 폰트 자동 탐색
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


def request_android_storage_permission() -> None:
    """Android 저장소 권한 및 Android 11+ 전체 파일 접근 권한을 요청합니다."""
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
    """Android 11 이상에서 ROM 폴더 접근을 위한 '모든 파일에 대한 액세스' 설정 화면을 엽니다."""
    if platform != "android":
        return
    try:
        from jnius import autoclass
        Build = autoclass("android.os.Build")
        if Build.VERSION.SDK_INT >= 30:
            Environment = autoclass("android.os.Environment")
            if not Environment.isExternalStorageManager():
                Intent = autoclass("android.content.Intent")
                Settings = autoclass("android.provider.Settings")
                Uri = autoclass("android.net.Uri")
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                activity = PythonActivity.mActivity
                uri = Uri.parse(f"package:{activity.getPackageName()}")
                intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, uri)
                activity.startActivity(intent)
    except Exception:  # noqa: BLE001
        pass


class CardBox(BoxLayout):
    def __init__(self, bg=SURFACE, radius=10, **kwargs):
        super().__init__(**kwargs)
        self._bg_color = bg
        self._radius = radius
        with self.canvas.before:
            self._color_instr = Color(*self._bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(self._radius)])
        self.bind(pos=self._sync_bg, size=self._sync_bg)

    def _sync_bg(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size


class FlatButton(Button):
    def __init__(self, bg=SURFACE_ALT, fg=TEXT_MAIN, **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ""
        self.background_down = ""
        self.background_disabled_normal = ""
        self.background_color = bg
        self.color = fg
        self.bold = True


class PreviewRow(Button):
    def __init__(self, plan: core.RenamePlan, rel_folder: str, on_toggle, **kwargs):
        super().__init__(**kwargs)
        self.plan = plan
        self.selected = False
        self._on_toggle = on_toggle
        self.size_hint_y = None
        self.height = dp(64)
        self.halign = "left"
        self.valign = "middle"
        self.padding = (dp(10), dp(8))
        self.background_normal = ""
        self.background_down = ""
        self.background_color = INPUT_BG
        self.color = TEXT_MAIN
        self.font_size = "13sp"
        self.text = f"[{rel_folder}] {plan.src.name}\n  -> {plan.dst.name}  ({plan.reason})"
        self.bind(width=self._update_text_size, texture_size=self._update_height)
        self.bind(on_release=self._handle_press)

    def _update_text_size(self, *_args):
        self.text_size = (max(dp(100), self.width - dp(20)), None)

    def _update_height(self, *_args):
        self.height = max(dp(64), self.texture_size[1] + dp(16))

    def _handle_press(self, *_args):
        self.selected = not self.selected
        self.background_color = ROW_SELECTED if self.selected else INPUT_BG
        self._on_toggle()


class ScrapScopeApp(App):
    title = "Scrap Scope"

    def build(self):
        _configure_ssl_certs()
        _register_korean_font()
        if _CORE_IMPORT_ERROR is not None:
            return self._build_error_view(_CORE_IMPORT_ERROR)
        try:
            return self._build_main_ui()
        except Exception:
            return self._build_error_view(traceback.format_exc())

    def _build_error_view(self, err_text: str):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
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

    def _build_main_ui(self):
        request_android_storage_permission()

        self.plans: List[core.RenamePlan] = []
        self.row_widgets: List[PreviewRow] = []
        self.excluded_count: int = 0
        self.region_priority: List[str] = list(core.DEFAULT_REGION_PRIORITY)
        self.stop_event = threading.Event()
        self.current_folder: Optional[Path] = None
        self.mode: str = "dat"

        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))

        # 1. 폴더 입력 카드
        folder_card = CardBox(orientation="vertical", size_hint_y=None, height=dp(116), padding=dp(10), spacing=dp(6))
        row_f1 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        default_dir = "/storage/emulated/0/ROMs" if platform == "android" else str(Path.home())
        self.folder_input = TextInput(
            text=default_dir,
            multiline=False,
            background_normal="",
            background_active="",
            background_color=INPUT_BG,
            foreground_color=TEXT_MAIN,
            cursor_color=TEXT_MAIN,
            hint_text="ROM 폴더 경로 (예: /storage/emulated/0/ROMs)",
            padding=(dp(10), dp(10)),
        )
        row_f1.add_widget(self.folder_input)
        if platform == "android":
            btn_perm = FlatButton(text="저장소 권한", bg=ACCENT, size_hint_x=None, width=dp(96))
            btn_perm.bind(on_release=lambda *_: open_android_all_files_settings())
            row_f1.add_widget(btn_perm)
        folder_card.add_widget(row_f1)

        # 빠른 경로 프리셋
        row_preset = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
        for label, path_val in (
            ("내장 ROMs", "/storage/emulated/0/ROMs"),
            ("내장 Roms", "/storage/emulated/0/Roms"),
            ("Download", "/storage/emulated/0/Download"),
        ):
            b = FlatButton(text=label, bg=SURFACE_ALT, font_size="12sp")
            b.bind(on_release=lambda _btn, pv=path_val: setattr(self.folder_input, "text", pv))
            row_preset.add_widget(b)
        folder_card.add_widget(row_preset)
        root.add_widget(folder_card)

        # 2. 모드 및 옵션 카드
        opt_card = CardBox(orientation="vertical", size_hint_y=None, height=dp(136), padding=dp(10), spacing=dp(6))
        mode_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
        self.btn_mode_dat = FlatButton(text="DAT 해시 매칭 (자동 DAT)", bg=ACCENT, font_size="13sp")
        self.btn_mode_clean = FlatButton(text="오프라인 정리 (clean)", bg=SURFACE_ALT, font_size="13sp")
        self.btn_mode_dat.bind(on_release=lambda *_: self._set_mode("dat"))
        self.btn_mode_clean.bind(on_release=lambda *_: self._set_mode("clean"))
        mode_row.add_widget(self.btn_mode_dat)
        mode_row.add_widget(self.btn_mode_clean)
        opt_card.add_widget(mode_row)

        chk_grid = GridLayout(cols=2, size_hint_y=None, height=dp(52), spacing=dp(4))
        self.chk_recursive = self._make_checkbox(chk_grid, "하위 폴더 포함", True)
        self.chk_arcade = self._make_checkbox(chk_grid, "아케이드 보호(fbneo/mame)", True)
        self.chk_extra = self._make_checkbox(chk_grid, "부가 태그 유지((En) 등)", False)
        self.chk_fallback = self._make_checkbox(chk_grid, "실패 시 clean 정리", True)
        opt_card.add_widget(chk_grid)

        prio_row = BoxLayout(size_hint_y=None, height=dp(32), spacing=dp(6))
        self.lbl_prio = Label(
            text=self._prio_summary(),
            color=TEXT_MUTED,
            font_size="12sp",
            halign="left",
            valign="middle",
        )
        self.lbl_prio.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        btn_prio = FlatButton(text="국가 순서", bg=SURFACE_ALT, size_hint_x=None, width=dp(88), font_size="12sp")
        btn_prio.bind(on_release=lambda *_: self._open_region_popup())
        prio_row.add_widget(self.lbl_prio)
        prio_row.add_widget(btn_prio)
        opt_card.add_widget(prio_row)
        root.add_widget(opt_card)

        # 3. 변경 미리보기 리스트 (변경되는 파일만 표시, 터치로 다중 선택 후 제외)
        list_card = CardBox(orientation="vertical", padding=dp(8), spacing=dp(4))
        list_header = Label(
            text="변경 미리보기 (터치하여 다중 선택 후 [제외] 가능)",
            size_hint_y=None,
            height=dp(24),
            color=TEXT_MUTED,
            font_size="12sp",
            halign="left",
            valign="middle",
        )
        list_header.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        list_card.add_widget(list_header)

        scroll = ScrollView(do_scroll_x=False)
        self.list_layout = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self.list_layout.bind(minimum_height=self.list_layout.setter("height"))
        scroll.add_widget(self.list_layout)
        list_card.add_widget(scroll)
        root.add_widget(list_card)

        # 4. 상태 표시줄
        self.status_label = Label(
            text="폴더 경로를 확인한 뒤 [미리보기]를 눌러주세요.",
            size_hint_y=None,
            height=dp(26),
            color=TEXT_MUTED,
            font_size="12sp",
            halign="left",
            valign="middle",
        )
        self.status_label.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        root.add_widget(self.status_label)

        # 5. 하단 액션 버튼 바: 미리보기 - 되돌리기 - 적용하기 - 제외 - 중단
        btn_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        self.btn_preview = FlatButton(text="미리보기", bg=ACCENT, font_size="13sp")
        self.btn_undo = FlatButton(text="되돌리기", bg=SURFACE_ALT, font_size="13sp")
        self.btn_apply = FlatButton(text="적용하기", bg=SUCCESS, font_size="13sp", disabled=True)
        self.btn_exclude = FlatButton(text="제외", bg=SURFACE_ALT, font_size="13sp", disabled=True)
        self.btn_stop = FlatButton(text="중단", bg=DANGER, font_size="13sp", disabled=True)

        self.btn_preview.bind(on_release=lambda *_: self._on_preview())
        self.btn_undo.bind(on_release=lambda *_: self._on_undo())
        self.btn_apply.bind(on_release=lambda *_: self._on_apply())
        self.btn_exclude.bind(on_release=lambda *_: self._on_exclude())
        self.btn_stop.bind(on_release=lambda *_: self._on_stop())

        for b in (self.btn_preview, self.btn_undo, self.btn_apply, self.btn_exclude, self.btn_stop):
            btn_row.add_widget(b)
        root.add_widget(btn_row)

        return root

    def _make_checkbox(self, parent: GridLayout, label_text: str, active: bool) -> CheckBox:
        box = BoxLayout(spacing=dp(4))
        cb = CheckBox(active=active, size_hint_x=None, width=dp(28))
        lbl = Label(text=label_text, color=TEXT_MAIN, font_size="12sp", halign="left", valign="middle")
        lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        box.add_widget(cb)
        box.add_widget(lbl)
        parent.add_widget(box)
        return cb

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.btn_mode_dat.background_color = ACCENT if mode == "dat" else SURFACE_ALT
        self.btn_mode_clean.background_color = ACCENT if mode == "clean" else SURFACE_ALT

    def _prio_summary(self) -> str:
        return "선호 국가: " + " > ".join(self.region_priority[:5]) + " ..."

    def _open_region_popup(self) -> None:
        working = list(self.region_priority)
        selected_idx = [0]

        content = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        scroll = ScrollView()
        rows_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        rows_box.bind(minimum_height=rows_box.setter("height"))
        scroll.add_widget(rows_box)
        content.add_widget(scroll)

        def _render():
            rows_box.clear_widgets()
            for idx, reg in enumerate(working):
                bg = ACCENT if idx == selected_idx[0] else INPUT_BG
                btn = FlatButton(text=f"{idx + 1}. {reg}", bg=bg, size_hint_y=None, height=dp(36))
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

        ctrl = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        btn_up = FlatButton(text="위로", bg=SURFACE_ALT)
        btn_dn = FlatButton(text="아래로", bg=SURFACE_ALT)
        btn_ok = FlatButton(text="적용", bg=SUCCESS)
        btn_up.bind(on_release=lambda *_: _move(-1))
        btn_dn.bind(on_release=lambda *_: _move(1))
        ctrl.add_widget(btn_up)
        ctrl.add_widget(btn_dn)
        ctrl.add_widget(btn_ok)
        content.add_widget(ctrl)

        popup = Popup(title="국가/지역 선호도 정렬", content=content, size_hint=(0.9, 0.8))

        def _save(*_):
            self.region_priority = list(working)
            self.lbl_prio.text = self._prio_summary()
            popup.dismiss()

        btn_ok.bind(on_release=_save)
        _render()
        popup.open()

    def _set_busy(self, busy: bool) -> None:
        self.btn_preview.disabled = busy
        self.btn_undo.disabled = busy
        self.btn_stop.disabled = not busy
        if busy:
            self.btn_apply.disabled = True
            self.btn_exclude.disabled = True

    def _on_stop(self) -> None:
        self.stop_event.set()
        self.status_label.text = "작업 중단 요청 중..."

    def _on_preview(self) -> None:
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
            self.status_label.text = "대상 ROM 파일이 없습니다. 저장소 권한을 확인해 주세요."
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
                        Clock.schedule_once(lambda *_: setattr(self.status_label, "text", f"DAT {len(auto_paths)}개 색인 중..."))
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
        for p in changed_plans:
            rel_parent = str(p.src.parent.relative_to(self.current_folder))
            row = PreviewRow(p, rel_parent, on_toggle=self._sync_selection_buttons)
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
        folder = Path(self.folder_input.text.strip())
        if not folder.is_dir():
            self.status_label.text = "먼저 대상 폴더 경로를 입력해 주세요."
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

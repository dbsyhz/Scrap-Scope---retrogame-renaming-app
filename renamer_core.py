#!/usr/bin/env python3
"""
ScreenScraper ROM Renamer (screenscraper_renamer.py)

폴더 및 하위 폴더 내 게임(ROM) 파일 이름을 ScreenScraper(Skraper, ES-DE, Batocera, RetroBat 등)가
정확하게 인식·수집할 수 있는 표준 게임명으로 일괄 변경하는 도구입니다.

실행 방법:
  - 더블클릭 (인자 없이 실행) 또는 --gui 옵션: 그래픽 창(GUI) 모드로 실행
  - 명령줄(CLI) 인자 전달 시: 콘솔 일괄 처리 모드로 실행

주요 특징:
  - 하위 폴더까지 기본 탐색 (폴더별 경로 표시 및 시스템 자동 감지 지원)
  - 같은 게임이라도 국가/지역이 다르면 (USA), (Japan), (Korea), (Europe) 등 국가를 인식하여 구분 저장
  - 3가지 모드 지원:
      1. clean : 오프라인 파일명 정리 (번호 접두사, 덤프/사이트 태그 제거, No-Intro 국가 태그 표준화)
      2. dat   : No-Intro / Redump / TOSEC 등 Logiqx XML(.dat) 해시(CRC32/MD5/SHA1) 매칭 (오프라인 최고 정확도)
      3. api   : ScreenScraper API v2(jeuInfos.php / jeuRecherche.php) 직접 조회 (개발자 계정 필요)
  - 기본값은 미리보기(Dry-run)이며, 변경 시 자동 복구 로그(JSON)를 저장해 언제든 되돌릴 수 있습니다.
  - 외부 라이브러리 설치 없이 Python 3 표준 라이브러리만으로 동작합니다.
"""

from __future__ import annotations

import argparse
try:
    import bz2
except ImportError:
    bz2 = None  # type: ignore[assignment]
import difflib
import gzip
import hashlib
import html
import json
try:
    import lzma
    _LZMA_ERRORS: Tuple[type, ...] = (lzma.LZMAError,)
except ImportError:
    lzma = None  # type: ignore[assignment]
    _LZMA_ERRORS = ()
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# ScreenScraper API v2 엔드포인트
SS_API_BASE = "https://api.screenscraper.fr/api2"
SS_JEU_INFOS_URL = f"{SS_API_BASE}/jeuInfos.php"
SS_JEU_RECHERCHE_URL = f"{SS_API_BASE}/jeuRecherche.php"

# 자주 사용하는 ScreenScraper 시스템 ID 매핑 (systemeid)
SYSTEM_IDS: Dict[str, int] = {
    "md": 1,
    "megadrive": 1,
    "genesis": 1,
    "sms": 2,
    "mastersystem": 2,
    "nes": 3,
    "fc": 3,
    "famicom": 3,
    "snes": 4,
    "sfc": 4,
    "superfamicom": 4,
    "gb": 9,
    "gameboy": 9,
    "gameboycolor": 10,
    "gameboyadvance": 12,
    "gbc": 10,
    "gba": 12,
    "gc": 13,
    "gamecube": 13,
    "n64": 14,
    "nds": 15,
    "wii": 16,
    "3ds": 17,
    "gg": 21,
    "gamegear": 21,
    "saturn": 22,
    "dc": 23,
    "dreamcast": 23,
    "pce": 31,
    "pcengine": 31,
    "tg16": 31,
    "ps1": 57,
    "psx": 57,
    "ps2": 58,
    "psp": 61,
    "ps3": 59,
    "psvita": 62,
    "mame": 75,
    "arcade": 75,
    "fbneo": 75,
    "neogeo": 142,
    "ngp": 25,
    "ngpc": 82,
    "wonderswan": 45,
    "wsc": 46,
    "msx": 113,
    "msx2": 116,
    "dos": 135,
    "scummvm": 123,
    "switch": 225,
    "wiiu": 18,
    "virtualboy": 11,
    "vb": 11,
    "fds": 106,
    "segacd": 20,
    "megacd": 20,
    "sega32x": 19,
    "32x": 19,
    "3do": 29,
    "atari2600": 26,
    "atari5200": 40,
    "atari7800": 41,
    "atarilynx": 28,
    "lynx": 28,
    "atarijaguar": 27,
    "jaguar": 27,
    "atarist": 42,
    "c64": 66,
    "amiga": 64,
    "zxspectrum": 76,
    "amstradcpc": 65,
    "pc98": 208,
    "x68000": 79,
    "pcfx": 72,
    "colecovision": 48,
    "intellivision": 115,
    "vectrex": 102,
    "pokemini": 211,
    "xbox": 32,
    "xbox360": 33,
    "mame2003": 75,
    "mame2003p": 75,
    "fba": 75,
}

# GitHub libretro-database 원격 DAT 기본 URL
LIBRETRO_DAT_RAW_BASE = "https://raw.githubusercontent.com/libretro/libretro-database/master"

# 파일명을 바꾸면 에뮬레이터 실행이 깨지는 아케이드 폴더명 (기본 보호 대상)
ARCADE_FOLDER_NAMES = {
    "fbneo", "fba", "fbalpha", "mame", "mame2003", "mame2003p", "mame2003plus",
    "mame2010", "mame2016", "arcade", "neogeo", "cps", "cps1", "cps2", "cps3",
    "naomi", "atomiswave", "daphne", "hbmame",
}

# 절대 이름을 바꾸면 안 되는 프론트엔드/OS 시스템 파일
IGNORED_METADATA_FILES = {
    "gamelist.xml", "desktop.ini", "thumbs.db", ".ds_store", "neogeo.zip",
}

# ES-DE 표준 미디어 폴더명 (ROM 스캔 시 자동 제외)
ESDE_MEDIA_DIRS = {
    "downloaded_media", "3dboxes", "backcovers", "covers", "custom", "fanart",
    "manuals", "marquees", "miximages", "physicalmedia",
    "screenshots", "titlescreens", "videos", "dat_cache",
}

# 기종 단축명/폴더명 -> libretro-database GitHub 내 .dat 상대 경로 후보 목록
SYSTEM_DAT_PATHS: Dict[str, List[str]] = {
    # Nintendo
    "nes": [
        "metadat/no-intro/Nintendo - Nintendo Entertainment System.dat",
        "dat/Nintendo - Nintendo Entertainment System.dat",
    ],
    "fc": ["metadat/no-intro/Nintendo - Nintendo Entertainment System.dat"],
    "famicom": ["metadat/no-intro/Nintendo - Nintendo Entertainment System.dat"],
    "fds": ["metadat/no-intro/Nintendo - Family Computer Disk System.dat"],
    "snes": ["metadat/no-intro/Nintendo - Super Nintendo Entertainment System.dat"],
    "sfc": ["metadat/no-intro/Nintendo - Super Nintendo Entertainment System.dat"],
    "superfamicom": ["metadat/no-intro/Nintendo - Super Nintendo Entertainment System.dat"],
    "gb": ["metadat/no-intro/Nintendo - Game Boy.dat"],
    "gameboy": ["metadat/no-intro/Nintendo - Game Boy.dat"],
    "gbc": ["metadat/no-intro/Nintendo - Game Boy Color.dat"],
    "gameboycolor": ["metadat/no-intro/Nintendo - Game Boy Color.dat"],
    "gba": ["metadat/no-intro/Nintendo - Game Boy Advance.dat"],
    "gameboyadvance": ["metadat/no-intro/Nintendo - Game Boy Advance.dat"],
    "n64": ["metadat/no-intro/Nintendo - Nintendo 64.dat"],
    "nds": ["metadat/no-intro/Nintendo - Nintendo DS.dat"],
    "3ds": ["metadat/no-intro/Nintendo - Nintendo 3DS.dat"],
    "gc": ["metadat/redump/Nintendo - GameCube.dat"],
    "gamecube": ["metadat/redump/Nintendo - GameCube.dat"],
    "wii": ["metadat/redump/Nintendo - Wii.dat"],
    "vb": ["metadat/no-intro/Nintendo - Virtual Boy.dat"],
    "virtualboy": ["metadat/no-intro/Nintendo - Virtual Boy.dat"],
    "pokemini": ["metadat/no-intro/Nintendo - Pokemon Mini.dat"],
    # Sega
    "md": ["metadat/no-intro/Sega - Mega Drive - Genesis.dat"],
    "megadrive": ["metadat/no-intro/Sega - Mega Drive - Genesis.dat"],
    "genesis": ["metadat/no-intro/Sega - Mega Drive - Genesis.dat"],
    "sms": ["metadat/no-intro/Sega - Master System - Mark III.dat"],
    "mastersystem": ["metadat/no-intro/Sega - Master System - Mark III.dat"],
    "gg": ["metadat/no-intro/Sega - Game Gear.dat"],
    "gamegear": ["metadat/no-intro/Sega - Game Gear.dat"],
    "32x": ["metadat/no-intro/Sega - 32X.dat"],
    "sega32x": ["metadat/no-intro/Sega - 32X.dat"],
    "sg1000": ["metadat/no-intro/Sega - SG-1000.dat"],
    "segacd": ["metadat/redump/Sega - Mega-CD - Sega CD.dat"],
    "megacd": ["metadat/redump/Sega - Mega-CD - Sega CD.dat"],
    "saturn": ["metadat/redump/Sega - Saturn.dat"],
    "dc": ["metadat/redump/Sega - Dreamcast.dat"],
    "dreamcast": ["metadat/redump/Sega - Dreamcast.dat"],
    # Sony
    "ps1": ["metadat/redump/Sony - PlayStation.dat"],
    "psx": ["metadat/redump/Sony - PlayStation.dat"],
    "playstation": ["metadat/redump/Sony - PlayStation.dat"],
    "ps2": ["metadat/redump/Sony - PlayStation 2.dat"],
    "psp": ["metadat/redump/Sony - PlayStation Portable.dat"],
    # NEC / SNK / Bandai
    "pce": ["metadat/no-intro/NEC - PC Engine - TurboGrafx 16.dat"],
    "pcengine": ["metadat/no-intro/NEC - PC Engine - TurboGrafx 16.dat"],
    "tg16": ["metadat/no-intro/NEC - PC Engine - TurboGrafx 16.dat"],
    "pcecd": ["metadat/redump/NEC - PC Engine CD - TurboGrafx-CD.dat"],
    "sgx": ["metadat/no-intro/NEC - PC Engine SuperGrafx.dat"],
    "pcfx": ["metadat/redump/NEC - PC-FX.dat"],
    "ngp": ["metadat/no-intro/SNK - Neo Geo Pocket.dat"],
    "ngpc": ["metadat/no-intro/SNK - Neo Geo Pocket Color.dat"],
    "ws": ["metadat/no-intro/Bandai - WonderSwan.dat"],
    "wonderswan": ["metadat/no-intro/Bandai - WonderSwan.dat"],
    "wsc": ["metadat/no-intro/Bandai - WonderSwan Color.dat"],
    # Atari / Retro PC / 기타
    "atari2600": ["metadat/no-intro/Atari - 2600.dat"],
    "atari5200": ["metadat/no-intro/Atari - 5200.dat"],
    "atari7800": ["metadat/no-intro/Atari - 7800.dat"],
    "atarilynx": ["metadat/no-intro/Atari - Lynx.dat"],
    "lynx": ["metadat/no-intro/Atari - Lynx.dat"],
    "atarijaguar": ["metadat/no-intro/Atari - Jaguar.dat"],
    "jaguar": ["metadat/no-intro/Atari - Jaguar.dat"],
    "atarist": ["metadat/no-intro/Atari - ST.dat"],
    "msx": ["metadat/no-intro/Microsoft - MSX.dat"],
    "msx2": ["metadat/no-intro/Microsoft - MSX2.dat"],
    "colecovision": ["metadat/no-intro/Coleco - ColecoVision.dat"],
    "intellivision": ["metadat/no-intro/Mattel - Intellivision.dat"],
    "vectrex": ["metadat/no-intro/GCE - Vectrex.dat"],
    "3do": ["metadat/redump/The 3DO Company - 3DO.dat"],
    "c64": ["metadat/no-intro/Commodore - 64.dat"],
    "amiga": ["metadat/no-intro/Commodore - Amiga.dat"],
}

# 폴더명으로 기종을 알 수 없을 때 확장자로 기종 자동 추정
EXT_TO_SYSTEM_KEY: Dict[str, str] = {
    ".nes": "nes", ".unf": "nes", ".unif": "nes",
    ".fds": "fds",
    ".sfc": "snes", ".smc": "snes", ".swc": "snes", ".fig": "snes",
    ".gb": "gb",
    ".gbc": "gbc",
    ".gba": "gba",
    ".n64": "n64", ".z64": "n64", ".v64": "n64",
    ".nds": "nds", ".dsi": "nds",
    ".3ds": "3ds", ".cia": "3ds", ".cci": "3ds",
    ".gcm": "gc", ".rvz": "gc",
    ".wbfs": "wii",
    ".vb": "vb", ".vboy": "vb",
    ".min": "pokemini",
    ".md": "md", ".gen": "md", ".smd": "md",
    ".sms": "sms",
    ".gg": "gg",
    ".32x": "32x",
    ".sg": "sg1000",
    ".gdi": "dreamcast", ".cdi": "dreamcast",
    ".cso": "psp", ".zso": "psp",
    ".pce": "pce",
    ".sgx": "sgx",
    ".ngp": "ngp",
    ".ngc": "ngpc",
    ".ws": "ws",
    ".wsc": "wsc",
    ".a26": "atari2600",
    ".a52": "atari5200",
    ".a78": "atari7800",
    ".lnx": "atarilynx", ".lyx": "atarilynx",
    ".j64": "atarijaguar", ".jag": "atarijaguar",
    ".mx1": "msx", ".mx2": "msx2",
    ".col": "colecovision",
    ".int": "intellivision",
    ".vec": "vectrex",
    ".adf": "amiga",
    ".d64": "c64", ".t64": "c64",
}

# 기본 대상 ROM 및 압축 확장자 (주요 콘솔·휴대기·레트로 PC·압축 포맷 포함)
DEFAULT_ROM_EXTENSIONS = {
    # 압축 포맷
    ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".tar", ".tgz", ".lzh", ".lha", ".zst",
    # Nintendo (FC/NES, FDS, SFC/SNES, GB/GBC/GBA, NDS, 3DS, N64, GC, Wii, Wii U, Switch, VB, PokeMini)
    ".nes", ".fds", ".unf", ".unif", ".qd",
    ".sfc", ".smc", ".swc", ".fig", ".bs",
    ".gb", ".gbc", ".gba", ".srl",
    ".nds", ".dsi", ".ids",
    ".3ds", ".3dsx", ".cia", ".cci", ".cxi",
    ".n64", ".z64", ".v64", ".ndd",
    ".gcm", ".gcz", ".rvz", ".wia", ".ciso", ".wbfs", ".wad", ".dol", ".elf",
    ".wud", ".wux", ".wua", ".rpx",
    ".nsp", ".xci", ".nsz", ".xcz",
    ".vb", ".vboy", ".min",
    # Sega (SG-1000, SMS, GG, MD/Genesis, 32X, Mega-CD, Saturn, Dreamcast)
    ".sg", ".sc", ".sms", ".gg", ".md", ".gen", ".smd", ".32x",
    ".cdi", ".gdi", ".mdf", ".mds", ".ccd", ".img",
    # Sony (PS1, PS2, PS3, PSP, PS Vita)
    ".iso", ".cso", ".zso", ".pbp", ".ecm", ".chd", ".cue", ".bin", ".m3u", ".pkg", ".vpk",
    # NEC / SNK / Bandai
    ".pce", ".sgx", ".ngp", ".ngc", ".neo", ".ws", ".wsc",
    # Atari (2600, 5200, 7800, Lynx, Jaguar, ST, 8-bit)
    ".a26", ".a52", ".a78", ".lnx", ".lyx", ".j64", ".jag", ".st", ".stx", ".msa", ".atr", ".xex", ".car",
    # MSX / PC-88 / PC-98 / X68000 / Amiga / C64 / ZX Spectrum / Amstrad / Coleco / Intellivision / Vectrex / Xbox
    ".rom", ".mx1", ".mx2", ".dsk", ".cas",
    ".fdi", ".hdi", ".nhd", ".d88", ".t88", ".dim", ".xdf", ".hdf",
    ".adf", ".adz", ".dms", ".ipf",
    ".d64", ".t64", ".prg", ".crt", ".g64",
    ".tap", ".tzx", ".z80", ".sna", ".cdt",
    ".col", ".int", ".vec", ".o2", ".xiso", ".xbe",
}

# 지역 코드 / 국가명(영문·한글) -> No-Intro/Redump 표준 국가명
REGION_CODE_MAP: Dict[str, str] = {
    # 영문/약어 코드
    "U": "USA",
    "US": "USA",
    "USA": "USA",
    "J": "Japan",
    "JP": "Japan",
    "JPN": "Japan",
    "JAPAN": "Japan",
    "E": "Europe",
    "EU": "Europe",
    "EUR": "Europe",
    "EUROPE": "Europe",
    "K": "Korea",
    "KR": "Korea",
    "KOR": "Korea",
    "KOREA": "Korea",
    "W": "World",
    "WOR": "World",
    "WORLD": "World",
    "F": "France",
    "FR": "France",
    "FRANCE": "France",
    "G": "Germany",
    "DE": "Germany",
    "GER": "Germany",
    "GERMANY": "Germany",
    "S": "Spain",
    "ES": "Spain",
    "SPA": "Spain",
    "SPAIN": "Spain",
    "I": "Italy",
    "IT": "Italy",
    "ITA": "Italy",
    "ITALY": "Italy",
    "A": "Australia",
    "AU": "Australia",
    "AUS": "Australia",
    "AUSTRALIA": "Australia",
    "C": "China",
    "CN": "China",
    "CH": "China",
    "CHN": "China",
    "CHINA": "China",
    "TW": "Taiwan",
    "TWN": "Taiwan",
    "TAIWAN": "Taiwan",
    "HK": "Hong Kong",
    "HONGKONG": "Hong Kong",
    "AS": "Asia",
    "ASI": "Asia",
    "ASIA": "Asia",
    "BR": "Brazil",
    "B": "Brazil",
    "BRA": "Brazil",
    "BRAZIL": "Brazil",
    "CA": "Canada",
    "CAN": "Canada",
    "CANADA": "Canada",
    "UK": "United Kingdom",
    "GB": "United Kingdom",
    "UNITEDKINGDOM": "United Kingdom",
    "NL": "Netherlands",
    "NETHERLANDS": "Netherlands",
    "SW": "Sweden",
    "SE": "Sweden",
    "SWEDEN": "Sweden",
    "RU": "Russia",
    "RUS": "Russia",
    "RUSSIA": "Russia",
    "PD": "World",
    # 복합 지역 코드
    "JU": "Japan, USA",
    "UJ": "USA, Japan",
    "UE": "USA, Europe",
    "EUU": "USA, Europe",
    "JE": "Japan, Europe",
    "JUE": "World",
    "UJE": "World",
    "EJU": "World",
    # 한국어 국가/판본 표기
    "한국": "Korea",
    "한국판": "Korea",
    "한국어": "Korea",
    "한국어판": "Korea",
    "정발": "Korea",
    "정발판": "Korea",
    "한글": "Korea",
    "한글판": "Korea",
    "한글화": "Korea",
    "한글패치": "Korea",
    "국산": "Korea",
    "미국": "USA",
    "미국판": "USA",
    "북미": "USA",
    "북미판": "USA",
    "미판": "USA",
    "일본": "Japan",
    "일본판": "Japan",
    "일판": "Japan",
    "일어": "Japan",
    "일어판": "Japan",
    "유럽": "Europe",
    "유럽판": "Europe",
    "구주": "Europe",
    "구주판": "Europe",
    "월드": "World",
    "전세계": "World",
    "중국": "China",
    "중국판": "China",
    "중문": "China",
    "대만": "Taiwan",
    "대만판": "Taiwan",
    "홍콩": "Hong Kong",
    "아시아": "Asia",
    "아시아판": "Asia",
    "프랑스": "France",
    "독일": "Germany",
    "스페인": "Spain",
    "이탈리아": "Italy",
    "호주": "Australia",
    "브라질": "Brazil",
    "캐나다": "Canada",
    "영국": "United Kingdom",
    "러시아": "Russia",
}

# 표준 국가명 -> ScreenScraper API 지역 코드 역매핑
STANDARD_TO_SS_REGION: Dict[str, str] = {
    "USA": "us",
    "Japan": "jp",
    "Europe": "eu",
    "Korea": "kr",
    "World": "wor",
    "France": "fr",
    "Germany": "de",
    "Spain": "es",
    "Italy": "it",
    "Australia": "au",
    "China": "cn",
    "Taiwan": "tw",
    "Hong Kong": "hk",
    "Asia": "asi",
    "Brazil": "br",
    "Canada": "ca",
    "United Kingdom": "uk",
    "Netherlands": "nl",
    "Sweden": "se",
    "Russia": "ru",
}

# ScreenScraper 지원 국가/지역 기본 선호도 목록 (표준 풀네임, SS 코드, 한글 표시명)
SCREENSCRAPER_REGIONS: List[Tuple[str, str, str]] = [
    ("Korea", "kr", "한국 (Korea)"),
    ("Japan", "jp", "일본 (Japan)"),
    ("USA", "us", "미국/북미 (USA)"),
    ("World", "wor", "월드 (World)"),
    ("Europe", "eu", "유럽 (Europe)"),
    ("Asia", "asi", "아시아 (Asia)"),
    ("Taiwan", "tw", "대만 (Taiwan)"),
    ("China", "cn", "중국 (China)"),
    ("Hong Kong", "hk", "홍콩 (Hong Kong)"),
    ("United Kingdom", "uk", "영국 (United Kingdom)"),
    ("France", "fr", "프랑스 (France)"),
    ("Germany", "de", "독일 (Germany)"),
    ("Spain", "es", "스페인 (Spain)"),
    ("Italy", "it", "이탈리아 (Italy)"),
    ("Australia", "au", "호주 (Australia)"),
    ("Canada", "ca", "캐나다 (Canada)"),
    ("Brazil", "br", "브라질 (Brazil)"),
    ("Netherlands", "nl", "네덜란드 (Netherlands)"),
    ("Sweden", "se", "스웨덴 (Sweden)"),
    ("Russia", "ru", "러시아 (Russia)"),
]

DEFAULT_REGION_PRIORITY: List[str] = [item[0] for item in SCREENSCRAPER_REGIONS]


def normalize_region_priority(regions: Sequence[str]) -> List[str]:
    """사용자 입력 지역 목록(kr/jp/us 또는 Korea/Japan/USA 등)을 표준 풀네임 리스트로 정규화합니다."""
    result: List[str] = []
    for item in regions:
        for std in parse_region_tag(item.strip()):
            if std not in result:
                result.append(std)
        # 이미 표준 풀네임인 경우
        if item.strip() in STANDARD_TO_SS_REGION and item.strip() not in result:
            result.append(item.strip())
    return result if result else list(DEFAULT_REGION_PRIORITY)


def sort_regions_by_priority(regions: Sequence[str], priority: Sequence[str]) -> List[str]:
    """복수 국가 태그를 사용자 선호 국가 순으로 정렬합니다."""
    unique = list(dict.fromkeys(r.strip() for r in regions if r and r.strip()))
    if not priority or len(unique) <= 1:
        return unique
    rank_map = {name: i for i, name in enumerate(priority)}
    return sorted(unique, key=lambda r: rank_map.get(r, len(rank_map)))


def select_dual_title_by_priority(title: str, priority: Sequence[str]) -> str:
    """
    No-Intro 병기 제목('일본/원제 ~ 영문명', 예: 'Bare Knuckle ~ Streets of Rage')에서
    사용자의 선호 국가 순서에 따라 알맞은 제목을 선택합니다.
    """
    if " ~ " not in title:
        return title
    left, right = [part.strip() for part in title.split(" ~ ", 1)]
    if not left or not right:
        return title
    rank_map = {name: i for i, name in enumerate(priority)}
    east_rank = min(rank_map.get(r, 999) for r in ("Japan", "Korea", "Asia", "Taiwan", "China", "Hong Kong"))
    west_rank = min(rank_map.get(r, 999) for r in ("USA", "Europe", "World", "United Kingdom", "Australia", "Canada"))
    return left if east_rank <= west_rank else right

# 파일명 끝의 비괄호 지역 접미사 패턴 (예: Super_Mario_US, Zelda-JP, Sonic_KOR)
TRAILING_REGION_TOKEN_RE = re.compile(
    r"(?:[\s._-]+)(USA|US|JPN|JP|EUR|EU|KOR|KR|WOR|CHN|CN|TWN|TW|HK|ASI|BRA|AUS|UK|FRA|DEU|ESP|ITA|RUS)$",
    re.IGNORECASE,
)

# 번역 패치 태그에서 대상 국가 감지 (예: [T+Kor], [T-Kor1.0], [T+Eng], [T+Chi])
TRANSLATION_TAG_RE = re.compile(
    r"^T[+-](Kor|Ko|Eng|En|Jpn|Jp|Chi|Cn|Spa|Es|Fre|Fr|Ger|De|Ita|It|Por|Br|Rus|Ru)",
    re.IGNORECASE,
)
TRANSLATION_LANG_TO_REGION: Dict[str, str] = {
    "KOR": "Korea",
    "KO": "Korea",
    "ENG": "USA",
    "EN": "USA",
    "JPN": "Japan",
    "JP": "Japan",
    "CHI": "China",
    "CN": "China",
    "SPA": "Spain",
    "ES": "Spain",
    "FRE": "France",
    "FR": "France",
    "GER": "Germany",
    "DE": "Germany",
    "ITA": "Italy",
    "IT": "Italy",
    "POR": "Brazil",
    "BR": "Brazil",
    "RUS": "Russia",
    "RU": "Russia",
}

# Windows / macOS / Linux 공통 금지 문자
INVALID_FILENAME_CHARS_RE = re.compile(r'[\\/:*?"<>|]')

# 파일명 앞 번호 접두사 패턴 (예: "001 - ", "01. ", "[0012] ", "001_")
LEADING_NUMBER_RE = re.compile(
    r"^(?:\[\s*\d+\s*\]|\(\s*\d+\s*\)|\d{1,5}\s*[-._)])\s*"
)

# GoodTools 덤프/핵/홍보 대괄호 태그
BRACKET_TAG_RE = re.compile(r"\[([^\]]*)\]")

# 괄호 안 사이트/배포자/불필요 태그 (국가를 나타내는 태그는 제외)
PAREN_JUNK_PATTERNS = [
    re.compile(r"\((?:www\.[^)]+|https?://[^)]+|[^)]*\.(?:com|net|org|kr|co\.kr))\)", re.IGNORECASE),
    re.compile(r"\((?:h\d*|hack|patched|trained|fixed|overdump|bad dump|pirate|unl|unlicensed)\)", re.IGNORECASE),
    re.compile(r"\((?:무설치|최신|비공식)\)", re.IGNORECASE),
]

# 리비전/버전/디스크 정규화 패턴
REV_PATTERN = re.compile(r"^(?:rev|revision)\s*\.?\s*([a-z0-9.]+)$", re.IGNORECASE)
VER_PATTERN = re.compile(r"^v(?:er)?\.?\s*(\d+(?:\.\d+)*)$", re.IGNORECASE)
DISC_PATTERN = re.compile(r"^(?:disc|disk|cd)\s*(\d+)$", re.IGNORECASE)


@dataclass
class RomHashes:
    size: int
    crc32: str
    md5: str
    sha1: str
    inner_name: Optional[str] = None


@dataclass
class RenamePlan:
    src: Path
    dst: Path
    reason: str
    changed: bool


def sanitize_filename(name: str) -> str:
    """운영체제에서 사용할 수 없는 문자를 안전하게 치환합니다."""
    name = html.unescape(name).strip()
    name = re.sub(r"\s*:\s*", " - ", name)
    name = INVALID_FILENAME_CHARS_RE.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name


# No-Intro 2글자 언어 태그 (예: En, Fr, De, Es, It, Ja, Ko 등 Title-Case 표기)는 발매지역이 아닌 언어 코드로 구분
ISO_LANG_TAG_PART_RE = re.compile(r"^(?:En|Ja|Fr|De|Es|It|Nl|Pt|Sv|No|Da|Fi|Ko|Zh|Ru|Pl|Cs|Hu|El|Tr|Ar|He)(?:-[A-Z]{2})?$")


def parse_region_tag(inner: str) -> List[str]:
    """
    괄호/대괄호 내부 문자열이 발매 국가/지역 태그이면 풀네임 국가명 리스트를 반환합니다.
    예: "U" -> ["USA"], "JU" -> ["Japan", "USA"], "한글판" -> ["Korea"], "T+Kor" -> ["Korea"]
    (En), (Fr,De,Es) 같은 No-Intro 언어 약어 태그는 발매지역으로 오인하지 않고 제외합니다.
    """
    cleaned = inner.strip()
    if not cleaned:
        return []

    # (En), (Fr,De,Es) 같은 Title-Case 언어 코드 태그는 발매지역이 아니므로 제외
    lang_parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if lang_parts and all(ISO_LANG_TAG_PART_RE.fullmatch(p) for p in lang_parts):
        return []

    m_tr = TRANSLATION_TAG_RE.match(cleaned)
    if m_tr:
        reg = TRANSLATION_LANG_TO_REGION.get(m_tr.group(1).upper())
        return [reg] if reg else []

    key = cleaned.upper().replace(" ", "")
    if key in REGION_CODE_MAP:
        return [p.strip() for p in REGION_CODE_MAP[key].split(",") if p.strip()]
    if cleaned in REGION_CODE_MAP:
        return [p.strip() for p in REGION_CODE_MAP[cleaned].split(",") if p.strip()]

    parts = [p.strip() for p in re.split(r"[,/+]", cleaned) if p.strip()]
    if len(parts) >= 2:
        resolved: List[str] = []
        for p in parts:
            pk = p.upper().replace(" ", "")
            mapped = REGION_CODE_MAP.get(pk) or REGION_CODE_MAP.get(p)
            if not mapped:
                return []
            for sub in mapped.split(","):
                sub = sub.strip()
                if sub and sub not in resolved:
                    resolved.append(sub)
        return resolved

    return []


def format_region_tag(regions: Sequence[str]) -> str:
    """중복을 제거한 표준 국가 태그 문자열을 반환합니다. (예: '(Japan, USA)')"""
    unique = list(dict.fromkeys(r.strip() for r in regions if r and r.strip()))
    if not unique:
        return ""
    return f"({', '.join(unique)})"


def append_region_if_missing(stem: str, regions: Sequence[str]) -> str:
    """파일명 스템에 이미 국가 태그가 없다면 표준 국가 태그를 덧붙입니다."""
    tag = format_region_tag(regions)
    if not tag:
        return stem
    existing_regions = detect_regions_from_filename(stem)
    if existing_regions:
        return stem
    return sanitize_filename(f"{stem} {tag}")


def rebuild_clean_tags(
    stem: str,
    fallback_regions: Sequence[str] = (),
    strip_region: bool = False,
    keep_extra_tags: bool = False,
    region_priority: Sequence[str] = (),
) -> str:
    """
    기존 파일명에 붙어 있던 괄호/대괄호 태그를 먼저 제거한 뒤 표준 국가 태그만 깔끔하게 다시 붙입니다.
    - region_priority가 지정되면 복수 국가 태그 순서와 '원제 ~ 영문명' 병기 제목을 선호 국가 순으로 정렬·선택합니다.
    """
    detected = detect_regions_from_filename(stem)
    regions = detected if detected else list(fallback_regions)
    if region_priority and regions:
        regions = sort_regions_by_priority(regions, region_priority)

    if keep_extra_tags:
        if strip_region:
            base = re.sub(r"\(([^)]*)\)", lambda m: " " if parse_region_tag(m.group(1)) else m.group(0), stem)
            return sanitize_filename(base)
        return append_region_if_missing(stem, regions)

    # 멀티디스크 태그 보존 ((Disc 1), (Disc 2) 등)
    disc_tags: List[str] = []
    for m in re.finditer(r"\(([^)]*)\)", stem):
        m_disc = DISC_PATTERN.match(m.group(1).strip())
        if m_disc:
            tag = f"Disc {m_disc.group(1)}"
            if tag not in disc_tags:
                disc_tags.append(tag)

    # 기존 괄호/대괄호 태그를 모두 제거하고 순수 제목만 추출
    base_title = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", stem)
    base_title = re.sub(r"\s+", " ", base_title).strip(" -._")
    if not base_title:
        return sanitize_filename(stem)

    if region_priority:
        base_title = select_dual_title_by_priority(base_title, region_priority)

    final_tags: List[str] = []
    if not strip_region and regions:
        final_tags.append(", ".join(dict.fromkeys(regions)))
    final_tags.extend(disc_tags)

    if final_tags:
        return sanitize_filename(f"{base_title} " + " ".join(f"({t})" for t in final_tags))
    return sanitize_filename(base_title)


def detect_regions_from_filename(stem: str) -> List[str]:
    """파일명 전체에서 국가/지역 정보를 추출합니다 (소괄호, 대괄호, 말미 접미사 모두 지원)."""
    found: List[str] = []

    def _add_all(items: Sequence[str]) -> None:
        for r in items:
            if r not in found:
                found.append(r)

    for m in re.finditer(r"\(([^)]*)\)", stem):
        _add_all(parse_region_tag(m.group(1)))

    for m in BRACKET_TAG_RE.finditer(stem):
        _add_all(parse_region_tag(m.group(1)))

    stripped = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", stem).strip()
    m_tail = TRAILING_REGION_TOKEN_RE.search(stripped)
    if m_tail:
        _add_all(parse_region_tag(m_tail.group(1)))

    return found


def clean_rom_stem(stem: str, strip_region: bool = False) -> str:
    """
    ROM 파일명(확장자 제외)을 ScreenScraper가 잘 인식하는 No-Intro 스타일로 정리합니다.
    같은 게임이라도 국가/지역 태그가 다르면 서로 다른 표준 국가명으로 구분합니다.
    """
    text = stem.strip()

    # 1. 앞쪽 순번 접두사 제거 (단, "1942", "2048" 같은 숫자 게임 제목은 보호)
    m_num = LEADING_NUMBER_RE.match(text)
    if m_num:
        remainder = text[m_num.end():].strip()
        remainder_no_tags = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", remainder).strip(" -._")
        if remainder_no_tags:
            text = remainder

    # 2. 언더스코어가 공백 대신 쓰인 경우 공백으로 변환
    if "_" in text and " " not in text:
        text = text.replace("_", " ")
    else:
        text = re.sub(r"_+", " ", text)

    region_tags: List[str] = []
    other_tags: List[str] = []

    def _add_regions(regs: Sequence[str]) -> None:
        for r in regs:
            if r not in region_tags:
                region_tags.append(r)

    # 3. 괄호 안 홍보/덤프/비표준 태그 제거
    for pat in PAREN_JUNK_PATTERNS:
        text = pat.sub(" ", text)

    # 4. 소괄호 태그 파싱 및 표준화 (원본 발매 국가 우선)
    def _collect_paren(match: re.Match) -> str:
        inner = match.group(1).strip()
        if not inner:
            return " "

        regs = parse_region_tag(inner)
        if regs:
            _add_regions(regs)
            return " "

        parts = [p.strip() for p in inner.split(",") if p.strip()]
        if parts and all(re.fullmatch(r"[A-Za-z]{2}(?:-[A-Za-z]{2})?", p) for p in parts):
            std = ",".join(p.capitalize() for p in parts)
            if std not in other_tags:
                other_tags.append(std)
            return " "

        m_rev = REV_PATTERN.match(inner)
        if m_rev:
            other_tags.append(f"Rev {m_rev.group(1).upper()}")
            return " "

        m_ver = VER_PATTERN.match(inner)
        if m_ver:
            other_tags.append(f"v{m_ver.group(1)}")
            return " "

        m_disc = DISC_PATTERN.match(inner)
        if m_disc:
            other_tags.append(f"Disc {m_disc.group(1)}")
            return " "

        if re.match(r"^(?:beta|proto|prototype|sample|demo|virtual console|switch online)\b", inner, re.IGNORECASE):
            other_tags.append(inner)
            return " "

        return " "

    text = re.sub(r"\(([^)]*)\)", _collect_paren, text)

    # 5. 대괄호 태그 처리: 국가/번역 태그는 추출해 보존하고, 나머지 덤프 태그([!], [b1] 등)는 제거
    def _collect_bracket(match: re.Match) -> str:
        inner = match.group(1).strip()
        regs = parse_region_tag(inner)
        if regs:
            _add_regions(regs)
        return " "

    title_only = BRACKET_TAG_RE.sub(_collect_bracket, text)
    title_only = re.sub(r"\s+", " ", title_only).strip(" -._")

    # 6. 괄호 없는 말미 지역 토큰 처리 (예: "Super Mario World US" -> 제목 + (USA))
    m_tail = TRAILING_REGION_TOKEN_RE.search(title_only)
    if m_tail:
        tail_regs = parse_region_tag(m_tail.group(1))
        trimmed = title_only[: m_tail.start()].strip(" -._")
        if tail_regs and trimmed:
            _add_regions(tail_regs)
            title_only = trimmed

    if not title_only:
        return sanitize_filename(stem)

    kept_tags: List[str] = []
    if not strip_region:
        if region_tags:
            kept_tags.append(", ".join(region_tags))
        kept_tags.extend(other_tags)

    if kept_tags:
        result = f"{title_only} " + " ".join(f"({tag})" for tag in kept_tags)
    else:
        result = title_only

    return sanitize_filename(result)


def _find_7z_executable() -> Optional[str]:
    """시스템에 설치된 7-Zip 실행 파일(7z/7za) 경로를 찾습니다."""
    for cmd in ("7z", "7za", "7zz"):
        found = shutil.which(cmd)
        if found:
            return found
    if os.name == "nt":
        for candidate in (
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
        ):
            if Path(candidate).is_file():
                return candidate
    return None


def _parse_7z_slt_output(output: str) -> Optional[RomHashes]:
    """`7z l -slt` 출력에서 단일 ROM 항목의 내부 파일명, 크기, CRC32를 추출합니다."""
    entries: List[Dict[str, str]] = []
    current: Dict[str, str] = {}
    in_entries = False

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line == "----------":
            in_entries = True
            continue
        if not in_entries:
            continue
        if not line:
            if current:
                entries.append(current)
                current = {}
            continue
        if " = " in line:
            k, v = line.split(" = ", 1)
            current[k.strip()] = v.strip()
    if current:
        entries.append(current)

    file_entries = [
        e for e in entries
        if e.get("Path") and e.get("Folder", "-") != "+" and not e.get("Attributes", "").startswith("D")
    ]
    if len(file_entries) != 1:
        return None

    item = file_entries[0]
    crc = item.get("CRC", "").strip().upper()
    size_str = item.get("Size", "").strip()
    if not re.fullmatch(r"[0-9A-F]{8}", crc) or not size_str.isdigit():
        return None

    return RomHashes(
        size=int(size_str),
        crc32=crc,
        md5="",
        sha1="",
        inner_name=item["Path"],
    )


def _inspect_archive_via_7z(file_path: Path) -> Optional[RomHashes]:
    """7-Zip CLI가 설치되어 있으면 .7z/.rar/.lzh/.lha 등의 내부 ROM CRC32와 크기를 빠르게 읽습니다."""
    exe = _find_7z_executable()
    if not exe:
        return None
    try:
        kwargs = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 15}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run([exe, "l", "-slt", str(file_path)], **kwargs)
        if proc.returncode != 0:
            return None
        return _parse_7z_slt_output(proc.stdout)
    except (OSError, subprocess.SubprocessError):
        return None


def _hash_stream(fp, max_bytes: int) -> Optional[Tuple[int, str, str, str]]:
    """스트림에서 크기, CRC32, MD5, SHA1을 계산합니다. max_bytes 초과 시 None을 반환합니다."""
    md5_h = hashlib.md5()
    sha1_h = hashlib.sha1()
    crc_val = 0
    total = 0
    while True:
        chunk = fp.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            return None
        crc_val = zlib.crc32(chunk, crc_val)
        md5_h.update(chunk)
        sha1_h.update(chunk)
    return total, f"{crc_val & 0xFFFFFFFF:08X}", md5_h.hexdigest().upper(), sha1_h.hexdigest().upper()


def compute_hashes(
    file_path: Path,
    inspect_zip: bool = True,
    max_hash_mb: int = 512,
    fast_zip_header: bool = False,
) -> Optional[RomHashes]:
    """
    파일의 크기, CRC32, MD5, SHA1을 계산합니다.
    fast_zip_header=True이면 .zip 압축을 풀지 않고 헤더의 CRC32+크기만 즉시 읽어 속도를 크게 높입니다.
    """
    max_bytes = max_hash_mb * 1024 * 1024
    ext = file_path.suffix.lower()

    if inspect_zip and ext in (".7z", ".rar", ".lzh", ".lha", ".zst"):
        res_7z = _inspect_archive_via_7z(file_path)
        if res_7z is not None:
            return res_7z

    if inspect_zip and ext in (".tar", ".tgz"):
        try:
            with tarfile.open(file_path, "r:*") as tf:
                members = [m for m in tf.getmembers() if m.isfile()]
                if len(members) == 1 and members[0].size <= max_bytes:
                    fp = tf.extractfile(members[0])
                    if fp is not None:
                        with fp:
                            hashed = _hash_stream(fp, max_bytes)
                            if hashed is not None:
                                sz, crc_s, md5_s, sha1_s = hashed
                                return RomHashes(size=sz, crc32=crc_s, md5=md5_s, sha1=sha1_s, inner_name=members[0].name)
        except (tarfile.TarError, OSError, EOFError, zlib.error) + _LZMA_ERRORS:
            pass

    if inspect_zip and ext in (".gz", ".bz2", ".xz"):
        opener = {
            ".gz": gzip.open,
            ".bz2": bz2.open if bz2 is not None else None,
            ".xz": lzma.open if lzma is not None else None,
        }[ext]
        if opener is not None:
            try:
                with opener(file_path, "rb") as fp:
                    hashed = _hash_stream(fp, max_bytes)
                    if hashed is not None:
                        sz, crc_s, md5_s, sha1_s = hashed
                        return RomHashes(size=sz, crc32=crc_s, md5=md5_s, sha1=sha1_s, inner_name=file_path.stem)
            except (OSError, EOFError, zlib.error) + _LZMA_ERRORS:
                pass

    if inspect_zip and file_path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                members = [info for info in zf.infolist() if not info.is_dir()]
                if len(members) == 1:
                    info = members[0]
                    header_crc = f"{info.CRC & 0xFFFFFFFF:08X}"
                    if fast_zip_header:
                        return RomHashes(
                            size=info.file_size,
                            crc32=header_crc,
                            md5="",
                            sha1="",
                            inner_name=info.filename,
                        )
                    if info.file_size <= max_bytes:
                        try:
                            md5_h = hashlib.md5()
                            sha1_h = hashlib.sha1()
                            crc_val = 0
                            with zf.open(info, "r") as fp:
                                while True:
                                    chunk = fp.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    crc_val = zlib.crc32(chunk, crc_val)
                                    md5_h.update(chunk)
                                    sha1_h.update(chunk)
                            return RomHashes(
                                size=info.file_size,
                                crc32=f"{crc_val & 0xFFFFFFFF:08X}",
                                md5=md5_h.hexdigest().upper(),
                                sha1=sha1_h.hexdigest().upper(),
                                inner_name=info.filename,
                            )
                        except (NotImplementedError, RuntimeError, zipfile.BadZipFile, zlib.error, OSError):
                            # Deflate64 등 Python zipfile이 풀지 못하는 압축 방식이어도
                            # ZIP 헤더의 CRC32와 파일 크기로 DAT 매칭을 계속 진행
                            return RomHashes(
                                size=info.file_size,
                                crc32=header_crc,
                                md5="",
                                sha1="",
                                inner_name=info.filename,
                            )
                    else:
                        return RomHashes(
                            size=info.file_size,
                            crc32=header_crc,
                            md5="",
                            sha1="",
                            inner_name=info.filename,
                        )
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError):
            pass

    size = file_path.stat().st_size
    if size > max_bytes:
        return None

    md5_h = hashlib.md5()
    sha1_h = hashlib.sha1()
    crc_val = 0
    with file_path.open("rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            crc_val = zlib.crc32(chunk, crc_val)
            md5_h.update(chunk)
            sha1_h.update(chunk)

    return RomHashes(
        size=size,
        crc32=f"{crc_val & 0xFFFFFFFF:08X}",
        md5=md5_h.hexdigest().upper(),
        sha1=sha1_h.hexdigest().upper(),
        inner_name=None,
    )


class DatIndex:
    """No-Intro / Redump / Libretro DAT 파일(Logiqx XML 및 ClrMamePro 형식 모두 지원)을 색인합니다."""

    _CMP_GAME_NAME_RE = re.compile(r'\bname\s+"([^"]+)"')
    _CMP_ROM_RE = re.compile(r'\brom\s*\((.*)\)\s*$', re.IGNORECASE)
    _CMP_CRC_RE = re.compile(r'\bcrc\s+([0-9a-fA-F]{8})\b')
    _CMP_MD5_RE = re.compile(r'\bmd5\s+([0-9a-fA-F]{32})\b')
    _CMP_SHA1_RE = re.compile(r'\bsha1\s+([0-9a-fA-F]{40})\b')
    _CMP_SIZE_RE = re.compile(r'\bsize\s+(\d+)\b')

    def __init__(self) -> None:
        self.by_sha1: Dict[str, List[str]] = {}
        self.by_md5: Dict[str, List[str]] = {}
        self.by_crc_size: Dict[Tuple[str, int], List[str]] = {}
        self.by_crc: Dict[str, List[str]] = {}
        self.entry_count: int = 0

    @staticmethod
    def _append_unique(bucket: Dict, key, value: str) -> None:
        lst = bucket.setdefault(key, [])
        if value not in lst:
            lst.append(value)

    def _index_rom(self, game_name: str, crc: str, md5: str, sha1: str, size_str: str) -> None:
        self.entry_count += 1
        crc = crc.strip().upper()
        md5 = md5.strip().upper()
        sha1 = sha1.strip().upper()
        size_str = size_str.strip()

        if sha1:
            self._append_unique(self.by_sha1, sha1, game_name)
        if md5:
            self._append_unique(self.by_md5, md5, game_name)
        if crc:
            self._append_unique(self.by_crc, crc, game_name)
            if size_str.isdigit():
                self._append_unique(self.by_crc_size, (crc, int(size_str)), game_name)

    def _load_clrmamepro(self, text: str) -> None:
        current_game: Optional[str] = None
        in_game = False
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            low = stripped.lower()
            if low.startswith(("game (", "game(", "machine (", "machine(")):
                in_game = True
                current_game = None
                continue
            if not in_game:
                continue
            if stripped == ")":
                in_game = False
                current_game = None
                continue
            if current_game is None and low.startswith("name "):
                m_name = self._CMP_GAME_NAME_RE.search(stripped)
                if m_name:
                    current_game = m_name.group(1).strip()
                continue
            if current_game and low.startswith("rom "):
                m_rom = self._CMP_ROM_RE.search(stripped)
                if m_rom:
                    body = m_rom.group(1)
                    crc = m.group(1) if (m := self._CMP_CRC_RE.search(body)) else ""
                    md5 = m.group(1) if (m := self._CMP_MD5_RE.search(body)) else ""
                    sha1 = m.group(1) if (m := self._CMP_SHA1_RE.search(body)) else ""
                    size_s = m.group(1) if (m := self._CMP_SIZE_RE.search(body)) else ""
                    if crc or md5 or sha1:
                        self._index_rom(current_game, crc, md5, sha1, size_s)

    def load(self, dat_paths: Sequence[Path]) -> None:
        for dat_path in dat_paths:
            raw = dat_path.read_text(encoding="utf-8", errors="replace")
            head = raw.lstrip()[:200].lower()
            if head.startswith("<!doctype html") or head.startswith("<html"):
                raise ValueError(
                    f"'{dat_path.name}' 파일이 DAT가 아니라 HTML 웹페이지입니다. "
                    "올바른 .dat/.xml 파일을 다시 다운로드해 주세요."
                )
            if head.startswith("<"):
                root = ET.fromstring(raw)
                for tag_name in ("game", "machine"):
                    for game_el in root.iter(tag_name):
                        game_name = game_el.attrib.get("name", "").strip()
                        if not game_name:
                            continue
                        for rom_el in game_el.findall("rom"):
                            self._index_rom(
                                game_name,
                                rom_el.attrib.get("crc", ""),
                                rom_el.attrib.get("md5", ""),
                                rom_el.attrib.get("sha1", ""),
                                rom_el.attrib.get("size", ""),
                            )
            else:
                self._load_clrmamepro(raw)

    @staticmethod
    def _pick_best_candidate(candidates: Sequence[str], region_priority: Sequence[str]) -> str:
        if len(candidates) == 1 or not region_priority:
            return candidates[0]
        rank_map = {name: i for i, name in enumerate(region_priority)}
        default_rank = len(rank_map) + 1

        def _score(name: str) -> Tuple[int, int]:
            regs = detect_regions_from_filename(name)
            best_r = min((rank_map.get(r, default_rank) for r in regs), default=default_rank)
            return (best_r, len(name))

        return min(candidates, key=_score)

    def lookup(self, hashes: RomHashes, region_priority: Sequence[str] = ()) -> Optional[str]:
        if hashes.sha1 and hashes.sha1 in self.by_sha1:
            return self._pick_best_candidate(self.by_sha1[hashes.sha1], region_priority)
        if hashes.md5 and hashes.md5 in self.by_md5:
            return self._pick_best_candidate(self.by_md5[hashes.md5], region_priority)
        if hashes.crc32 and (hashes.crc32, hashes.size) in self.by_crc_size:
            return self._pick_best_candidate(self.by_crc_size[(hashes.crc32, hashes.size)], region_priority)
        if hashes.crc32 and hashes.crc32 in self.by_crc:
            return self._pick_best_candidate(self.by_crc[hashes.crc32], region_priority)
        return None


def get_default_dat_cache_dir() -> Path:
    """자동 다운로드한 GitHub DAT 파일을 보관할 캐시 폴더 경로를 반환합니다."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    candidate = base / "dat_cache"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate
    except OSError:
        fallback = Path.home() / ".screenscraper_renamer" / "dat_cache"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def is_in_arcade_folder(file_path: Path, root_folder: Optional[Path] = None) -> bool:
    """파일이 fbneo/mame 등 아케이드 전용 폴더 안에 있는지 판별합니다."""
    parts = list(file_path.parent.parts)
    if root_folder is not None:
        try:
            rel_parent = file_path.parent.relative_to(root_folder)
            parts = list(rel_parent.parts) + [root_folder.name]
        except ValueError:
            pass
    for part in parts:
        key = re.sub(r"[^a-z0-9]", "", part.lower())
        if key in ARCADE_FOLDER_NAMES:
            return True
    return False


def _match_system_key_from_folder_name(folder_name: str) -> Optional[str]:
    """폴더명(예: megadrive, md_jap, snes-kor, gameboy 등)에서 기종 키를 추출합니다."""
    full_key = re.sub(r"[^a-z0-9]", "", folder_name.lower())
    if full_key in SYSTEM_DAT_PATHS or full_key in SYSTEM_IDS:
        return full_key
    # 구분자(_, -, 공백)로 나뉜 앞쪽 토큰 확인 (예: md_jap -> md, psx_kor -> psx)
    tokens = [t.lower() for t in re.split(r"[^a-zA-Z0-9]+", folder_name) if t]
    for tok in tokens:
        if tok in SYSTEM_DAT_PATHS or tok in SYSTEM_IDS:
            return tok
    return None


def detect_system_key_for_file(
    file_path: Path,
    root_folder: Optional[Path] = None,
    inner_name: Optional[str] = None,
) -> Optional[str]:
    """하위/상위 폴더명(접두사 포함) 또는 파일/ZIP 내부 확장자로 기종 키를 판별합니다."""
    # 1. 파일의 직계 상위 폴더들부터 최대 4단계 위까지 탐색
    for ancestor in list(file_path.parents)[:4]:
        matched = _match_system_key_from_folder_name(ancestor.name)
        if matched:
            return matched

    # 2. ZIP 내부 파일 확장자 확인 (예: 007.zip 안의 007.md -> md)
    if inner_name:
        inner_ext = Path(inner_name).suffix.lower()
        if inner_ext in EXT_TO_SYSTEM_KEY:
            return EXT_TO_SYSTEM_KEY[inner_ext]

    # 3. 파일 자체 확장자 확인
    ext = file_path.suffix.lower()
    if ext in EXT_TO_SYSTEM_KEY:
        return EXT_TO_SYSTEM_KEY[ext]

    # 4. .zip 파일이면 내부 첫 파일 확장자 빠르게 확인
    if ext == ".zip":
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                for info in zf.infolist():
                    if not info.is_dir():
                        ie = Path(info.filename).suffix.lower()
                        if ie in EXT_TO_SYSTEM_KEY:
                            return EXT_TO_SYSTEM_KEY[ie]
                        break
        except (zipfile.BadZipFile, OSError):
            pass

    return None


class GitHubDatManager:
    """libretro-database GitHub 저장소에서 기종별 DAT 파일을 자동 다운로드 및 캐시합니다."""

    def __init__(self, cache_dir: Optional[Path] = None, timeout: float = 30.0) -> None:
        self.cache_dir = cache_dir if cache_dir is not None else get_default_dat_cache_dir()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    def _download_raw(self, rel_path: str) -> Optional[bytes]:
        encoded_path = "/".join(urllib.parse.quote(seg) for seg in rel_path.split("/"))
        url = f"{LIBRETRO_DAT_RAW_BASE}/{encoded_path}"
        req = urllib.request.Request(url, headers={"User-Agent": "ScreenScraperRenamer/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = resp.read()
                head = data[:200].lstrip().lower()
                if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
                    return None
                return data
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
            return None

    def ensure_dat_for_system(
        self,
        system_key: str,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> Optional[Path]:
        candidates = SYSTEM_DAT_PATHS.get(system_key, [])
        for rel_path in candidates:
            filename = Path(rel_path).name
            cached = self.cache_dir / filename
            if cached.is_file() and cached.stat().st_size > 0:
                return cached
            if status_callback:
                status_callback(f"GitHub에서 DAT 다운로드 중: {filename}")
            data = self._download_raw(rel_path)
            if data:
                cached.write_bytes(data)
                return cached
        return None

    def prepare_dats_for_files(
        self,
        files: Sequence[Path],
        root_folder: Optional[Path] = None,
        skip_arcade: bool = True,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> List[Path]:
        system_keys: List[str] = []
        for f in files:
            if skip_arcade and is_in_arcade_folder(f, root_folder):
                continue
            key = detect_system_key_for_file(f, root_folder)
            if key and key not in system_keys:
                system_keys.append(key)

        downloaded: List[Path] = []
        seen_paths: set = set()
        for key in system_keys:
            dat_path = self.ensure_dat_for_system(key, status_callback=status_callback)
            if dat_path and str(dat_path) not in seen_paths:
                seen_paths.add(str(dat_path))
                downloaded.append(dat_path)
        return downloaded


class ScreenScraperClient:
    """ScreenScraper API v2 클라이언트 (표준 라이브러리 urllib 사용)."""

    def __init__(
        self,
        dev_id: str,
        dev_password: str,
        soft_name: str = "ScrapScope",
        user_id: str = "",
        user_password: str = "",
        delay: float = 1.2,
        timeout: float = 20.0,
    ) -> None:
        self.dev_id = dev_id
        self.dev_password = dev_password
        self.soft_name = soft_name
        self.user_id = user_id
        self.user_password = user_password
        self.delay = delay
        self.timeout = timeout
        self._last_request_ts = 0.0
        self._req_lock = threading.Lock()

    def _base_params(self) -> Dict[str, str]:
        params = {
            "devid": self.dev_id,
            "devpassword": self.dev_password,
            "softname": self.soft_name,
            "output": "json",
        }
        if self.user_id:
            params["ssid"] = self.user_id
        if self.user_password:
            params["sspassword"] = self.user_password
        return params

    def _request_json(self, url: str, params: Dict[str, str]) -> Optional[dict]:
        with self._req_lock:
            elapsed = time.monotonic() - self._last_request_ts
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)
            self._last_request_ts = time.monotonic()

        query = urllib.parse.urlencode(params)
        full_url = f"{url}?{query}"
        req = urllib.request.Request(
            full_url,
            headers={"User-Agent": f"{self.soft_name}/1.0"},
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code in (404, 430):
                return None
            if e.code in (401, 403):
                raise RuntimeError(
                    f"ScreenScraper API 인증 실패 (HTTP {e.code}). "
                    "devid/devpassword 및 ssid/sspassword를 확인하세요."
                ) from e
            if e.code == 429:
                raise RuntimeError(
                    "ScreenScraper API 호출 한도 초과(HTTP 429). 잠시 후 다시 시도하세요."
                ) from e
            return None
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
            return None

    def fetch_game_by_info(
        self,
        rom_name: str,
        hashes: Optional[RomHashes] = None,
        system_id: Optional[int] = None,
    ) -> Optional[dict]:
        params = self._base_params()
        params["romtype"] = "rom"
        params["romnom"] = rom_name
        if system_id is not None:
            params["systemeid"] = str(system_id)
        if hashes is not None:
            params["crc"] = hashes.crc32
            params["md5"] = hashes.md5
            params["sha1"] = hashes.sha1
            params["romtaille"] = str(hashes.size)

        data = self._request_json(SS_JEU_INFOS_URL, params)
        if not data:
            return None
        return data.get("response", {}).get("jeu")

    def search_game_by_name(
        self,
        query_name: str,
        system_id: Optional[int] = None,
    ) -> Optional[dict]:
        params = self._base_params()
        params["recherche"] = query_name
        if system_id is not None:
            params["systemeid"] = str(system_id)

        data = self._request_json(SS_JEU_RECHERCHE_URL, params)
        if not data:
            return None
        jeux = data.get("response", {}).get("jeux")
        if not isinstance(jeux, list) or not jeux:
            return None

        target_low = query_name.lower()
        best_game = jeux[0]
        best_score = -1.0
        for jeu in jeux:
            for nom in jeu.get("noms", []):
                text = html.unescape(str(nom.get("text", ""))).strip()
                score = difflib.SequenceMatcher(None, target_low, text.lower()).ratio()
                if score > best_score:
                    best_score = score
                    best_game = jeu
        return best_game


def extract_rom_regions_from_api(jeu: dict) -> List[str]:
    """ScreenScraper API 응답의 rom.regions 에서 해당 ROM의 국가 목록을 추출합니다."""
    rom_obj = jeu.get("rom")
    if not isinstance(rom_obj, dict):
        return []

    found: List[str] = []
    regions_obj = rom_obj.get("regions")
    if isinstance(regions_obj, dict):
        shortnames = regions_obj.get("regions_shortname")
        if isinstance(shortnames, list):
            for code in shortnames:
                for reg in parse_region_tag(str(code)):
                    if reg not in found:
                        found.append(reg)
        elif isinstance(shortnames, str):
            for reg in parse_region_tag(shortnames):
                if reg not in found:
                    found.append(reg)
    elif isinstance(regions_obj, list):
        for item in regions_obj:
            code = item.get("shortname", "") if isinstance(item, dict) else str(item)
            for reg in parse_region_tag(code):
                if reg not in found:
                    found.append(reg)

    if not found and rom_obj.get("romfilename"):
        found = detect_regions_from_filename(Path(str(rom_obj["romfilename"])).stem)

    return found


def extract_game_name_from_api(
    jeu: dict,
    region_priority: Sequence[str],
    use_rom_filename: bool = False,
    detected_regions: Sequence[str] = (),
    strip_region: bool = False,
) -> Optional[str]:
    """
    API 응답(jeu 객체)에서 게임명을 추출합니다.
    ROM의 국가/지역 정보가 감지되면 해당 국가 태그를 포함해 국가별로 이름이 구분되도록 합니다.
    """
    api_regions = extract_rom_regions_from_api(jeu)
    effective_regions = api_regions if api_regions else list(detected_regions)

    if use_rom_filename:
        rom_obj = jeu.get("rom")
        if isinstance(rom_obj, dict):
            rom_fn = rom_obj.get("romfilename")
            if rom_fn:
                stem = sanitize_filename(Path(str(rom_fn)).stem)
                if not strip_region and effective_regions:
                    stem = append_region_if_missing(stem, effective_regions)
                return stem

    noms = jeu.get("noms", [])
    if not isinstance(noms, list) or not noms:
        return None

    by_region: Dict[str, str] = {}
    fallback_first: Optional[str] = None
    for item in noms:
        if not isinstance(item, dict):
            continue
        reg = str(item.get("region", "")).lower().strip()
        txt = html.unescape(str(item.get("text", ""))).strip()
        if not txt:
            continue
        if fallback_first is None:
            fallback_first = txt
        if reg and reg not in by_region:
            by_region[reg] = txt

    # 감지된 ROM 국가에 해당하는 지역명을 우선 확인한 뒤 사용자 지정 우선순위 적용
    effective_priority: List[str] = []
    for std_reg in effective_regions:
        ss_code = STANDARD_TO_SS_REGION.get(std_reg)
        if ss_code and ss_code not in effective_priority:
            effective_priority.append(ss_code)
    for r in region_priority:
        rc = r.lower().strip()
        if rc and rc not in effective_priority:
            effective_priority.append(rc)

    chosen: Optional[str] = None
    for reg in effective_priority:
        if reg in by_region:
            chosen = sanitize_filename(by_region[reg])
            break

    if not chosen and fallback_first:
        chosen = sanitize_filename(fallback_first)

    if not chosen:
        return None

    if not strip_region and effective_regions:
        chosen = append_region_if_missing(chosen, effective_regions)

    return chosen


def resolve_system_id(system_arg: Optional[str]) -> Optional[int]:
    if not system_arg:
        return None
    val = system_arg.strip().lower()
    if val in ("", "auto", "전체", "자동"):
        return None
    if val.isdigit():
        return int(val)
    if val in SYSTEM_IDS:
        return SYSTEM_IDS[val]
    supported = ", ".join(sorted(SYSTEM_IDS.keys()))
    raise ValueError(f"알 수 없는 시스템 이름 '{system_arg}'. 숫자 ID 또는 다음 중 하나를 입력하세요:\n{supported}")


def infer_system_id_from_path(file_path: Path, root_folder: Optional[Path]) -> Optional[int]:
    """하위 폴더 이름(예: snes, gba, ps1 등)으로 ScreenScraper 시스템 ID를 자동 추정합니다."""
    parts = list(file_path.parent.parts)
    if root_folder is not None:
        try:
            rel_parent = file_path.parent.relative_to(root_folder)
            parts = list(rel_parent.parts) + [root_folder.name]
        except ValueError:
            pass
    for part in reversed(parts):
        key = re.sub(r"[^a-z0-9]", "", part.lower())
        if key in SYSTEM_IDS:
            return SYSTEM_IDS[key]
    return None


def collect_target_files(
    folder: Path,
    recursive: bool,
    extensions: Optional[set],
    all_files: bool,
) -> List[Path]:
    iterator: Iterable[Path] = folder.rglob("*") if recursive else folder.iterdir()
    files: List[Path] = []
    for p in sorted(iterator):
        if not p.is_file():
            continue
        try:
            rel_parts = p.relative_to(folder).parts[:-1]
        except ValueError:
            rel_parts = p.parent.parts
        if any(part.lower() in ESDE_MEDIA_DIRS for part in rel_parts):
            continue
        if p.name.startswith("rename_log_") and p.suffix.lower() == ".json":
            continue
        if p.name.lower() in IGNORED_METADATA_FILES:
            continue
        if not all_files and extensions is not None:
            if p.suffix.lower() not in extensions:
                continue
        files.append(p)
    return files


def deduplicate_destination(dst: Path, reserved: set, src: Path) -> Path:
    """대상 파일명이 이미 존재하거나 예약된 경우 번호를 붙여 덮어쓰기를 방지합니다."""
    if dst == src:
        return dst

    candidate = dst
    counter = 2
    while (candidate != src and candidate.exists()) or (str(candidate).lower() in reserved):
        candidate = dst.with_name(f"{dst.stem} ({counter}){dst.suffix}")
        counter += 1
    reserved.add(str(candidate).lower())
    return candidate


def build_plans(
    files: Sequence[Path],
    mode: str,
    dat_index: Optional[DatIndex] = None,
    api_client: Optional[ScreenScraperClient] = None,
    system_id: Optional[int] = None,
    regions: Sequence[str] = ("us", "wor", "eu", "jp", "kr", "ss"),
    use_rom_filename: bool = False,
    strip_region: bool = False,
    keep_extra_tags: bool = False,
    fallback_clean: bool = True,
    max_hash_mb: int = 512,
    root_folder: Optional[Path] = None,
    skip_arcade: bool = True,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> List[RenamePlan]:
    plans: List[RenamePlan] = []
    reserved: set = set()
    total = len(files)
    std_region_priority = normalize_region_priority(regions)

    for idx, src in enumerate(files, start=1):
        if stop_event is not None and stop_event.is_set():
            break

        if progress_callback is not None:
            display_name = str(src.relative_to(root_folder)) if root_folder else src.name
            progress_callback(idx, total, display_name)

        if skip_arcade and is_in_arcade_folder(src, root_folder):
            plans.append(RenamePlan(src=src, dst=src, reason="arcade-skip (보호됨)", changed=False))
            continue

        new_stem: Optional[str] = None
        reason = ""
        filename_regions = detect_regions_from_filename(src.stem)

        if mode == "clean":
            cleaned = clean_rom_stem(src.stem, strip_region=strip_region)
            new_stem = rebuild_clean_tags(
                cleaned,
                fallback_regions=filename_regions,
                strip_region=strip_region,
                keep_extra_tags=keep_extra_tags,
                region_priority=std_region_priority,
            )
            reason = f"clean ({', '.join(filename_regions)})" if (filename_regions and not strip_region) else "clean"

        elif mode == "dat":
            assert dat_index is not None
            hashes = compute_hashes(src, inspect_zip=True, max_hash_mb=max_hash_mb, fast_zip_header=True)
            if hashes is not None:
                matched = dat_index.lookup(hashes, region_priority=std_region_priority)
                if not matched and src.suffix.lower() == ".zip" and not hashes.md5:
                    # 헤더 CRC로 못 찾은 경우에만 압축 해제 후 MD5/SHA1 재시도
                    full_h = compute_hashes(src, inspect_zip=True, max_hash_mb=max_hash_mb, fast_zip_header=False)
                    if full_h is not None:
                        hashes = full_h
                        matched = dat_index.lookup(hashes, region_priority=std_region_priority)
                if matched:
                    new_stem = rebuild_clean_tags(
                        sanitize_filename(matched),
                        fallback_regions=filename_regions,
                        strip_region=strip_region,
                        keep_extra_tags=keep_extra_tags,
                        region_priority=std_region_priority,
                    )
                    reason = f"dat-hash ({hashes.crc32})"
            if not new_stem:
                if fallback_clean:
                    cleaned = clean_rom_stem(src.stem, strip_region=strip_region)
                    new_stem = rebuild_clean_tags(
                        cleaned,
                        fallback_regions=filename_regions,
                        strip_region=strip_region,
                        keep_extra_tags=keep_extra_tags,
                        region_priority=std_region_priority,
                    )
                    reason = "dat-miss -> clean"
                else:
                    new_stem = src.stem
                    reason = "dat-miss (skip)"

        elif mode == "api":
            assert api_client is not None
            if progress_callback is None:
                print(f"[{idx}/{total}] API 조회 중: {src.name}", file=sys.stderr)
            file_system_id = system_id if system_id is not None else infer_system_id_from_path(src, root_folder)
            hashes = compute_hashes(src, inspect_zip=True, max_hash_mb=max_hash_mb)
            query_rom_name = hashes.inner_name if (hashes and hashes.inner_name) else src.name
            jeu = api_client.fetch_game_by_info(
                rom_name=query_rom_name,
                hashes=hashes,
                system_id=file_system_id,
            )
            if jeu:
                raw_api_name = extract_game_name_from_api(
                    jeu,
                    regions,
                    use_rom_filename=use_rom_filename,
                    detected_regions=filename_regions,
                    strip_region=strip_region,
                )
                if raw_api_name:
                    new_stem = rebuild_clean_tags(
                        raw_api_name,
                        fallback_regions=filename_regions,
                        strip_region=strip_region,
                        keep_extra_tags=keep_extra_tags,
                    )
                reason = "api-jeuInfos"
            else:
                cleaned_query = clean_rom_stem(src.stem, strip_region=True)
                jeu = api_client.search_game_by_name(cleaned_query, system_id=file_system_id)
                if jeu:
                    raw_api_name = extract_game_name_from_api(
                        jeu,
                        regions,
                        use_rom_filename=False,
                        detected_regions=filename_regions,
                        strip_region=strip_region,
                    )
                    if raw_api_name:
                        new_stem = rebuild_clean_tags(
                            raw_api_name,
                            fallback_regions=filename_regions,
                            strip_region=strip_region,
                            keep_extra_tags=keep_extra_tags,
                        )
                    reason = "api-jeuRecherche"

            if not new_stem:
                if fallback_clean:
                    new_stem = clean_rom_stem(src.stem, strip_region=strip_region)
                    reason = "api-miss -> clean"
                else:
                    new_stem = src.stem
                    reason = "api-miss (skip)"

        if not new_stem:
            new_stem = src.stem

        raw_dst = src.with_name(f"{new_stem}{src.suffix}")
        final_dst = deduplicate_destination(raw_dst, reserved, src)
        plans.append(
            RenamePlan(
                src=src,
                dst=final_dst,
                reason=reason,
                changed=(final_dst != src),
            )
        )

    return plans


def execute_plans(plans: Sequence[RenamePlan], log_dir: Path) -> Optional[Path]:
    changed_plans = [p for p in plans if p.changed]
    if not changed_plans:
        return None

    records = []
    for p in changed_plans:
        p.src.rename(p.dst)
        records.append({
            "old_path": str(p.src.resolve()),
            "new_path": str(p.dst.resolve()),
            "reason": p.reason,
        })

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"rename_log_{ts}.json"
    log_path.write_text(
        json.dumps({"created_at": ts, "renames": records}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return log_path


def undo_renames(log_path: Path, apply: bool) -> int:
    data = json.loads(log_path.read_text(encoding="utf-8"))
    renames = data.get("renames", [])
    restored = 0

    for item in reversed(renames):
        old_p = Path(item["old_path"])
        new_p = Path(item["new_path"])
        if not new_p.exists():
            print(f"[건너뜀] 파일 없음: {new_p.name}")
            continue
        if old_p.exists():
            print(f"[건너뜀] 복구 대상이 이미 존재함: {old_p.name}")
            continue

        if apply:
            new_p.rename(old_p)
            print(f"[복구 완료] {new_p.name} -> {old_p.name}")
        else:
            print(f"[복구 예정] {new_p.name} -> {old_p.name}")
        restored += 1

    return restored


def launch_gui() -> int:
    """더블클릭 실행 시 열리는 모던 다크 테마 Tkinter GUI를 시작합니다."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass

    try:
        import tkinter as tk
        from tkinter import filedialog, font as tkfont, messagebox, ttk
    except ImportError as exc:
        print(
            "오류: Tkinter GUI 라이브러리를 불러올 수 없습니다.\n"
            "명령줄(CLI) 모드로 사용하거나 Python 설치 시 tcl/tk 옵션을 포함해 주세요.\n"
            f"상세 오류: {exc}",
            file=sys.stderr,
        )
        return 1

    # 다크 테마 팔레트
    COLORS = {
        "bg": "#12151C",
        "surface": "#1B202B",
        "surface_alt": "#222836",
        "input_bg": "#141821",
        "border": "#2E3648",
        "fg": "#E6ECF5",
        "fg_muted": "#9AA5B8",
        "accent": "#3B82F6",
        "accent_hover": "#2563EB",
        "accent_active": "#1D4ED8",
        "success": "#10B981",
        "success_hover": "#059669",
        "danger": "#EF4444",
        "changed_fg": "#60A5FA",
        "unchanged_fg": "#7C879C",
        "row_even": "#161B24",
        "row_odd": "#1A202B",
        "select_bg": "#273B5E",
    }

    if sys.platform == "win32":
        FONT_FAMILY = "Malgun Gothic"
    elif sys.platform == "darwin":
        FONT_FAMILY = "Apple SD Gothic Neo"
    else:
        FONT_FAMILY = "Sans"

    FONT_TITLE = (FONT_FAMILY, 13, "bold")
    FONT_SUBTITLE = (FONT_FAMILY, 9)
    FONT_SECTION = (FONT_FAMILY, 10, "bold")
    FONT_BODY = (FONT_FAMILY, 10)
    FONT_TABLE = (FONT_FAMILY, 9)
    FONT_BTN = (FONT_FAMILY, 10, "bold")

    class RenamerApp(tk.Tk):
        def __init__(self) -> None:
            super().__init__()
            self.title("Scrap Scope")
            self._apply_window_icon()
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            win_w = min(1200, max(860, int(sw * 0.82)))
            win_h = min(780, max(600, int(sh * 0.82)))
            pos_x = max(0, (sw - win_w) // 2)
            pos_y = max(0, (sh - win_h) // 2 - 20)
            self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
            self.minsize(820, 560)
            self.configure(bg=COLORS["bg"])

            self.plans: List[RenamePlan] = []
            self.item_to_plan: Dict[str, RenamePlan] = {}
            self.excluded_count: int = 0
            self.current_folder: Optional[Path] = None
            self.dat_files: List[Path] = []
            self.region_priority: List[str] = list(DEFAULT_REGION_PRIORITY)
            self.worker_thread: Optional[threading.Thread] = None
            self.stop_event = threading.Event()

            self._init_vars()
            self._configure_styles()
            self._build_ui()
            self._on_mode_change()

        def _apply_window_icon(self) -> None:
            candidates = []
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass) / "crosshair.ico")
            if getattr(sys, "frozen", False):
                candidates.append(Path(sys.executable).resolve().parent / "crosshair.ico")
            else:
                candidates.append(Path(__file__).resolve().parent / "crosshair.ico")
            for ico in candidates:
                if ico.is_file():
                    try:
                        self.iconbitmap(default=str(ico))
                        return
                    except Exception:  # noqa: BLE001
                        pass

        def _init_vars(self) -> None:
            self.folder_var = tk.StringVar()
            self.mode_var = tk.StringVar(value="dat")
            self.recursive_var = tk.BooleanVar(value=True)
            self.skip_arcade_var = tk.BooleanVar(value=True)
            self.auto_dat_var = tk.BooleanVar(value=True)
            self.all_files_var = tk.BooleanVar(value=False)
            self.strip_region_var = tk.BooleanVar(value=False)
            self.keep_extra_tags_var = tk.BooleanVar(value=False)
            self.fallback_clean_var = tk.BooleanVar(value=True)
            self.ext_var = tk.StringVar(value="")

            self.dat_display_var = tk.StringVar(value="자동 다운로드 사용 중 (수동 DAT 추가 선택 가능)")
            self.region_order_summary_var = tk.StringVar(value=self._format_region_order_summary())

            self.system_var = tk.StringVar(value="auto")
            self.regions_var = tk.StringVar(value="us,wor,eu,jp,kr,ss")
            self.use_rom_fn_var = tk.BooleanVar(value=False)
            self.devid_var = tk.StringVar(value=os.environ.get("SS_DEVID", ""))
            self.devpw_var = tk.StringVar(value=os.environ.get("SS_DEVPASSWORD", ""))
            self.user_var = tk.StringVar(value=os.environ.get("SS_USER", ""))
            self.userpw_var = tk.StringVar(value=os.environ.get("SS_PASSWORD", ""))

            self.status_var = tk.StringVar(value="대상 ROM 폴더를 선택한 뒤 [미리보기]를 눌러주세요.")

        def _configure_styles(self) -> None:
            style = ttk.Style(self)
            # clam 테마는 Windows/macOS/Linux 모두에서 커스텀 다크 색상을 완벽히 반영함
            style.theme_use("clam")

            self.option_add("*Font", FONT_BODY)
            self.option_add("*TCombobox*Listbox.background", COLORS["input_bg"])
            self.option_add("*TCombobox*Listbox.foreground", COLORS["fg"])
            self.option_add("*TCombobox*Listbox.selectBackground", COLORS["select_bg"])
            self.option_add("*TCombobox*Listbox.selectForeground", COLORS["fg"])

            style.configure(".", background=COLORS["bg"], foreground=COLORS["fg"], font=FONT_BODY)
            style.configure("App.TFrame", background=COLORS["bg"])
            style.configure("Card.TFrame", background=COLORS["surface"])
            style.configure("Card.TLabelframe", background=COLORS["surface"], bordercolor=COLORS["border"], relief="solid", borderwidth=1)
            style.configure("Card.TLabelframe.Label", background=COLORS["surface"], foreground=COLORS["fg"], font=FONT_SECTION)

            style.configure("Title.TLabel", background=COLORS["bg"], foreground=COLORS["fg"], font=FONT_TITLE)
            style.configure("Subtitle.TLabel", background=COLORS["bg"], foreground=COLORS["fg_muted"], font=FONT_SUBTITLE)
            style.configure("Card.TLabel", background=COLORS["surface"], foreground=COLORS["fg"], font=FONT_BODY)
            style.configure("Muted.TLabel", background=COLORS["surface"], foreground=COLORS["fg_muted"], font=FONT_SUBTITLE)
            style.configure("Status.TLabel", background=COLORS["bg"], foreground=COLORS["fg_muted"], font=FONT_BODY)

            style.configure(
                "Dark.TEntry",
                fieldbackground=COLORS["input_bg"],
                foreground=COLORS["fg"],
                insertcolor=COLORS["fg"],
                bordercolor=COLORS["border"],
                lightcolor=COLORS["border"],
                darkcolor=COLORS["border"],
                padding=(8, 6),
            )
            style.map("Dark.TEntry", bordercolor=[("focus", COLORS["accent"])])

            style.configure(
                "Dark.TCombobox",
                fieldbackground=COLORS["input_bg"],
                background=COLORS["surface_alt"],
                foreground=COLORS["fg"],
                arrowcolor=COLORS["fg"],
                bordercolor=COLORS["border"],
                padding=(6, 5),
            )
            style.map(
                "Dark.TCombobox",
                fieldbackground=[("readonly", COLORS["input_bg"])],
                foreground=[("readonly", COLORS["fg"])],
            )

            style.configure(
                "Dark.TRadiobutton",
                background=COLORS["surface"],
                foreground=COLORS["fg"],
                indicatorcolor=COLORS["input_bg"],
                indicatordiameter=14,
                padding=(4, 3),
            )
            style.map(
                "Dark.TRadiobutton",
                background=[("active", COLORS["surface"])],
                indicatorcolor=[("selected", COLORS["accent"])],
            )

            style.configure(
                "Dark.TCheckbutton",
                background=COLORS["surface"],
                foreground=COLORS["fg"],
                indicatorcolor=COLORS["input_bg"],
                indicatordiameter=14,
                padding=(4, 3),
            )
            style.map(
                "Dark.TCheckbutton",
                background=[("active", COLORS["surface"])],
                indicatorcolor=[("selected", COLORS["accent"])],
            )

            style.configure(
                "Secondary.TButton",
                background=COLORS["surface_alt"],
                foreground=COLORS["fg"],
                bordercolor=COLORS["border"],
                focusthickness=0,
                padding=(14, 7),
                font=FONT_BODY,
            )
            style.map(
                "Secondary.TButton",
                background=[("active", "#2D3548"), ("disabled", "#181C26")],
                foreground=[("disabled", "#5A6478")],
            )

            style.configure(
                "Primary.TButton",
                background=COLORS["accent"],
                foreground="#FFFFFF",
                bordercolor=COLORS["accent"],
                focusthickness=0,
                padding=(16, 7),
                font=FONT_BTN,
            )
            style.map(
                "Primary.TButton",
                background=[("active", COLORS["accent_hover"]), ("pressed", COLORS["accent_active"]), ("disabled", "#25344E")],
                foreground=[("disabled", "#7C8AA5")],
            )

            style.configure(
                "Success.TButton",
                background=COLORS["success"],
                foreground="#FFFFFF",
                bordercolor=COLORS["success"],
                focusthickness=0,
                padding=(16, 7),
                font=FONT_BTN,
            )
            style.map(
                "Success.TButton",
                background=[("active", COLORS["success_hover"]), ("disabled", "#1D3B34")],
                foreground=[("disabled", "#6C8E85")],
            )

            style.configure(
                "Dark.Treeview",
                background=COLORS["input_bg"],
                fieldbackground=COLORS["input_bg"],
                foreground=COLORS["fg"],
                bordercolor=COLORS["border"],
                rowheight=30,
                font=FONT_TABLE,
            )
            style.configure(
                "Dark.Treeview.Heading",
                background=COLORS["surface_alt"],
                foreground=COLORS["fg"],
                bordercolor=COLORS["border"],
                relief="flat",
                padding=(8, 8),
                font=FONT_SECTION,
            )
            style.map(
                "Dark.Treeview",
                background=[("selected", COLORS["select_bg"])],
                foreground=[("selected", "#FFFFFF")],
            )
            style.map("Dark.Treeview.Heading", background=[("active", "#2A3244")])

            style.configure(
                "Dark.Horizontal.TProgressbar",
                troughcolor=COLORS["surface_alt"],
                background=COLORS["accent"],
                bordercolor=COLORS["border"],
                lightcolor=COLORS["accent"],
                darkcolor=COLORS["accent"],
                thickness=8,
            )

            style.configure(
                "Dark.Vertical.TScrollbar",
                background=COLORS["surface_alt"],
                troughcolor=COLORS["input_bg"],
                bordercolor=COLORS["border"],
                arrowcolor=COLORS["fg_muted"],
            )
            style.configure(
                "Dark.Horizontal.TScrollbar",
                background=COLORS["surface_alt"],
                troughcolor=COLORS["input_bg"],
                bordercolor=COLORS["border"],
                arrowcolor=COLORS["fg_muted"],
            )

        def _build_ui(self) -> None:
            root_frame = ttk.Frame(self, style="App.TFrame", padding=(16, 14))
            root_frame.pack(fill=tk.BOTH, expand=True)

            # 1. 대상 폴더 선택
            folder_frame = ttk.LabelFrame(root_frame, text="  1. 대상 ROM 폴더  ", style="Card.TLabelframe", padding=(12, 10))
            folder_frame.pack(fill=tk.X, pady=(0, 10))
            folder_frame.columnconfigure(0, weight=1)

            ttk.Entry(folder_frame, textvariable=self.folder_var, style="Dark.TEntry").grid(row=0, column=0, sticky="ew", padx=(0, 10))
            ttk.Button(folder_frame, text="폴더 찾기...", style="Secondary.TButton", command=self._choose_folder).grid(row=0, column=1)

            # 2. 변환 방식 및 공통 옵션 (2단 그리드로 배치해 글자 잘림 방지)
            opt_frame = ttk.LabelFrame(root_frame, text="  2. 변환 방식 및 옵션  ", style="Card.TLabelframe", padding=(12, 10))
            opt_frame.pack(fill=tk.X, pady=(0, 10))

            mode_row = ttk.Frame(opt_frame, style="Card.TFrame")
            mode_row.pack(fill=tk.X, pady=(0, 8))
            ttk.Radiobutton(
                mode_row, text="DAT 해시 매칭 (추천 · 오프라인/자동 DAT)", variable=self.mode_var,
                value="dat", style="Dark.TRadiobutton", command=self._on_mode_change,
            ).pack(side=tk.LEFT, padx=(0, 20))
            ttk.Radiobutton(
                mode_row, text="오프라인 파일명 정리 (clean)", variable=self.mode_var,
                value="clean", style="Dark.TRadiobutton", command=self._on_mode_change,
            ).pack(side=tk.LEFT, padx=(0, 20))
            ttk.Radiobutton(
                mode_row, text="ScreenScraper API v2 직접 조회 (개발자 계정)", variable=self.mode_var,
                value="api", style="Dark.TRadiobutton", command=self._on_mode_change,
            ).pack(side=tk.LEFT)

            chk_grid = ttk.Frame(opt_frame, style="Card.TFrame")
            chk_grid.pack(fill=tk.X)
            for col in range(4):
                chk_grid.columnconfigure(col, weight=1)

            ttk.Checkbutton(chk_grid, text="하위 폴더 포함", variable=self.recursive_var, style="Dark.TCheckbutton").grid(row=0, column=0, sticky="w", pady=2)
            ttk.Checkbutton(chk_grid, text="아케이드 보호 (fbneo/mame 제외)", variable=self.skip_arcade_var, style="Dark.TCheckbutton").grid(row=0, column=1, sticky="w", pady=2)
            ttk.Checkbutton(chk_grid, text="매칭 실패 시 clean 정리 적용", variable=self.fallback_clean_var, style="Dark.TCheckbutton").grid(row=0, column=2, sticky="w", pady=2)
            ttk.Checkbutton(chk_grid, text="모든 파일 포함", variable=self.all_files_var, style="Dark.TCheckbutton").grid(row=0, column=3, sticky="w", pady=2)

            ttk.Checkbutton(chk_grid, text="부가 태그 유지 ((En), (Rev) 등)", variable=self.keep_extra_tags_var, style="Dark.TCheckbutton").grid(row=1, column=0, sticky="w", pady=(4, 0))
            ttk.Checkbutton(chk_grid, text="국가 태그도 모두 제거", variable=self.strip_region_var, style="Dark.TCheckbutton").grid(row=1, column=1, sticky="w", pady=(4, 0))

            ext_box = ttk.Frame(chk_grid, style="Card.TFrame")
            ext_box.grid(row=1, column=2, columnspan=2, sticky="ew", pady=(4, 0))
            ttk.Label(ext_box, text="확장자 직접 지정 (선택):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 8))
            ttk.Entry(ext_box, textvariable=self.ext_var, style="Dark.TEntry", width=26).pack(side=tk.LEFT, fill=tk.X, expand=True)

            # 3-A. DAT 설정 영역 (자동 다운로드 + ScreenScraper 국가/지역 선호도 정렬)
            self.dat_frame = ttk.LabelFrame(
                root_frame,
                text="  DAT 파일 설정 (GitHub 기종별 자동 다운로드 · 국가 선호도 정렬)  ",
                style="Card.TLabelframe",
                padding=(12, 10),
            )
            self.dat_frame.columnconfigure(1, weight=1)
            ttk.Checkbutton(
                self.dat_frame,
                text="GitHub에서 기종별 DAT 자동 다운로드",
                variable=self.auto_dat_var,
                style="Dark.TCheckbutton",
            ).grid(row=0, column=0, sticky="w", padx=(0, 14))
            ttk.Label(self.dat_frame, textvariable=self.dat_display_var, style="Muted.TLabel").grid(row=0, column=1, sticky="ew", padx=(0, 10))
            ttk.Button(self.dat_frame, text="수동 DAT 추가...", style="Secondary.TButton", command=self._choose_dat_files).grid(row=0, column=2, padx=(0, 6))
            ttk.Button(self.dat_frame, text="초기화", style="Secondary.TButton", command=self._clear_dat_files).grid(row=0, column=3)

            ttk.Label(self.dat_frame, text="국가/지역 선호도:", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
            ttk.Label(self.dat_frame, textvariable=self.region_order_summary_var, style="Muted.TLabel").grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=(8, 0))
            ttk.Button(
                self.dat_frame,
                text="국가 선호도 정렬...",
                style="Secondary.TButton",
                command=self._open_region_priority_dialog,
            ).grid(row=1, column=2, columnspan=2, sticky="e", pady=(8, 0))

            # 3-B. API 설정 영역
            self.api_frame = ttk.LabelFrame(
                root_frame,
                text="  ScreenScraper API v2 설정 (개발자 계정 필요 · 시스템 auto 시 하위폴더명으로 자동 감지)  ",
                style="Card.TLabelframe",
                padding=(12, 10),
            )
            api_row1 = ttk.Frame(self.api_frame, style="Card.TFrame")
            api_row1.pack(fill=tk.X, pady=(0, 8))
            ttk.Label(api_row1, text="시스템:", style="Card.TLabel").pack(side=tk.LEFT)
            sys_choices = ["auto"] + sorted(SYSTEM_IDS.keys())
            ttk.Combobox(api_row1, textvariable=self.system_var, values=sys_choices, style="Dark.TCombobox", width=15).pack(side=tk.LEFT, padx=(6, 16))
            ttk.Label(api_row1, text="지역 우선순위:", style="Card.TLabel").pack(side=tk.LEFT)
            ttk.Entry(api_row1, textvariable=self.regions_var, style="Dark.TEntry", width=24).pack(side=tk.LEFT, padx=(6, 16))
            ttk.Checkbutton(api_row1, text="표준 ROM 파일명 사용", variable=self.use_rom_fn_var, style="Dark.TCheckbutton").pack(side=tk.LEFT)

            api_row2 = ttk.Frame(self.api_frame, style="Card.TFrame")
            api_row2.pack(fill=tk.X)
            for idx_col in (1, 3, 5, 7):
                api_row2.columnconfigure(idx_col, weight=1)
            ttk.Label(api_row2, text="Dev ID:", style="Card.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6))
            ttk.Entry(api_row2, textvariable=self.devid_var, style="Dark.TEntry").grid(row=0, column=1, sticky="ew", padx=(0, 12))
            ttk.Label(api_row2, text="Dev PW:", style="Card.TLabel").grid(row=0, column=2, sticky="w", padx=(0, 6))
            ttk.Entry(api_row2, textvariable=self.devpw_var, show="*", style="Dark.TEntry").grid(row=0, column=3, sticky="ew", padx=(0, 12))
            ttk.Label(api_row2, text="회원 ID:", style="Card.TLabel").grid(row=0, column=4, sticky="w", padx=(0, 6))
            ttk.Entry(api_row2, textvariable=self.user_var, style="Dark.TEntry").grid(row=0, column=5, sticky="ew", padx=(0, 12))
            ttk.Label(api_row2, text="회원 PW:", style="Card.TLabel").grid(row=0, column=6, sticky="w", padx=(0, 6))
            ttk.Entry(api_row2, textvariable=self.userpw_var, show="*", style="Dark.TEntry").grid(row=0, column=7, sticky="ew")

            # 4. 하단 상태 줄 + 액션 버튼 바를 먼저 BOTTOM에 고정 (창을 줄여도 절대 잘리지 않음)
            bottom_container = ttk.Frame(root_frame, style="App.TFrame")
            bottom_container.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))

            status_row = ttk.Frame(bottom_container, style="App.TFrame")
            status_row.pack(fill=tk.X, pady=(0, 8))
            self.progress = ttk.Progressbar(status_row, mode="determinate", length=220, style="Dark.Horizontal.TProgressbar")
            self.progress.pack(side=tk.LEFT, padx=(0, 12))
            ttk.Label(status_row, textvariable=self.status_var, style="Status.TLabel").pack(side=tk.LEFT, fill=tk.X, expand=True)

            action_row = ttk.Frame(bottom_container, style="App.TFrame")
            action_row.pack(fill=tk.X)

            self.btn_preview = ttk.Button(action_row, text="미리보기", style="Primary.TButton", command=self._on_preview)
            self.btn_preview.pack(side=tk.LEFT)

            self.btn_undo = ttk.Button(action_row, text="되돌리기", style="Secondary.TButton", command=self._on_undo)
            self.btn_undo.pack(side=tk.LEFT, padx=(8, 0))

            self.btn_apply = ttk.Button(action_row, text="적용하기", style="Success.TButton", command=self._on_apply, state=tk.DISABLED)
            self.btn_apply.pack(side=tk.LEFT, padx=(8, 0))

            self.btn_stop = ttk.Button(action_row, text="중단", style="Secondary.TButton", command=self._on_stop, state=tk.DISABLED)
            self.btn_stop.pack(side=tk.RIGHT)

            self.btn_exclude = ttk.Button(
                action_row,
                text="제외",
                style="Secondary.TButton",
                command=self._on_exclude_selected,
                state=tk.DISABLED,
            )
            self.btn_exclude.pack(side=tk.RIGHT, padx=(0, 8))

            # 5. 미리보기 결과 테이블 (창 크기에 맞춰 가운데 영역이 자동으로 늘어나고 줄어듦)
            self.table_frame = ttk.LabelFrame(root_frame, text="  3. 변경 미리보기 (변경되는 파일만 표시 · Ctrl/Shift 다중선택 후 제외 가능)  ", style="Card.TLabelframe", padding=(10, 8))
            self.table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

            columns = ("folder", "status", "src", "dst", "reason")
            self.tree = ttk.Treeview(
                self.table_frame,
                columns=columns,
                show="headings",
                selectmode="extended",
                style="Dark.Treeview",
                height=5,
            )
            self.tree.bind("<Delete>", lambda _e: self._on_exclude_selected())
            self.tree.bind("<Control-a>", self._on_select_all_rows)
            self.tree.bind("<Control-A>", self._on_select_all_rows)
            self.tree.heading("folder", text="폴더", anchor=tk.W)
            self.tree.heading("status", text="상태", anchor=tk.CENTER)
            self.tree.heading("src", text="기존 파일명", anchor=tk.W)
            self.tree.heading("dst", text="변경될 파일명", anchor=tk.W)
            self.tree.heading("reason", text="처리 방식", anchor=tk.W)

            self.tree.column("folder", width=130, minwidth=80, anchor=tk.W, stretch=False)
            self.tree.column("status", width=68, minwidth=58, anchor=tk.CENTER, stretch=False)
            self.tree.column("src", width=340, minwidth=160, anchor=tk.W, stretch=True)
            self.tree.column("dst", width=360, minwidth=160, anchor=tk.W, stretch=True)
            self.tree.column("reason", width=160, minwidth=110, anchor=tk.W, stretch=False)

            self.tree.tag_configure("changed_even", foreground=COLORS["changed_fg"], background=COLORS["row_even"])
            self.tree.tag_configure("changed_odd", foreground=COLORS["changed_fg"], background=COLORS["row_odd"])
            self.tree.tag_configure("unchanged_even", foreground=COLORS["unchanged_fg"], background=COLORS["row_even"])
            self.tree.tag_configure("unchanged_odd", foreground=COLORS["unchanged_fg"], background=COLORS["row_odd"])

            vsb = ttk.Scrollbar(self.table_frame, orient=tk.VERTICAL, command=self.tree.yview, style="Dark.Vertical.TScrollbar")
            hsb = ttk.Scrollbar(self.table_frame, orient=tk.HORIZONTAL, command=self.tree.xview, style="Dark.Horizontal.TScrollbar")
            self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

            self.tree.grid(row=0, column=0, sticky="nsew")
            vsb.grid(row=0, column=1, sticky="ns")
            hsb.grid(row=1, column=0, sticky="ew")
            self.table_frame.rowconfigure(0, weight=1)
            self.table_frame.columnconfigure(0, weight=1)

        def _on_mode_change(self) -> None:
            mode = self.mode_var.get()
            self.dat_frame.pack_forget()
            self.api_frame.pack_forget()
            if mode == "dat":
                self.dat_frame.pack(fill=tk.X, pady=(0, 10), before=self.table_frame)
            elif mode == "api":
                self.api_frame.pack(fill=tk.X, pady=(0, 10), before=self.table_frame)

        def _choose_folder(self) -> None:
            selected = filedialog.askdirectory(title="ROM 파일이 들어있는 폴더 선택")
            if selected:
                self.folder_var.set(selected)

        def _choose_dat_files(self) -> None:
            paths = filedialog.askopenfilenames(
                title="No-Intro / Redump / Libretro .dat 파일 선택",
                filetypes=[("DAT / XML 파일", "*.dat *.xml"), ("모든 파일", "*.*")],
            )
            if paths:
                self.dat_files = [Path(p) for p in paths]
                names = ", ".join(p.name for p in self.dat_files)
                self.dat_display_var.set(f"수동 {len(self.dat_files)}개 선택됨: {names}")

        def _clear_dat_files(self) -> None:
            self.dat_files = []
            self.dat_display_var.set("자동 다운로드 사용 중 (수동 DAT 추가 선택 가능)")

        def _format_region_order_summary(self) -> str:
            top = self.region_priority[:6]
            suffix = " ..." if len(self.region_priority) > 6 else ""
            return " > ".join(top) + suffix

        def _open_region_priority_dialog(self) -> None:
            dlg = tk.Toplevel(self)
            dlg.title("ScreenScraper 국가/지역 선호도 정렬")
            dlg.geometry("460x520")
            dlg.minsize(400, 440)
            dlg.configure(bg=COLORS["bg"])
            dlg.transient(self)
            dlg.grab_set()

            label_map = {std: label for std, _code, label in SCREENSCRAPER_REGIONS}
            working_order = list(self.region_priority)

            container = ttk.Frame(dlg, style="App.TFrame", padding=14)
            container.pack(fill=tk.BOTH, expand=True)

            ttk.Label(
                container,
                text="위쪽에 있는 국가/지역일수록 우선 적용됩니다.",
                style="Title.TLabel",
            ).pack(anchor="w", pady=(0, 4))
            ttk.Label(
                container,
                text="DAT 중복 매칭, '원제 ~ 영문명' 병기 제목, 복수 국가 태그 순서에 반영됩니다.",
                style="Subtitle.TLabel",
            ).pack(anchor="w", pady=(0, 10))

            body = ttk.Frame(container, style="App.TFrame")
            body.pack(fill=tk.BOTH, expand=True, pady=(0, 12))
            body.columnconfigure(0, weight=1)
            body.rowconfigure(0, weight=1)

            lb = tk.Listbox(
                body,
                bg=COLORS["input_bg"],
                fg=COLORS["fg"],
                selectbackground=COLORS["accent"],
                selectforeground="#FFFFFF",
                highlightthickness=1,
                highlightbackground=COLORS["border"],
                relief="flat",
                font=FONT_BODY,
                activestyle="none",
            )
            lb.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

            def _refresh(select_idx: int = 0) -> None:
                lb.delete(0, tk.END)
                for rank, std in enumerate(working_order, start=1):
                    lb.insert(tk.END, f" {rank:2d}.  {label_map.get(std, std)}")
                if working_order:
                    idx = max(0, min(select_idx, len(working_order) - 1))
                    lb.selection_set(idx)
                    lb.activate(idx)
                    lb.see(idx)

            def _move(delta: int) -> None:
                sel = lb.curselection()
                if not sel:
                    return
                idx = sel[0]
                target = idx + delta
                if 0 <= target < len(working_order):
                    working_order[idx], working_order[target] = working_order[target], working_order[idx]
                    _refresh(target)

            def _move_top() -> None:
                sel = lb.curselection()
                if not sel or sel[0] == 0:
                    return
                idx = sel[0]
                item = working_order.pop(idx)
                working_order.insert(0, item)
                _refresh(0)

            def _reset() -> None:
                working_order[:] = list(DEFAULT_REGION_PRIORITY)
                _refresh(0)

            btn_col = ttk.Frame(body, style="App.TFrame")
            btn_col.grid(row=0, column=1, sticky="ns")
            ttk.Button(btn_col, text="▲ 위로", style="Secondary.TButton", command=lambda: _move(-1)).pack(fill=tk.X, pady=(0, 6))
            ttk.Button(btn_col, text="▼ 아래로", style="Secondary.TButton", command=lambda: _move(1)).pack(fill=tk.X, pady=(0, 6))
            ttk.Button(btn_col, text="⤒ 맨 위로", style="Secondary.TButton", command=_move_top).pack(fill=tk.X, pady=(0, 14))
            ttk.Button(btn_col, text="기본값 복원", style="Secondary.TButton", command=_reset).pack(fill=tk.X)

            footer = ttk.Frame(container, style="App.TFrame")
            footer.pack(fill=tk.X)

            def _save() -> None:
                self.region_priority = list(working_order)
                self.region_order_summary_var.set(self._format_region_order_summary())
                self.regions_var.set(",".join(STANDARD_TO_SS_REGION.get(r, r.lower()) for r in self.region_priority[:8]))
                dlg.destroy()

            ttk.Button(footer, text="적용", style="Primary.TButton", command=_save).pack(side=tk.RIGHT, padx=(8, 0))
            ttk.Button(footer, text="취소", style="Secondary.TButton", command=dlg.destroy).pack(side=tk.RIGHT)

            _refresh(0)

        def _autosize_tree_columns(self) -> None:
            """목록의 각 열(헤더 + 표시된 행)의 실제 글자 너비를 측정해 열 간격을 자동 조절합니다."""
            cell_font = tkfont.Font(font=FONT_TABLE)
            head_font = tkfont.Font(font=FONT_SECTION)
            col_limits = {
                "folder": (90, 260),
                "status": (64, 90),
                "src": (180, 760),
                "dst": (180, 760),
                "reason": (130, 280),
            }
            padding_px = 28

            for col in ("folder", "status", "src", "dst", "reason"):
                heading_text = str(self.tree.heading(col, "text"))
                max_w = head_font.measure(heading_text) + padding_px
                for item_id in self.tree.get_children():
                    val = str(self.tree.set(item_id, col))
                    w = cell_font.measure(val) + padding_px
                    if w > max_w:
                        max_w = w
                min_w, cap_w = col_limits[col]
                final_w = max(min_w, min(max_w, cap_w))
                self.tree.column(col, width=final_w, minwidth=min_w, stretch=False)

        def _set_busy(self, busy: bool) -> None:
            state = tk.DISABLED if busy else tk.NORMAL
            self.btn_preview.configure(state=state)
            self.btn_undo.configure(state=state)
            self.btn_stop.configure(state=tk.NORMAL if busy else tk.DISABLED)
            if busy:
                self.btn_apply.configure(state=tk.DISABLED)
                self.btn_exclude.configure(state=tk.DISABLED)

        def _on_stop(self) -> None:
            self.stop_event.set()
            self.status_var.set("작업 중단 요청 중...")

        def _on_preview(self) -> None:
            folder_str = self.folder_var.get().strip()
            if not folder_str:
                messagebox.showwarning("폴더 필요", "먼저 대상 ROM 폴더를 선택해 주세요.")
                return
            folder = Path(folder_str)
            if not folder.is_dir():
                messagebox.showerror("폴더 오류", f"폴더를 찾을 수 없습니다:\n{folder}")
                return

            mode = self.mode_var.get()
            auto_dat = self.auto_dat_var.get()
            skip_arcade = self.skip_arcade_var.get()
            if mode == "dat" and not self.dat_files and not auto_dat:
                messagebox.showwarning(
                    "DAT 파일 필요",
                    "DAT 모드에서는 'GitHub에서 기종별 DAT 자동 다운로드'를 체크하거나 수동으로 .dat 파일을 선택해야 합니다.",
                )
                return

            api_client: Optional[ScreenScraperClient] = None
            system_id: Optional[int] = None
            if mode == "api":
                devid = self.devid_var.get().strip()
                devpw = self.devpw_var.get().strip()
                if not devid or not devpw:
                    messagebox.showwarning(
                        "API 계정 필요",
                        "ScreenScraper API v2는 개발자 계정(Dev ID / Dev PW)이 필요합니다.\n"
                        "계정이 없다면 DAT 해시 매칭(dat) 또는 오프라인 정리(clean) 모드를 사용하세요.",
                    )
                    return
                try:
                    system_id = resolve_system_id(self.system_var.get())
                except ValueError as e:
                    messagebox.showerror("시스템 설정 오류", str(e))
                    return
                api_client = ScreenScraperClient(
                    dev_id=devid,
                    dev_password=devpw,
                    user_id=self.user_var.get().strip(),
                    user_password=self.userpw_var.get().strip(),
                )

            ext_text = self.ext_var.get().strip()
            extensions = DEFAULT_ROM_EXTENSIONS
            if ext_text:
                extensions = {
                    e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}"
                    for e in ext_text.split(",")
                    if e.strip()
                }

            files = collect_target_files(
                folder,
                recursive=self.recursive_var.get(),
                extensions=extensions,
                all_files=self.all_files_var.get(),
            )
            if not files:
                messagebox.showinfo("파일 없음", "대상 폴더에 처리할 ROM 파일이 없습니다.\n(필요하면 '모든 파일 포함'에 체크하세요)")
                return

            for item in self.tree.get_children():
                self.tree.delete(item)
            self.plans = []
            self.item_to_plan = {}
            self.excluded_count = 0
            self.current_folder = folder
            self.stop_event.clear()
            self.progress.configure(maximum=len(files), value=0)
            self._set_busy(True)
            self.status_var.set(f"분석 시작... (총 {len(files)}개 파일)")

            if mode == "api":
                regions = [r.strip() for r in self.regions_var.get().split(",") if r.strip()]
            else:
                regions = list(self.region_priority)
            dat_paths = list(self.dat_files)
            strip_region = self.strip_region_var.get()
            keep_extra_tags = self.keep_extra_tags_var.get()
            fallback_clean = self.fallback_clean_var.get()
            use_rom_fn = self.use_rom_fn_var.get()

            def _worker() -> None:
                try:
                    dat_index: Optional[DatIndex] = None
                    if mode == "dat":
                        effective_dats = list(dat_paths)
                        if auto_dat:
                            mgr = GitHubDatManager()
                            auto_paths = mgr.prepare_dats_for_files(
                                files=files,
                                root_folder=folder,
                                skip_arcade=skip_arcade,
                                status_callback=lambda msg: self.after(0, lambda m=msg: self.status_var.set(m)),
                            )
                            for ap in auto_paths:
                                if ap not in effective_dats:
                                    effective_dats.append(ap)
                        self.after(0, lambda n=len(effective_dats): self.status_var.set(f"DAT 파일 {n}개 색인 중..."))
                        dat_index = DatIndex()
                        if effective_dats:
                            dat_index.load(effective_dats)

                    def _on_progress(idx: int, total: int, name: str) -> None:
                        self.after(0, lambda: self._update_progress(idx, total, name))

                    plans = build_plans(
                        files=files,
                        mode=mode,
                        dat_index=dat_index,
                        api_client=api_client,
                        system_id=system_id,
                        regions=regions,
                        use_rom_filename=use_rom_fn,
                        strip_region=strip_region,
                        keep_extra_tags=keep_extra_tags,
                        fallback_clean=fallback_clean,
                        root_folder=folder,
                        skip_arcade=skip_arcade,
                        progress_callback=_on_progress,
                        stop_event=self.stop_event,
                    )
                    self.after(0, lambda: self._finish_preview(plans, None))
                except Exception as exc:  # noqa: BLE001
                    self.after(0, lambda err=exc: self._finish_preview([], err))

            self.worker_thread = threading.Thread(target=_worker, daemon=True)
            self.worker_thread.start()

        def _update_progress(self, idx: int, total: int, filename: str) -> None:
            self.progress.configure(value=idx)
            self.status_var.set(f"[{idx}/{total}] 처리 중: {filename}")

        def _finish_preview(self, plans: List[RenamePlan], error: Optional[Exception]) -> None:
            self._set_busy(False)
            if error is not None:
                self.status_var.set("오류 발생")
                messagebox.showerror("처리 오류", str(error))
                return

            self.plans = plans
            changed_count = 0
            seen_dirs = set()
            assert self.current_folder is not None

            visible_idx = 0
            for p in plans:
                rel_parent = p.src.parent.relative_to(self.current_folder)
                folder_label = "." if str(rel_parent) == "." else str(rel_parent)
                seen_dirs.add(folder_label)
                if not p.changed:
                    continue
                changed_count += 1
                parity = "even" if visible_idx % 2 == 0 else "odd"
                visible_idx += 1
                item_id = self.tree.insert(
                    "", tk.END,
                    values=(folder_label, "변경", p.src.name, p.dst.name, p.reason),
                    tags=(f"changed_{parity}",),
                )
                self.item_to_plan[item_id] = p

            self._autosize_tree_columns()

            unchanged_count = len(plans) - changed_count
            stopped_msg = " (중단됨)" if self.stop_event.is_set() else ""
            if changed_count > 0:
                self.status_var.set(
                    f"미리보기 완료{stopped_msg}: {len(seen_dirs)}개 폴더 / 총 {len(plans)}개 중 {changed_count}개 변경 예정 ({unchanged_count}개 유지 숨김)"
                )
            else:
                self.status_var.set(
                    f"미리보기 완료{stopped_msg}: {len(seen_dirs)}개 폴더 / 총 {len(plans)}개 파일 모두 변경 불필요"
                )
            has_changes = changed_count > 0
            self.btn_apply.configure(state=tk.NORMAL if has_changes else tk.DISABLED)
            self.btn_exclude.configure(state=tk.NORMAL if has_changes else tk.DISABLED)

        def _on_apply(self) -> None:
            if not self.plans or self.current_folder is None:
                return
            changed_count = sum(1 for p in self.plans if p.changed)
            if changed_count == 0:
                messagebox.showinfo("알림", "변경할 파일이 없습니다.")
                return

            confirm = messagebox.askyesno(
                "파일명 변경 확인",
                f"총 {changed_count}개 파일의 이름을 실제로 변경합니다.\n"
                "복구용 로그(rename_log_*.json)가 최상위 폴더에 자동 저장됩니다.\n\n진행할까요?",
            )
            if not confirm:
                return

            try:
                log_path = execute_plans(self.plans, log_dir=self.current_folder)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("변경 실패", f"파일명 변경 중 오류가 발생했습니다:\n{exc}")
                return

            self.btn_apply.configure(state=tk.DISABLED)
            self.btn_exclude.configure(state=tk.DISABLED)
            self.plans = []
            self.item_to_plan = {}
            self.status_var.set(f"변경 완료! ({changed_count}개) 복구 로그: {log_path.name if log_path else '-'}")
            messagebox.showinfo(
                "완료",
                f"{changed_count}개 파일명 변경을 완료했습니다.\n\n복구 로그:\n{log_path}",
            )

        def _on_select_all_rows(self, _event=None):
            children = self.tree.get_children()
            if children:
                self.tree.selection_set(children)
            return "break"

        def _on_exclude_selected(self) -> None:
            selected = list(self.tree.selection())
            if not selected:
                self.status_var.set("제외할 항목을 목록에서 먼저 선택해 주세요. (Ctrl/Shift 다중선택 가능)")
                return

            excluded_plans = set()
            for item_id in selected:
                plan = self.item_to_plan.pop(item_id, None)
                if plan is not None:
                    excluded_plans.add(id(plan))
                if self.tree.exists(item_id):
                    self.tree.delete(item_id)

            if excluded_plans:
                self.plans = [p for p in self.plans if id(p) not in excluded_plans]
                self.excluded_count += len(excluded_plans)

            remaining_ids = self.tree.get_children()
            for idx, item_id in enumerate(remaining_ids):
                parity = "even" if idx % 2 == 0 else "odd"
                self.tree.item(item_id, tags=(f"changed_{parity}",))

            remaining_changes = sum(1 for p in self.plans if p.changed)
            has_changes = remaining_changes > 0
            self.btn_apply.configure(state=tk.NORMAL if has_changes else tk.DISABLED)
            self.btn_exclude.configure(state=tk.NORMAL if has_changes else tk.DISABLED)
            self.status_var.set(
                f"{len(selected)}개 항목 제외됨 — 남은 변경 예정: {remaining_changes}개 (총 {self.excluded_count}개 제외)"
            )

        def _on_undo(self) -> None:
            initial_dir = self.folder_var.get().strip() or str(Path.cwd())
            selected = filedialog.askopenfilename(
                title="복구 로그 파일(rename_log_*.json) 선택",
                initialdir=initial_dir,
                filetypes=[("복구 로그 JSON", "rename_log_*.json"), ("JSON 파일", "*.json")],
            )
            if not selected:
                return

            log_path = Path(selected)
            try:
                data = json.loads(log_path.read_text(encoding="utf-8"))
                count = len(data.get("renames", []))
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("로그 오류", f"로그 파일을 읽을 수 없습니다:\n{exc}")
                return

            if not messagebox.askyesno("되돌리기 확인", f"로그에 기록된 {count}개 파일명을 원래대로 복구할까요?"):
                return

            restored = undo_renames(log_path, apply=True)
            self.status_var.set(f"복구 완료: {restored}개 파일이 원래 이름으로 되돌아갔습니다.")
            messagebox.showinfo("복구 완료", f"총 {restored}개 파일명을 원래대로 복구했습니다.")

    app = RenamerApp()
    app.mainloop()
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="폴더 및 하위 폴더 내 ROM 파일명을 ScreenScraper가 잘 수집하는 국가별 표준 게임명으로 변경합니다.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""사용 예시:
  0) 더블클릭 또는 GUI 창 열기:
     python3 screenscraper_renamer.py

  1) 오프라인 파일명 정리 (하위 폴더 포함 미리보기):
     python3 screenscraper_renamer.py ./roms --mode clean

  2) 오프라인 파일명 정리 (실제 적용):
     python3 screenscraper_renamer.py ./roms --mode clean --apply

  3) 최상위 폴더만 대상으로 실행:
     python3 screenscraper_renamer.py ./roms --mode clean --no-recursive

  4) No-Intro / Redump DAT 해시 매칭 (가장 정확, API 키 불필요):
     python3 screenscraper_renamer.py ./roms --mode dat --dat "Nintendo - Super Nintendo Entertainment System.dat" --apply

  5) ScreenScraper API v2 직접 조회:
     python3 screenscraper_renamer.py ./roms --mode api --system auto --devid YOUR_DEV_ID --devpassword YOUR_DEV_PW --user YOUR_ID --password YOUR_PW --apply

  6) 이전 변경 되돌리기:
     python3 screenscraper_renamer.py --undo ./roms/rename_log_20261128_093000.json --apply
""",
    )
    parser.add_argument("folder", nargs="?", help="ROM 파일이 들어있는 대상 폴더 경로")
    parser.add_argument("--gui", action="store_true", help="그래픽 창(GUI) 모드로 실행합니다.")
    parser.add_argument(
        "--mode",
        choices=["clean", "dat", "api"],
        default="clean",
        help="변경 방식: clean(오프라인 정리), dat(DAT 해시 매칭), api(ScreenScraper API 조회) [기본값: clean]",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="실제로 파일명을 변경합니다. 생략하면 미리보기(Dry-run)만 출력합니다.",
    )
    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        default=True,
        help="하위 폴더까지 모두 탐색합니다. [기본값: 활성화]",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_false",
        dest="recursive",
        help="하위 폴더를 제외하고 지정한 폴더 바로 아래 파일만 탐색합니다.",
    )
    parser.add_argument(
        "--ext",
        help="대상 확장자 지정 (쉼표 구분, 예: .sfc,.smc,.zip). 생략 시 기본 ROM 확장자 사용",
    )
    parser.add_argument(
        "--all-files",
        action="store_true",
        help="확장자 필터 없이 폴더 내 모든 파일을 대상으로 합니다.",
    )
    parser.add_argument(
        "--strip-region",
        action="store_true",
        help="(USA), (Japan), (Korea) 등 국가/지역 태그까지 제거하고 순수 제목만 남깁니다.",
    )
    parser.add_argument(
        "--keep-extra-tags",
        action="store_true",
        help="(En), (SGB Enhanced), (Rev 1) 등 국가 외 부가 태그까지 모두 유지합니다.",
    )
    parser.add_argument(
        "--no-fallback-clean",
        action="store_true",
        help="dat/api 매칭 실패 시 clean 정리를 적용하지 않고 원본 이름을 유지합니다.",
    )
    parser.add_argument(
        "--max-hash-mb",
        type=int,
        default=512,
        help="해시를 계산할 최대 파일 크기(MB) [기본값: 512]",
    )

    # DAT 모드 옵션
    parser.add_argument(
        "--dat",
        action="append",
        help="수동 .dat/.xml 파일 경로 (여러 번 지정 가능, 생략 시 GitHub 자동 다운로드 사용)",
    )
    parser.add_argument(
        "--auto-dat",
        action="store_true",
        help="GitHub(libretro-database)에서 기종별 DAT를 자동 다운로드해 함께 사용합니다.",
    )
    parser.add_argument(
        "--include-arcade",
        action="store_true",
        help="기본 보호되는 아케이드 폴더(fbneo, mame2003p 등)도 이름 변경 대상에 포함합니다.",
    )

    # API 모드 옵션
    parser.add_argument(
        "--system",
        help="시스템 이름 또는 ScreenScraper systemeid (예: snes, nes, gba, ps1, mame, 4, auto)",
    )
    parser.add_argument(
        "--regions",
        default="us,wor,eu,jp,kr,ss",
        help="API 모드 게임명 지역 우선순위 (쉼표 구분) [기본값: us,wor,eu,jp,kr,ss]",
    )
    parser.add_argument(
        "--use-rom-filename",
        action="store_true",
        help="API 모드에서 게임 제목 대신 ScreenScraper에 등록된 표준 ROM 파일명 사용",
    )
    parser.add_argument("--devid", default=os.environ.get("SS_DEVID", ""), help="ScreenScraper 개발자 ID (또는 환경변수 SS_DEVID)")
    parser.add_argument("--devpassword", default=os.environ.get("SS_DEVPASSWORD", ""), help="ScreenScraper 개발자 비밀번호 (또는 환경변수 SS_DEVPASSWORD)")
    parser.add_argument("--user", default=os.environ.get("SS_USER", ""), help="ScreenScraper 회원 ID (또는 환경변수 SS_USER)")
    parser.add_argument("--password", default=os.environ.get("SS_PASSWORD", ""), help="ScreenScraper 회원 비밀번호 (또는 환경변수 SS_PASSWORD)")
    parser.add_argument("--delay", type=float, default=1.2, help="API 요청 간 대기 시간(초) [기본값: 1.2]")

    # 복구 모드 옵션
    parser.add_argument("--undo", help="지정한 rename_log_*.json 파일로 파일명 변경을 되돌립니다.")
    parser.add_argument("--list-systems", action="store_true", help="내장된 시스템 이름과 ScreenScraper ID 목록을 출력합니다.")

    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    # 인자 없이 실행(더블클릭 등)하면 바로 GUI 창 실행
    raw_args = sys.argv[1:] if argv is None else list(argv)
    if not raw_args:
        return launch_gui()

    args = parse_args(raw_args)

    if args.gui:
        return launch_gui()

    if args.list_systems:
        print("지원 시스템 단축명 -> ScreenScraper systemeid:")
        for k, v in sorted(SYSTEM_IDS.items(), key=lambda kv: (kv[1], kv[0])):
            print(f"  {k:<14} -> {v}")
        return 0

    if args.undo:
        log_path = Path(args.undo)
        if not log_path.is_file():
            print(f"오류: 로그 파일을 찾을 수 없습니다: {log_path}", file=sys.stderr)
            return 1
        count = undo_renames(log_path, apply=args.apply)
        if not args.apply:
            print(f"\n[미리보기] {count}개 파일 복구 예정. 실제 복구하려면 --apply 옵션을 추가하세요.")
        else:
            print(f"\n총 {count}개 파일 복구 완료.")
        return 0

    if not args.folder:
        print("오류: 대상 폴더 경로를 입력하세요. 도움말은 --help 를 참고하세요.", file=sys.stderr)
        return 1

    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"오류: 폴더를 찾을 수 없습니다: {folder}", file=sys.stderr)
        return 1

    extensions = DEFAULT_ROM_EXTENSIONS
    if args.ext:
        extensions = {
            e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}"
            for e in args.ext.split(",")
            if e.strip()
        }

    files = collect_target_files(folder, recursive=args.recursive, extensions=extensions, all_files=args.all_files)
    if not files:
        print("대상 파일이 없습니다. (--ext 또는 --all-files 옵션을 확인하세요)")
        return 0

    dat_index: Optional[DatIndex] = None
    api_client: Optional[ScreenScraperClient] = None
    system_id: Optional[int] = None

    skip_arcade = not args.include_arcade

    if args.mode == "dat":
        dat_paths: List[Path] = []
        if args.dat:
            for p_str in args.dat:
                dp = Path(p_str)
                if not dp.is_file():
                    print(f"오류: DAT 파일을 찾을 수 없습니다: {dp}", file=sys.stderr)
                    return 1
                dat_paths.append(dp)
        if args.auto_dat or not dat_paths:
            mgr = GitHubDatManager()
            auto_paths = mgr.prepare_dats_for_files(
                files=files,
                root_folder=folder,
                skip_arcade=skip_arcade,
                status_callback=lambda msg: print(msg, file=sys.stderr),
            )
            for ap in auto_paths:
                if ap not in dat_paths:
                    dat_paths.append(ap)
        dat_index = DatIndex()
        if dat_paths:
            dat_index.load(dat_paths)
            print(f"DAT {len(dat_paths)}개 로드 완료: {dat_index.entry_count:,}개 ROM 엔트리 색인됨.")
        else:
            print("경고: 자동 다운로드된 DAT가 없습니다. 매칭 실패 시 clean 정리로 진행합니다.", file=sys.stderr)

    elif args.mode == "api":
        if not args.devid or not args.devpassword:
            print(
                "오류: ScreenScraper API v2는 개발자 자격 증명(--devid, --devpassword 또는 환경변수 SS_DEVID, SS_DEVPASSWORD)이 필요합니다.\n"
                "개발자 계정이 없다면 --mode dat (No-Intro/Redump DAT) 또는 --mode clean 모드를 사용하세요.",
                file=sys.stderr,
            )
            return 1
        try:
            system_id = resolve_system_id(args.system)
        except ValueError as e:
            print(f"오류: {e}", file=sys.stderr)
            return 1
        api_client = ScreenScraperClient(
            dev_id=args.devid,
            dev_password=args.devpassword,
            user_id=args.user,
            user_password=args.password,
            delay=args.delay,
        )

    regions = [r.strip() for r in args.regions.split(",") if r.strip()]
    plans = build_plans(
        files=files,
        mode=args.mode,
        dat_index=dat_index,
        api_client=api_client,
        system_id=system_id,
        regions=regions,
        use_rom_filename=args.use_rom_filename,
        strip_region=args.strip_region,
        keep_extra_tags=args.keep_extra_tags,
        fallback_clean=not args.no_fallback_clean,
        max_hash_mb=args.max_hash_mb,
        root_folder=folder,
        skip_arcade=skip_arcade,
    )

    changed_count = 0
    for p in plans:
        rel_src = p.src.relative_to(folder)
        rel_dst = p.dst.relative_to(folder)
        if p.changed:
            changed_count += 1
            print(f"[변경] {rel_src}  ==>  {rel_dst}   ({p.reason})")
        else:
            print(f"[유지] {rel_src}   ({p.reason})")

    print(f"\n총 {len(plans)}개 파일 중 {changed_count}개 변경 대상.")

    if not args.apply:
        if changed_count > 0:
            print("미리보기(Dry-run) 모드입니다. 실제로 파일명을 변경하려면 --apply 옵션을 추가해 실행하세요.")
        return 0

    log_path = execute_plans(plans, log_dir=folder)
    if log_path:
        print(f"변경 완료! 복구 로그 저장됨: {log_path}")
    else:
        print("변경할 파일이 없습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
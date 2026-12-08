#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
==============================================================================
파일: gui/main_window.py
역할 및 목적:
    WNAP Manager 애플리케이션의 메인 사용자 인터페이스(GUI).
    CustomTkinter 기반의 다크 테마 GUI로, 소스 폴더 선택, 옵션 설정(dry-run, 안전모드 등),
    파이프라인 실행 제어(시작/일시정지/취소), 실시간 진행률(Progress Bar) 표시,
    처리 결과 목록(Treeview) 시각화 및 수동 장르 확인 대화상자 인터랙션을 제공합니다.
주요 구성 요소:
    - MainWindow: 메인 윈도우 클래스
    - _run_pipeline_thread(): 백그라운드 스레드에서 PipelineOrchestrator 구동
    - _update_progress(), _update_treeview(): UI 스레드 안전 갱신
상호 연관 관계 및 의존성:
    - Caller: main.py
    - Callee: core.pipeline_orchestrator.PipelineOrchestrator, core.pipeline_logger.PipelineLogger,
              gui.genre_confirm_dialog.show_genre_confirm_dialog, gui.utils.*, config.pipeline_config
수정 시 주의사항:
    - 파이프라인 처리는 긴 I/O 작업이므로 반드시 백그라운드 워커 스레드에서 실행하고, UI 갱신은 큐 또는 `root.after()`를 통해야 스레드 경합(Freeze)이 발생하지 않습니다.
==============================================================================
"""
import customtkinter as ctk
from tkinter import filedialog, messagebox
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Optional, Callable, List, Dict, Any
import threading
import queue
import os
import subprocess
import sys
from datetime import datetime
import time
import json

from config.pipeline_config import PipelineConfig, GENRE_WHITELIST
from core.pipeline_orchestrator import PipelineOrchestrator, PipelineResult
from core.pipeline_logger import PipelineLogger
from core.novel_task import NovelTask
from core.path_utils import get_config_path
from core.version import __version__, get_full_version
from gui.genre_confirm_dialog import show_genre_confirm_dialog
from gui.utils.state_manager import WindowStateManager
from gui.utils.tooltip_manager import TooltipManager, create_tooltip


# ============================================================================
# 테마 및 스타일 상수 정의 (고대비 테마)
# ============================================================================
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# 폰트 설정
FONT_FAMILY = "Segoe UI"
FONT_FAMILY_MONO = "Consolas"

# 폰트 크기 (시인성 향상)
FONT_SIZE_SMALL = 14
FONT_SIZE_BASE = 16
FONT_SIZE_MEDIUM = 18
FONT_SIZE_LARGE = 20
FONT_SIZE_XLARGE = 22
FONT_SIZE_DASHBOARD = 28

# 고대비 테마 딕셔너리
THEME = {
    # 배경색 (밝은 다크 그레이)
    "bg_main": "#2b2b2b",
    "bg_card": "#363636",
    "bg_card_hover": "#404040",
    "bg_input": "#1e1e1e",
    "bg_highlight": "#4a4a4a",
    
    # 텍스트 색상 (고대비)
    "text_primary": "#FFFFFF",
    "text_secondary": "#E0E0E0",
    "text_muted": "#B0B0B0",
    
    # 버튼 텍스트 색상 (WCAG AA+ 고대비 시인성)
    "button_text": "#FFFFFF",
    "button_text_disabled": "#9CA3AF",
    "button_disabled_bg": "#3A3F47",
    "button_disabled_border": "#4B5563",
    
    # 강조 색상 (다크 테마에서 흰색 글자 대비 >= 4.8:1 보장)
    "status_info": "#60A5FA",
    "accent_blue": "#2563EB",
    "accent_blue_hover": "#1D4ED8",
    "accent_green": "#15803D",
    "accent_green_hover": "#166534",
    "accent_gray": "#475569",
    "accent_gray_hover": "#334155",
    "accent_purple": "#7C3AED",
    "accent_purple_hover": "#6D28D9",
    "accent_orange": "#C2410C",
    "accent_orange_hover": "#9A3412",
    "accent_indigo": "#1D4ED8",
    "accent_indigo_hover": "#1E40AF",
    "accent_red": "#DC2626",
    "accent_red_hover": "#B91C1C",
    
    # 상태 색상
    "status_success": "#4ade80",
    "status_error": "#f87171",
    "status_warning": "#fbbf24",
    "status_skipped": "#94a3b8",
    
    # 프로그레스 바 색상
    "progress_dryrun": "#87CEEB",    # 하늘색
    "progress_execute": "#4ade80",   # 초록색
    
    # 테이블 색상
    "table_bg": "#2b2b2b",
    "table_header": "#404040",
    "table_row_odd": "#2b2b2b",
    "table_row_even": "#333333",
    "table_selected": "#4A90D9",
    "table_border": "#505050",
}

# 패딩 및 여백
PADDING_SMALL = 8
PADDING_BASE = 12
PADDING_LARGE = 15
PADDING_XLARGE = 20

# 버튼 크기
BUTTON_HEIGHT = 45
BUTTON_WIDTH_SMALL = 110
BUTTON_WIDTH_MEDIUM = 140
BUTTON_CORNER_RADIUS = 10

# 툴팁 텍스트
TOOLTIP_TEXTS = {
    "dry_run": "Dry-run 모드: 실제 파일을 이동하지 않고\n미리보기만 수행합니다.\n결과를 확인한 후 실제 실행을 진행하세요.",
    "log_level": "로그 레벨: 기록할 로그의 상세 수준을 설정합니다.\n• DEBUG: 모든 상세 정보\n• INFO: 일반 정보\n• WARNING: 경고만\n• ERROR: 오류만",
    "confirm_dialog": "실행 전 확인: 파이프라인 실행 전에\n확인 대화상자를 표시합니다.\n실수로 인한 파일 이동을 방지합니다.",
    "save_settings": "현재 설정을 저장합니다.\n다음 실행 시 자동으로 불러옵니다.",
    "source_folder": "정리할 웹소설 파일들이 있는 폴더를 선택하세요.",
    "target_folder": "정리된 파일들이 저장될 폴더입니다.\n비워두면 소스폴더/정리완료 에 저장됩니다.",
    "manage_dict": "장르 사전 관리: 중국 웹소설 음독 패턴 및 통합 장르 키워드 사전을 최적화/동기화합니다.",
    "organize_initial_folders": "초성 폴더 정리: 지정 폴더의 직계 파일들을 앞부분 [장르]와 공백을 제외한\n첫 글자 기준으로 9개 서브폴더(0-9, A-Z, 가나~파하)로 이동합니다.",
    "btn_folder": "1단계 [폴더 스캔]: 소스 폴더 내의 소설 파일들을 탐색하고 스캔합니다.",
    "btn_genre": "2단계 [장르 추론]: 키워드, 사전, 웹 검색을 활용하여 장르와 국적을 정밀 추론합니다. (파일명 정규화는 자동 실행되지 않음)",
    "btn_normalize": "3단계 [파일명 정규화]: 현재 장르 및 규칙을 바탕으로 정규화 파일명 미리보기를 생성합니다.",
    "btn_execute": "4단계 [정규화 실행]: 미리보기된 정규화 파일명으로 타겟 폴더에 파일을 이동/저장합니다.",
    "btn_apply_source": "소스에 즉시 반영: 미리보기된 정규화 파일명을 원본 소스 폴더의 실제 파일에 직접 변경 적용합니다.",
    "btn_batch": "원클릭 일괄 처리: [폴더 스캔 ➔ 장르 추론 ➔ 파일명 정규화 ➔ 최종 실행] 전체 흐름을 일괄 진행합니다.",
    "btn_reset": "현재 작업 목록 및 진행 상태를 초기화합니다.",
}


class EditNameDialog(ctk.CTkToplevel):
    """파일명 전용 편집 다이얼로그 (와이드 입력창 + Enter/Esc 지원)"""
    def __init__(self, parent, title: str = "파일명 편집", initial_value: str = ""):
        super().__init__(parent)
        self.title(title)
        dlg_width = 750
        dlg_height = 200
        self.geometry(f"{dlg_width}x{dlg_height}")
        self.resizable(True, False)
        self.minsize(500, 200)
        
        # 모달 설정
        self.transient(parent)
        self.grab_set()
        
        # 중앙 배치
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() // 2) - (dlg_width // 2)
        y = parent.winfo_y() + (parent.winfo_height() // 2) - (dlg_height // 2)
        self.geometry(f"+{x}+{y}")
        
        self.result = None
        self.configure(fg_color=THEME["bg_card"])
        
        label = ctk.CTkLabel(
            self, text="새로운 파일명을 입력하세요 (확장자 포함/미포함 모두 가능):",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            text_color=THEME["text_primary"]
        )
        label.pack(anchor="w", padx=25, pady=(20, 8))
        
        self.entry = ctk.CTkEntry(
            self,
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            fg_color=THEME["bg_input"], text_color=THEME["text_primary"],
            height=40
        )
        self.entry.pack(fill="x", padx=25, pady=8)
        self.entry.insert(0, initial_value)
        self.entry.focus_set()
        self.entry.icursor(len(initial_value))
        self.entry.bind("<Return>", self._on_ok)
        self.bind("<Escape>", lambda e: self.destroy())
        
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=15)
        
        ok_btn = ctk.CTkButton(
            btn_frame, text="확인", width=110, height=36,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            command=self._on_ok
        )
        ok_btn.pack(side="left", padx=10)
        
        cancel_btn = ctk.CTkButton(
            btn_frame, text="취소", width=110, height=36,
            fg_color=THEME["accent_gray"], hover_color=THEME["accent_gray_hover"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            command=self.destroy
        )
        cancel_btn.pack(side="left", padx=10)
        
        self.wait_window()

    def _on_ok(self, event=None):
        self.result = self.entry.get().strip()
        self.destroy()
    
    def get_input(self):
        return self.result


class EditGenreDialog(ctk.CTkToplevel):
    """장르 전용 편집 다이얼로그 (표준 장르 콤보박스 + 주요 장르 칩 + 키워드 칩)"""
    def __init__(self, parent, title: str = "장르 편집", initial_value: str = "", novel_title: str = ""):
        super().__init__(parent)
        self.title(title)
        dlg_width = 640
        dlg_height = 420
        self.geometry(f"{dlg_width}x{dlg_height}")
        self.resizable(False, False)
        
        # 모달 설정
        self.transient(parent)
        self.grab_set()
        
        # 중앙 배치
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() // 2) - (dlg_width // 2)
        y = parent.winfo_y() + (parent.winfo_height() // 2) - (dlg_height // 2)
        self.geometry(f"+{x}+{y}")
        
        self.result = None
        self.configure(fg_color=THEME["bg_card"])
        
        # 상단 소설명 안내
        if novel_title:
            novel_label = ctk.CTkLabel(
                self, text=f"📖 소설: {novel_title}",
                font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
                text_color=THEME["accent_blue"]
            )
            novel_label.pack(anchor="w", padx=25, pady=(16, 2))
            
        main_label = ctk.CTkLabel(
            self, text="장르 및 세부 태그를 선택하거나 직접 수정하세요:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            text_color=THEME["text_primary"]
        )
        main_label.pack(anchor="w", padx=25, pady=(4, 10))
        
        # 1. 메인 장르 드롭다운
        combo_frame = ctk.CTkFrame(self, fg_color="transparent")
        combo_frame.pack(fill="x", padx=25, pady=4)
        
        combo_lbl = ctk.CTkLabel(
            combo_frame, text="표준 대분류:", width=90, anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_secondary"]
        )
        combo_lbl.pack(side="left")
        
        standard_genres = [
            '선협', '무협', '판타지', '현판', '로맨스', '로판', '언정',
            '현대', '퓨판', '겜판', '역사', '패러디', '스포츠', 'SF', '소설'
        ]
        self.genre_combo = ctk.CTkComboBox(
            combo_frame,
            values=standard_genres,
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            fg_color=THEME["bg_input"], text_color=THEME["text_primary"],
            button_color=THEME["accent_blue"],
            command=self._on_combo_select,
            width=220, height=36
        )
        self.genre_combo.pack(side="left", padx=5)
        
        # 2. 주요 장르 빠른 선택 칩
        chip1_frame = ctk.CTkFrame(self, fg_color="transparent")
        chip1_frame.pack(fill="x", padx=25, pady=(12, 2))
        
        chip1_lbl = ctk.CTkLabel(
            chip1_frame, text="인기 장르:", width=90, anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_secondary"]
        )
        chip1_lbl.pack(side="left")
        
        for g in ['선협', '무협', '판타지', '현판', '로판', '언정', '패러디']:
            btn = ctk.CTkButton(
                chip1_frame, text=g, width=56, height=28,
                corner_radius=14,
                font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
                fg_color="#3A3A3A", hover_color=THEME["accent_blue"],
                command=lambda genre_name=g: self._set_primary_genre(genre_name)
            )
            btn.pack(side="left", padx=3)
            
        # 3. 세부 키워드 칩
        chip2_frame = ctk.CTkFrame(self, fg_color="transparent")
        chip2_frame.pack(fill="x", padx=25, pady=(6, 12))
        
        chip2_lbl = ctk.CTkLabel(
            chip2_frame, text="키워드 추가:", width=90, anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_secondary"]
        )
        chip2_lbl.pack(side="left")
        
        for kw in ['시스템', '빙의', '회귀', '공간', '연대물', '재테크', '군사']:
            btn = ctk.CTkButton(
                chip2_frame, text=f"+{kw}", width=64, height=28,
                corner_radius=14,
                font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
                fg_color="#2D3748", hover_color="#4A5568",
                command=lambda keyword=kw: self._append_keyword(keyword)
            )
            btn.pack(side="left", padx=3)

        # 4. 최종 결과 편집 Entry
        entry_lbl = ctk.CTkLabel(
            self, text="최종 장르 태그 (쉼표로 구분):", anchor="w",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_secondary"]
        )
        entry_lbl.pack(anchor="w", padx=25, pady=(4, 2))

        self.entry = ctk.CTkEntry(
            self,
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            fg_color=THEME["bg_input"], text_color=THEME["text_primary"],
            height=40
        )
        self.entry.pack(fill="x", padx=25, pady=(0, 15))
        self.entry.insert(0, initial_value)
        self.entry.focus_set()
        self.entry.bind("<Return>", self._on_ok)
        self.bind("<Escape>", lambda e: self.destroy())

        # 버튼
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=10)
        
        ok_btn = ctk.CTkButton(
            btn_frame, text="적용", width=110, height=36,
            fg_color=THEME["accent_green"], hover_color=THEME["accent_green_hover"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            command=self._on_ok
        )
        ok_btn.pack(side="left", padx=10)
        
        cancel_btn = ctk.CTkButton(
            btn_frame, text="취소", width=110, height=36,
            fg_color=THEME["accent_gray"], hover_color=THEME["accent_gray_hover"],
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            command=self.destroy
        )
        cancel_btn.pack(side="left", padx=10)
        
        self.wait_window()

    def _on_combo_select(self, choice):
        self._set_primary_genre(choice)

    def _set_primary_genre(self, prime_genre: str):
        curr = self.entry.get().strip()
        tokens = [t.strip() for t in curr.split(',') if t.strip()]
        if not tokens:
            new_text = prime_genre
        else:
            new_text = ", ".join([prime_genre] + tokens[1:])
        self.entry.delete(0, "end")
        self.entry.insert(0, new_text)

    def _append_keyword(self, keyword: str):
        curr = self.entry.get().strip()
        tokens = [t.strip() for t in curr.split(',') if t.strip()]
        if not tokens:
            new_text = keyword
        elif keyword in tokens:
            return
        else:
            tokens.append(keyword)
            new_text = ", ".join(tokens)
        self.entry.delete(0, "end")
        self.entry.insert(0, new_text)

    def _on_ok(self, event=None):
        self.result = self.entry.get().strip()
        self.destroy()
        
    def get_input(self):
        return self.result


class WNAPMainWindow(ctk.CTk):
    """WNAP 메인 윈도우 - 프로페셔널 에디션 v2"""
    pipeline_config: PipelineConfig
    stat_total_label: ctk.CTkLabel
    stat_success_label: ctk.CTkLabel
    stat_failed_label: ctk.CTkLabel
    stat_skipped_label: ctk.CTkLabel
    run_btn: Optional[ctk.CTkButton] = None
    
    def __init__(self, log_level: str = "INFO"):
        super().__init__()
        
        # 윈도우 설정
        self.title(f"WNAP - Web Novel Archive Pipeline v{__version__}")
        self.configure(fg_color=THEME["bg_main"])
        self.minsize(1100, 700)
        
        # 윈도우 상태 복원
        WindowStateManager.restore_state(self)
        
        # 설정 로드
        self.pipeline_config = self._load_config()
        self.pipeline_config.log_level = log_level # CLI 인자 우선 적용
        
        # 파일 로거 초기화 (GUI 모드: 콘솔 출력 비활성화 - CLI에서 제어함)
        # 단, CLI --log-level이 있으면 그것을 따름
        self.file_logger = PipelineLogger(
            log_level=self.pipeline_config.log_level,
            log_dir=Path("logs"),
            console_output=True # CLI에서 제어함
        )
        
        # 상태 변수
        self.is_running = False
        self.step_folder_done = False
        self.step_normalize_done = False
        self.step_genre_done = False
        self.progress_queue = queue.Queue()
        self.genre_confirm_queue = queue.Queue()
        self.genre_confirm_response = queue.Queue()
        self.last_result: Optional[PipelineResult] = None
        self.last_mapping_csv: Optional[Path] = None
        self.last_target_folder: Optional[Path] = None
        self.tasks_cache: List[NovelTask] = []  # 더블클릭용 태스크 캐시
        
        # 비활성화할 위젯 목록 (실행 중)
        self.disable_on_run: List[ctk.CTkBaseClass] = []
        
        # 툴팁 매니저 목록
        self.tooltips: List[TooltipManager] = []
        
        # UI 구성
        self._create_widgets()
        self._load_config_to_ui()
        
        # 타이머 설정
        self.after(50, self._process_progress_queue)
        self.after(100, self._process_genre_confirm_queue)
        
        # 윈도우 종료 시 상태 저장
        self.protocol("WM_DELETE_WINDOW", self._on_closing)
    
    def _on_closing(self):
        """윈도우 종료 시 상태 저장"""
        try:
            # 1. 마지막 설정 저장 (폴더 경로 등)
            config_path = get_config_path()
            self._update_config_from_ui()
            self.pipeline_config.save(config_path)
        except Exception as e:
            # 종료 중 오류는 무시하거나 콘솔에만 출력
            print(f"설정 저장 실패: {e}")
            
        # 2. 윈도우 상태 저장
        WindowStateManager.save_state(self)
        self.file_logger.close()
        self.destroy()
    
    def _load_config(self) -> PipelineConfig:
        """설정 파일 로드"""
        config_path = get_config_path()
        if config_path.exists():
            return PipelineConfig.load(config_path)
        return PipelineConfig()
    
    def _save_config(self):
        """현재 설정을 파일에 저장"""
        config_path = get_config_path()
        self._update_config_from_ui()
        self.pipeline_config.save(config_path)
        self._log_to_file("설정이 저장되었습니다.")
        messagebox.showinfo("알림", "설정이 저장되었습니다.")
    
    def _log_to_file(self, message: str):
        """파일에 로그 기록"""
        self.file_logger.info(message)
    
    def _create_widgets(self):
        """UI 위젯 생성 - 옵션 섹션 제거 및 테이블 확장 (v1.3.2)"""
        # 메인 컨테이너 설정
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=10) # 결과 테이블 (최대 확장)
        self.grid_rowconfigure(2, weight=0)  # 버튼 영역 (고정)

        
        # === 상단: 폴더 설정 + 대시보드 ===
        self._create_top_section()
        
        # === 옵션 섹션 (삭제) ===
        # self._create_options_section()
        
        # === 결과 테이블 + 프로그레스 바 ===
        self._create_result_table_section()
        
        # === 실행 버튼 ===
        self._create_action_buttons()

        # === 우클릭 컨텍스트 메뉴 ===
        self._create_context_menu()

    def _create_top_section(self):
        """상단 섹션: 폴더 설정 카드 + 대시보드 위젯"""
        top_frame = ctk.CTkFrame(self, fg_color="transparent")
        top_frame.grid(row=0, column=0, padx=PADDING_LARGE, pady=(PADDING_LARGE, PADDING_BASE), sticky="ew")
        top_frame.grid_columnconfigure(0, weight=2)
        top_frame.grid_columnconfigure(1, weight=1)
        
        self._create_folder_card(top_frame)
        self._create_dashboard_widget(top_frame)
    
    def _create_folder_card(self, parent):
        """폴더 설정 카드 생성"""
        folder_card = ctk.CTkFrame(
            parent, 
            fg_color=THEME["bg_card"],
            corner_radius=12,
            border_width=1,
            border_color=THEME["accent_blue"]
        )
        folder_card.grid(row=0, column=0, padx=(0, PADDING_BASE), pady=0, sticky="nsew")
        folder_card.grid_columnconfigure(1, weight=1)
        
        # 카드 제목
        title_frame = ctk.CTkFrame(folder_card, fg_color="transparent")
        title_frame.grid(row=0, column=0, columnspan=3, padx=PADDING_LARGE, pady=(PADDING_LARGE, PADDING_BASE), sticky="w")
        
        title_label = ctk.CTkLabel(
            title_frame, 
            text="📁 폴더 설정",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_LARGE, weight="bold"),
            text_color=THEME["text_primary"]
        )
        title_label.pack(side="left")
        
        # 소스 폴더
        source_frame = ctk.CTkFrame(folder_card, fg_color="transparent")
        source_frame.grid(row=1, column=0, padx=(PADDING_LARGE, PADDING_BASE), pady=PADDING_BASE, sticky="w")
        
        source_label = ctk.CTkLabel(
            source_frame, 
            text="소스 폴더:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            text_color=THEME["text_secondary"]
        )
        source_label.pack(side="left")
        
        source_help = ctk.CTkLabel(source_frame, text=" (?)", text_color=THEME["accent_blue"],
                                   font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        source_help.pack(side="left")
        self.tooltips.append(create_tooltip(source_help, TOOLTIP_TEXTS["source_folder"]))
        
        self.source_entry = ctk.CTkEntry(
            folder_card, 
            placeholder_text="정리할 폴더 경로를 선택하세요",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            height=38,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            text_color=THEME["text_primary"]
        )
        self.source_entry.grid(row=1, column=1, padx=PADDING_SMALL, pady=PADDING_BASE, sticky="ew")
        # 입력 변경 시 실행 버튼 비활성화 (재분석 유도)
        self.source_entry.bind("<KeyRelease>", lambda e: self._on_input_changed())
        
        self.source_btn = ctk.CTkButton(
            folder_card, 
            text="찾아보기",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            width=BUTTON_WIDTH_SMALL,
            height=38,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            command=self._browse_source_folder
        )
        self.source_btn.grid(row=1, column=2, padx=(PADDING_SMALL, PADDING_LARGE), pady=PADDING_BASE)
        self.disable_on_run.append(self.source_btn)
        
        # 타겟 폴더
        target_frame = ctk.CTkFrame(folder_card, fg_color="transparent")
        target_frame.grid(row=2, column=0, padx=(PADDING_LARGE, PADDING_BASE), pady=(0, PADDING_LARGE), sticky="w")
        
        target_label = ctk.CTkLabel(
            target_frame, 
            text="타겟 폴더:",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            text_color=THEME["text_secondary"]
        )
        target_label.pack(side="left")
        
        target_help = ctk.CTkLabel(target_frame, text=" (?)", text_color=THEME["accent_blue"],
                                   font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        target_help.pack(side="left")
        self.tooltips.append(create_tooltip(target_help, TOOLTIP_TEXTS["target_folder"]))
        
        self.target_entry = ctk.CTkEntry(
            folder_card, 
            placeholder_text="결과물이 저장될 폴더 (기본: 소스폴더/정리완료)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE),
            height=38,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            text_color=THEME["text_primary"],
            textvariable=ctk.StringVar()
        )
        self.target_entry.grid(row=2, column=1, padx=PADDING_SMALL, pady=(0, PADDING_LARGE), sticky="ew")
        # 입력 변경 시 실행 버튼 비활성화 (재분석 유도)
        self.target_entry.bind("<KeyRelease>", lambda e: self._on_input_changed())
        
        self.target_btn = ctk.CTkButton(
            folder_card,
            text="찾아보기",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold"),
            width=BUTTON_WIDTH_SMALL,
            height=38,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            command=self._browse_target_folder
        )
        self.target_btn.grid(row=2, column=2, padx=(PADDING_SMALL, PADDING_LARGE), pady=(0, PADDING_LARGE))
        self.disable_on_run.append(self.target_btn)

    
    def _create_dashboard_widget(self, parent):
        """대시보드 위젯 생성 - 실행 결과 요약 및 단계별 누적 이력"""
        dashboard_card = ctk.CTkFrame(
            parent,
            fg_color=THEME["bg_card"],
            corner_radius=12,
            border_width=1,
            border_color=THEME["accent_blue"]
        )
        dashboard_card.grid(row=0, column=1, padx=0, pady=0, sticky="nsew")

        # 헤더 행 (제목 + 현재 상태)
        header_row = ctk.CTkFrame(dashboard_card, fg_color="transparent")
        header_row.pack(fill="x", padx=PADDING_LARGE, pady=(PADDING_BASE, 4))

        title_label = ctk.CTkLabel(
            header_row,
            text="📊 실행 결과",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_LARGE, weight="bold"),
            text_color=THEME["text_primary"]
        )
        title_label.pack(side="left")

        self.status_label = ctk.CTkLabel(
            header_row,
            text="⏸ 대기 중",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_muted"]
        )
        self.status_label.pack(side="right")

        # 상단 컴팩트 KPI 바 (4개 지표를 한 줄에 깔끔하게 표시)
        stats_frame = ctk.CTkFrame(dashboard_card, fg_color=THEME["bg_input"], corner_radius=8)
        stats_frame.pack(fill="x", padx=PADDING_LARGE, pady=(0, 6))
        stats_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self._create_stat_item(stats_frame, 0, 0, "총 파일", "-", THEME["text_primary"], "total")
        self._create_stat_item(stats_frame, 0, 1, "✓ 성공", "-", THEME["status_success"], "success")
        self._create_stat_item(stats_frame, 0, 2, "⚠ 미분류/건너뜀", "-", THEME["status_warning"], "skipped")
        self._create_stat_item(stats_frame, 0, 3, "✗ 실패", "-", THEME["status_error"], "failed")

        # 단계별 누적 이력 패널 (단계를 진행해도 이전 단계 기록 보존)
        history_frame = ctk.CTkFrame(dashboard_card, fg_color="transparent")
        history_frame.pack(fill="both", expand=True, padx=PADDING_LARGE, pady=(0, PADDING_BASE))
        history_frame.grid_columnconfigure(1, weight=1)

        self._active_stage_key: Optional[str] = None
        self._stage_start_time: float = 0.0
        self.stage_history: Dict[str, Dict[str, Any]] = {}
        self.stage_row_widgets: Dict[str, tuple] = {}

        stage_defs = [
            ("scan", "1. 스캔"),
            ("classify", "2. 추론"),
            ("normalize", "3. 정규화"),
            ("execute", "4. 실행"),
        ]
        for idx, (s_key, s_title) in enumerate(stage_defs):
            badge_lbl = ctk.CTkLabel(
                history_frame,
                text=f"○ {s_title}",
                font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
                text_color=THEME["text_muted"],
                width=74,
                anchor="w"
            )
            badge_lbl.grid(row=idx, column=0, padx=(0, 6), pady=1, sticky="w")

            detail_lbl = ctk.CTkLabel(
                history_frame,
                text="대기",
                font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
                text_color=THEME["text_muted"],
                anchor="w"
            )
            detail_lbl.grid(row=idx, column=1, padx=0, pady=1, sticky="ew")

            self.stage_row_widgets[s_key] = (badge_lbl, detail_lbl, s_title)
            self.stage_history[s_key] = {"state": "pending", "detail": "대기"}

    def _create_stat_item(self, parent, row, col, label_text, value, color, attr_name):
        """통계 아이템 생성 (컴팩트 KPI 셀)"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=col, padx=6, pady=4, sticky="ew")

        label = ctk.CTkLabel(
            frame,
            text=label_text,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11),
            text_color=THEME["text_muted"]
        )
        label.pack(anchor="center")

        value_label = ctk.CTkLabel(
            frame,
            text=value,
            font=ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold"),
            text_color=color
        )
        value_label.pack(anchor="center")

        if attr_name == "total":
            self.stat_total_label = value_label
        elif attr_name == "success":
            self.stat_success_label = value_label
        elif attr_name == "failed":
            self.stat_failed_label = value_label
        elif attr_name == "skipped":
            self.stat_skipped_label = value_label
        setattr(self, f"stat_{attr_name}_label", value_label)

    # def _create_options_section(self): # REMOVED
    def _create_result_table_section(self):
        """결과 테이블 섹션 생성 - 확장 레이아웃, 프로그레스 바 포함"""
        table_card = ctk.CTkFrame(
            self,
            fg_color=THEME["bg_card"],
            corner_radius=12,
            border_width=1,
            border_color=THEME["accent_blue"]
        )
        table_card.grid(row=1, column=0, padx=PADDING_LARGE, pady=PADDING_BASE, sticky="nsew")
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(1, weight=1)
        
        # 헤더
        header_frame = ctk.CTkFrame(table_card, fg_color="transparent")
        header_frame.grid(row=0, column=0, padx=PADDING_LARGE, pady=(PADDING_LARGE, PADDING_BASE), sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)
        
        # 좌측 타이틀
        self.table_title_label = ctk.CTkLabel(
            header_frame,
            text="📋 처리 결과 테이블",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_LARGE, weight="bold"),
            text_color=THEME["text_primary"]
        )
        self.table_title_label.pack(side="left", padx=(0, PADDING_BASE))

        # 중앙 검색 및 필터 바
        search_frame = ctk.CTkFrame(header_frame, fg_color="transparent")
        search_frame.pack(side="left", padx=PADDING_SMALL)

        self.filter_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="🔍 검색 (제목/장르/국적)",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            width=210,
            height=32,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            text_color=THEME["text_primary"]
        )
        self.filter_entry.pack(side="left", padx=(0, 5))
        self.filter_entry.bind("<KeyRelease>", lambda e: self._apply_table_filter())

        self.filter_combobox = ctk.CTkComboBox(
            search_frame,
            values=[
                "전체 보기",
                "미분류만",
                "저신뢰도 (low/medium)",
                "수동 수정됨",
                "실패/건너뜀",
                "해외작만 (CN/JP)",
                "국내작만 (KR)",
            ],
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            width=170,
            height=32,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            text_color=THEME["text_primary"],
            command=lambda val: self._apply_table_filter()
        )
        self.filter_combobox.pack(side="left", padx=(0, 5))

        self.filter_clear_btn = ctk.CTkButton(
            search_frame,
            text="✕",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=32,
            height=32,
            corner_radius=8,
            fg_color="#3A3A3A",
            hover_color="#505050",
            text_color=THEME["text_muted"],
            command=self._clear_filter
        )
        self.filter_clear_btn.pack(side="left")
        
        # 우측 액션 버튼들
        self.manage_dict_btn = ctk.CTkButton(
            header_frame,
            text="📚 사전 관리",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=105,
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="normal",
            command=self._open_genre_dictionary_dialog
        )
        self.manage_dict_btn.pack(side="right", padx=(PADDING_SMALL, 0))
        self.tooltips.append(create_tooltip(self.manage_dict_btn, TOOLTIP_TEXTS["manage_dict"]))
        self.disable_on_run.append(self.manage_dict_btn)

        self.organize_folders_btn = ctk.CTkButton(
            header_frame,
            text="📂 초성 폴더 정리",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=128,
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_green"],
            hover_color=THEME["accent_green_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="normal",
            command=self._on_organize_initial_folders_click
        )
        self.organize_folders_btn.pack(side="right", padx=(PADDING_SMALL, 0))
        self.tooltips.append(create_tooltip(self.organize_folders_btn, TOOLTIP_TEXTS["organize_initial_folders"]))
        self.disable_on_run.append(self.organize_folders_btn)
        
        self.save_csv_btn = ctk.CTkButton(
            header_frame,
            text="💾 CSV 저장", # Renamed
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=100,
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_gray"],
            hover_color=THEME["accent_gray_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._save_to_csv # Changed handler
        )
        self.save_csv_btn.pack(side="right", padx=(PADDING_SMALL, 0))

        self.copy_feedback_btn = ctk.CTkButton(
            header_frame,
            text="📋 피드백 복사",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=115,
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_gray"],
            hover_color=THEME["accent_gray_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._copy_feedback_to_clipboard
        )
        self.copy_feedback_btn.pack(side="right", padx=(PADDING_SMALL, 0))
        
        self.open_folder_btn = ctk.CTkButton(
            header_frame,
            text="📂 폴더 열기",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL, weight="bold"),
            width=100,
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_gray"],
            hover_color=THEME["accent_gray_hover"],
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="normal", # Always normal, manages internal logic
            command=self._open_target_folder
        )
        self.open_folder_btn.pack(side="right", padx=(PADDING_SMALL, 0))
        
        # Treeview 스타일 설정 (고대비)
        self._configure_treeview_style()
        
        # Treeview 컨테이너
        tree_container = ctk.CTkFrame(table_card, fg_color=THEME["table_bg"], corner_radius=8)
        tree_container.grid(row=1, column=0, padx=PADDING_LARGE, pady=(0, PADDING_BASE), sticky="nsew")
        tree_container.grid_columnconfigure(0, weight=1)
        tree_container.grid_rowconfigure(0, weight=1)
        
        # Treeview (Ctrl/Shift 다중 선택 지원)
        columns = ("origin", "original", "normalized", "genre", "confidence", "source")
        self.result_tree = ttk.Treeview(
            tree_container,
            columns=columns,
            show="headings",
            selectmode="extended",
            style="Custom.Treeview"
        )
        
        # 컬럼 설정 (클릭 시 소트)
        self.result_tree.heading("origin", text="국적", command=lambda: self._sort_treeview("origin", False))
        self.result_tree.heading("original", text="원본 파일명", command=lambda: self._sort_treeview("original", False))
        self.result_tree.heading("normalized", text="정규화 파일명", command=lambda: self._sort_treeview("normalized", False))
        self.result_tree.heading("genre", text="장르", command=lambda: self._sort_treeview("genre", False))
        self.result_tree.heading("confidence", text="신뢰도", command=lambda: self._sort_treeview("confidence", False))
        self.result_tree.heading("source", text="판단근거", command=lambda: self._sort_treeview("source", False))
        
        self.result_tree.column("origin", width=70, minwidth=60, stretch=False, anchor="center")
        self.result_tree.column("original", width=200, minwidth=140)
        self.result_tree.column("normalized", width=460, minwidth=280)
        self.result_tree.column("genre", width=250, minwidth=180, stretch=False)
        self.result_tree.column("confidence", width=95, minwidth=90, stretch=False, anchor="center")
        self.result_tree.column("source", width=130, minwidth=120, stretch=False, anchor="center")
        
        # 상태별 태그 스타일 (Row Coloring)
        self.result_tree.tag_configure("completed", background="#1E3A2A", foreground="#FFFFFF")
        self.result_tree.tag_configure("skipped", background="#404040", foreground="#AAAAAA")
        self.result_tree.tag_configure("failed", background="#4A1E1E", foreground="#FF9999")
        
        # 더블클릭, 우클릭 및 단축키 이벤트 바인딩
        self.result_tree.bind("<Double-1>", self._on_treeview_double_click)
        self.result_tree.bind("<Button-3>", self._on_treeview_right_click)
        self.result_tree.bind("<Control-c>", lambda e: self._copy_feedback_to_clipboard())
        self.result_tree.bind("<Control-C>", lambda e: self._copy_feedback_to_clipboard())
        self.result_tree.bind("<Control-a>", lambda e: self._select_all_visible_rows())
        self.result_tree.bind("<Control-A>", lambda e: self._select_all_visible_rows())
        
        # 스크롤바
        y_scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.result_tree.yview)
        x_scrollbar = ttk.Scrollbar(tree_container, orient="horizontal", command=self.result_tree.xview)
        self.result_tree.configure(yscrollcommand=y_scrollbar.set, xscrollcommand=x_scrollbar.set)
        
        # 배치
        self.result_tree.grid(row=0, column=0, sticky="nsew", padx=1, pady=1)
        y_scrollbar.grid(row=0, column=1, sticky="ns")
        x_scrollbar.grid(row=1, column=0, sticky="ew")
        
        # 프로그레스 프레임 (로그 섹션 대신 여기에 배치)
        progress_frame = ctk.CTkFrame(table_card, fg_color="transparent")
        progress_frame.grid(row=2, column=0, padx=PADDING_LARGE, pady=(PADDING_BASE, PADDING_LARGE), sticky="ew")
        progress_frame.grid_columnconfigure(0, weight=1)
        
        # 프로그레스 바
        self.progress_bar = ctk.CTkProgressBar(
            progress_frame,
            height=14,
            corner_radius=7,
            progress_color=THEME["progress_dryrun"]  # 기본: 하늘색 (dry-run)
        )
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=(0, PADDING_SMALL))
        self.progress_bar.set(0)
        
        # 진행 상황 레이블
        self.progress_label = ctk.CTkLabel(
            progress_frame, 
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_SMALL),
            text_color=THEME["text_muted"]
        )
        self.progress_label.grid(row=1, column=0, sticky="w")
    
    def _configure_treeview_style(self):
        """Treeview 고대비 스타일 설정"""
        style = ttk.Style()
        style.theme_use("clam")
        
        # 기본 Treeview 스타일
        style.configure(
            "Custom.Treeview",
            background=THEME["table_bg"],
            foreground=THEME["text_primary"],
            fieldbackground=THEME["table_bg"],
            rowheight=38, # 높이 증가
            font=(FONT_FAMILY, int(FONT_SIZE_BASE * 1.2)), # 폰트 1.2배
            borderwidth=0
        )
        
        # 헤더 스타일
        style.configure(
            "Custom.Treeview.Heading",
            background=THEME["table_header"],
            foreground=THEME["text_primary"],
            font=(FONT_FAMILY, FONT_SIZE_BASE, 'bold'),
            padding=(10, 8),
            borderwidth=1,
            relief="solid"
        )
        
        # 선택 상태
        style.map(
            "Custom.Treeview",
            background=[("selected", THEME["table_selected"])],
            foreground=[("selected", THEME["text_primary"])]
        )
        
        # 선택 상태
        style.map(
            "Custom.Treeview",
            background=[("selected", THEME["table_selected"])],
            foreground=[("selected", THEME["text_primary"])]
        )
    
    def _create_action_buttons(self):
        """실행 버튼 섹션 생성 - 직관적 단계별 독립 버튼 (스캔 ➔ 장르추론 ➔ 정규화 ➔ 실행)"""
        button_frame = ctk.CTkFrame(
            self,
            fg_color=THEME["bg_card"],
            corner_radius=12,
            border_width=1,
            border_color=THEME["accent_blue"]
        )
        button_frame.grid(row=2, column=0, padx=PADDING_LARGE, pady=(PADDING_BASE, PADDING_LARGE), sticky="ew")
        for i in range(7):
            button_frame.grid_columnconfigure(i, weight=1)
            
        # 버튼 높이 (약 58px)
        BTN_H = int(BUTTON_HEIGHT * 1.3)
        btn_font = ctk.CTkFont(family=FONT_FAMILY, size=FONT_SIZE_BASE, weight="bold")
        
        # 1. 폴더 스캔 (col 0)
        self.btn_folder = ctk.CTkButton(
            button_frame, text="1. 폴더 스캔",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_gray"], hover_color=THEME["accent_gray_hover"],
            border_width=1, border_color="#64748B",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            command=self._on_btn_folder_click
        )
        self.btn_folder.grid(row=0, column=0, padx=(PADDING_BASE, 3), pady=PADDING_BASE, sticky="ew")
        
        # 2. 장르 추론 (col 1, Glow Border)
        self.btn_genre = ctk.CTkButton(
            button_frame, text="2. 장르 추론",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            border_width=2, border_color="#60A5FA",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._on_btn_genre_click
        )
        self.btn_genre.grid(row=0, column=1, padx=3, pady=PADDING_BASE, sticky="ew")
        
        # 3. 파일명 정규화 (col 2, 독립적 미리보기 생성)
        self.btn_normalize = ctk.CTkButton(
            button_frame, text="3. 파일명 정규화",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_purple"], hover_color=THEME["accent_purple_hover"],
            border_width=1, border_color="#A78BFA",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._on_btn_normalize_click
        )
        self.btn_normalize.grid(row=0, column=2, padx=3, pady=PADDING_BASE, sticky="ew")
        
        # 4. 정규화 실행 (col 3, 타겟 폴더 이동/저장)
        self.btn_execute = ctk.CTkButton(
            button_frame, text="4. 정규화 실행",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_green"], hover_color=THEME["accent_green_hover"],
            border_width=1, border_color="#4ADE80",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._on_btn_execute_click
        )
        self.btn_execute.grid(row=0, column=3, padx=3, pady=PADDING_BASE, sticky="ew")

        # [옵션] 소스 폴더 즉시 반영 버튼 (col 4)
        self.btn_apply_source = ctk.CTkButton(
            button_frame, text="소스에 즉시 반영",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_orange"], hover_color=THEME["accent_orange_hover"],
            border_width=1, border_color="#FB923C",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            state="disabled",
            command=self._on_btn_apply_source_click
        )
        self.btn_apply_source.grid(row=0, column=4, padx=3, pady=PADDING_BASE, sticky="ew")
        
        # 5. 일괄 처리 (col 5, Deep Indigo Blue)
        self.btn_batch = ctk.CTkButton(
            button_frame, text="⚡ 일괄 처리",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_indigo"], hover_color=THEME["accent_indigo_hover"],
            border_width=1, border_color="#60A5FA",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            command=self._on_btn_batch_click
        )
        self.btn_batch.grid(row=0, column=5, padx=3, pady=PADDING_BASE, sticky="ew")
        
        # 6. 초기화 (col 6, Deep Crimson)
        self.btn_reset = ctk.CTkButton(
            button_frame, text="↺ 초기화",
            font=btn_font,
            height=BTN_H, corner_radius=BUTTON_CORNER_RADIUS,
            fg_color=THEME["accent_red"], hover_color=THEME["accent_red_hover"],
            border_width=1, border_color="#F87171",
            text_color=THEME["button_text"],
            text_color_disabled=THEME["button_text_disabled"],
            command=self._on_btn_reset_click
        )
        self.btn_reset.grid(row=0, column=6, padx=(3, PADDING_BASE), pady=PADDING_BASE, sticky="ew")

        # 활성/비활성 시 배경·테두리 대비 자동 전환을 위한 스타일 맵 등록
        self._button_active_styles = {
            self.source_btn: (THEME["accent_blue"], THEME["accent_blue"]),
            self.target_btn: (THEME["accent_blue"], THEME["accent_blue"]),
            self.manage_dict_btn: (THEME["accent_blue"], THEME["accent_blue"]),
            self.organize_folders_btn: (THEME["accent_green"], THEME["accent_green"]),
            self.save_csv_btn: (THEME["accent_gray"], THEME["accent_gray"]),
            self.copy_feedback_btn: (THEME["accent_gray"], THEME["accent_gray"]),
            self.open_folder_btn: (THEME["accent_gray"], THEME["accent_gray"]),
            self.btn_folder: (THEME["accent_gray"], "#64748B"),
            self.btn_genre: (THEME["accent_blue"], "#60A5FA"),
            self.btn_normalize: (THEME["accent_purple"], "#A78BFA"),
            self.btn_execute: (THEME["accent_green"], "#4ADE80"),
            self.btn_apply_source: (THEME["accent_orange"], "#FB923C"),
            self.btn_batch: (THEME["accent_indigo"], "#60A5FA"),
            self.btn_reset: (THEME["accent_red"], "#F87171"),
        }
        # 초기 비활성 버튼들 즉시 고대비 비활성 스타일 적용
        for _b in (self.btn_genre, self.btn_normalize, self.btn_execute, self.btn_apply_source, self.save_csv_btn, self.copy_feedback_btn):
            self._set_button_state(_b, "disabled")

        # 툴팁 연결
        self.tooltips.extend([
            create_tooltip(self.btn_folder, TOOLTIP_TEXTS["btn_folder"]),
            create_tooltip(self.btn_genre, TOOLTIP_TEXTS["btn_genre"]),
            create_tooltip(self.btn_normalize, TOOLTIP_TEXTS["btn_normalize"]),
            create_tooltip(self.btn_execute, TOOLTIP_TEXTS["btn_execute"]),
            create_tooltip(self.btn_apply_source, TOOLTIP_TEXTS["btn_apply_source"]),
            create_tooltip(self.btn_batch, TOOLTIP_TEXTS["btn_batch"]),
            create_tooltip(self.btn_reset, TOOLTIP_TEXTS["btn_reset"]),
        ])

        # 실행 중 비활성화할 버튼 목록 업데이트
        self.disable_on_run.extend([
            self.btn_folder, self.btn_genre, self.btn_normalize, self.btn_execute, self.btn_apply_source, self.btn_batch, self.btn_reset
        ])

    def _on_input_changed(self):
        """입력 변경 시 실행 버튼 비활성화 (재분석 유도)"""
        run_btn = getattr(self, 'run_btn', None)
        if run_btn is not None:
            run_btn.configure(state="disabled")

    # ========================================================================
    # 이벤트 핸들러
    # ========================================================================
    
    def _browse_source_folder(self):
        """소스 폴더 선택 다이얼로그"""
        folder = filedialog.askdirectory(title="소스 폴더 선택")
        if folder:
            self.source_entry.delete(0, "end")
            self.source_entry.insert(0, folder)
            self._log_to_file(f"소스 폴더 선택: {folder}")
            self._on_input_changed() # 경로 변경 시 상태 초기화
    
    def _browse_target_folder(self):
        """타겟 폴더 선택 다이얼로그"""
        folder = filedialog.askdirectory(title="타겟 폴더 선택")
        if folder:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, folder)
            self._log_to_file(f"타겟 폴더 선택: {folder}")
            self._on_input_changed() # 경로 변경 시 상태 초기화
    
    def _load_config_to_ui(self):
        """설정을 UI에 반영"""
        if self.pipeline_config.source_folder:
            self.source_entry.delete(0, "end")
            self.source_entry.insert(0, self.pipeline_config.source_folder)
        
        if self.pipeline_config.target_folder:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, self.pipeline_config.target_folder)
        

        # self.log_level_var.set(self.pipeline_config.log_level) # Removed
    
    def _update_config_from_ui(self):
        """UI 값을 설정에 반영"""
        self.pipeline_config.source_folder = self.source_entry.get()
        self.pipeline_config.target_folder = self.target_entry.get() or "정리완료"
        # dry_run은 실행 시 결정됨
        # self.pipeline_config.log_level = self.log_level_var.get() # Removed
    
    def _process_progress_queue(self):
        """진행 상황 큐 처리 (메인 스레드에서 실행)"""
        try:
            while True:
                data = self.progress_queue.get_nowait()
                # data format: (current, total, filename) or (current, total, filename, task)
                current, total, filename = data[0], data[1], data[2]
                task = data[3] if len(data) > 3 else None
                
                progress = current / total if total > 0 else 0
                self.progress_bar.set(progress)
                self.progress_label.configure(text=f"[{current}/{total}] {filename}")
                self.status_label.configure(
                    text=f"⏳ 처리 중 ({current}/{total})",
                    text_color=THEME["status_warning"]
                )
                if getattr(self, "_active_stage_key", None) in getattr(self, "stage_row_widgets", {}):
                    self._set_stage_status(self._active_stage_key, "running", f"진행 중 ({current}/{total})")
                
                # Real-time Treeview Update
                if task and self.result_tree.exists(str(current - 1)):
                    # current is 1-based index, treeview iid is 0-based index
                    item_id = str(current - 1)
                    
                    # Update values (Origin, Original, Normalized, Genre, Confidence, Source)
                    raw_values = self.result_tree.item(item_id, "values")
                    values_list: List[Any] = list(raw_values)
                    origin = task.metadata.get('country_origin') or "-"
                    normalized = task.metadata.get('normalized_name', '') or "-"
                    if isinstance(normalized, Path):
                        normalized = normalized.name
                    normalized = str(normalized).replace("[미분류] ", "").strip()
                    genre = task.genre or "-"
                    confidence = task.confidence or "-"
                    source = task.source or "-"
                    
                    if len(values_list) >= 6:
                        values_list[0] = origin
                        values_list[2] = normalized
                        values_list[3] = genre
                        values_list[4] = confidence
                        values_list[5] = source
                        self.result_tree.item(item_id, values=tuple(values_list))
                    
                    # Row Coloring based on status
                    if task.status == 'completed':
                        self.result_tree.item(item_id, tags=('completed',))
                    elif task.status == 'skipped':
                        self.result_tree.item(item_id, tags=('skipped',))
                    elif task.status == 'failed':
                        self.result_tree.item(item_id, tags=('failed',))
                        
                    self.result_tree.see(item_id) # Scroll to item
                    
        except queue.Empty:
            pass
        
        self.after(50, self._process_progress_queue)
    
    def _on_progress(self, *args):
        """진행 상황 콜백 (백그라운드 스레드에서 호출됨)"""
        # args: (current, total, filename, [task])
        self.progress_queue.put(args)
    
    def _process_genre_confirm_queue(self):
        """장르 확인 요청 큐 처리 (메인 스레드에서 실행)"""
        try:
            while True:
                filename, suggested_genre, confidence = self.genre_confirm_queue.get_nowait()
                genre_list = sorted(GENRE_WHITELIST)
                confirmed, selected_genre = show_genre_confirm_dialog(
                    self, filename, suggested_genre, confidence, genre_list
                )
                if confirmed and selected_genre:
                    self.genre_confirm_response.put(selected_genre)
                else:
                    self.genre_confirm_response.put(None)
        except queue.Empty:
            pass
        
        self.after(100, self._process_genre_confirm_queue)
    
    def _on_genre_confirm(self, filename: str, suggested_genre: str, confidence: str) -> Optional[str]:
        """장르 확인 콜백 (백그라운드 스레드에서 호출됨)"""
        # Smart Filter: High confidence -> Auto accept
        # 배치 처리 시 혹은 일반 실행 시에도 피로도를 줄이기 위해 High는 자동 통과
        if confidence and confidence.lower() == 'high':
            # self._log_to_file(f"자동 확정 (High Confidence): {filename} -> {suggested_genre}")
            return suggested_genre

        self.genre_confirm_queue.put((filename, suggested_genre, confidence))
        try:
            selected_genre = self.genre_confirm_response.get(timeout=300)
            return selected_genre
        except queue.Empty:
            return None
    
    def _open_folder_and_select_file(self, folder: Path, file: Path):
        """OS별 폴더 열기 및 파일 선택"""
        try:
            if sys.platform == "win32":
                # Windows: explorer /select,"파일경로"
                subprocess.run(["explorer", "/select,", str(file)])
            elif sys.platform == "darwin":
                # macOS: open -R "파일경로"
                subprocess.run(["open", "-R", str(file)])
            else:
                # Linux: xdg-open (파일 선택 미지원, 폴더만 열기)
                subprocess.run(["xdg-open", str(folder)])
            self._log_to_file(f"폴더 열기: {folder}")
        except Exception as e:
            messagebox.showerror("오류", f"폴더를 열 수 없습니다:\n{e}")

    def _clear_all(self):
        """결과 테이블 초기화"""
        for item in self.result_tree.get_children():
            self.result_tree.delete(item)
        self._reset_summary()
        self.progress_bar.set(0)
        self.progress_label.configure(text="")
        self.status_label.configure(text="⏸ 대기 중", text_color=THEME["text_muted"])
        self.open_folder_btn.configure(state="disabled")
        self.last_result = None
        self.last_mapping_csv = None
        self.last_target_folder = None
        self.tasks_cache = []
    
    def _reset_summary(self):
        """요약 레이블 및 단계별 누적 이력 초기화"""
        self.stat_total_label.configure(text="-")
        self.stat_success_label.configure(text="-")
        self.stat_failed_label.configure(text="-")
        self.stat_skipped_label.configure(text="-")
        self._active_stage_key = None
        for s_key in ("scan", "classify", "normalize", "execute"):
            self._set_stage_status(s_key, "pending", "대기")

    def _set_stage_status(self, stage_key: str, state: str, detail_text: str):
        """특정 단계의 누적 이력 행만 갱신 (다른 단계 기록은 유지)"""
        widgets = getattr(self, "stage_row_widgets", {}).get(stage_key)
        if not widgets:
            return
        badge_lbl, detail_lbl, s_title = widgets
        icon_map = {
            "pending": ("○", THEME["text_muted"], THEME["text_muted"]),
            "running": ("⏳", THEME["status_warning"], THEME["status_warning"]),
            "done": ("✅", THEME["status_success"], THEME["text_primary"]),
            "error": ("❌", THEME["status_error"], THEME["status_error"]),
        }
        icon, badge_color, detail_color = icon_map.get(state, icon_map["pending"])
        badge_lbl.configure(text=f"{icon} {s_title}", text_color=badge_color)
        detail_lbl.configure(text=detail_text, text_color=detail_color)
        self.stage_history[stage_key] = {"state": state, "detail": detail_text}

    def _summarize_stage_metrics(
        self,
        tasks: List[NovelTask],
        stage: str,
        result: Optional[PipelineResult] = None,
        elapsed: Optional[float] = None
    ) -> str:
        """단계별 핵심 통계 요약 문자열 생성"""
        total = len(tasks)
        time_suffix = f" ({elapsed:.1f}s)" if elapsed is not None and elapsed >= 0.05 else ""

        if stage == "scan":
            kr = sum(1 for t in tasks if t.metadata.get("country_origin") == "KR")
            cn = sum(1 for t in tasks if t.metadata.get("country_origin") == "CN")
            jp = sum(1 for t in tasks if t.metadata.get("country_origin") == "JP")
            if kr == 0 and cn == 0 and jp == 0:
                return f"{total}건 탐색 완료{time_suffix}"
            etc = total - kr - cn - jp
            parts = [f"KR {kr}", f"CN {cn}"]
            if jp:
                parts.append(f"JP {jp}")
            if etc:
                parts.append(f"기타 {etc}")
            return f"{total}건 ({' · '.join(parts)}){time_suffix}"

        if stage == "classify":
            unclassified = sum(1 for t in tasks if not t.genre or t.genre == "미분류")
            classified = total - unclassified
            kr = sum(1 for t in tasks if t.metadata.get("country_origin") == "KR")
            cn = sum(1 for t in tasks if t.metadata.get("country_origin") == "CN")
            origin_str = f" · KR {kr}/CN {cn}" if (kr or cn) else ""
            return f"확정 {classified} · 미분류 {unclassified}{origin_str}{time_suffix}"

        if stage == "normalize":
            changed = 0
            unchanged = 0
            for t in tasks:
                norm_name = str(t.metadata.get("normalized_name") or "").strip()
                if not norm_name:
                    continue
                if norm_name != t.raw_name:
                    changed += 1
                else:
                    unchanged += 1
            return f"변경 {changed} · 유지 {unchanged}{time_suffix}"

        if stage == "apply_source":
            ok = result.processed if result else sum(1 for t in tasks if t.status != "failed")
            fail = result.failed if result else sum(1 for t in tasks if t.status == "failed")
            return f"소스적용 {ok} · 실패 {fail}{time_suffix}"

        # execute
        ok = result.processed if result else sum(1 for t in tasks if t.status == "completed")
        fail = result.failed if result else sum(1 for t in tasks if t.status == "failed")
        skip = result.skipped if result else sum(1 for t in tasks if t.status == "skipped")
        return f"이동 {ok} · 실패 {fail} · 건너뜀 {skip}{time_suffix}"

    def _refresh_live_stage_summaries(self):
        """수동 편집/단일 재추론 직후 현재 완료된 단계 통계 및 상단 KPI 실시간 갱신"""
        tasks = getattr(self, "tasks_cache", [])
        if not tasks:
            return
        if getattr(self, "step_genre_done", False):
            self._set_stage_status("classify", "done", self._summarize_stage_metrics(tasks, "classify"))
        if getattr(self, "step_normalize_done", False):
            self._set_stage_status("normalize", "done", self._summarize_stage_metrics(tasks, "normalize"))
        # 현재 가장 최신 완료 단계 기준으로 상단 KPI도 동기화
        if getattr(self, "step_genre_done", False):
            res = self._build_stage_result(tasks, "classify")
            self._update_summary(res)

    def _update_summary(self, result: PipelineResult):
        """요약 레이블 업데이트"""
        self.stat_total_label.configure(text=str(result.total_files))
        self.stat_success_label.configure(text=str(result.processed))
        self.stat_failed_label.configure(text=str(result.failed))
        self.stat_skipped_label.configure(text=str(result.skipped))
    
    def _update_progress_bar_color(self, dry_run: bool):
        """실행 모드에 따른 프로그레스 바 색상 변경"""
        if dry_run:
            color = THEME["progress_dryrun"]  # 하늘색
        else:
            color = THEME["progress_execute"]  # 초록색
        self.progress_bar.configure(progress_color=color)

    
    def _populate_result_table(self, tasks: List[NovelTask]):
        """결과 테이블에 데이터 채우기 (캐시 저장 후 실시간 필터 적용)"""
        self.tasks_cache = tasks
        self._apply_table_filter()

    def _apply_table_filter(self):
        """실시간 검색어 및 필터 옵션 적용하여 테이블 렌더링 (정렬·선택·스크롤 상태 유지)"""
        prev_selected = list(self.result_tree.selection())
        prev_focus = self.result_tree.focus()
        try:
            prev_yview = self.result_tree.yview()
        except Exception:
            prev_yview = (0.0, 1.0)

        for item in self.result_tree.get_children():
            self.result_tree.delete(item)

        tasks = getattr(self, 'tasks_cache', [])
        if not tasks:
            if hasattr(self, 'table_title_label'):
                self.table_title_label.configure(text="📋 처리 결과 테이블")
            return

        query = self.filter_entry.get().strip().lower() if hasattr(self, 'filter_entry') else ""
        mode = self.filter_combobox.get() if hasattr(self, 'filter_combobox') else "전체 보기"

        visible_count = 0
        for idx, task in enumerate(tasks):
            origin = task.metadata.get('country_origin') or "-"
            genre = task.genre or "-"
            raw_title = task.title or ""
            original = task.raw_name or (str(task.original_path.name) if task.original_path else "-")
            normalized = task.metadata.get('normalized_name', '') or \
                        task.metadata.get('target_path', '') or "-"
            if isinstance(normalized, Path):
                normalized = normalized.name
            elif normalized and '/' in str(normalized):
                normalized = Path(normalized).name
            elif normalized and '\\' in str(normalized):
                normalized = Path(normalized).name
            
            normalized = str(normalized).replace("[미분류] ", "").strip()
            
            # 1. 콤보박스 필터링
            if mode == "미분류만" and (task.genre and task.genre != "미분류"):
                continue
            elif mode == "저신뢰도 (low/medium)" and (task.confidence not in ("low", "medium", "")):
                continue
            elif mode == "수동 수정됨" and not task.metadata.get('user_edited'):
                continue
            elif mode == "실패/건너뜀" and task.status not in ("failed", "skipped"):
                continue
            elif mode == "해외작만 (CN/JP)" and origin not in ("CN", "JP"):
                continue
            elif mode == "국내작만 (KR)" and origin != "KR":
                continue

            # 2. 검색어 필터링
            if query:
                combined_text = f"{origin} {original} {normalized} {genre} {raw_title}".lower()
                if query not in combined_text:
                    continue

            confidence = task.confidence or "-"
            source = task.source or "-"
            
            # 상태에 따른 태그 + 홀수/짝수 행
            tags = []
            if task.status == "completed":
                tags.append("success")
            elif task.status == "failed":
                tags.append("failed")
            elif task.status == "skipped":
                tags.append("skipped")
            
            if visible_count % 2 == 0:
                tags.append("evenrow")
            else:
                tags.append("oddrow")
            
            self.result_tree.insert("", "end", iid=str(idx), values=(
                origin,
                original,
                normalized,
                genre,
                confidence,
                source
            ), tags=tuple(tags))
            visible_count += 1
        
        # 태그 색상 설정
        self.result_tree.tag_configure("success", foreground=THEME["status_success"])
        self.result_tree.tag_configure("failed", foreground=THEME["status_error"])
        self.result_tree.tag_configure("skipped", foreground=THEME["status_skipped"])
        self.result_tree.tag_configure("evenrow", background=THEME["table_row_even"])
        self.result_tree.tag_configure("oddrow", background=THEME["table_row_odd"])

        if hasattr(self, 'table_title_label'):
            if visible_count == len(tasks):
                self.table_title_label.configure(text=f"📋 처리 결과 테이블 ({len(tasks)}개)")
            else:
                self.table_title_label.configure(text=f"📋 처리 결과 테이블 ({visible_count}/{len(tasks)}개)")

        # 기존 정렬 상태가 있으면 필터/편집 후에도 동일하게 유지
        sort_col = getattr(self, '_sort_col', None)
        if sort_col:
            self._sort_treeview(sort_col, getattr(self, '_sort_reverse', False), update_heading=False)

        # 편집 전 선택·포커스·스크롤 위치 복원
        existing_selected = [iid for iid in prev_selected if self.result_tree.exists(iid)]
        if existing_selected:
            self.result_tree.selection_set(existing_selected)
        if prev_focus and self.result_tree.exists(prev_focus):
            self.result_tree.focus(prev_focus)
        if prev_yview and prev_yview[0] > 0:
            try:
                self.result_tree.yview_moveto(prev_yview[0])
            except Exception:
                pass

    def _clear_filter(self):
        """검색창 및 필터 초기화"""
        if hasattr(self, 'filter_entry'):
            self.filter_entry.delete(0, "end")
        if hasattr(self, 'filter_combobox'):
            self.filter_combobox.set("전체 보기")
        self._apply_table_filter()

    def _save_to_csv(self):
        """[NEW] 현재 목록(선택/필터 우선)을 CSV로 저장"""
        if not self.tasks_cache:
            messagebox.showwarning("경고", "저장할 데이터가 없습니다.")
            return

        selected_tasks = self._get_selected_tasks()
        visible_tasks = self._get_visible_tasks()
        target_tasks = self.tasks_cache
        scope_label = "전체"

        if len(selected_tasks) > 1:
            target_tasks = selected_tasks
            scope_label = f"선택 {len(selected_tasks)}건"
        elif visible_tasks and len(visible_tasks) < len(self.tasks_cache):
            target_tasks = visible_tasks
            scope_label = f"필터 {len(visible_tasks)}건"

        try:
            # 기본 파일명 생성
            import datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            default_name = f"wnap_list_{timestamp}.csv"
            
            filepath = filedialog.asksaveasfilename(
                title=f"CSV 저장 ({scope_label})",
                initialfile=default_name,
                defaultextension=".csv",
                filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")]
            )
            
            if not filepath:
                return
                
            # CSV 저장
            import csv
            with open(filepath, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Origin", "Original", "Normalized", "Genre",
                    "Status", "Confidence", "Source", "Title", "OriginReasons", "Error"
                ])
                
                for task in target_tasks:
                    origin = task.metadata.get('country_origin') or "-"
                    original = task.raw_name or (task.original_path.name if task.original_path else "")
                    normalized = task.metadata.get('normalized_name', '')
                    genre = task.genre or ""
                    status = task.status
                    conf = task.confidence or ""
                    src = task.source or ""
                    title = task.title or ""
                    reasons = ", ".join(task.metadata.get('origin_reasons') or [])
                    err = task.error_message or ""
                    writer.writerow([origin, original, normalized, genre, status, conf, src, title, reasons, err])
                    
            messagebox.showinfo("완료", f"파일이 저장되었습니다 ({scope_label}):\n{filepath}")
            self._log_to_file(f"CSV 저장 완료 ({scope_label}): {filepath}")
            
        except Exception as e:
            self._log_to_file(f"CSV 저장 실패: {e}")
            messagebox.showerror("오류", f"CSV 저장 중 오류 발생:\n{e}")

    def _open_target_folder(self):
        """타겟/소스 폴더 열기 (Smart Fallback)"""
        # 1. 실행 결과 타겟 폴더
        folder = self.last_target_folder
        
        # 2. UI 입력값 (Target)
        if not folder or not folder.exists():
            target_input = self.target_entry.get()
            if target_input:
                folder = Path(target_input)
        
        # 3. UI 입력값 (Source) / 정리완료
        if not folder or not folder.exists():
             source_input = self.source_entry.get()
             if source_input:
                 # Check if '정리완료' exists
                 candidate = Path(source_input) / "정리완료"
                 if candidate.exists():
                     folder = candidate
                 else:
                     # Fallback to Source itself (better than nothing)
                     folder = Path(source_input)

        if folder and folder.exists():
            try:
                if sys.platform == "win32":
                    os.startfile(str(folder))
                elif sys.platform == "darwin":
                    subprocess.run(["open", str(folder)])
                else:
                    subprocess.run(["xdg-open", str(folder)])
                self._log_to_file(f"폴더 열기: {folder}")
            except Exception as e:
                messagebox.showerror("오류", f"폴더를 열 수 없습니다:\n{e}")
        else:
            messagebox.showwarning("경고", "열 수 있는 폴더를 찾지 못했습니다.\n소스 또는 타겟 폴더를 설정해주세요.")
    
    def _open_genre_dictionary_dialog(self):
        """장르 사전 관리 및 최적화 다이얼로그 오픈"""
        from gui.genre_dictionary_dialog import show_genre_dictionary_dialog
        show_genre_dictionary_dialog(self)
    
    def _sort_treeview(self, col: str, reverse: bool, update_heading: bool = True):
        """
        Treeview 컬럼 클릭 시 소트 (정렬 상태를 인스턴스에 보존하여 편집 후에도 유지)
        
        Args:
            col: 소트할 컬럼 이름
            reverse: 역순 여부
            update_heading: 헤더 클릭 커맨드/표시 갱신 여부
        """
        self._sort_col = col
        self._sort_reverse = reverse

        # 현재 데이터 가져오기
        data = [(self.result_tree.set(item, col), item) for item in self.result_tree.get_children('')]
        
        # 소트 (대소문자 무시)
        data.sort(key=lambda x: x[0].lower() if isinstance(x[0], str) else x[0], reverse=reverse)
        
        # 재배치
        for idx, (val, item) in enumerate(data):
            self.result_tree.move(item, '', idx)
            
            # 홀수/짝수 행 색상 재적용
            current_tags = list(self.result_tree.item(item, 'tags'))
            # 기존 행 색상 태그 제거
            current_tags = [t for t in current_tags if t not in ('evenrow', 'oddrow')]
            # 새 행 색상 태그 추가
            if idx % 2 == 0:
                current_tags.append('evenrow')
            else:
                current_tags.append('oddrow')
            self.result_tree.item(item, tags=tuple(current_tags))
        
        if update_heading:
            base_labels = {
                "origin": "국적",
                "original": "원본 파일명",
                "normalized": "정규화 파일명",
                "genre": "장르",
                "confidence": "신뢰도",
                "source": "판단근거",
            }
            for c, label in base_labels.items():
                if c == col:
                    arrow = " ▼" if reverse else " ▲"
                    self.result_tree.heading(c, text=f"{label}{arrow}", command=lambda _c=c, _r=not reverse: self._sort_treeview(_c, _r))
                else:
                    self.result_tree.heading(c, text=label, command=lambda _c=c: self._sort_treeview(_c, False))
    
    def _validate_inputs(self) -> bool:
        """입력값 검증"""
        source = self.source_entry.get()
        if not source:
            messagebox.showerror("오류", "소스 폴더를 선택해주세요.")
            return False
        
        path = Path(source)
        if not path.exists():
            messagebox.showerror("오류", f"소스 폴더가 존재하지 않습니다:\n{source}")
            return False
        
        if not path.is_dir():
            messagebox.showerror("오류", f"지정된 경로가 폴더가 아닙니다:\n{source}")
            return False
        
        return True

    def _set_button_state(self, btn, state: str):
        """버튼 활성/비활성 상태에 맞춰 배경·테두리·글자색 대비를 자동 전환"""
        styles = getattr(self, "_button_active_styles", {})
        if state == "normal":
            if btn in styles:
                fg, bd = styles[btn]
                btn.configure(state="normal", fg_color=fg, border_color=bd, text_color=THEME["button_text"])
            else:
                btn.configure(state="normal")
        else:
            if btn in styles:
                btn.configure(
                    state="disabled",
                    fg_color=THEME["button_disabled_bg"],
                    border_color=THEME["button_disabled_border"],
                    text_color_disabled=THEME["button_text_disabled"]
                )
            else:
                btn.configure(state="disabled")

    def _update_button_states(self):
        """단계별 버튼 활성화/비활성화 상태 업데이트 (독립적 기능 분리: 1.스캔 -> 2.장르추론 / 3.정규화 -> 4.실행)"""
        if not hasattr(self, 'btn_genre') or not hasattr(self, 'btn_normalize') or not hasattr(self, 'btn_execute'): 
            return

        # 1단계(스캔) 완료 -> 2단계(장르 추론) 및 3단계(파일명 정규화) 활성화
        # (장르 추론 없이도 기본 정규화 미리보기가 가능하도록 독립성 보장)
        stage2_state = "normal" if self.step_folder_done else "disabled"
        self._set_button_state(self.btn_genre, stage2_state)
        self._set_button_state(self.btn_normalize, stage2_state)
            
        # 3단계(파일명 정규화 미리보기) 완료 -> 4단계(정규화 실행) 및 [소스에 즉시 반영] 활성화
        stage4_state = "normal" if self.step_normalize_done else "disabled"
        self._set_button_state(self.btn_execute, stage4_state)
        if hasattr(self, 'btn_apply_source'):
            self._set_button_state(self.btn_apply_source, stage4_state)

        # 결과가 1건 이상 있으면 CSV 저장 및 피드백 복사 버튼 활성화
        export_state = "normal" if getattr(self, 'tasks_cache', None) else "disabled"
        if hasattr(self, 'save_csv_btn'):
            self._set_button_state(self.save_csv_btn, export_state)
        if hasattr(self, 'copy_feedback_btn'):
            self._set_button_state(self.copy_feedback_btn, export_state)

    # ========================================================================
    # 버튼 핸들러 (독립적 기능 분리 파이프라인)
    # ========================================================================

    def _on_btn_folder_click(self):
        """1. 폴더 스캔 버튼 클릭"""
        if not self._validate_inputs(): return
        self._run_async_task(self._execute_stage1, "Stage 1: 폴더 스캔", stage_key="scan")

    def _on_btn_genre_click(self):
        """2. 장르 추론 버튼 클릭"""
        if not self.step_folder_done:
            messagebox.showwarning("순서 오류", "먼저 [1. 폴더 스캔]을 실행해주세요.")
            return
        self._run_async_task(self._execute_stage2, "Stage 2: 장르 추론 (키워드/사전/웹검색)", stage_key="classify")

    def _on_btn_normalize_click(self):
        """3. 파일명 정규화 (미리보기 생성) 버튼 클릭"""
        if not self.step_folder_done:
            messagebox.showwarning("순서 오류", "먼저 [1. 폴더 스캔]을 실행해주세요.")
            return
        self._run_async_task(self._execute_stage_normalize, "Stage 3: 파일명 정규화 미리보기", stage_key="normalize")

    def _on_btn_execute_click(self):
        """4. 정규화 실행 (타겟 이동/저장) 버튼 클릭"""
        if not self.step_normalize_done:
            messagebox.showwarning("순서 오류", "먼저 [3. 파일명 정규화]를 실행해주세요.")
            return

        if not messagebox.askyesno("최종 정규화 실행 확인", f"총 {len(self.tasks_cache)}개의 파일명을 최종 정규화하고 타겟 폴더로 이동/저장하시겠습니까?"):
            return
            
        self._run_async_task(self._execute_stage3, "Stage 4: 파일명 정규화 및 이동", stage_key="execute")

    def _on_btn_apply_source_click(self):
        """정규화 결과 소스 즉시 반영 버튼 클릭"""
        if not getattr(self, "step_normalize_done", False):
            messagebox.showwarning("순서 오류", "먼저 [3. 파일명 정규화]를 완료해주세요.")
            return
            
        if not messagebox.askyesno("소스 즉시 반영 확인", f"현재 미리보기 중인 {len(self.tasks_cache)}개의 정규화된 파일명을 원본 소스 폴더의 실제 파일에 그대로 적용하시겠습니까?"):
            return
            
        self._run_async_task(self._execute_apply_source, "소스 파일명 변경 (In-place)", stage_key="execute")

    def _on_btn_batch_click(self):
        """일괄 처리 버튼 클릭 (순서: 폴더 스캔 ➔ 장르 추론 ➔ 파일명 정규화 ➔ 최종 실행)"""
        if not self._validate_inputs(): return
        
        if not messagebox.askyesno(
            "일괄 처리", 
            "전체 흐름(폴더 스캔 ➔ 장르 추론 ➔ 파일명 정규화 ➔ 최종 실행)으로 일괄 진행하시겠습니까?"
        ):
            return
            
        self._run_async_task(self._execute_batch, "일괄 처리 (장르 추론 ➔ 파일명 정규화 ➔ 이동)", stage_key="scan")

    def _on_btn_reset_click(self):
        """초기화 버튼 클릭"""
        # 데이터 초기화
        for item in self.result_tree.get_children():
            self.result_tree.delete(item)
        
        self.last_result = None
        self.last_mapping_csv = None
        self.last_target_folder = None
        self.tasks_cache = []
        
        # 상태 리셋
        self.step_folder_done = False
        self.step_genre_done = False
        self.step_normalize_done = False

        self._update_button_states()
        
        self._reset_summary()
        self.progress_bar.set(0)
        self.progress_label.configure(text="")
        self.status_label.configure(text="⏸ 대기 중", text_color=THEME["text_muted"])
        self.open_folder_btn.configure(state="disabled")
        self._log_to_file("UI 및 상태 초기화 완료")


    def _run_async_task(self, target_func, description: str, stage_key: Optional[str] = None):
        """비동기 작업 실행 공통 래퍼"""
        if self.is_running: return
        
        # 설정 업데이트
        self._update_config_from_ui()
        
        self.is_running = True
        self._set_ui_state(False)
        self.progress_bar.set(0)
        self.progress_label.configure(text=f"{description} 준비 중...")
        self.status_label.configure(text=f"⏳ {description} 중...", text_color=THEME["status_warning"])

        # 단계별 누적 이력 상태 갱신 (이전 단계는 보존하고, 현재 이후 단계만 대기 초기화)
        self._active_stage_key = stage_key
        self._stage_start_time = time.monotonic()
        stage_order = ["scan", "classify", "normalize", "execute"]
        if stage_key in stage_order:
            idx = stage_order.index(stage_key)
            self._set_stage_status(stage_key, "running", "진행 중...")
            for downstream in stage_order[idx + 1:]:
                self._set_stage_status(downstream, "pending", "대기")
        
        thread = threading.Thread(target=target_func, daemon=True)
        thread.start()

    # ========================================================================
    # 실제 실행 로직 (백그라운드)
    # ========================================================================

    def _build_stage_result(self, tasks: List[NovelTask], stage: str) -> PipelineResult:
        """중간 단계별 태스크 목록으로부터 실행 결과 통계를 집계"""
        processed = 0
        failed = 0
        skipped = 0

        for task in tasks:
            if task.status == 'failed':
                failed += 1
            elif task.status == 'skipped':
                skipped += 1
            elif stage == 'classify':
                if not task.genre or task.genre == '미분류':
                    skipped += 1
                else:
                    processed += 1
            elif stage == 'normalize':
                if task.metadata.get('normalized_name'):
                    processed += 1
                else:
                    skipped += 1
            else:
                processed += 1

        return PipelineResult(
            total_files=len(tasks),
            processed=processed,
            failed=failed,
            skipped=skipped,
            tasks=tasks
        )

    def _execute_stage1(self):
        """Stage 1 실행 로직 (폴더 스캔)"""
        try:
            source_folder = Path(self.pipeline_config.source_folder)
            orchestrator = PipelineOrchestrator(self.pipeline_config, progress_callback=self._on_progress)
            
            # Run Stage 1 (Scan)
            tasks = orchestrator.run_stage1(source_folder)
            
            # 결과 저장
            result = self._build_stage_result(tasks, 'scan')
            self.last_result = result
            self.tasks_cache = tasks
            
            self.step_folder_done = True
            self.step_genre_done = False
            self.step_normalize_done = False
            
            # UI 업데이트
            self.after(0, lambda: self._show_stage_result(result, "Stage 1 폴더 스캔 완료", stage_key="scan"))
            self.after(0, self._update_button_states)
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _execute_stage2(self):
        """Stage 2 실행 로직 (장르 추론 - 키워드/사전/웹검색 및 국적 판별)"""
        try:
            current_tasks = self.tasks_cache
            orchestrator = PipelineOrchestrator(
                self.pipeline_config, 
                progress_callback=self._on_progress,
                genre_confirm_callback=self._on_genre_confirm
            )
            
            # Run Stage 2 (Search & Classify)
            tasks = orchestrator.run_stage2(current_tasks)
            
            # 결과 갱신
            self.tasks_cache = tasks
            self.step_genre_done = True
            self.step_normalize_done = False
            
            # 결과 통계 집계
            result = self._build_stage_result(tasks, 'classify')
            self.last_result = result
            
            self.after(0, lambda: self._show_stage_result(result, "Stage 2 장르 추론 완료", stage_key="classify"))
            self.after(0, self._update_button_states)
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _execute_stage_normalize(self):
        """Stage 3 실행 로직 (파일명 정규화 미리보기 생성)"""
        try:
            current_tasks = self.tasks_cache
            orchestrator = PipelineOrchestrator(
                self.pipeline_config, 
                progress_callback=self._on_progress
            )
            
            # Run Stage 3 Normalize Preview (확정된 장르 반영)
            tasks = orchestrator.run_stage_normalize_preview(current_tasks)
            
            self.tasks_cache = tasks
            self.step_normalize_done = True
            
            result = self._build_stage_result(tasks, 'normalize')
            self.last_result = result
            
            self.after(0, lambda: self._show_stage_result(result, "Stage 3 파일명 정규화 완료", stage_key="normalize"))
            self.after(0, self._update_button_states)
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _execute_stage3(self):
        """Stage 4 실행 로직 (정규화 실행 및 이동 - Execute Only)"""
        try:
            current_tasks = self.tasks_cache
            source_folder = Path(self.pipeline_config.source_folder)
            orchestrator = PipelineOrchestrator(
                self.pipeline_config, 
                progress_callback=self._on_progress
            )
            
            # Run Stage 4 (Execute)
            result = orchestrator.run_stage3(current_tasks, source_folder)
            
            self.last_result = result
            self.last_mapping_csv = result.mapping_csv_path
            
            target_folder = self.target_entry.get() or str(source_folder / "정리완료")
            self.last_target_folder = Path(target_folder)

            self.after(0, lambda: self._show_final_result(result))
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _execute_apply_source(self):
        """소스 폴더 즉시 적용 실행 로직"""
        try:
            current_tasks = self.tasks_cache
            orchestrator = PipelineOrchestrator(
                self.pipeline_config, 
                progress_callback=self._on_progress
            )
            
            # Run apply_normalization_to_source
            tasks = orchestrator.apply_normalization_to_source(current_tasks)
            
            self.tasks_cache = tasks
            
            result = self._build_stage_result(tasks, 'apply_source')
            self.last_result = result
            
            self.after(0, lambda: self._show_stage_result(result, "소스 변경 완료", stage_key="execute", metric_stage="apply_source"))
            self.after(0, lambda: messagebox.showinfo("완료", "정규화된 파일명이 소스 폴더에 즉시 변경(저장)되었습니다."))
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _execute_batch(self):
        """일괄 처리 로직 (1.스캔 ➔ 2.장르추론 ➔ 3.파일명정규화 ➔ 확인 ➔ 4.실행 및 이동)"""
        try:
            source_folder = Path(self.pipeline_config.source_folder)
            
            orchestrator = PipelineOrchestrator(
                self.pipeline_config, 
                progress_callback=self._on_progress
            )
            
            # --- 1단계: 폴더 스캔 ---
            t0 = time.monotonic()
            self._log_to_file("=== [일괄 처리] 1단계: 폴더 스캔 시작 ===")
            tasks = orchestrator.run_stage1(source_folder)
            if not tasks:
                self.after(0, lambda: messagebox.showinfo("완료", "처리할 파일이 없습니다."))
                return

            self.tasks_cache = tasks
            self.step_folder_done = True
            scan_res = self._build_stage_result(tasks, 'scan')
            scan_elapsed = time.monotonic() - t0
            self.after(0, lambda r=scan_res, e=scan_elapsed: self._show_stage_result(r, "1단계 스캔 완료", stage_key="scan", elapsed=e))
            
            # --- 2단계: 장르 추론 (키워드/사전/웹검색 및 국적 판별) ---
            t1 = time.monotonic()
            self._active_stage_key = "classify"
            self.after(0, lambda: self._set_stage_status("classify", "running", "진행 중..."))
            self._log_to_file("=== [일괄 처리] 2단계: 장르 추론 시작 ===")
            tasks = orchestrator.run_stage2(tasks)
            self.tasks_cache = tasks
            self.step_genre_done = True
            cls_res = self._build_stage_result(tasks, 'classify')
            cls_elapsed = time.monotonic() - t1
            self.after(0, lambda r=cls_res, e=cls_elapsed: self._show_stage_result(r, "2단계 장르 추론 완료", stage_key="classify", elapsed=e))
            
            # --- 3단계: 파일명 정규화 (추론된 장르 바탕 최종 정규화 미리보기 생성) ---
            t2 = time.monotonic()
            self._active_stage_key = "normalize"
            self.after(0, lambda: self._set_stage_status("normalize", "running", "진행 중..."))
            self._log_to_file("=== [일괄 처리] 3단계: 파일명 정규화 시작 ===")
            tasks = orchestrator.run_stage_normalize_preview(tasks)
            self.tasks_cache = tasks
            self.step_normalize_done = True
            norm_res = self._build_stage_result(tasks, 'normalize')
            norm_elapsed = time.monotonic() - t2
            self.after(0, lambda r=norm_res, e=norm_elapsed: self._show_stage_result(r, "3단계 정규화 완료", stage_key="normalize", elapsed=e))
            
            # --- 최종 실행 안전 확인 팝업 (메인 스레드 연동) ---
            confirm_event = threading.Event()
            confirm_result = {}
            
            def show_confirm():
                confirm_result['ok'] = messagebox.askyesno(
                    "최종 정규화 실행 확인", 
                    f"장르 추론 및 파일명 정규화가 완료되었습니다.\n총 {len(tasks)}개의 파일명을 최종 정규화하여 타겟 폴더로 이동/저장하시겠습니까?\n(취소 시 파일 변경 없이 중단됩니다)"
                )
                confirm_event.set()
                
            self.after(0, show_confirm)
            confirm_event.wait()
            
            if not confirm_result.get('ok'):
                self._log_to_file("사용자가 최종 파일명 정규화 실행을 취소하였습니다.")
                self.after(0, self._update_button_states)
                return

            # --- 4단계: 최종 파일명 정규화 및 이동 실행 ---
            self._stage_start_time = time.monotonic()
            self._active_stage_key = "execute"
            self.after(0, lambda: self._set_stage_status("execute", "running", "진행 중..."))
            self._log_to_file("=== [일괄 처리] 4단계: 파일명 정규화 및 이동 시작 ===")
            result = orchestrator.run_stage3(tasks, source_folder)
            
            # 완료 처리
            self.last_result = result
            self.tasks_cache = result.tasks
            
            target_folder = self.target_entry.get() or str(source_folder / "정리완료")
            self.last_target_folder = Path(target_folder)
            
            self.after(0, lambda: self._show_final_result(result))
            
        except Exception as e:
            self._handle_error(e)
        finally:
            self._finish_task()

    def _handle_error(self, e):
        """에러 처리"""
        self._log_to_file(f"오류 발생: {e}")
        stage_k = getattr(self, "_active_stage_key", None)
        if stage_k:
            self.after(0, lambda sk=stage_k: self._set_stage_status(sk, "error", "오류 발생"))
        self.after(0, lambda: messagebox.showerror("오류", f"작업 중 오류 발생:\n{e}"))

    def _finish_task(self):
        """작업 종료 공통 처리"""
        self.is_running = False
        self._active_stage_key = None
        self.after(0, lambda: self._set_ui_state(True))
        self.after(0, lambda: self.progress_bar.set(1))
        self.after(0, self._update_button_states)

    def _show_stage_result(
        self,
        result: PipelineResult,
        msg: str,
        stage_key: Optional[str] = None,
        metric_stage: Optional[str] = None,
        elapsed: Optional[float] = None
    ):
        """중간 단계 결과 표시 (이전 단계 기록 보존 + 현재 단계 누적 갱신)"""
        self._populate_result_table(result.tasks)
        self.status_label.configure(text=f"✅ {msg}", text_color=THEME["status_success"])
        self.progress_label.configure(text=f"{msg} ({result.total_files}개 파일)")
        self._update_summary(result)

        if stage_key:
            used_elapsed = elapsed
            if used_elapsed is None and getattr(self, "_stage_start_time", 0.0) > 0:
                used_elapsed = time.monotonic() - self._stage_start_time
            detail = self._summarize_stage_metrics(
                result.tasks,
                metric_stage or stage_key,
                result=result,
                elapsed=used_elapsed
            )
            self._set_stage_status(stage_key, "done", detail)

    def _show_final_result(self, result: PipelineResult):
        """최종 실행 결과 표시"""
        self._show_stage_result(result, "최종 실행 완료", stage_key="execute", metric_stage="execute")
        self.open_folder_btn.configure(state="normal")
        
        # 자동 폴더 열기 (편의성)
        self._open_target_folder()

    def _set_ui_state(self, enabled: bool):
        """UI 활성화/비활성화"""
        state = "normal" if enabled else "disabled"
        for widget in self.disable_on_run:
            self._set_button_state(widget, state)
        # 상태에 따른 버튼 재조정은 _finish_task에서 _update_button_states 호출로 처리

    def get_config(self) -> PipelineConfig:
        self._update_config_from_ui()
        return self.pipeline_config

    def _create_context_menu(self):
        """Treeview 우클릭 컨텍스트 메뉴 생성"""
        self.context_menu = tk.Menu(
            self, tearoff=0,
            bg=THEME["bg_card"], fg=THEME["text_primary"],
            activebackground=THEME["accent_blue"],
            activeforeground="#FFFFFF",
            relief="solid", bd=1,
            font=(FONT_FAMILY, 10)
        )
        self.context_menu.add_command(label="✏️ 정규화 파일명 편집", command=self._ctx_edit_name)
        self.context_menu.add_command(label="🏷️ 장르 직접 변경", command=self._ctx_edit_genre)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🔍 이 항목만 장르 재추론", command=self._ctx_reclassify_single)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="📂 파일 위치 열기 (탐색기)", command=self._ctx_open_in_explorer)
        self.context_menu.add_command(label="📋 정규화 파일명 복사", command=self._ctx_copy_normalized_name)
        self.context_menu.add_command(label="📋 원본 파일명 복사", command=self._ctx_copy_original_name)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="📝 선택 항목 피드백용 복사 (Ctrl+C)", command=self._copy_feedback_to_clipboard)
        self.context_menu.add_command(label="☑️ 현재 목록 전체 선택 (Ctrl+A)", command=self._select_all_visible_rows)

    def _on_treeview_right_click(self, event):
        """우클릭 시 메뉴 팝업 (다중 선택 유지)"""
        row_id = self.result_tree.identify_row(event.y)
        if row_id:
            if row_id not in self.result_tree.selection():
                self.result_tree.selection_set(row_id)
            self.result_tree.focus(row_id)
            try:
                self.context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.context_menu.grab_release()

    def _get_focused_task(self) -> tuple[Optional[int], Optional[NovelTask]]:
        """현재 선택된 태스크 인덱스 및 객체 획득"""
        item = self.result_tree.focus()
        if not item:
            sel = self.result_tree.selection()
            if sel: item = sel[0]
        if not item: return None, None
        try:
            task_idx = int(item)
            if 0 <= task_idx < len(self.tasks_cache):
                return task_idx, self.tasks_cache[task_idx]
        except (ValueError, TypeError):
            pass
        return None, None

    def _ctx_edit_name(self):
        """우클릭/더블클릭: 파일명 편집"""
        task_idx, task = self._get_focused_task()
        if task_idx is None or task is None: return
        
        current_val = task.metadata.get('normalized_name') or task.title or task.raw_name
        dialog = EditNameDialog(self, title="파일명 편집", initial_value=current_val)
        new_val = dialog.get_input()
        if new_val and new_val != current_val:
            task.metadata['normalized_name'] = new_val
            task.metadata['user_edited'] = True
            # 수동 편집한 파일명 선두에 [장르] 브래킷이 있으면 Genre 컬럼도 자동 동기화
            import re as _re
            m_g = _re.match(r'^\s*\[([^\]]+)\]\s+', new_val)
            if m_g:
                edited_genre = m_g.group(1).strip()
                if edited_genre and edited_genre != task.genre:
                    task.genre = edited_genre
                    task.metadata['genre'] = edited_genre
            self._log_to_file(f"파일명 수동 변경: {current_val} -> {new_val}")
            self._apply_table_filter()
            self._refresh_live_stage_summaries()

    def _ctx_edit_genre(self):
        """우클릭/더블클릭: 장르 편집"""
        task_idx, task = self._get_focused_task()
        if task_idx is None or task is None: return

        current_genre = task.genre or ""
        current_normalized = task.metadata.get('normalized_name') or task.title or task.raw_name

        dialog = EditGenreDialog(
            self, 
            title="장르 편집", 
            initial_value=current_genre, 
            novel_title=task.title or task.raw_name
        )
        new_genre = dialog.get_input()
        if new_genre is not None and new_genre != current_genre:
            task.genre = new_genre
            task.metadata['genre'] = new_genre
            task.metadata['user_edited'] = True
            
            # 3단계(파일명 정규화)가 이미 실행된 상태라면 정규화 파일명도 즉시 업데이트
            if self.step_normalize_done and task.metadata.get('normalized_name'):
                old_genre_tag = f"[{current_genre}]" if current_genre and current_genre != '-' else ""
                new_genre_tag = f"[{new_genre}]" if new_genre else ""

                new_normalized = current_normalized
                if old_genre_tag and old_genre_tag in current_normalized:
                    new_normalized = current_normalized.replace(old_genre_tag, new_genre_tag, 1)
                elif new_genre_tag:
                    new_normalized = f"{new_genre_tag} {current_normalized}".strip()
                
                task.metadata['normalized_name'] = new_normalized
                
            self._log_to_file(f"장르 수동 변경: {current_genre} -> {new_genre}")
            self._apply_table_filter()
            self._refresh_live_stage_summaries()

    def _ctx_reclassify_single(self):
        """우클릭: 단일 항목 장르 재추론 (비동기)"""
        task_idx, task = self._get_focused_task()
        if task_idx is None or task is None: return

        valid_task_idx: int = task_idx
        target_task: NovelTask = task

        novel_name = target_task.title or target_task.raw_name
        self.status_label.configure(
            text=f"⏳ '{novel_name}' 장르 재추론 중...", 
            text_color=THEME["status_warning"]
        )

        def worker():
            try:
                orchestrator = PipelineOrchestrator(self.pipeline_config, self.file_logger)
                target_task.genre = ""
                target_task.confidence = 'low'
                target_task.source = '-'
                updated_task = orchestrator.genre_classifier.classify(target_task)
                
                # 3단계(파일명 정규화)가 이미 완료된 상태에서만 정규화 파일명 갱신
                if self.step_normalize_done:
                    preview_name = orchestrator.filename_normalizer.preview_normalized_name(updated_task)
                    updated_task.metadata['normalized_name'] = preview_name
                else:
                    if not updated_task.metadata.get('user_edited'):
                        updated_task.metadata.pop('normalized_name', None)
                        
                self.after(0, lambda: self._on_reclassify_done(valid_task_idx, updated_task))
            except Exception as ex:
                self.file_logger.error(f"단일 재추론 실패: {ex}")
                self.after(0, lambda: messagebox.showerror("오류", f"재추론 실패: {ex}"))

        threading.Thread(target=worker, daemon=True).start()

    def _on_reclassify_done(self, task_idx: int, updated_task: NovelTask):
        """단일 재추론 완료 콜백"""
        if 0 <= task_idx < len(self.tasks_cache):
            self.tasks_cache[task_idx] = updated_task
            self._apply_table_filter()
            self._refresh_live_stage_summaries()
            self.status_label.configure(
                text=f"✔ '{updated_task.title}' 재추론 완료: [{updated_task.genre}]", 
                text_color=THEME["status_success"]
            )
            self._log_to_file(f"단일 항목 재추론 완료: {updated_task.raw_name} -> [{updated_task.genre}]")

    def _ctx_open_in_explorer(self):
        """우클릭: 탐색기에서 파일 열기"""
        task_idx, task = self._get_focused_task()
        if task is None: return
        target = task.current_path or task.original_path
        if target and target.exists():
            self._open_folder_and_select_file(target.parent, target)
        elif task.original_path and task.original_path.parent.exists():
            self._open_folder_and_select_file(task.original_path.parent, task.original_path)
        else:
            messagebox.showinfo("알림", "해당 파일 경로를 찾을 수 없습니다.")

    def _ctx_copy_normalized_name(self):
        """우클릭: 정규화 파일명 복사"""
        task_idx, task = self._get_focused_task()
        if task is None: return
        name = task.metadata.get('normalized_name') or task.title or task.raw_name
        self.clipboard_clear()
        self.clipboard_append(name)
        self.status_label.configure(text=f"📋 정규화 파일명이 클립보드에 복사되었습니다.", text_color=THEME["accent_blue"])

    def _ctx_copy_original_name(self):
        """우클릭: 원본 파일명 복사"""
        task_idx, task = self._get_focused_task()
        if task is None: return
        name = task.raw_name or (task.original_path.name if task.original_path else "")
        self.clipboard_clear()
        self.clipboard_append(name)
        self.status_label.configure(text=f"📋 원본 파일명이 클립보드에 복사되었습니다.", text_color=THEME["accent_blue"])

    def _tasks_from_item_ids(self, item_ids) -> List[NovelTask]:
        """Treeview item id 목록을 NovelTask 목록으로 변환"""
        tasks = []
        for item in item_ids:
            try:
                idx = int(item)
                if 0 <= idx < len(self.tasks_cache):
                    tasks.append(self.tasks_cache[idx])
            except (ValueError, TypeError):
                continue
        return tasks

    def _get_selected_tasks(self) -> List[NovelTask]:
        """현재 선택된 행의 NovelTask 목록 반환"""
        if not hasattr(self, 'result_tree'):
            return []
        return self._tasks_from_item_ids(self.result_tree.selection())

    def _get_visible_tasks(self) -> List[NovelTask]:
        """현재 필터링되어 테이블에 표시된 NovelTask 목록 반환"""
        if not hasattr(self, 'result_tree'):
            return []
        return self._tasks_from_item_ids(self.result_tree.get_children(''))

    def _select_all_visible_rows(self):
        """현재 테이블에 표시된 모든 행 선택 (Ctrl+A)"""
        items = self.result_tree.get_children('')
        if items:
            self.result_tree.selection_set(items)
            self.status_label.configure(
                text=f"☑️ 현재 표시된 {len(items)}개 항목이 선택되었습니다.",
                text_color=THEME["accent_blue"]
            )
        return "break"

    @staticmethod
    def _format_tasks_for_feedback(tasks: List[NovelTask]) -> str:
        """선택/필터된 결과를 채팅 첨부용 마크다운 텍스트로 포맷"""
        lines = [f"### 결과 테이블 피드백 ({len(tasks)}건)", ""]
        for task in tasks:
            origin = task.metadata.get('country_origin') or "-"
            original = task.raw_name or (task.original_path.name if task.original_path else "-")
            normalized = task.metadata.get('normalized_name') or task.metadata.get('target_path') or "-"
            if isinstance(normalized, Path):
                normalized = normalized.name
            elif '/' in str(normalized) or '\\' in str(normalized):
                normalized = Path(normalized).name
            genre = task.genre or "미분류"
            confidence = task.confidence or "-"
            source = task.source or "-"

            lines.append(f"- [{origin}] {original}")
            lines.append(f"  -> {normalized}")
            meta_parts = [f"장르: {genre}", f"신뢰도: {confidence}", f"근거: {source}"]
            if task.title:
                meta_parts.append(f"추출제목: {task.title}")
            if task.error_message:
                meta_parts.append(f"오류: {task.error_message}")
            lines.append(f"  -> ({' | '.join(meta_parts)})")
        return "\n".join(lines)

    def _copy_feedback_to_clipboard(self):
        """선택 행(없으면 현재 필터 목록)을 개선 요청용 포맷으로 클립보드에 복사"""
        if not self.tasks_cache:
            messagebox.showwarning("경고", "복사할 데이터가 없습니다.")
            return

        selected = self._get_selected_tasks()
        visible = self._get_visible_tasks()
        target_tasks = selected if selected else visible

        if not target_tasks:
            messagebox.showinfo("알림", "현재 표시된 항목이 없습니다.")
            return

        if not selected and len(target_tasks) > 200:
            if not messagebox.askyesno(
                "대량 복사 확인",
                f"선택된 행이 없어 현재 표시된 {len(target_tasks)}건을 모두 복사합니다.\n계속하시겠습니까?\n(특정 항목만 선택 후 Ctrl+C 또는 '💾 CSV 저장'을 이용할 수도 있습니다.)"
            ):
                return

        text = self._format_tasks_for_feedback(target_tasks)
        self.clipboard_clear()
        self.clipboard_append(text)
        scope = f"선택 {len(target_tasks)}건" if selected else f"표시 목록 {len(target_tasks)}건"
        self.status_label.configure(
            text=f"📝 피드백용 텍스트({scope})가 클립보드에 복사되었습니다. 채팅창에 바로 붙여넣기 하세요.",
            text_color=THEME["status_success"]
        )
        return "break"

    def _on_treeview_double_click(self, event):
        """Treeview 더블클릭 -> 정규화 이름(#3) 또는 장르(#4) 편집, #1/#2는 탐색기 열기"""
        region = self.result_tree.identify("region", event.x, event.y)
        if region != "cell": return
        
        item = self.result_tree.focus()
        if not item: return
        
        col = self.result_tree.identify_column(event.x)
        
        # 'normalized' 컬럼 (#3) 인 경우 파일명 편집
        if col == "#3":
            self._ctx_edit_name()

        # 'genre' 컬럼 (#4) 인 경우 장르 편집
        elif col == "#4":
            self._ctx_edit_genre()

        # 원본 파일명(#2) 또는 국적(#1) 클릭 시 폴더 열기
        elif col in ("#1", "#2"):
            self._ctx_open_in_explorer()

    def _on_organize_initial_folders_click(self):
        """지정 폴더의 직계 파일을 [장르]+공백 제외 첫 글자 기준 9개 서브폴더(0-9, A-Z, 가나~파하)로 이동"""
        if self.is_running:
            messagebox.showwarning("경고", "현재 다른 작업이 실행 중입니다.")
            return

        # 기본 폴더: 타겟 폴더 우선, 없으면 소스 폴더
        initial_dir = ""
        for candidate in (self.target_entry.get().strip(), self.source_entry.get().strip()):
            if candidate and Path(candidate).is_dir():
                initial_dir = candidate
                break

        selected_dir = filedialog.askdirectory(
            title="초성 서브폴더(0-9, A-Z, 가나~파하)로 정리할 폴더 선택",
            initialdir=initial_dir or None
        )
        if not selected_dir:
            return

        from core.utils.initial_folder_organizer import (
            SUBFOLDER_ORDER,
            plan_initial_folder_moves,
            execute_initial_folder_moves,
        )

        target_path = Path(selected_dir)
        plan = plan_initial_folder_moves(target_path)

        if plan.total_files == 0:
            messagebox.showinfo("알림", f"선택한 폴더에 정리할 직계 파일이 없습니다.\n\n경로: {target_path}")
            return

        if plan.move_count == 0:
            messagebox.showinfo(
                "이동 대상 없음",
                f"이동할 수 있는 파일이 없습니다.\n\n"
                f"• 전체 직계 파일: {plan.total_files}개\n"
                f"• 동명 파일 충돌(건너뜀): {plan.conflict_count}개\n"
                f"• 매핑 불가(보류): {plan.unmapped_count}개"
            )
            return

        # 폴더별 이동 예정 요약 메시지 구성
        breakdown_lines = [
            f"  • {folder}: {plan.folder_counts[folder]}개"
            for folder in SUBFOLDER_ORDER
            if plan.folder_counts.get(folder, 0) > 0
        ]
        summary_msg = (
            f"대상 폴더: {target_path}\n\n"
            f"총 {plan.move_count}개 파일을 각 초성 서브폴더로 이동합니다.\n"
            f"(원본 파일명은 변경되지 않으며, 기존 파일과 충돌 시 덮어쓰지 않고 건너뜁니다.)\n\n"
            f"[폴더별 이동 예정]\n" + "\n".join(breakdown_lines)
        )
        if plan.conflict_count > 0:
            summary_msg += f"\n\n• 동명 파일 충돌 건너뜀: {plan.conflict_count}개"
        if plan.unmapped_count > 0:
            summary_msg += f"\n• 매핑 불가(원 위치 유지): {plan.unmapped_count}개"
        summary_msg += "\n\n진행하시겠습니까?"

        if not messagebox.askyesno("초성 폴더 정리 확인", summary_msg):
            return

        # 1. 메인 결과 테이블 및 대시보드 KPI에 사전 계획 표시
        for row_id in self.result_tree.get_children():
            self.result_tree.delete(row_id)

        item_row_map: Dict[str, str] = {}
        for idx, item in enumerate(plan.items):
            folder_disp = item.target_folder or "-"
            dest_disp = f"{item.target_folder}/{item.source.name}" if item.target_folder else "(이동 보류)"
            if item.status == "move":
                status_disp, row_tag = "대기", ""
            elif item.status == "conflict":
                status_disp, row_tag = "충돌 건너뜀", "skipped"
            else:
                status_disp, row_tag = "매핑 보류", "skipped"
            row_id = self.result_tree.insert(
                "",
                "end",
                values=(folder_disp, item.source.name, dest_disp, f"폴더: {folder_disp}", status_disp, "초성폴더정리"),
                tags=(row_tag,) if row_tag else ()
            )
            item_row_map[item.source.name] = row_id

        initial_skipped = plan.conflict_count + plan.unmapped_count
        self.stat_total_label.configure(text=str(plan.total_files))
        self.stat_success_label.configure(text="0")
        self.stat_skipped_label.configure(text=str(initial_skipped))
        self.stat_failed_label.configure(text="0")
        self._set_stage_status("execute", "running", f"초성정리 진행 중 (0/{plan.move_count})...")

        self.is_running = True
        self._set_ui_state(False)
        self.progress_bar.set(0)
        self.progress_label.configure(text=f"0/{plan.move_count} (0%)")
        self.status_label.configure(
            text=f"📂 초성 폴더 정리 진행 중... (0/{plan.move_count})",
            text_color=THEME["status_info"]
        )

        import time
        start_ts = time.perf_counter()

        def _worker():
            try:
                step_interval = 1 if plan.move_count <= 50 else max(1, plan.move_count // 40)

                def _on_progress(done: int, total: int, fname: str):
                    if done != total and (done % step_interval != 0):
                        return
                    ratio = done / total if total > 0 else 1.0
                    pct = int(ratio * 100)
                    self.after(0, lambda r=ratio, d=done, t=total, p=pct, n=fname: (
                        self.progress_bar.set(r),
                        self.progress_label.configure(text=f"{d}/{t} ({p}%)"),
                        self.stat_success_label.configure(text=str(d)),
                        self.status_label.configure(
                            text=f"📂 초성 폴더 정리 중... ({d}/{t}) {n[:40]}",
                            text_color=THEME["status_info"]
                        )
                    ))

                result = execute_initial_folder_moves(plan, progress_callback=_on_progress)
                elapsed = time.perf_counter() - start_ts
            except Exception as err:
                err_msg = str(err)
                def _on_err():
                    self.is_running = False
                    self._set_ui_state(True)
                    self._update_button_states()
                    self._set_stage_status("execute", "error", f"초성정리 오류: {err_msg[:40]}")
                    self.status_label.configure(text=f"❌ 초성 폴더 정리 오류: {err_msg}", text_color=THEME["status_error"])
                    messagebox.showerror("초성 폴더 정리 오류", f"작업 중 오류가 발생했습니다:\n{err_msg}")
                self.after(0, _on_err)
                return

            def _on_done():
                self.is_running = False
                self._set_ui_state(True)
                self._update_button_states()

                # 테이블 각 행의 최종 이동 상태 반영
                for fname, status_code in result.item_statuses.items():
                    row_id = item_row_map.get(fname)
                    if not row_id or not self.result_tree.exists(row_id):
                        continue
                    vals = list(self.result_tree.item(row_id, "values"))
                    if status_code == "moved":
                        vals[4] = "이동 완료"
                        self.result_tree.item(row_id, values=tuple(vals), tags=("completed",))
                    elif status_code == "conflict":
                        vals[4] = "충돌 건너뜀"
                        self.result_tree.item(row_id, values=tuple(vals), tags=("skipped",))
                    elif status_code == "unmapped":
                        vals[4] = "매핑 보류"
                        self.result_tree.item(row_id, values=tuple(vals), tags=("skipped",))
                    elif status_code == "error":
                        vals[4] = "오류"
                        self.result_tree.item(row_id, values=tuple(vals), tags=("failed",))

                # 대시보드 KPI 및 4단계 누적 이력 영구 기록
                skipped_total = result.conflict_count + result.unmapped_count
                self.stat_total_label.configure(text=str(plan.total_files))
                self.stat_success_label.configure(text=str(result.moved_count))
                self.stat_skipped_label.configure(text=str(skipped_total))
                self.stat_failed_label.configure(text=str(result.error_count))

                stage_state = "done" if result.error_count == 0 else "error"
                stage_detail = (
                    f"초성정리: {result.moved_count}건 이동"
                    f" · 충돌 {result.conflict_count}"
                    f" · 보류 {result.unmapped_count}"
                    f" ({elapsed:.1f}s)"
                )
                self._set_stage_status("execute", stage_state, stage_detail)

                # 폴더 열기 버튼 연결
                self.last_target_folder = target_path
                self._set_button_state(self.open_folder_btn, "normal")

                self.progress_bar.set(1.0)
                self.progress_label.configure(text=f"{result.moved_count}/{plan.move_count} (100%)")
                self.status_label.configure(
                    text=f"✅ 초성 폴더 정리 완료: {result.moved_count}개 이동 (충돌 {result.conflict_count} / 보류 {result.unmapped_count} / 오류 {result.error_count})",
                    text_color=THEME["status_success"] if result.error_count == 0 else THEME["status_warning"]
                )
                done_lines = [
                    f"  • {folder}: {result.folder_moved_counts[folder]}개"
                    for folder in SUBFOLDER_ORDER
                    if result.folder_moved_counts.get(folder, 0) > 0
                ]
                msg = (
                    f"초성 폴더 정리가 완료되었습니다. ({elapsed:.1f}초)\n\n"
                    f"• 대상 폴더: {result.base_dir}\n"
                    f"• 이동 완료: {result.moved_count}개\n"
                    f"• 충돌 건너뜀: {result.conflict_count}개\n"
                    f"• 매핑 불가(보류): {result.unmapped_count}개\n"
                    f"• 오류: {result.error_count}개"
                )
                if done_lines:
                    msg += "\n\n[폴더별 이동 결과]\n" + "\n".join(done_lines)
                if result.errors:
                    msg += "\n\n[오류 상세 (최대 5건)]\n" + "\n".join(result.errors[:5])
                messagebox.showinfo("초성 폴더 정리 완료", msg)

            self.after(0, _on_done)

        threading.Thread(target=_worker, daemon=True).start()

def main():
    """GUI 애플리케이션 실행"""
    app = WNAPMainWindow()
    app.mainloop()

if __name__ == "__main__":
    main()

"""
==============================================================================
파일: core/utils/initial_folder_organizer.py
역할 및 목적:
    파일명 앞부분의 장르 대괄호([장르], [장르, 특성1, 특성2])와 공백만 제외한
    제목의 첫 글자를 기준으로 9개 초성/문자 서브폴더(0-9, A-Z, 가나~파하)로
    파일을 안전하게 이동하는 정리 유틸리티 모듈.
주요 구성 요소:
    - SUBFOLDER_ORDER: 9개 표준 서브폴더 목록
    - MovePlanItem / OrganizePlan / OrganizeResult: 미리보기 및 실행 결과 데이터클래스
    - strip_leading_genre_brackets(): 앞부분 장르 대괄호 + 공백만 제거 (제목 본문 보존)
    - get_target_subfolder(): 파일명 -> 대상 서브폴더명 결정
    - plan_initial_folder_moves(): 지정 폴더 직계 파일 이동 계획(Dry-run) 생성
    - execute_initial_folder_moves(): 계획된 이동 실행 (충돌 시 덮어쓰기 금지)
==============================================================================
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional
import re
import shutil


# 표준 9개 서브폴더 순서
SUBFOLDER_ORDER: List[str] = [
    "0-9", "A-Z", "가나", "다라", "마바", "사아", "자차", "카타", "파하"
]

# 한글 유니코드 초성 19자 테이블 (0xAC00 ~ 0xD7A3)
_CHOSUNG_LIST: List[str] = [
    "ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ",
    "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"
]

# 초성 -> 서브폴더 매핑 (쌍자음 통합)
_CHOSUNG_TO_FOLDER: Dict[str, str] = {
    "ㄱ": "가나", "ㄲ": "가나", "ㄴ": "가나",
    "ㄷ": "다라", "ㄸ": "다라", "ㄹ": "다라",
    "ㅁ": "마바", "ㅂ": "마바", "ㅃ": "마바",
    "ㅅ": "사아", "ㅆ": "사아", "ㅇ": "사아",
    "ㅈ": "자차", "ㅉ": "자차", "ㅊ": "자차",
    "ㅋ": "카타", "ㅌ": "카타",
    "ㅍ": "파하", "ㅎ": "파하",
}

# 파일명 선두의 연속된 [장르] / [장르, 특성1, 특성2] 대괄호와 공백만 제거
_LEADING_GENRE_BRACKET_RE = re.compile(r'^\s*(?:\[[^\]]+\]\s*)+')


@dataclass
class MovePlanItem:
    """개별 파일 이동 계획 항목"""
    source: Path
    target_folder: Optional[str]        # '0-9' ~ '파하' 또는 None (미분류/보류)
    destination: Optional[Path]         # 최종 이동 경로
    status: str                         # 'move', 'conflict', 'unmapped'
    reason: str = ""


@dataclass
class OrganizePlan:
    """폴더 정리 사전 계획(미리보기) 결과"""
    base_dir: Path
    total_files: int = 0
    items: List[MovePlanItem] = field(default_factory=list)
    folder_counts: Dict[str, int] = field(default_factory=lambda: {f: 0 for f in SUBFOLDER_ORDER})
    move_count: int = 0
    conflict_count: int = 0
    unmapped_count: int = 0


@dataclass
class OrganizeResult:
    """폴더 정리 실제 실행 결과"""
    base_dir: Path
    moved_count: int = 0
    conflict_count: int = 0
    unmapped_count: int = 0
    error_count: int = 0
    folder_moved_counts: Dict[str, int] = field(default_factory=lambda: {f: 0 for f in SUBFOLDER_ORDER})
    item_statuses: Dict[str, str] = field(default_factory=dict)  # filename -> 'moved' | 'conflict' | 'unmapped' | 'error'
    errors: List[str] = field(default_factory=list)


def strip_leading_genre_brackets(filename: str) -> str:
    """
    파일명 앞부분의 [장르] / [장르, 특성1, 특성2] 대괄호와 공백만 제거하고
    제목 본문(예: '말세：...')은 일절 손대지 않고 반환합니다.
    """
    if not filename:
        return ""
    return _LEADING_GENRE_BRACKET_RE.sub("", filename).lstrip()


def get_target_subfolder(filename: str) -> Optional[str]:
    """
    파일명 앞부분의 장르 대괄호와 공백을 제외한 첫 글자에 따라
    9개 서브폴더('0-9', 'A-Z', '가나'~'파하') 중 하나를 반환합니다.
    매핑할 수 없는 문자(한자·특수문자 등)면 None을 반환합니다.
    """
    title_part = strip_leading_genre_brackets(filename)
    if not title_part:
        return None

    first_char = title_part[0]

    # 1. 숫자 (0-9)
    if "0" <= first_char <= "9":
        return "0-9"

    # 2. 영문 알파벳 (A-Z, a-z)
    if ("A" <= first_char <= "Z") or ("a" <= first_char <= "z"):
        return "A-Z"

    # 3. 한글 완성형 (가-힣)
    code = ord(first_char)
    if 0xAC00 <= code <= 0xD7A3:
        chosung_idx = (code - 0xAC00) // 588
        chosung = _CHOSUNG_LIST[chosung_idx]
        return _CHOSUNG_TO_FOLDER.get(chosung)

    # 4. 한글 단독 자모(ㄱ-ㅎ)가 첫 글자인 경우
    if first_char in _CHOSUNG_TO_FOLDER:
        return _CHOSUNG_TO_FOLDER[first_char]

    return None


def plan_initial_folder_moves(base_dir: Path) -> OrganizePlan:
    """
    지정 폴더의 직계 파일만 스캔하여(비재귀) 서브폴더 이동 계획을 생성합니다.
    실제 파일 이동이나 폴더 생성은 수행하지 않습니다.
    """
    base_path = Path(base_dir)
    plan = OrganizePlan(base_dir=base_path)

    if not base_path.exists() or not base_path.is_dir():
        return plan

    direct_files = sorted(
        (p for p in base_path.iterdir() if p.is_file()),
        key=lambda p: p.name.lower()
    )
    plan.total_files = len(direct_files)

    for file_path in direct_files:
        subfolder = get_target_subfolder(file_path.name)
        if not subfolder:
            plan.unmapped_count += 1
            plan.items.append(MovePlanItem(
                source=file_path,
                target_folder=None,
                destination=None,
                status="unmapped",
                reason="첫 글자가 0-9/A-Z/한글 범위에 해당하지 않음"
            ))
            continue

        dest_path = base_path / subfolder / file_path.name
        if dest_path.exists():
            plan.conflict_count += 1
            plan.items.append(MovePlanItem(
                source=file_path,
                target_folder=subfolder,
                destination=dest_path,
                status="conflict",
                reason=f"대상 폴더 '{subfolder}'에 동일 파일명 이미 존재"
            ))
            continue

        plan.move_count += 1
        plan.folder_counts[subfolder] = plan.folder_counts.get(subfolder, 0) + 1
        plan.items.append(MovePlanItem(
            source=file_path,
            target_folder=subfolder,
            destination=dest_path,
            status="move"
        ))

    return plan


def execute_initial_folder_moves(
    plan: OrganizePlan,
    progress_callback: Optional[Callable[[int, int, str], None]] = None
) -> OrganizeResult:
    """
    사전 생성된 OrganizePlan에 따라 실제 파일 이동을 수행합니다.
    파일명은 변경하지 않고 원본 파일명 그대로 대상 서브폴더로 이동합니다.
    """
    result = OrganizeResult(
        base_dir=plan.base_dir,
        conflict_count=plan.conflict_count,
        unmapped_count=plan.unmapped_count
    )

    for item in plan.items:
        if item.status in ("conflict", "unmapped"):
            result.item_statuses[item.source.name] = item.status

    move_items = [item for item in plan.items if item.status == "move" and item.destination and item.target_folder]
    total_moves = len(move_items)

    for idx, item in enumerate(move_items, start=1):
        try:
            dest = item.destination
            assert dest is not None and item.target_folder is not None
            dest.parent.mkdir(parents=True, exist_ok=True)
            # 실행 시점 재확인 (동시성/충돌 안전장치)
            if dest.exists():
                result.conflict_count += 1
                result.item_statuses[item.source.name] = "conflict"
                if progress_callback:
                    progress_callback(idx, total_moves, item.source.name)
                continue
            shutil.move(str(item.source), str(dest))
            result.moved_count += 1
            result.item_statuses[item.source.name] = "moved"
            result.folder_moved_counts[item.target_folder] = (
                result.folder_moved_counts.get(item.target_folder, 0) + 1
            )
            if progress_callback:
                progress_callback(idx, total_moves, item.source.name)
        except Exception as e:
            result.error_count += 1
            result.item_statuses[item.source.name] = "error"
            result.errors.append(f"{item.source.name}: {e}")
            if progress_callback:
                progress_callback(idx, total_moves, item.source.name)

    return result

"""Цепочка быстрых skills до vision/LLM."""
from typing import Callable, Optional


def keep_case(command: str) -> bool:
    """Патч/скрипт/страница: регистр в тексте и URL важен."""
    low = (command or "").strip().lower()
    if not low:
        return False
    try:
        from skills.code import is_code_command
        from skills.fetch import is_fetch_command
        from skills.patch import is_patch_command

        return is_code_command(low) or is_patch_command(low) or is_fetch_command(low)
    except Exception:
        return False


def fold_command(command: str) -> str:
    raw = (command or "").strip()
    if keep_case(raw):
        return raw
    return raw.lower()


def run_skill_chain(command: str, _execute_simple: Callable) -> Optional[str]:
    from skills.calculator import try_calculator
    from skills.code import try_code_command
    from skills.downloads import try_downloads_command
    from skills.exam import try_exam
    from skills.fetch import try_fetch_command
    from skills.files import try_files_command
    from skills.homework import try_homework
    from skills.patch import try_patch_command
    from control.media import try_media_command
    from core.memory import parse_remember_command
    from skills.message import try_message
    from desktop.click_path import try_click_command
    from desktop.screen import try_confirm_send
    from skills.search import try_entry_command, try_platform_search
    from skills.terminal import try_terminal_command

    for handler in (
        try_confirm_send,
        try_message,
        try_homework,
        try_exam,
        try_code_command,
        try_patch_command,
        try_fetch_command,
        try_click_command,
        try_downloads_command,
        parse_remember_command,
        try_calculator,
        try_media_command,
        try_entry_command,
        try_platform_search,
        try_files_command,
        try_terminal_command,
    ):
        result = handler(command)
        if result is not None:
            return result
    return None

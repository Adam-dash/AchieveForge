import argparse
import ctypes
from contextlib import contextmanager
from datetime import date, datetime
import hashlib
import json
import logging
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import psutil
import pygame.mixer
from PIL import Image, ImageTk

if os.name == "nt":
    import winsound
else:
    winsound = None


POLL_INTERVAL_MS = 500
DAEMON_POLL_INTERVAL_SECONDS = 2
APP_TITLE = "AchieveForge"
TOAST_VISIBLE_MS = 5000
TOAST_ANIMATION_MS = 350
TOAST_WIDTH = 320
TOAST_HEIGHT = 76
TOAST_ICON_SIZE = 44
THEMES = {
    "Steam": {
        "background": "#171a21",
        "border": "#66c0f4",
        "accent": "#66c0f4",
        "title": "#ffffff",
        "description": "#c7d5e0",
        "header": "ACHIEVEMENT UNLOCKED",
        "header_color": "#66c0f4",
    },
    "PS5": {
        "background": "#121316",
        "border": "#ffffff",
        "accent": "#ffffff",
        "title": "#ffffff",
        "description": "#d3d4d8",
        "header": "🏆  TROPHY UNLOCKED",
        "header_color": "#d8c27a",
    },
    "Xbox": {
        "background": "#1f1f1f",
        "border": "#107c10",
        "accent": "#107c10",
        "title": "#ffffff",
        "description": "#d0d0d0",
        "header": "ACHIEVEMENT UNLOCKED",
        "header_color": "#ffffff",
    },
}


def get_application_data_directory():
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / APP_TITLE
        return Path.home() / "AppData" / "Local" / APP_TITLE
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_TITLE
    return Path.home() / ".local" / "share" / APP_TITLE


def library_config_path(game_directory, application_data_directory=None):
    application_data_directory = (
        Path(application_data_directory)
        if application_data_directory is not None
        else get_application_data_directory()
    )
    canonical_path = os.path.normcase(
        os.path.realpath(os.fspath(game_directory))
    )
    config_id = hashlib.sha256(canonical_path.encode("utf-8")).hexdigest()
    return application_data_directory / "library_configs" / (config_id + ".json")


def game_watcher_lock_path(game_directory, application_data_directory=None):
    config_path = library_config_path(
        game_directory, application_data_directory
    )
    return config_path.with_suffix(".watcher.lock")
LANGUAGES = ("en", "ar")
TOAST_HEADERS = {
    "en": {
        "Steam": "ACHIEVEMENT UNLOCKED",
        "PS5": "🏆 TROPHY UNLOCKED",
        "Xbox": "ACHIEVEMENT UNLOCKED",
    },
    "ar": {
        "Steam": "تم فتح إنجاز!",
        "PS5": "🏆 تم فتح الكأس!",
        "Xbox": "تم فتح إنجاز!",
    },
}
CONDITION_CATEGORIES = {
    "Playtime & Streaks": (
        "Playtime (Seconds)",
        "Total Playtime (Minutes)",
        "Sessions Played",
        "Consecutive Days Streak",
        "Different Days Played",
        "Return After Days",
    ),
    "Save System": (
        "Save File Modified",
        "Save File Created",
        "Save Files Count",
        "Save File Size (KB)",
        "Save Modified Count",
    ),
    "Screenshots": (
        "Screenshot Taken",
        "Screenshots Count",
        "Screenshot After Playtime",
    ),
    "Achievements (Meta)": (
        "Platinum (All Unlocked)",
        "Achievements Unlocked Count",
        "Session Achievements Count",
        "Category Master",
    ),
    "Game Events": (
        "Log / Text Match",
        "Night Owl (Hour Range)",
        "Log Keyword Count",
        "Numeric Value >=",
        "Window Title Match",
    ),
    "System & Input": (
        "Key Combo",
        "Key Press Count",
        "Active Focus Playtime",
        "Launch After Reboot",
        "Gamepad Connected",
    ),
}
CONDITION_TYPES = {
    condition_type
    for condition_types in CONDITION_CATEGORIES.values()
    for condition_type in condition_types
}
DEFAULT_STATS = {
    "total_playtime_seconds": 0,
    "sessions_played": 0,
    "days_played": [],
    "streak_days": 0,
    "last_played_date": "",
    "screenshots_taken": 0,
    "save_mod_counts": {},
    "last_boot_time": 0.0,
}
KEY_CODES = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "CTRL": 0x11,
    "SHIFT": 0x10,
    "ALT": 0x12,
    "PRINTSCREEN": 0x2C,
}
KEY_CODES.update({chr(code): code for code in range(ord("A"), ord("Z") + 1)})
KEY_CODES.update({str(code): ord(str(code)) for code in range(10)})
KEY_CODES.update({"F{}".format(number): 0x6F + number for number in range(1, 13)})


class _Rect(ctypes.Structure):
    _fields_ = (
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    )


@contextmanager
def _config_write_lock(config_path):
    lock_path = str(config_path) + ".write.lock"
    lock_file = None
    for attempt in range(400):
        lock_file = _acquire_daemon_lock(lock_path)
        if lock_file is not None:
            break
        if attempt == 399:
            raise TimeoutError(
                "Timed out waiting to write the game achievement config."
            )
        time.sleep(0.025)
    if lock_file is None:
        raise TimeoutError(
            "Timed out waiting to write the game achievement config."
        )
    try:
        yield
    finally:
        _release_daemon_lock(lock_file)


def _contains_arabic(text):
    return any("\u0600" <= character <= "\u06ff" for character in text)


def format_text(text):
    return "\u202b{}\u202c".format(text) if _contains_arabic(text) else text


def parse_key_combo(value):
    keys = [key.strip().upper() for key in value.split("+")]
    if not keys or any(not key for key in keys):
        raise ValueError("Key combos must contain valid key names separated by '+'.")
    try:
        return tuple(KEY_CODES[key] for key in keys)
    except KeyError as error:
        raise ValueError('Unsupported key name in combo: "{}".'.format(error.args[0])) from error


def parse_hour_range(value):
    start_text, separator, end_text = value.partition("-")
    if not separator or "-" in end_text:
        raise ValueError('Hour ranges must use "start-end" format.')
    try:
        start_hour = int(start_text)
        end_hour = int(end_text)
    except ValueError as error:
        raise ValueError("Hour ranges must contain numeric hours.") from error
    if not 0 <= start_hour <= 23 or not 0 <= end_hour <= 23:
        raise ValueError("Hour ranges must use hours from 0 to 23.")
    return start_hour, end_hour


def parse_log_match(value):
    relative_path, separator, keyword = value.partition("|")
    relative_path = relative_path.strip()
    keyword = keyword.strip()
    if not separator or not relative_path or not keyword:
        raise ValueError('Log matches must use "file_path|keyword" format.')
    return relative_path, keyword


def _parse_path_count(value, condition_name):
    relative_path, separator, count_text = value.rpartition("|")
    if not separator or not relative_path.strip():
        raise ValueError(
            '{} values must use "file_path|count" format.'.format(condition_name)
        )
    try:
        count = int(count_text.strip())
    except ValueError as error:
        raise ValueError('{} count must be an integer.'.format(condition_name)) from error
    if count < 0:
        raise ValueError('{} count must be non-negative.'.format(condition_name))
    return relative_path.strip(), count


def _parse_key_count(value):
    key_name, separator, count_text = value.partition("|")
    key_name = key_name.strip().upper()
    if not separator or key_name not in KEY_CODES:
        raise ValueError('Key press counts must use "KEY_NAME|count" format.')
    try:
        count = int(count_text.strip())
    except ValueError as error:
        raise ValueError("Key press count must be an integer.") from error
    if count < 0:
        raise ValueError("Key press count must be non-negative.")
    return key_name, count


def _is_within_path(parent, candidate):
    try:
        return os.path.commonpath((parent, candidate)) == parent
    except ValueError:
        return False


def _validate_stats(stats):
    defaults = dict(DEFAULT_STATS)
    defaults["days_played"] = []
    defaults["save_mod_counts"] = {}
    defaults["last_boot_time"] = float(psutil.boot_time())
    for key, value in defaults.items():
        stats.setdefault(key, value)

    total_playtime = stats["total_playtime_seconds"]
    try:
        total_playtime_is_finite = math.isfinite(float(total_playtime))
    except (OverflowError, TypeError, ValueError):
        total_playtime_is_finite = False
    if (
        isinstance(total_playtime, bool)
        or not isinstance(total_playtime, (int, float))
        or not total_playtime_is_finite
        or total_playtime < 0
    ):
        raise ValueError('"stats.total_playtime_seconds" must be a non-negative number.')

    integer_stats = ("sessions_played", "streak_days", "screenshots_taken")
    for key in integer_stats:
        if type(stats[key]) is not int or stats[key] < 0:
            raise ValueError('"stats.{}" must be a non-negative integer.'.format(key))

    days_played = stats["days_played"]
    if not isinstance(days_played, list):
        raise ValueError('"stats.days_played" must be a JSON array.')
    for played_date in days_played:
        if not isinstance(played_date, str):
            raise ValueError('"stats.days_played" entries must be YYYY-MM-DD strings.')
        try:
            if date.fromisoformat(played_date).isoformat() != played_date:
                raise ValueError
        except ValueError as error:
            raise ValueError('"stats.days_played" entries must be YYYY-MM-DD strings.') from error
    stats["days_played"] = list(dict.fromkeys(days_played))

    last_played_date = stats["last_played_date"]
    if not isinstance(last_played_date, str):
        raise ValueError('"stats.last_played_date" must be a YYYY-MM-DD string.')
    if last_played_date:
        try:
            if date.fromisoformat(last_played_date).isoformat() != last_played_date:
                raise ValueError
        except ValueError as error:
            raise ValueError('"stats.last_played_date" must be a YYYY-MM-DD string.') from error

    save_mod_counts = stats["save_mod_counts"]
    if not isinstance(save_mod_counts, dict) or any(
        not isinstance(path, str) or type(count) is not int or count < 0
        for path, count in save_mod_counts.items()
    ):
        raise ValueError('"stats.save_mod_counts" must map paths to non-negative integers.')

    last_boot_time = stats["last_boot_time"]
    try:
        boot_time_is_finite = math.isfinite(float(last_boot_time))
    except (OverflowError, TypeError, ValueError):
        boot_time_is_finite = False
    if (
        isinstance(last_boot_time, bool)
        or not isinstance(last_boot_time, (int, float))
        or not boot_time_is_finite
        or last_boot_time < 0
    ):
        raise ValueError('"stats.last_boot_time" must be a non-negative number.')
    stats["last_boot_time"] = float(last_boot_time)
    return stats


def _validate_condition_value(condition_type, condition_value, game_directory):
    integer_conditions = {
        "Playtime (Seconds)",
        "Sessions Played",
        "Consecutive Days Streak",
        "Different Days Played",
        "Return After Days",
        "Screenshots Count",
        "Screenshot After Playtime",
        "Achievements Unlocked Count",
        "Session Achievements Count",
        "Active Focus Playtime",
    }
    if condition_type in integer_conditions:
        try:
            threshold = int(condition_value)
        except ValueError as error:
            raise ValueError(
                'Condition values must be integers: "{}".'.format(condition_type)
            ) from error
        if threshold < 0:
            raise ValueError(
                'Condition values must be non-negative: "{}".'.format(condition_type)
            )
    elif condition_type == "Total Playtime (Minutes)":
        try:
            threshold = float(condition_value)
        except ValueError as error:
            raise ValueError("Total playtime values must be numeric.") from error
        if not math.isfinite(threshold) or threshold < 0:
            raise ValueError("Total playtime values must be finite and non-negative.")
    elif condition_type == "Key Combo":
        parse_key_combo(condition_value)
    elif condition_type == "Save File Modified":
        if resolve_save_path(game_directory, condition_value) is None:
            raise ValueError("Save file conditions require a path inside the game folder.")
    elif condition_type == "Save File Created":
        if resolve_save_path(game_directory, condition_value) is None:
            raise ValueError("Save file conditions require a path inside the game folder.")
    elif condition_type in ("Save Files Count", "Save Modified Count"):
        relative_path, _count = _parse_path_count(condition_value, condition_type)
        if resolve_save_path(game_directory, relative_path) is None:
            raise ValueError("Save conditions require a path inside the game folder.")
    elif condition_type == "Save File Size (KB)":
        relative_path, separator, size_text = condition_value.rpartition("|")
        try:
            minimum_size = float(size_text.strip())
        except ValueError as error:
            raise ValueError('Save file size must use "file_path|min_kb" format.') from error
        if (
            not separator
            or resolve_save_path(game_directory, relative_path.strip()) is None
            or not math.isfinite(minimum_size)
            or minimum_size < 0
        ):
            raise ValueError("Save file size requires a valid path and non-negative size.")
    elif condition_type == "Log / Text Match":
        relative_path, _keyword = parse_log_match(condition_value)
        if resolve_save_path(game_directory, relative_path) is None:
            raise ValueError("Log file conditions require a path inside the game folder.")
    elif condition_type == "Log Keyword Count":
        relative_path, separator, keyword_count = condition_value.partition("|")
        if not separator or not keyword_count.strip():
            raise ValueError('Log keyword counts must use "file_path|keyword|count".')
        relative_path, keyword = parse_log_match(
            "{}|{}".format(relative_path, keyword_count.rpartition("|")[0])
        )
        try:
            count = int(keyword_count.rpartition("|")[2].strip())
        except ValueError as error:
            raise ValueError("Log keyword count must be an integer.") from error
        if count < 0 or resolve_save_path(game_directory, relative_path) is None:
            raise ValueError("Log keyword count requires a valid path and non-negative count.")
        if not keyword:
            raise ValueError("Log keyword count requires a keyword.")
    elif condition_type == "Numeric Value >=":
        target_parts = condition_value.rpartition("|")
        source_parts = target_parts[0].partition("|")
        if (
            not target_parts[1]
            or not source_parts[1]
            or not source_parts[0].strip()
            or not source_parts[2].strip()
        ):
            raise ValueError(
                'Numeric conditions must use "file_path|regex_or_key|target_num".'
            )
        try:
            target = float(target_parts[2].strip())
            re.compile(source_parts[2])
        except (ValueError, re.error) as error:
            raise ValueError("Numeric conditions require a valid regex and target number.") from error
        if (
            not math.isfinite(target)
            or resolve_save_path(game_directory, source_parts[0].strip()) is None
        ):
            raise ValueError("Numeric conditions require a valid path and finite target.")
    elif condition_type == "Night Owl (Hour Range)":
        parse_hour_range(condition_value)
    elif condition_type == "Key Press Count":
        _parse_key_count(condition_value)
    elif condition_type in ("Category Master", "Window Title Match"):
        if not condition_value.strip():
            raise ValueError('{} requires a non-empty value.'.format(condition_type))


def is_virtual_key_pressed(virtual_key):
    if os.name != "nt":
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(virtual_key) & 0x8000)


def set_process_dpi_awareness():
    if os.name != "nt":
        return
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(1) == 0:
            return
    except (AttributeError, OSError):
        pass

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def _get_primary_work_area(root):
    if os.name == "nt":
        rect = _Rect()
        if not ctypes.windll.user32.SystemParametersInfoW(
            48,
            0,
            ctypes.byref(rect),
            0,
        ):
            raise ctypes.WinError()
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def load_config(config_path, require_enabled=True, game_directory=None):
    if not os.path.isfile(config_path):
        return None

    asset_directory = game_directory or os.path.dirname(config_path)
    with open(config_path, "r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("achievements.json must contain a JSON object.")
    if require_enabled and data.get("enabled") is not True:
        return None

    theme = data.get("theme", "Steam")
    if not isinstance(theme, str) or theme not in THEMES:
        raise ValueError('The "theme" field must be "Steam", "PS5", or "Xbox".')
    language = data.get("language", "en")
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError('The "language" field must be "en" or "ar".')
    data["language"] = language

    sound_path = data.get("sound_path")
    if sound_path is not None:
        if not isinstance(sound_path, str) or resolve_save_path(
            asset_directory, sound_path
        ) is None:
            raise ValueError('The "sound_path" field must be a relative path inside the game folder.')

    stats = data.get("stats", {})
    if not isinstance(stats, dict):
        raise ValueError('The "stats" field must be a JSON object.')
    data["stats"] = _validate_stats(stats)

    achievements = data.get("achievements", [])
    if not isinstance(achievements, list):
        raise ValueError('The "achievements" field must be a JSON array.')
    for achievement in achievements:
        if not isinstance(achievement, dict):
            raise ValueError("Each achievement must be a JSON object.")
        for key in ("id", "title", "description", "condition_type", "condition_value"):
            if not isinstance(achievement.get(key), str):
                raise ValueError('Each achievement must have a string "{}" field.'.format(key))
        if not isinstance(achievement.get("unlocked", False), bool):
            raise ValueError('The "unlocked" field must be true or false.')
        icon_path = achievement.get("icon_path")
        if icon_path is not None and (
            not isinstance(icon_path, str)
            or resolve_save_path(asset_directory, icon_path) is None
        ):
            raise ValueError(
                'The "icon_path" field must be a relative path inside the game folder.'
            )
        condition_type = achievement["condition_type"]
        condition_value = achievement["condition_value"]
        if condition_type not in CONDITION_TYPES:
            raise ValueError('Unsupported condition type: "{}".'.format(condition_type))
        _validate_condition_value(
            condition_type, condition_value, asset_directory
        )
        compound_op = achievement.get("compound_op", "NONE")
        if compound_op not in ("NONE", "AND", "OR"):
            raise ValueError('The "compound_op" field must be "NONE", "AND", or "OR".')
        if compound_op != "NONE":
            second_condition_type = achievement.get("second_condition_type")
            second_condition_value = achievement.get("second_condition_value")
            if (
                not isinstance(second_condition_type, str)
                or second_condition_type not in CONDITION_TYPES
                or not isinstance(second_condition_value, str)
            ):
                raise ValueError(
                    "Compound conditions require a valid second condition type and value."
                )
            _validate_condition_value(
                second_condition_type,
                second_condition_value,
                asset_directory,
            )

    return data


def play_notification_sound(sound_path=None):
    if sound_path and os.path.isfile(sound_path):
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(sound_path)
            pygame.mixer.music.play()
            return
        except (OSError, pygame.error):
            pass

    if winsound is not None:
        winsound.MessageBeep(winsound.MB_ICONASTERISK)


def is_game_executable(executable, game_directory):
    if not executable or not executable.lower().endswith(".exe"):
        return False
    try:
        executable_path = os.path.normcase(os.path.abspath(executable))
        game_path = os.path.normcase(os.path.abspath(game_directory))
        return os.path.commonpath((game_path, executable_path)) == game_path
    except ValueError:
        return False


def find_game_processes(game_directory):
    matching = []
    for process in psutil.process_iter(["exe"]):
        try:
            executable = process.info.get("exe")
        except (psutil.Error, OSError):
            continue
        if is_game_executable(executable, game_directory):
            matching.append(process)
    return matching


def get_game_start_time(processes):
    start_times = []
    for process in processes:
        try:
            start_times.append(process.create_time())
        except (psutil.Error, OSError):
            continue
    return min(start_times) if start_times else time.time()


def resolve_save_path(game_directory, relative_path):
    if not relative_path or os.path.isabs(relative_path):
        return None
    game_path = os.path.normcase(os.path.realpath(game_directory))
    save_path = os.path.normcase(os.path.realpath(os.path.join(game_path, relative_path)))
    try:
        if os.path.commonpath((game_path, save_path)) != game_path:
            return None
    except ValueError:
        return None
    return save_path


def write_config(config_path, data):
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=os.path.dirname(config_path),
            prefix=".achievements-",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = file.name
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        os.replace(temporary_path, config_path)
    except OSError:
        if temporary_path is not None and os.path.exists(temporary_path):
            os.unlink(temporary_path)
        raise


def _condition_playtime(condition_value, context):
    return context["session_seconds"] >= int(condition_value)


def _condition_total_playtime(condition_value, context):
    return context["stats"]["total_playtime_seconds"] / 60 >= float(condition_value)


def _condition_sessions(condition_value, context):
    return context["stats"]["sessions_played"] >= int(condition_value)


def _condition_key_combo(condition_value, _context):
    return all(is_virtual_key_pressed(key) for key in parse_key_combo(condition_value))


def _condition_save_modified(condition_value, context):
    path = resolve_save_path(context["game_directory"], condition_value)
    return bool(path and os.path.isfile(path) and os.path.getmtime(path) > context["game_start_time"])


def _condition_log_match(condition_value, context):
    relative_path, keyword = parse_log_match(condition_value)
    path = resolve_save_path(context["game_directory"], relative_path)
    if not path or not os.path.isfile(path):
        return False
    with open(path, "r", encoding="utf-8", errors="ignore") as file:
        return keyword in file.read()


def _condition_night_owl(condition_value, _context):
    start_hour, end_hour = parse_hour_range(condition_value)
    current_hour = datetime.now().hour
    if start_hour <= end_hour:
        return start_hour <= current_hour <= end_hour
    return current_hour >= start_hour or current_hour <= end_hour


def _condition_screenshot(_condition_value, context):
    return context["screenshot_pressed"]


def _condition_platinum(_condition_value, context):
    achievement = context["achievement"]
    return all(
        other.get("unlocked", False)
        for other in context["achievements"]
        if other is not achievement
    )


def _condition_consecutive_days(condition_value, context):
    return context["stats"]["streak_days"] >= int(condition_value)


def _condition_different_days(condition_value, context):
    return len(context["stats"]["days_played"]) >= int(condition_value)


def _condition_return_after_days(condition_value, context):
    previous_date = context["previous_played_date"]
    if not previous_date:
        return False
    gap = (date.today() - date.fromisoformat(previous_date)).days
    return gap >= int(condition_value)


def _condition_save_created(condition_value, context):
    path = resolve_save_path(context["game_directory"], condition_value)
    if not path:
        return False
    baseline = context["save_files_at_launch"]
    return any(
        current_path not in baseline
        and (current_path == path or _is_within_path(path, current_path))
        for current_path in context["current_save_files"]
    )


def _condition_save_files_count(condition_value, context):
    relative_path, minimum_count = _parse_path_count(condition_value, "Save Files Count")
    folder_path = resolve_save_path(context["game_directory"], relative_path)
    if not folder_path or not os.path.isdir(folder_path):
        return False
    return sum(len(files) for _root, _directories, files in os.walk(folder_path)) >= minimum_count


def _condition_save_file_size(condition_value, context):
    relative_path, _separator, size_text = condition_value.rpartition("|")
    path = resolve_save_path(context["game_directory"], relative_path.strip())
    return bool(
        path
        and os.path.isfile(path)
        and os.path.getsize(path) / 1024 >= float(size_text.strip())
    )


def _condition_save_modified_count(condition_value, context):
    relative_path, count = _parse_path_count(condition_value, "Save Modified Count")
    return context["stats"]["save_mod_counts"].get(relative_path, 0) >= count


def _condition_screenshots_count(condition_value, context):
    return context["stats"]["screenshots_taken"] >= int(condition_value)


def _condition_screenshot_after_playtime(condition_value, context):
    return (
        context["screenshot_pressed"]
        and context["session_seconds"] >= int(condition_value) * 60
    )


def _condition_achievements_count(condition_value, context):
    unlocked = sum(bool(item.get("unlocked", False)) for item in context["achievements"])
    return unlocked >= int(condition_value)


def _condition_session_achievements_count(condition_value, context):
    return context["session_unlocked_count"] >= int(condition_value)


def _condition_category_master(condition_value, context):
    achievement = context["achievement"]
    category = condition_value
    return all(
        other.get("unlocked", False)
        for other in context["achievements"]
        if other is not achievement and other.get("category") == category
    )


def _condition_log_keyword_count(condition_value, context):
    relative_path, separator, keyword_count = condition_value.partition("|")
    keyword, _separator, count_text = keyword_count.rpartition("|")
    path = resolve_save_path(context["game_directory"], relative_path.strip())
    if not separator or not path or not os.path.isfile(path):
        return False
    with open(path, "r", encoding="utf-8", errors="ignore") as file:
        return file.read().count(keyword) >= int(count_text.strip())


def _condition_numeric_value(condition_value, context):
    path_text, _separator, expression_and_target = condition_value.partition("|")
    expression, _separator, target_text = expression_and_target.rpartition("|")
    path = resolve_save_path(context["game_directory"], path_text.strip())
    if not path or not os.path.isfile(path):
        return False
    with open(path, "r", encoding="utf-8", errors="ignore") as file:
        contents = file.read()
    match = re.search(expression, contents)
    if not match:
        return False
    number_match = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)", contents[match.end():])
    return bool(number_match and float(number_match.group()) >= float(target_text.strip()))


def _condition_window_title(condition_value, _context):
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    window = user32.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(window, title, len(title))
    return condition_value.lower() in title.value.lower()


def _condition_key_press_count(condition_value, context):
    key_name, count = _parse_key_count(condition_value)
    return context["key_press_counts"].get(key_name, 0) >= count


def _condition_active_focus_playtime(condition_value, context):
    return context["active_focus_seconds"] >= int(condition_value) * 60


def _condition_launch_after_reboot(_condition_value, context):
    return context["launched_after_reboot"]


def _condition_gamepad_connected(_condition_value, _context):
    if os.name != "nt":
        return False
    try:
        xinput = ctypes.windll.xinput1_4
    except (AttributeError, OSError):
        try:
            xinput = ctypes.windll.xinput9_1_0
        except (AttributeError, OSError):
            return False

    class Gamepad(ctypes.Structure):
        _fields_ = (
            ("buttons", ctypes.c_ushort),
            ("left_trigger", ctypes.c_ubyte),
            ("right_trigger", ctypes.c_ubyte),
            ("thumb_lx", ctypes.c_short),
            ("thumb_ly", ctypes.c_short),
            ("thumb_rx", ctypes.c_short),
            ("thumb_ry", ctypes.c_short),
        )

    class State(ctypes.Structure):
        _fields_ = (("packet_number", ctypes.c_ulong), ("gamepad", Gamepad))

    try:
        return xinput.XInputGetState(0, ctypes.byref(State())) == 0
    except (AttributeError, OSError):
        return False


CONDITION_EVALUATORS = {
    "Playtime (Seconds)": _condition_playtime,
    "Total Playtime (Minutes)": _condition_total_playtime,
    "Sessions Played": _condition_sessions,
    "Key Combo": _condition_key_combo,
    "Save File Modified": _condition_save_modified,
    "Log / Text Match": _condition_log_match,
    "Night Owl (Hour Range)": _condition_night_owl,
    "Screenshot Taken": _condition_screenshot,
    "Platinum (All Unlocked)": _condition_platinum,
    "Consecutive Days Streak": _condition_consecutive_days,
    "Different Days Played": _condition_different_days,
    "Return After Days": _condition_return_after_days,
    "Save File Created": _condition_save_created,
    "Save Files Count": _condition_save_files_count,
    "Save File Size (KB)": _condition_save_file_size,
    "Save Modified Count": _condition_save_modified_count,
    "Screenshots Count": _condition_screenshots_count,
    "Screenshot After Playtime": _condition_screenshot_after_playtime,
    "Achievements Unlocked Count": _condition_achievements_count,
    "Session Achievements Count": _condition_session_achievements_count,
    "Category Master": _condition_category_master,
    "Log Keyword Count": _condition_log_keyword_count,
    "Numeric Value >=": _condition_numeric_value,
    "Window Title Match": _condition_window_title,
    "Key Press Count": _condition_key_press_count,
    "Active Focus Playtime": _condition_active_focus_playtime,
    "Launch After Reboot": _condition_launch_after_reboot,
    "Gamepad Connected": _condition_gamepad_connected,
}


def evaluate_condition(cond_type, cond_value, context):
    evaluator = CONDITION_EVALUATORS.get(cond_type)
    if evaluator is None:
        raise ValueError('Unsupported condition type: "{}".'.format(cond_type))
    return bool(evaluator(cond_value, context))


class Toast:
    def __init__(self, root, achievement, offset, theme, icon_path, on_close, language="en"):
        self.style = THEMES[theme]
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=self.style["background"])
        self.on_close = on_close
        self.closed = False

        outer = tk.Frame(self.window, bg=self.style["border"])
        outer.pack(fill="both", expand=True)
        body = tk.Frame(outer, bg=self.style["background"])
        body.pack(fill="both", expand=True, padx=1, pady=1)
        if theme == "PS5":
            tk.Frame(body, bg=self.style["accent"], width=5).pack(side="left", fill="y")

        content = tk.Frame(body, bg=self.style["background"])
        content.pack(side="left", fill="both", expand=True)
        header = tk.Frame(content, bg=self.style["background"])
        header.pack(fill="x", padx=8, pady=(5, 2))
        header_text = format_text(TOAST_HEADERS[language][theme])
        if theme == "Xbox":
            pill = tk.Canvas(
                header,
                width=150,
                height=18,
                bg=self.style["background"],
                highlightthickness=0,
            )
            pill.pack(side="left")
            pill.create_oval(0, 0, 18, 18, fill=self.style["accent"], outline="")
            pill.create_oval(132, 0, 150, 18, fill=self.style["accent"], outline="")
            pill.create_rectangle(9, 0, 141, 18, fill=self.style["accent"], outline="")
            pill.create_text(
                75,
                9,
                text=header_text,
                fill="#ffffff",
                font=("Segoe UI", 7, "bold"),
            )
        else:
            tk.Label(
                header,
                text=header_text,
                bg=self.style["background"],
                fg=self.style["header_color"],
                font=("Segoe UI", 8, "bold"),
                anchor="e" if language == "ar" else "w",
                justify="right" if language == "ar" else "left",
            ).pack(side="left")

        details = tk.Frame(content, bg=self.style["background"])
        details.pack(fill="both", expand=True, padx=8, pady=(0, 5))
        has_icon = bool(icon_path and os.path.isfile(icon_path))
        if has_icon:
            with Image.open(icon_path) as image:
                image = image.convert("RGBA")
                image.thumbnail((TOAST_ICON_SIZE, TOAST_ICON_SIZE), Image.LANCZOS)
                self.icon_image = ImageTk.PhotoImage(image, master=self.window)
            icon_holder = tk.Frame(
                details,
                width=TOAST_ICON_SIZE,
                height=TOAST_ICON_SIZE,
                bg=self.style["background"],
            )
            icon_holder.pack(side="left", padx=(0, 8), anchor="n")
            icon_holder.pack_propagate(False)
            tk.Label(
                icon_holder,
                image=self.icon_image,
                bg=self.style["background"],
            ).pack(expand=True)

        text = tk.Frame(details, bg=self.style["background"])
        text.pack(side="left", fill="both", expand=True)
        wraplength = TOAST_WIDTH - (80 if has_icon else 32)
        title_is_rtl = _contains_arabic(achievement["title"])
        description_is_rtl = _contains_arabic(achievement["description"])
        tk.Label(
            text,
            text=format_text(achievement["title"]),
            bg=self.style["background"],
            fg=self.style["title"],
            font=("Segoe UI", 9, "bold"),
            anchor="e" if title_is_rtl else "w",
            wraplength=wraplength,
            justify="right" if title_is_rtl else "left",
        ).pack(fill="x", pady=(0, 2))
        tk.Label(
            text,
            text=format_text(achievement["description"]),
            bg=self.style["background"],
            fg=self.style["description"],
            font=("Segoe UI", 8),
            anchor="e" if description_is_rtl else "w",
            wraplength=wraplength,
            justify="right" if description_is_rtl else "left",
        ).pack(fill="x")

        self.width = TOAST_WIDTH
        self.height = TOAST_HEIGHT
        _work_left, _work_top, self.screen_right, work_bottom = _get_primary_work_area(root)
        self.target_x = self.screen_right - self.width - 12
        self.y = work_bottom - self.height - 12 - offset
        self.window.geometry(
            "{}x{}+{}+{}".format(self.width, self.height, self.screen_right, self.y)
        )
        self.animation_started = time.monotonic()
        self.window.after(0, self._slide_in)

    def _slide_in(self):
        progress = min(
            1.0,
            (time.monotonic() - self.animation_started) * 1000 / TOAST_ANIMATION_MS,
        )
        eased = 1 - (1 - progress) ** 3
        x = round(self.screen_right + (self.target_x - self.screen_right) * eased)
        self.window.geometry("{}x{}+{}+{}".format(self.width, self.height, x, self.y))
        if progress < 1:
            self.window.after(16, self._slide_in)
        else:
            self.window.after(TOAST_VISIBLE_MS, self._start_slide_out)

    def _start_slide_out(self):
        self.animation_started = time.monotonic()
        self.window.after(0, self._slide_out)

    def _slide_out(self):
        progress = min(
            1.0,
            (time.monotonic() - self.animation_started) * 1000 / TOAST_ANIMATION_MS,
        )
        x = round(self.target_x + (self.screen_right - self.target_x) * progress ** 3)
        self.window.geometry("{}x{}+{}+{}".format(self.width, self.height, x, self.y))
        if progress < 1:
            self.window.after(16, self._slide_out)
        else:
            self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.window.destroy()
        self.on_close(self)


class AchievementWatcher:
    def __init__(self, root, game_directory, config, config_path=None):
        self.root = root
        self.game_directory = os.path.abspath(game_directory)
        self.config_path = config_path or os.path.join(
            self.game_directory, "achievements.json"
        )
        self.achievements = config["achievements"]
        self.stats = _validate_stats(config.setdefault("stats", {}))
        self.theme = config.get("theme", "Steam")
        self.language = config.get("language", "en")
        self.sound_path = (
            resolve_save_path(self.game_directory, config["sound_path"])
            if config.get("sound_path")
            else None
        )
        self.game_started = False
        self.game_start_time = None
        self.last_active_time = None
        self.session_seconds = 0.0
        self.active_focus_seconds = 0.0
        self.session_unlocked_count = 0
        self.launched_after_reboot = False
        self.previous_played_date = ""
        self.save_files_at_launch = set()
        self.current_save_files = set()
        self.observed_save_mtimes = {}
        self.game_pids = set()
        self.key_press_counts = {}
        self.previous_key_states = {}
        self.screenshot_pressed = False
        self.toasts = []

    def start(self):
        self.poll()
        self.root.mainloop()

    def poll(self):
        processes = find_game_processes(self.game_directory)
        if not processes:
            if self.game_started:
                if not self.toasts:
                    self.root.destroy()
                    return
            self.root.after(POLL_INTERVAL_MS, self.poll)
            return

        now = time.monotonic()
        starting_session = not self.game_started
        if starting_session:
            self.game_started = True
            self.game_start_time = get_game_start_time(processes)
            self.session_seconds = max(0.0, time.time() - self.game_start_time)
            elapsed = 0.0
        elif self.last_active_time is not None:
            elapsed = max(0.0, now - self.last_active_time)
            self.session_seconds += elapsed
            self.stats["total_playtime_seconds"] += elapsed
        else:
            elapsed = 0.0
        self.last_active_time = now

        try:
            if starting_session:
                self._start_session(processes)
            game_focused = self._is_game_focused()
            self.active_focus_seconds += elapsed if game_focused else 0.0
            self._sample_inputs(game_focused)
            self._scan_save_files()
            if not self._persist_stats():
                self.root.destroy()
                return
            self._check_achievements()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            messagebox.showerror("Achievement Watcher Error", str(error), parent=self.root)
            self.root.destroy()
            return
        self.root.after(POLL_INTERVAL_MS, self.poll)

    def _start_session(self, processes):
        self.game_pids = set()
        for process in processes:
            try:
                self.game_pids.add(process.pid)
            except (AttributeError, psutil.Error, OSError):
                continue

        today = date.today()
        today_text = today.isoformat()
        self.previous_played_date = self.stats["last_played_date"]
        if self.previous_played_date:
            previous_date = date.fromisoformat(self.previous_played_date)
            day_gap = (today - previous_date).days
            if day_gap == 1:
                self.stats["streak_days"] += 1
            elif day_gap > 1 or day_gap < 0:
                self.stats["streak_days"] = 1
            elif self.stats["streak_days"] == 0:
                self.stats["streak_days"] = 1
        else:
            self.stats["streak_days"] = 1

        if today_text not in self.stats["days_played"]:
            self.stats["days_played"].append(today_text)
        self.stats["last_played_date"] = today_text
        self.stats["sessions_played"] += 1
        self.stats["total_playtime_seconds"] += self.session_seconds

        previous_boot_time = self.stats["last_boot_time"]
        current_boot_time = float(psutil.boot_time())
        self.launched_after_reboot = (
            previous_boot_time > 0 and previous_boot_time != current_boot_time
        )
        self.stats["last_boot_time"] = current_boot_time

        self.save_files_at_launch = self._list_game_files()
        self.current_save_files = set(self.save_files_at_launch)
        self.observed_save_mtimes = {
            path: os.path.getmtime(path) for path in self.save_files_at_launch
        }
        self.key_press_counts = {}
        self.session_unlocked_count = 0

    def _list_game_files(self):
        paths = set()
        targets = set()
        for achievement in self.achievements:
            condition_type = achievement.get("condition_type")
            value = achievement.get("condition_value", "")
            if condition_type == "Save File Created":
                target = resolve_save_path(self.game_directory, value)
                if target:
                    targets.add(target)
            elif condition_type == "Save Modified Count":
                relative_path, _count = _parse_path_count(value, condition_type)
                target = resolve_save_path(self.game_directory, relative_path)
                if target:
                    targets.add(target)

        def raise_walk_error(error):
            raise error

        for target in targets:
            if os.path.isdir(target):
                for folder, _directories, files in os.walk(target, onerror=raise_walk_error):
                    for name in files:
                        paths.add(
                            os.path.normcase(os.path.realpath(os.path.join(folder, name)))
                        )
            elif os.path.isfile(target):
                paths.add(os.path.normcase(os.path.realpath(target)))
        return paths

    def _is_game_focused(self):
        if os.name != "nt" or not self.game_pids:
            return False
        user32 = ctypes.windll.user32
        window = user32.GetForegroundWindow()
        if not window:
            return False
        process_id = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
        return process_id.value in self.game_pids

    def _sample_inputs(self, game_focused):
        key_names = {
            _parse_key_count(achievement["condition_value"])[0]
            for achievement in self.achievements
            if achievement.get("condition_type") == "Key Press Count"
            and not achievement.get("unlocked", False)
        }
        virtual_keys = {name: KEY_CODES[name] for name in key_names}
        virtual_keys.update({"F12": 0x7B, "PRINTSCREEN": 0x2C})
        pressed_by_name = {
            name: is_virtual_key_pressed(virtual_key)
            for name, virtual_key in virtual_keys.items()
        }
        screenshot_down = pressed_by_name["F12"] or pressed_by_name["PRINTSCREEN"]
        self.screenshot_pressed = screenshot_down and not (
            self.previous_key_states.get("F12", False)
            or self.previous_key_states.get("PRINTSCREEN", False)
        )
        if self.screenshot_pressed:
            self.stats["screenshots_taken"] += 1

        if game_focused:
            for name in key_names:
                if pressed_by_name[name] and not self.previous_key_states.get(name, False):
                    self.key_press_counts[name] = self.key_press_counts.get(name, 0) + 1

        self.previous_key_states = pressed_by_name

    def _scan_save_files(self):
        self.current_save_files = self._list_game_files()
        for achievement in self.achievements:
            if achievement.get("condition_type") != "Save Modified Count":
                continue
            relative_path, _count = _parse_path_count(
                achievement["condition_value"], "Save Modified Count"
            )
            path = resolve_save_path(self.game_directory, relative_path)
            if not path or not os.path.isfile(path):
                continue
            current_mtime = os.path.getmtime(path)
            previous_mtime = self.observed_save_mtimes.get(path)
            if previous_mtime is not None and current_mtime != previous_mtime:
                counts = self.stats["save_mod_counts"]
                counts[relative_path] = counts.get(relative_path, 0) + 1
            self.observed_save_mtimes[path] = current_mtime

    def _persist_stats(self):
        with _config_write_lock(self.config_path):
            return self._persist_stats_locked()

    def _persist_stats_locked(self):
        config = load_config(
            self.config_path, game_directory=self.game_directory
        )
        if config is None:
            return False
        stored_stats = config["stats"]
        for key in ("total_playtime_seconds", "sessions_played", "streak_days", "screenshots_taken"):
            self.stats[key] = max(self.stats[key], stored_stats[key])
        self.stats["days_played"] = sorted(
            set(self.stats["days_played"]) | set(stored_stats["days_played"])
        )
        self.stats["save_mod_counts"] = {
            path: max(
                self.stats["save_mod_counts"].get(path, 0),
                stored_stats["save_mod_counts"].get(path, 0),
            )
            for path in (
                set(self.stats["save_mod_counts"]) | set(stored_stats["save_mod_counts"])
            )
        }
        if stored_stats["last_played_date"] > self.stats["last_played_date"]:
            self.stats["last_played_date"] = stored_stats["last_played_date"]
        config["stats"] = dict(self.stats)
        self._write_config(config)
        return True

    def _check_achievements(self):
        context = {
            "game_directory": self.game_directory,
            "stats": self.stats,
            "session_seconds": self.session_seconds,
            "active_focus_seconds": self.active_focus_seconds,
            "session_unlocked_count": self.session_unlocked_count,
            "screenshot_pressed": self.screenshot_pressed,
            "key_press_counts": self.key_press_counts,
            "game_start_time": self.game_start_time,
            "save_files_at_launch": self.save_files_at_launch,
            "current_save_files": self.current_save_files,
            "launched_after_reboot": self.launched_after_reboot,
            "previous_played_date": self.previous_played_date,
            "achievements": self.achievements,
        }
        for achievement in self.achievements:
            if achievement.get("unlocked", False):
                continue
            condition_type = achievement["condition_type"]
            condition_value = achievement["condition_value"]
            context["achievement"] = achievement
            unlocked = evaluate_condition(condition_type, condition_value, context)
            compound_op = achievement.get("compound_op", "NONE")
            if compound_op != "NONE":
                second_condition = evaluate_condition(
                    achievement["second_condition_type"],
                    achievement["second_condition_value"],
                    context,
                )
                unlocked = (
                    unlocked and second_condition
                    if compound_op == "AND"
                    else unlocked or second_condition
                )

            if unlocked and self._mark_unlocked(achievement):
                achievement["unlocked"] = True
                self.session_unlocked_count += 1
                play_notification_sound(self.sound_path)
                self._show_toast(achievement)

    def _mark_unlocked(self, achievement):
        with _config_write_lock(self.config_path):
            return self._mark_unlocked_locked(achievement)

    def _mark_unlocked_locked(self, achievement):
        game_directory = self.__dict__.get("game_directory")
        if game_directory is None:
            config = load_config(self.config_path)
        else:
            config = load_config(
                self.config_path, game_directory=game_directory
            )
        if config is None:
            return False
        for stored_achievement in config["achievements"]:
            if stored_achievement.get("id") != achievement["id"]:
                continue
            if stored_achievement.get("unlocked", False):
                return False
            stored_achievement["unlocked"] = True
            self._write_config(config)
            return True
        return False

    def _write_config(self, config):
        write_config(self.config_path, config)
        game_directory = self.__dict__.get("game_directory")
        if game_directory is None:
            return
        game_config_path = os.path.join(
            game_directory, "achievements.json"
        )
        if os.path.normcase(os.path.abspath(game_config_path)) == os.path.normcase(
            os.path.abspath(self.config_path)
        ):
            return
        try:
            write_config(game_config_path, config)
        except OSError as error:
            logging.getLogger(__name__).warning(
                "Could not sync achievement config to %s: %s",
                game_config_path,
                error,
            )

    def _show_toast(self, achievement):
        offset = len(self.toasts) * (TOAST_HEIGHT + 12)
        icon_path = (
            resolve_save_path(self.game_directory, achievement["icon_path"])
            if achievement.get("icon_path")
            else None
        )
        toast = Toast(
            self.root,
            achievement,
            offset,
            self.theme,
            icon_path,
            self._remove_toast,
            self.language,
        )
        self.toasts.append(toast)

    def _remove_toast(self, toast):
        if toast in self.toasts:
            self.toasts.remove(toast)


def _acquire_daemon_lock(lock_path):
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    lock_file = open(lock_path, "a+b")
    lock_file.seek(0, os.SEEK_END)
    if lock_file.tell() == 0:
        lock_file.write(b"\0")
        lock_file.flush()
    lock_file.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        return None
    return lock_file


def _release_daemon_lock(lock_file):
    if lock_file is None:
        return
    try:
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


class GameLibraryDaemon:
    def __init__(
        self,
        application_data_directory=None,
        process_factory=subprocess.Popen,
        poll_interval=DAEMON_POLL_INTERVAL_SECONDS,
    ):
        self.application_data_directory = Path(
            application_data_directory or get_application_data_directory()
        )
        self.library_path = self.application_data_directory / "games_library.json"
        self.stop_path = self.application_data_directory / "background_daemon.stop"
        self.lock_path = self.application_data_directory / "background_daemon.lock"
        self.process_factory = process_factory
        self.poll_interval = poll_interval
        self.watcher_processes = {}
        self.watcher_locks = {}
        self.logger = logging.getLogger(__name__)

    def _load_or_create_config(self, game_directory):
        config_path = library_config_path(
            game_directory, self.application_data_directory
        )
        with _config_write_lock(config_path):
            return self._load_or_create_config_locked(
                game_directory, config_path
            )

    def _load_or_create_config_locked(self, game_directory, config_path):
        if os.path.isfile(config_path):
            try:
                return load_config(
                    config_path,
                    require_enabled=False,
                    game_directory=game_directory,
                )
            except (OSError, ValueError, json.JSONDecodeError) as error:
                self.logger.warning(
                    "Could not read the library config for %s: %s",
                    game_directory,
                    error,
                )

        game_config_path = os.path.join(game_directory, "achievements.json")
        try:
            config = load_config(
                game_config_path,
                require_enabled=False,
                game_directory=game_directory,
            )
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.logger.warning(
                "Could not read achievements.json for %s: %s",
                game_directory,
                error,
            )
            return None
        if config is None:
            return None
        try:
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            write_config(config_path, config)
        except OSError as error:
            self.logger.warning(
                "Could not back up the achievement config for %s: %s",
                game_directory,
                error,
            )
            return None
        return config

    def _watcher_command(self, game_directory, config_path):
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command.append(os.path.abspath(__file__))
        command.extend(
            (
                "--game-dir",
                game_directory,
                "--config-path",
                str(config_path),
                "--daemon-child",
            )
        )
        return command

    def _launch_watcher(self, game_directory, config_path):
        options = {
            "cwd": os.path.dirname(os.path.abspath(__file__)),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return self.process_factory(
            self._watcher_command(game_directory, config_path),
            **options
        )

    def poll_once(self):
        for game_key, process in list(self.watcher_processes.items()):
            if process.poll() is not None:
                del self.watcher_processes[game_key]
                _release_daemon_lock(self.watcher_locks.pop(game_key, None))

        try:
            with self.library_path.open("r", encoding="utf-8") as file:
                games = json.load(file)
        except FileNotFoundError:
            games = []
        except (OSError, json.JSONDecodeError) as error:
            self.logger.warning("Could not read the games library: %s", error)
            return
        if not isinstance(games, list):
            self.logger.warning("The games library must contain a JSON array.")
            return

        library_game_keys = set()
        for game in games:
            if not isinstance(game, dict):
                continue
            game_directory = game.get("game_dir")
            executable_name = game.get("exe_name")
            if (
                not isinstance(game_directory, str)
                or not game_directory.strip()
                or not isinstance(executable_name, str)
                or not executable_name.strip()
            ):
                continue
            game_directory = os.path.abspath(game_directory)
            game_key = os.path.normcase(os.path.realpath(game_directory))
            library_game_keys.add(game_key)
            if game_key in self.watcher_processes:
                continue
            if not find_game_processes(game_directory):
                continue

            config_path = library_config_path(
                game_directory, self.application_data_directory
            )
            config = self._load_or_create_config(game_directory)
            if config is None or config.get("enabled") is not True:
                continue
            lock_file = _acquire_daemon_lock(
                str(
                    game_watcher_lock_path(
                        game_directory, self.application_data_directory
                    )
                )
            )
            if lock_file is None:
                continue
            try:
                process = self._launch_watcher(game_directory, config_path)
            except OSError as error:
                _release_daemon_lock(lock_file)
                self.logger.warning(
                    "Could not start achievement watcher for %s: %s",
                    game_directory,
                    error,
                )
            else:
                self.watcher_processes[game_key] = process
                self.watcher_locks[game_key] = lock_file

        for game_key in set(self.watcher_processes) - library_game_keys:
            process = self.watcher_processes.pop(game_key)
            self._stop_watcher(process)
            _release_daemon_lock(self.watcher_locks.pop(game_key, None))

    def _stop_watcher(self, process):
        if process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        except OSError as error:
            self.logger.warning("Could not stop an achievement watcher: %s", error)

    def stop_watchers(self):
        for game_key, process in self.watcher_processes.items():
            self._stop_watcher(process)
            _release_daemon_lock(self.watcher_locks.get(game_key))
        self.watcher_processes.clear()
        self.watcher_locks.clear()

    def run_forever(self):
        self.application_data_directory.mkdir(parents=True, exist_ok=True)
        lock_file = _acquire_daemon_lock(str(self.lock_path))
        if lock_file is None:
            return 0
        try:
            while not self.stop_path.exists():
                self.poll_once()
                time.sleep(self.poll_interval)
        finally:
            self.stop_watchers()
            try:
                self.stop_path.unlink()
            except FileNotFoundError:
                pass
            _release_daemon_lock(lock_file)
        return 0


def main():
    parser = argparse.ArgumentParser(description="Watch achievements for a running game.")
    parser.add_argument("--game-dir", help="Path to the game folder.")
    parser.add_argument("--config-path", help="Path to its library config backup.")
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Watch the game library and launch watchers for running games.",
    )
    parser.add_argument(
        "--daemon-child",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Show a sample notification and exit after its animation.",
    )
    args = parser.parse_args()

    if args.daemon:
        if args.game_dir or args.config_path or args.test or args.daemon_child:
            parser.error("--daemon cannot be combined with game or test options.")
        return GameLibraryDaemon().run_forever()
    if not args.game_dir:
        parser.error("--game-dir is required unless --daemon is used.")
    if args.daemon_child and (args.test or not args.config_path):
        parser.error("--daemon-child requires --game-dir and --config-path.")

    set_process_dpi_awareness()
    game_directory = os.path.abspath(args.game_dir)
    game_config_path = os.path.join(game_directory, "achievements.json")
    central_config_path = library_config_path(game_directory)
    if args.config_path:
        config_path = args.config_path
    elif os.path.isfile(central_config_path):
        config_path = central_config_path
    else:
        config_path = game_config_path
    watcher_lock = None
    if not args.test and not args.daemon_child:
        watcher_lock = _acquire_daemon_lock(
            str(game_watcher_lock_path(game_directory))
        )
        if watcher_lock is None:
            return 0
    try:
        config = load_config(
            config_path,
            require_enabled=not args.test,
            game_directory=game_directory,
        )
        if config is not None and not args.test:
            with _config_write_lock(config_path):
                if not args.config_path and config_path == game_config_path:
                    if os.path.isfile(central_config_path):
                        config_path = central_config_path
                        config = load_config(
                            config_path,
                            require_enabled=True,
                            game_directory=game_directory,
                        )
                    else:
                        os.makedirs(
                            os.path.dirname(central_config_path), exist_ok=True
                        )
                        write_config(central_config_path, config)
                        config_path = central_config_path
                else:
                    config = load_config(
                        config_path,
                        require_enabled=True,
                        game_directory=game_directory,
                    )

                if config is not None and os.path.abspath(
                    config_path
                ) != os.path.abspath(game_config_path):
                    try:
                        write_config(game_config_path, config)
                    except OSError as error:
                        logging.getLogger(__name__).warning(
                            "Could not sync achievement config to %s: %s",
                            game_config_path,
                            error,
                        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Achievement Watcher Error", str(error), parent=root)
        root.destroy()
        _release_daemon_lock(watcher_lock)
        return 1

    if args.test:
        config = config or {}
        sound_path = (
            resolve_save_path(game_directory, config["sound_path"])
            if config.get("sound_path")
            else None
        )
        sample = {
            "title": "Sample Achievement",
            "description": "Your custom achievement notification is ready.",
        }
        root = tk.Tk()
        root.withdraw()
        play_notification_sound(sound_path)
        Toast(
            root,
            sample,
            0,
            config.get("theme", "Steam"),
            None,
            lambda _toast: root.quit(),
            config.get("language", "en"),
        )
        root.mainloop()
        root.destroy()
        return 0

    if config is None:
        _release_daemon_lock(watcher_lock)
        return 0

    try:
        root = tk.Tk()
        root.withdraw()
        AchievementWatcher(
            root, game_directory, config, config_path=config_path
        ).start()
    finally:
        _release_daemon_lock(watcher_lock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import hashlib
import json
import logging
import math
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

try:
    import winreg
except ImportError:
    winreg = None


APP_TITLE = "AchieveForge"
CONDITION_CATEGORIES = {
    "Playtime": (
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
    "Achievements": (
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
    "System": (
        "Key Combo",
        "Key Press Count",
        "Active Focus Playtime",
        "Launch After Reboot",
        "Gamepad Connected",
    ),
}
CONDITION_TYPES = tuple(
    condition
    for conditions in CONDITION_CATEGORIES.values()
    for condition in conditions
)
NO_VALUE_CONDITIONS = (
    "Screenshot Taken",
    "Platinum (All Unlocked)",
    "Launch After Reboot",
    "Gamepad Connected",
)
GAME_SPECIFIC_CONDITIONS = {
    "Save File Modified",
    "Save File Created",
    "Save Files Count",
    "Save File Size (KB)",
    "Save Modified Count",
    "Log / Text Match",
    "Log Keyword Count",
    "Numeric Value >=",
    "Window Title Match",
}
UNIVERSAL_CONDITIONS = set(CONDITION_TYPES) - GAME_SPECIFIC_CONDITIONS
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
NOTIFICATION_THEMES = ("Steam", "PS5", "Xbox")
ASSET_DIRECTORY = ".achieveforge_assets"
LANGUAGES = ("en", "ar")

TRANSLATIONS = {
    "en": {
        "subtitle": "Your game achievements, in one place.",
        "master_switch": "Enable Achievements in Game",
        "background_auto_detect_on": "Background Auto-Detect: ON",
        "background_auto_detect_off": "Background Auto-Detect: OFF",
        "game_directory": "GAME DIRECTORY",
        "game_folder_placeholder": "Choose the folder containing your game executable",
        "browse_game_folder": "Browse Game Folder",
        "create_shortcut": "Create Desktop Shortcut",
        "notification_settings": "NOTIFICATION SETTINGS",
        "select_sound": "Select Sound (.mp3/.wav)",
        "test_notification": "Test Notification",
        "add_achievement": "ADD ACHIEVEMENT",
        "achievement_title": "Achievement Title",
        "description": "Description",
        "condition_type": "Condition Type",
        "condition_value": "Condition Value",
        "category": "Category",
        "second_condition": "2nd Condition",
        "combine_condition": "Combine with 2nd Condition (AND / OR)",
        "condition_and": "AND",
        "condition_or": "OR",
        "compound_operator": "Logic",
        "universal": "Universal",
        "game_specific": "Game-Specific",
        "categories": {
            "Playtime": "Playtime",
            "Save System": "Save System",
            "Screenshots": "Screenshots",
            "Achievements": "Achievements",
            "Game Events": "Game Events",
            "System": "System",
        },
        "input_format": "Input format",
        "example": "Example",
        "category_descriptions": {
            "Playtime": "Session duration, cumulative time, and return streaks.",
            "Save System": "Save-file creation, size, counts, and modifications.",
            "Screenshots": "Screenshot key presses and playtime milestones.",
            "Achievements": "Unlock totals, session totals, and category completion.",
            "Game Events": "Game logs, file values, window titles, and play time.",
            "System": "Keyboard input, focused playtime, reboot, and gamepad state.",
        },
        "guide_scope_note": (
            "Universal conditions use player, session, or system state and can be reused "
            "across games. Game-Specific conditions inspect this game's files or window."
        ),
        "what_it_does": "What it does",
        "format_example": "Format & Example",
        "select_icon": "Select Icon",
        "select_icon_named": "Select Icon: {name}",
        "add_achievement_button": "＋  Add Achievement",
        "achievements": "ACHIEVEMENTS",
        "count_one": "{count} achievement",
        "count_many": "{count} achievements",
        "empty_achievements": "No achievements yet. Add one above to get started.",
        "locked": "Locked",
        "unlocked": "Unlocked",
        "reset": "Reset",
        "delete": "Delete",
        "language_english": "EN",
        "language_arabic": "عربي",
        "guide_button": "📖 Guide",
        "guide_title": "AchieveForge Guide",
        "guide_quick_start": "1. Quick Start",
        "guide_conditions": "2. All 28 Conditions Explained",
        "guide_extra": "3. Extra Features",
        "guide_steps": [
            "Choose the folder that contains your game's .exe file.",
            "Add achievements with a title, description, condition, and optional icon.",
            "Enable Background Auto-Detect to watch games launched directly or through Steam, Epic Games, or Xbox.",
            "The daemon continues detecting games while AchieveForge is closed; a custom shortcut is optional.",
        ],
        "guide_extra_items": [
            "Master ON/OFF: enable or disable achievement tracking for this game.",
            "Custom Icons/Sounds: select an image for an achievement and an audio file for notifications.",
            "Themes: choose Steam, PS5, or Xbox styling for toast notifications.",
            "Platinum: automatically unlocks after every other achievement is unlocked.",
        ],
        "status_initial": "Select a game folder to get started.",
        "library_heading": "GAME LIBRARY",
        "library_empty": "No games added yet.",
        "library_progress": "{unlocked}/{total} · {percent}%",
        "library_progress_unavailable": "Progress unavailable",
        "library_remove": "Remove game from library",
        "dialog_library_error": "Game Library Error",
        "library_load_error": "Could not load the game library:\n{error}",
        "library_save_error": "Could not save the game library:\n{error}",
        "library_invalid": "The game library file must contain an array of game entries.",
        "game_progress_heading": "GAME COMPLETION",
        "game_progress_percent": "{percent}% complete",
        "game_progress_count": "{unlocked} / {total} achievements unlocked",
        "game_total_playtime": "Total playtime: {playtime}",
        "playtime_format": "{hours}h {minutes}m",
        "status_sound_saved": "Notification sound saved.",
        "status_icon_selected": "Icon selected for the next achievement.",
        "status_theme": "Notification theme set to {theme}.",
        "status_load_failed": "Could not load achievement data from that folder.",
        "status_loaded": "Loaded achievements from {folder}.",
        "status_choose_folder_save": "Choose a game folder to save this setting.",
        "status_enabled": "Achievements enabled. Background Auto-Detect watches games while ON.",
        "status_disabled": "Achievements disabled in achievements.json.",
        "status_shortcut_created": "Created desktop launcher: {path}",
        "status_added": "Achievement added and saved.",
        "status_deleted": "Achievement deleted.",
        "status_reset": "Achievement reset to locked.",
        "dialog_game_folder_required": "Game Folder Required",
        "msg_choose_folder_first": "Choose a game folder first.",
        "msg_choose_folder_add": "Choose a game folder before adding achievements.",
        "dialog_invalid_sound": "Invalid Sound File",
        "msg_invalid_sound": "Choose an .mp3 or .wav file.",
        "dialog_select_notification_sound": "Select Notification Sound",
        "filetype_audio": "Audio files",
        "dialog_sound_save_error": "Sound Save Error",
        "msg_sound_save_error": "Could not save the notification sound:\n{error}",
        "dialog_invalid_icon": "Invalid Icon File",
        "msg_invalid_icon": "Choose a .png, .jpg, or .jpeg file.",
        "dialog_select_icon": "Select Achievement Icon",
        "filetype_images": "Image files",
        "dialog_icon_save_error": "Icon Save Error",
        "msg_icon_save_error": "Could not save the achievement icon:\n{error}",
        "dialog_theme_save_error": "Theme Save Error",
        "msg_theme_save_error": "Could not save the notification theme:\n{error}",
        "dialog_watcher_missing": "Achievement Watcher Not Found",
        "msg_watcher_missing_exe": "Could not find the packaged watcher:\n{path}",
        "msg_watcher_missing_script": "Could not find the watcher helper:\n{path}",
        "dialog_test_error": "Test Notification Error",
        "msg_test_error": "Could not start the notification test:\n{error}",
        "dialog_folder_error": "Folder Error",
        "msg_folder_error": "Could not read the selected folder:\n{error}",
        "dialog_select_folder": "Select Game Folder",
        "dialog_invalid_game_folder": "Invalid Game Folder",
        "msg_invalid_game_folder": "The selected folder must contain at least one .exe file.",
        "dialog_game_exe_missing": "Game Executable Not Found",
        "msg_game_exe_missing": "No .exe file was found in the selected folder.",
        "dialog_select_exe": "Select Game Executable",
        "filetype_executables": "Windows executables",
        "dialog_invalid_exe": "Invalid Game Executable",
        "msg_invalid_exe": "Choose an executable directly inside the selected game folder.",
        "dialog_python_missing": "Python Launcher Not Found",
        "msg_python_missing": "Could not find pythonw.exe next to the current Python interpreter:\n{path}",
        "dialog_desktop_missing": "Desktop Not Found",
        "msg_desktop_missing": "Could not find the Desktop folder:\n{path}",
        "dialog_shortcut_error": "Shortcut Creation Error",
        "msg_shortcut_error": "Could not create the desktop launcher:\n{error}",
        "dialog_data_error": "Achievement Data Error",
        "msg_data_error": "{error}",
        "dialog_save_error": "Save Error",
        "msg_save_config_error": "Could not update achievements.json:\n{error}",
        "msg_save_achievement_error": "Could not save the achievement:\n{error}",
        "msg_update_achievement_error": "Could not update the achievement:\n{error}",
        "dialog_missing_information": "Missing Information",
        "msg_missing_information": "Enter a title, description, and any required condition value.",
        "dialog_icon_preview_error": "Icon Preview Error",
        "msg_icon_preview_error": "Could not load the achievement icon:\n{path}\n{error}",
        "condition_card": "{condition}: {value}",
        "condition_no_value": "{condition}",
        "compound_condition_card": "{first} {op} {second}",
        "guide_condition_what": "What it does: {what}",
        "guide_condition_format": "Format: {format}",
        "guide_condition_example": "Game example: {example}",
        "guide_section_tip": "Tip: Use paths relative to the game folder, not absolute paths.",
        "tooltips": {
            "language": "Switch the manager UI language.",
            "guide": "Open the walkthrough and condition reference.",
            "shortcut": "Optional: create a launcher for this game; Background Auto-Detect does not require one.",
            "theme": "Choose the visual style used by achievement notifications.",
            "sound": "Choose a sound file for achievement notifications.",
            "test": "Preview the notification theme, animation, and sound.",
            "condition": "Choose how the watcher should unlock this achievement.",
            "icon": "Choose an optional image for this achievement.",
            "library_remove": "Remove this game from the saved library.",
        },
        "conditions": {
            "Playtime (Seconds)": {
                "name": "Playtime (Seconds)",
                "hint": "Seconds in one session (e.g. 300)",
                "what": "Unlocks after the player has spent the specified time in one game session.",
                "format": "A non-negative whole number of seconds.",
                "example": "Use 300 to award an achievement for surviving the first five minutes.",
            },
            "Total Playtime (Minutes)": {
                "name": "Total Playtime (Minutes)",
                "hint": "Cumulative minutes across all sessions (e.g. 120)",
                "what": "Unlocks when the saved playtime total across sessions reaches the target.",
                "format": "A non-negative number of minutes; decimals are allowed.",
                "example": "Use 120 to reward playing the game for two hours in total.",
            },
            "Sessions Played": {
                "name": "Sessions Played",
                "hint": "Number of times game is launched (e.g. 5)",
                "what": "Unlocks after the game has been launched the specified number of times.",
                "format": "A non-negative whole number of launches.",
                "example": "Use 5 for an achievement awarded on the fifth game launch.",
            },
            "Key Combo": {
                "name": "Key Combo",
                "hint": "Key or combo (e.g. F9 or CTRL+SHIFT+K)",
                "what": "Unlocks while all listed keys are pressed at the same time.",
                "format": "Key names joined by +. Supports F1-F12, A-Z, 0-9, SPACE, ENTER, CTRL, SHIFT, ALT, PRINTSCREEN.",
                "example": "Use CTRL+SHIFT+K for a hidden keyboard combination.",
            },
            "Save File Modified": {
                "name": "Save File Modified",
                "hint": "Relative path to save file (e.g. saves/slot1.sav)",
                "what": "Unlocks when the selected save file changes after the game starts.",
                "format": "A file path relative to the game folder.",
                "example": "Use saves/slot1.sav to reward creating or updating the first save slot.",
            },
            "Log / Text Match": {
                "name": "Log / Text Match",
                "hint": "file_path|keyword (e.g. game.log|VICTORY)",
                "what": "Unlocks when the selected text or log file contains the specified keyword.",
                "format": "relative_file_path|keyword",
                "example": "Use logs/game.log|VICTORY to detect a victory entry in the game log.",
            },
            "Night Owl (Hour Range)": {
                "name": "Night Owl (Hour Range)",
                "hint": "24h start-end hours (e.g. 02-05 for 2AM to 5AM)",
                "what": "Unlocks when the local clock hour is within the selected range, including ranges across midnight.",
                "format": "start-end using 24-hour hours from 00 to 23.",
                "example": "Use 23-03 to reward playing between 11 PM and 3 AM.",
            },
            "Screenshot Taken": {
                "name": "Screenshot Taken",
                "hint": "No value needed (triggers on F12 or PrintScreen)",
                "what": "Unlocks when F12 or PrintScreen is pressed while the game is running.",
                "format": "Leave Condition Value empty.",
                "example": "Use it for a first-photo achievement when the player takes a screenshot.",
            },
            "Platinum (All Unlocked)": {
                "name": "Platinum (All Unlocked)",
                "hint": "No value needed (unlocks when all others are unlocked)",
                "what": "Unlocks automatically after every other achievement in the list is unlocked.",
                "format": "Leave Condition Value empty.",
                "example": "Add this as the final trophy to reward completing the entire achievement list.",
            },
        },

    },
    "ar": {
        "subtitle": "إنجازات ألعابك، في مكان واحد.",
        "master_switch": "تفعيل الإنجازات في اللعبة",
        "background_auto_detect_on": "الكشف التلقائي في الخلفية: ON",
        "background_auto_detect_off": "الكشف التلقائي في الخلفية: OFF",
        "game_directory": "مجلد اللعبة",
        "game_folder_placeholder": "اختر المجلد الذي يحتوي على ملف تشغيل اللعبة",
        "browse_game_folder": "استعراض مجلد اللعبة",
        "create_shortcut": "إنشاء اختصار على سطح المكتب",
        "notification_settings": "إعدادات الإشعارات",
        "select_sound": "اختيار صوت (.mp3/.wav)",
        "test_notification": "اختبار الإشعار",
        "add_achievement": "إضافة إنجاز",
        "achievement_title": "عنوان الإنجاز",
        "description": "الوصف",
        "condition_type": "نوع الشرط",
        "condition_value": "قيمة الشرط",
        "category": "الفئة",
        "second_condition": "الشرط الثاني",
        "combine_condition": "دمج مع شرط ثانٍ (AND / OR)",
        "condition_and": "AND",
        "condition_or": "OR",
        "compound_operator": "المنطق",
        "universal": "عام",
        "game_specific": "خاص باللعبة",
        "categories": {
            "Playtime": "مدة اللعب",
            "Save System": "نظام الحفظ",
            "Screenshots": "لقطات الشاشة",
            "Achievements": "الإنجازات",
            "Game Events": "أحداث اللعبة",
            "System": "النظام",
        },
        "input_format": "تنسيق الإدخال",
        "example": "مثال",
        "category_descriptions": {
            "Playtime": "مدة الجلسة والوقت التراكمي وسلاسل العودة.",
            "Save System": "إنشاء ملفات الحفظ وأحجامها وعددها وتعديلاتها.",
            "Screenshots": "ضغطات التقاط الشاشة ومحطات وقت اللعب.",
            "Achievements": "إجمالي الإنجازات المفتوحة وإنجازات الجلسة وإكمال الفئات.",
            "Game Events": "سجلات اللعبة وقيم الملفات وعناوين النوافذ ووقت اللعب.",
            "System": "إدخال لوحة المفاتيح ووقت التركيز وإعادة التشغيل وحالة وحدة التحكم.",
        },
        "guide_scope_note": (
            "الشروط العامة تعتمد على اللاعب أو الجلسة أو حالة النظام ويمكن استخدامها "
            "مع ألعاب مختلفة. الشروط الخاصة باللعبة تفحص ملفات هذه اللعبة أو نافذتها."
        ),
        "what_it_does": "ماذا يفعل؟",
        "format_example": "التنسيق والمثال",
        "select_icon": "اختيار أيقونة",
        "select_icon_named": "اختيار أيقونة: {name}",
        "add_achievement_button": "＋  إضافة إنجاز",
        "achievements": "الإنجازات",
        "count_one": "{count} إنجاز",
        "count_many": "{count} إنجازات",
        "empty_achievements": "لا توجد إنجازات بعد. أضف إنجازاً للبدء.",
        "locked": "مقفل",
        "unlocked": "مفتوح",
        "reset": "إعادة تعيين",
        "delete": "حذف",
        "language_english": "EN",
        "language_arabic": "عربي",
        "guide_button": "📖 دليل الاستخدام",
        "guide_title": "دليل AchieveForge",
        "guide_quick_start": "١. البدء السريع",
        "guide_conditions": "٢. شرح الشروط الثمانية والعشرين",
        "guide_extra": "٣. ميزات إضافية",
        "guide_steps": [
            "اختر المجلد الذي يحتوي على ملف تشغيل اللعبة بامتداد ‎.exe.",
            "أضف إنجازات مع عنوان ووصف وشرط، ويمكنك إضافة أيقونة اختيارية.",
            "فعّل الكشف التلقائي في الخلفية لمراقبة الألعاب التي تُشغّل مباشرة أو عبر Steam أو Epic Games أو Xbox.",
            "يواصل البرنامج الكشف عن الألعاب بعد إغلاق AchieveForge؛ الاختصار المخصص اختياري.",
        ],
        "guide_extra_items": [
            "مفتاح التشغيل: فعّل أو عطّل تتبّع الإنجازات لهذه اللعبة.",
            "الأيقونات والأصوات: اختر صورة للإنجاز وملفاً صوتياً للإشعارات.",
            "السمات: اختر نمط Steam أو PS5 أو Xbox لإشعارات الإنجاز.",
            "إنجاز البلاتين: يُفتح تلقائياً بعد فتح جميع الإنجازات الأخرى.",
        ],
        "status_initial": "اختر مجلد لعبة للبدء.",
        "library_heading": "مكتبة الألعاب",
        "library_empty": "لم تتم إضافة ألعاب بعد.",
        "library_progress": "{unlocked}/{total} · {percent}٪",
        "library_progress_unavailable": "التقدم غير متاح",
        "library_remove": "إزالة اللعبة من المكتبة",
        "dialog_library_error": "خطأ في مكتبة الألعاب",
        "library_load_error": "تعذّر تحميل مكتبة الألعاب:\n{error}",
        "library_save_error": "تعذّر حفظ مكتبة الألعاب:\n{error}",
        "library_invalid": "يجب أن يحتوي ملف مكتبة الألعاب على قائمة من سجلات الألعاب.",
        "game_progress_heading": "إنجاز اللعبة",
        "game_progress_percent": "{percent}٪ مكتمل",
        "game_progress_count": "تم فتح {unlocked} من أصل {total} إنجازات",
        "game_total_playtime": "إجمالي وقت اللعب: {playtime}",
        "playtime_format": "{hours} س {minutes} د",
        "status_sound_saved": "تم حفظ صوت الإشعار.",
        "status_icon_selected": "تم اختيار أيقونة للإنجاز التالي.",
        "status_theme": "تم اختيار سمة الإشعار: {theme}.",
        "status_load_failed": "تعذّر تحميل بيانات الإنجازات من هذا المجلد.",
        "status_loaded": "تم تحميل الإنجازات من {folder}.",
        "status_choose_folder_save": "اختر مجلد لعبة لحفظ هذا الإعداد.",
        "status_enabled": "الإنجازات مفعّلة. يراقب الكشف التلقائي الألعاب عند تشغيله.",
        "status_disabled": "تم تعطيل الإنجازات في achievements.json.",
        "status_shortcut_created": "تم إنشاء مشغّل سطح المكتب: {path}",
        "status_added": "تمت إضافة الإنجاز وحفظه.",
        "status_deleted": "تم حذف الإنجاز.",
        "status_reset": "تمت إعادة الإنجاز إلى الحالة المقفلة.",
        "dialog_game_folder_required": "مجلد اللعبة مطلوب",
        "msg_choose_folder_first": "اختر مجلد اللعبة أولاً.",
        "msg_choose_folder_add": "اختر مجلد اللعبة قبل إضافة إنجازات.",
        "dialog_invalid_sound": "ملف صوت غير صالح",
        "msg_invalid_sound": "اختر ملفاً بامتداد .mp3 أو .wav.",
        "dialog_select_notification_sound": "اختيار صوت الإشعار",
        "filetype_audio": "ملفات صوتية",
        "dialog_sound_save_error": "تعذّر حفظ الصوت",
        "msg_sound_save_error": "تعذّر حفظ صوت الإشعار:\n{error}",
        "dialog_invalid_icon": "ملف أيقونة غير صالح",
        "msg_invalid_icon": "اختر ملفاً بامتداد .png أو .jpg أو .jpeg.",
        "dialog_select_icon": "اختيار أيقونة الإنجاز",
        "filetype_images": "ملفات صور",
        "dialog_icon_save_error": "تعذّر حفظ الأيقونة",
        "msg_icon_save_error": "تعذّر حفظ أيقونة الإنجاز:\n{error}",
        "dialog_theme_save_error": "تعذّر حفظ السمة",
        "msg_theme_save_error": "تعذّر حفظ سمة الإشعار:\n{error}",
        "dialog_watcher_missing": "مراقب الإنجازات غير موجود",
        "msg_watcher_missing_exe": "تعذّر العثور على المراقب المضمّن:\n{path}",
        "msg_watcher_missing_script": "تعذّر العثور على ملف المراقب:\n{path}",
        "dialog_test_error": "تعذّر اختبار الإشعار",
        "msg_test_error": "تعذّر تشغيل اختبار الإشعار:\n{error}",
        "dialog_folder_error": "خطأ في المجلد",
        "msg_folder_error": "تعذّرت قراءة المجلد المحدد:\n{error}",
        "dialog_select_folder": "اختيار مجلد اللعبة",
        "dialog_invalid_game_folder": "مجلد لعبة غير صالح",
        "msg_invalid_game_folder": "يجب أن يحتوي المجلد المحدد على ملف واحد على الأقل بامتداد .exe.",
        "dialog_game_exe_missing": "ملف تشغيل اللعبة غير موجود",
        "msg_game_exe_missing": "لم يتم العثور على ملف .exe في المجلد المحدد.",
        "dialog_select_exe": "اختيار ملف تشغيل اللعبة",
        "filetype_executables": "ملفات تشغيل Windows",
        "dialog_invalid_exe": "ملف تشغيل غير صالح",
        "msg_invalid_exe": "اختر ملف تشغيل موجوداً مباشرة داخل مجلد اللعبة المحدد.",
        "dialog_python_missing": "مشغّل Python غير موجود",
        "msg_python_missing": "تعذّر العثور على pythonw.exe بجانب مفسّر Python الحالي:\n{path}",
        "dialog_desktop_missing": "سطح المكتب غير موجود",
        "msg_desktop_missing": "تعذّر العثور على مجلد سطح المكتب:\n{path}",
        "dialog_shortcut_error": "تعذّر إنشاء الاختصار",
        "msg_shortcut_error": "تعذّر إنشاء مشغّل سطح المكتب:\n{error}",
        "dialog_data_error": "خطأ في بيانات الإنجازات",
        "msg_data_error": "{error}",
        "dialog_save_error": "خطأ في الحفظ",
        "msg_save_config_error": "تعذّر تحديث achievements.json:\n{error}",
        "msg_save_achievement_error": "تعذّر حفظ الإنجاز:\n{error}",
        "msg_update_achievement_error": "تعذّر تحديث الإنجاز:\n{error}",
        "dialog_missing_information": "معلومات ناقصة",
        "msg_missing_information": "أدخل العنوان والوصف وأي قيمة شرط مطلوبة.",
        "dialog_icon_preview_error": "خطأ في معاينة الأيقونة",
        "msg_icon_preview_error": "تعذّر تحميل أيقونة الإنجاز:\n{path}\n{error}",
        "condition_card": "{condition}: {value}",
        "condition_no_value": "{condition}",
        "compound_condition_card": "{first} {op} {second}",
        "guide_condition_what": "الوظيفة: {what}",
        "guide_condition_format": "التنسيق: {format}",
        "guide_condition_example": "مثال في لعبة: {example}",
        "guide_section_tip": "تلميح: استخدم مسارات نسبية إلى مجلد اللعبة، وليس مسارات مطلقة.",
        "tooltips": {
            "language": "تبديل لغة واجهة مدير الإنجازات.",
            "guide": "فتح دليل الاستخدام ومرجع الشروط.",
            "shortcut": "اختياري: إنشاء مشغّل لهذه اللعبة؛ لا يحتاج الكشف التلقائي إلى اختصار.",
            "theme": "اختيار النمط المرئي لإشعارات الإنجاز.",
            "sound": "اختيار صوت لإشعارات الإنجاز.",
            "test": "معاينة سمة الإشعار وحركته وصوته.",
            "condition": "اختيار طريقة فتح هذا الإنجاز.",
            "icon": "اختيار صورة اختيارية لهذا الإنجاز.",
            "library_remove": "إزالة هذه اللعبة من المكتبة المحفوظة.",
        },
        "conditions": {
            "Playtime (Seconds)": {
                "name": "مدة اللعب (بالثواني)",
                "hint": "ثوانٍ في جلسة واحدة (مثال: 300)",
                "what": "يُفتح الإنجاز بعد قضاء المدة المحددة في جلسة لعب واحدة.",
                "format": "عدد صحيح غير سالب من الثواني.",
                "example": "استخدم 300 لمنح إنجاز عند النجاة خلال أول خمس دقائق.",
            },
            "Total Playtime (Minutes)": {
                "name": "إجمالي اللعب (بالدقائق)",
                "hint": "الدقائق التراكمية لكل الجلسات (مثال: 120)",
                "what": "يُفتح الإنجاز عندما يبلغ وقت اللعب المحفوظ عبر الجلسات الحد المطلوب.",
                "format": "عدد دقائق غير سالب؛ يُسمح بالكسور العشرية.",
                "example": "استخدم 120 لمكافأة اللعب لمدة ساعتين إجمالاً.",
            },
            "Sessions Played": {
                "name": "جلسات اللعب",
                "hint": "عدد مرات تشغيل اللعبة (مثال: 5)",
                "what": "يُفتح الإنجاز بعد تشغيل اللعبة العدد المحدد من المرات.",
                "format": "عدد صحيح غير سالب لمرات التشغيل.",
                "example": "استخدم 5 لمنح إنجاز عند تشغيل اللعبة للمرة الخامسة.",
            },
            "Key Combo": {
                "name": "مجموعة مفاتيح",
                "hint": "مفتاح أو مجموعة (مثال: F9 أو CTRL+SHIFT+K)",
                "what": "يُفتح الإنجاز عند ضغط جميع المفاتيح المحددة في الوقت نفسه.",
                "format": "أسماء المفاتيح مفصولة بعلامة +. المدعوم: F1-F12 وA-Z و0-9 وSPACE وENTER وCTRL وSHIFT وALT وPRINTSCREEN.",
                "example": "استخدم CTRL+SHIFT+K لمجموعة مفاتيح سرية.",
            },
            "Save File Modified": {
                "name": "تعديل ملف الحفظ",
                "hint": "مسار نسبي لملف الحفظ (مثال: saves/slot1.sav)",
                "what": "يُفتح الإنجاز عند تعديل ملف الحفظ المحدد بعد بدء اللعبة.",
                "format": "مسار ملف نسبي إلى مجلد اللعبة.",
                "example": "استخدم saves/slot1.sav لمكافأة إنشاء أو تحديث خانة الحفظ الأولى.",
            },
            "Log / Text Match": {
                "name": "مطابقة نص أو سجل",
                "hint": "file_path|keyword (مثال: game.log|VICTORY)",
                "what": "يُفتح الإنجاز عند احتواء ملف النص أو السجل المحدد على الكلمة المطلوبة.",
                "format": "relative_file_path|keyword",
                "example": "استخدم logs/game.log|VICTORY لاكتشاف تسجيل الفوز في سجل اللعبة.",
            },
            "Night Owl (Hour Range)": {
                "name": "بومة الليل (نطاق الساعات)",
                "hint": "ساعات 24h من-إلى (مثال: 02-05)",
                "what": "يُفتح الإنجاز عندما تقع الساعة المحلية ضمن النطاق، بما في ذلك النطاقات العابرة لمنتصف الليل.",
                "format": "ساعة-ساعة بنظام 24 ساعة، من 00 إلى 23.",
                "example": "استخدم 23-03 لمكافأة اللعب بين 11 مساءً و3 صباحاً.",
            },
            "Screenshot Taken": {
                "name": "التقاط لقطة شاشة",
                "hint": "لا حاجة لقيمة (يعمل مع F12 أو PrintScreen)",
                "what": "يُفتح الإنجاز عند ضغط F12 أو PrintScreen أثناء تشغيل اللعبة.",
                "format": "اترك قيمة الشرط فارغة.",
                "example": "استخدمه لإنجاز التقاط الصورة الأولى عند أخذ لقطة شاشة.",
            },
            "Platinum (All Unlocked)": {
                "name": "البلاتين (فتح الكل)",
                "hint": "لا حاجة لقيمة (يُفتح بعد فتح البقية)",
                "what": "يُفتح تلقائياً بعد فتح جميع الإنجازات الأخرى في القائمة.",
                "format": "اترك قيمة الشرط فارغة.",
                "example": "أضفه كآخر جائزة لمكافأة إكمال قائمة الإنجازات بالكامل.",
            },
        },
    },
}

_NEW_CONDITION_DETAILS = {
    "Consecutive Days Streak": {
        "en": ("Consecutive day streak", "Whole number of days, e.g. 7", "Unlocks after playing on consecutive calendar days.", "A non-negative integer day count.", "Use 7 to reward a full week of daily play."),
        "ar": ("سلسلة أيام متتالية", "عدد الأيام، مثال: 7", "يُفتح بعد اللعب في أيام تقويمية متتالية.", "عدد صحيح غير سالب للأيام.", "استخدم 7 لمكافأة اللعب يومياً لمدة أسبوع."),
    },
    "Different Days Played": {
        "en": ("Different days played", "Whole number of dates, e.g. 10", "Unlocks after playing on the specified number of distinct dates.", "A non-negative integer date count.", "Use 10 to reward playing on ten different days."),
        "ar": ("أيام لعب مختلفة", "عدد الأيام، مثال: 10", "يُفتح بعد اللعب في العدد المحدد من الأيام المختلفة.", "عدد صحيح غير سالب للأيام.", "استخدم 10 لمكافأة اللعب في عشرة أيام مختلفة."),
    },
    "Return After Days": {
        "en": ("Return after days", "Whole number of days, e.g. 30", "Unlocks when the gap since the previous launch reaches the target.", "A non-negative integer day gap.", "Use 30 for a welcome-back achievement after a month away."),
        "ar": ("العودة بعد أيام", "عدد الأيام، مثال: 30", "يُفتح عندما تبلغ المدة منذ التشغيل السابق الحد المطلوب.", "عدد صحيح غير سالب للأيام.", "استخدم 30 لإنجاز ترحيب بعد غياب شهر."),
    },
    "Save File Created": {
        "en": ("Save file created", "Relative file or folder path", "Unlocks when a file appears at this path after the game launches.", "Path relative to the game folder; a folder matches new files inside it.", "Use saves/slot1.sav to detect a newly created save."),
        "ar": ("إنشاء ملف حفظ", "مسار نسبي لملف أو مجلد", "يُفتح عند ظهور ملف في هذا المسار بعد تشغيل اللعبة.", "مسار نسبي إلى مجلد اللعبة؛ ويطابق المجلد الملفات الجديدة داخله.", "استخدم saves/slot1.sav لاكتشاف ملف حفظ جديد."),
    },
    "Save Files Count": {
        "en": ("Save files count", "folder_path|count", "Unlocks when the folder contains at least the requested number of files.", "Relative folder path, a vertical bar, then a non-negative integer.", "Use saves|10 to require ten files in saves/."),
        "ar": ("عدد ملفات الحفظ", "folder_path|count", "يُفتح عندما يحتوي المجلد على العدد المطلوب من الملفات أو أكثر.", "مسار مجلد نسبي ثم | ثم عدد صحيح غير سالب.", "استخدم saves|10 لاشتراط عشرة ملفات في saves/."),
    },
    "Save File Size (KB)": {
        "en": ("Save file size (KB)", "file_path|min_kb", "Unlocks when the selected file reaches the minimum size.", "Relative file path, a vertical bar, then a non-negative KB value.", "Use saves/slot1.sav|1024 for a file of at least 1 MB."),
        "ar": ("حجم ملف الحفظ (KB)", "file_path|min_kb", "يُفتح عندما يبلغ الملف المحدد الحد الأدنى للحجم.", "مسار ملف نسبي ثم | ثم حجم موجب بالكيلوبايت.", "استخدم saves/slot1.sav|1024 لملف حجمه 1 MB على الأقل."),
    },
    "Save Modified Count": {
        "en": ("Save modified count", "file_path|count", "Unlocks after the file's modification time changes the requested number of times.", "Relative file path, a vertical bar, then a non-negative integer.", "Use saves/slot1.sav|5 to require five detected modifications."),
        "ar": ("عدد تعديلات ملف الحفظ", "file_path|count", "يُفتح بعد تغيّر وقت تعديل الملف للعدد المطلوب من المرات.", "مسار ملف نسبي ثم | ثم عدد صحيح غير سالب.", "استخدم saves/slot1.sav|5 لاشتراط خمسة تعديلات مرصودة."),
    },
    "Screenshots Count": {
        "en": ("Screenshots count", "Whole number, e.g. 20", "Unlocks after the player presses F12 or PrintScreen the requested number of times.", "A non-negative integer screenshot count.", "Use 20 to reward taking twenty screenshots."),
        "ar": ("عدد لقطات الشاشة", "عدد صحيح، مثال: 20", "يُفتح بعد ضغط F12 أو PrintScreen للعدد المطلوب من المرات.", "عدد صحيح غير سالب لقطات الشاشة.", "استخدم 20 لمكافأة التقاط عشرين صورة."),
    },
    "Screenshot After Playtime": {
        "en": ("Screenshot after playtime", "Whole number of minutes, e.g. 60", "Unlocks when a screenshot is pressed after the session reaches the time target.", "Non-negative whole number of session minutes.", "Use 60 to reward a screenshot after an hour of play."),
        "ar": ("لقطة شاشة بعد وقت اللعب", "عدد الدقائق، مثال: 60", "يُفتح عند التقاط صورة بعد بلوغ الجلسة مدة اللعب المحددة.", "عدد صحيح غير سالب لدقائق الجلسة.", "استخدم 60 لمكافأة لقطة بعد ساعة من اللعب."),
    },
    "Achievements Unlocked Count": {
        "en": ("Achievements unlocked count", "Whole number, e.g. 25", "Unlocks when the total unlocked achievements reaches the target.", "A non-negative integer achievement count.", "Use 25 to reward unlocking twenty-five achievements."),
        "ar": ("عدد الإنجازات المفتوحة", "عدد صحيح، مثال: 25", "يُفتح عندما يبلغ إجمالي الإنجازات المفتوحة العدد المطلوب.", "عدد صحيح غير سالب للإنجازات.", "استخدم 25 لمكافأة فتح خمسة وعشرين إنجازاً."),
    },
    "Session Achievements Count": {
        "en": ("Session achievements count", "Whole number, e.g. 3", "Unlocks after this many achievements are earned in the current session.", "A non-negative integer achievement count.", "Use 3 to reward earning three achievements in one session."),
        "ar": ("إنجازات الجلسة", "عدد صحيح، مثال: 3", "يُفتح بعد إحراز هذا العدد من الإنجازات في الجلسة الحالية.", "عدد صحيح غير سالب للإنجازات.", "استخدم 3 لمكافأة إحراز ثلاثة إنجازات في جلسة واحدة."),
    },
    "Category Master": {
        "en": ("Category master", "Achievement category name", "Unlocks when every other achievement in the named category is unlocked.", "The exact value used by the achievements' category field.", "Use RPG when the related achievements have category set to RPG."),
        "ar": ("إتقان الفئة", "اسم فئة الإنجاز", "يُفتح عند فتح جميع الإنجازات الأخرى في الفئة المحددة.", "القيمة نفسها في حقل category للإنجازات.", "استخدم RPG عندما تكون فئة الإنجازات المرتبطة RPG."),
    },
    "Log Keyword Count": {
        "en": ("Log keyword count", "file_path|keyword|count", "Unlocks when the file contains the keyword at least the requested number of times.", "Relative file path, keyword, and non-negative integer separated by |.", "Use logs/game.log|VICTORY|3 to require three victory entries."),
        "ar": ("عدد كلمات السجل", "file_path|keyword|count", "يُفتح عند ظهور الكلمة في الملف للعدد المطلوب من المرات أو أكثر.", "مسار ملف نسبي وكلمة وعدد صحيح غير سالب تفصل بينها |.", "استخدم logs/game.log|VICTORY|3 لاشتراط ثلاثة أسطر فوز."),
    },
    "Numeric Value >=": {
        "en": ("Numeric value >=", "file_path|regex_or_key|target_num", "Unlocks when the first number following the regex or key reaches the target.", "Relative file path, regex/key, and finite number separated by |.", "Use logs/stats.txt|score|100 to require a score of at least 100."),
        "ar": ("قيمة رقمية >=", "file_path|regex_or_key|target_num", "يُفتح عندما يبلغ أول رقم بعد التعبير أو المفتاح الحد المطلوب.", "مسار ملف نسبي وتعبير/مفتاح ورقم محدود تفصل بينها |.", "استخدم logs/stats.txt|score|100 لاشتراط نتيجة 100 على الأقل."),
    },
    "Window Title Match": {
        "en": ("Window title match", "Text contained in the game window title", "Unlocks when the foreground window title contains this text.", "A case-insensitive title substring.", "Use Chapter 2 to detect a window title showing Chapter 2."),
        "ar": ("مطابقة عنوان النافذة", "نص موجود في عنوان نافذة اللعبة", "يُفتح عندما يحتوي عنوان النافذة الأمامية على هذا النص.", "جزء من العنوان؛ المطابقة غير حساسة لحالة الأحرف.", "استخدم Chapter 2 لاكتشاف عنوان يعرض الفصل الثاني."),
    },
    "Key Press Count": {
        "en": ("Key press count", "KEY_NAME|count", "Unlocks after this key is pressed the requested number of times while the game is focused.", "Supported key name, a vertical bar, then a non-negative integer.", "Use SPACE|20 to require twenty focused SPACE presses."),
        "ar": ("عدد ضغطات المفاتيح", "KEY_NAME|count", "يُفتح بعد ضغط المفتاح للعدد المطلوب أثناء تركيز نافذة اللعبة.", "اسم مفتاح مدعوم ثم | ثم عدد صحيح غير سالب.", "استخدم SPACE|20 لاشتراط عشرين ضغطة أثناء التركيز."),
    },
    "Active Focus Playtime": {
        "en": ("Active focus playtime", "Whole number of minutes, e.g. 30", "Counts time only while the game's process owns the foreground window.", "Non-negative whole number of focused-play minutes.", "Use 30 to reward thirty minutes with the game in focus."),
        "ar": ("وقت اللعب مع التركيز", "عدد الدقائق، مثال: 30", "يحسب الوقت فقط عندما تكون نافذة عملية اللعبة هي الأمامية.", "عدد صحيح غير سالب لدقائق اللعب مع التركيز.", "استخدم 30 لمكافأة اللعب ثلاثين دقيقة مع التركيز على اللعبة."),
    },
    "Launch After Reboot": {
        "en": ("Launch after reboot", "No value required", "Unlocks if the system boot time changed since the previous game launch.", "Leave the condition value empty.", "Use it for a first launch after restarting the computer."),
        "ar": ("التشغيل بعد إعادة التشغيل", "لا يتطلب قيمة", "يُفتح إذا تغيّر وقت إقلاع النظام منذ تشغيل اللعبة السابق.", "اترك قيمة الشرط فارغة.", "استخدمه لأول تشغيل بعد إعادة تشغيل الحاسوب."),
    },
    "Gamepad Connected": {
        "en": ("Gamepad connected", "No value required", "Unlocks when an XInput gamepad is connected as controller 0.", "Leave the condition value empty.", "Use it to reward playing with a connected gamepad."),
        "ar": ("اتصال وحدة التحكم", "لا يتطلب قيمة", "يُفتح عند اتصال وحدة تحكم XInput بالمنفذ 0.", "اترك قيمة الشرط فارغة.", "استخدمه لمكافأة اللعب مع وحدة تحكم متصلة."),
    },
}
for _condition, _locales in _NEW_CONDITION_DETAILS.items():
    for _language, (_name, _hint, _what, _format, _example) in _locales.items():
        TRANSLATIONS[_language]["conditions"][_condition] = {
            "name": _name,
            "hint": _hint,
            "what": _what,
            "format": _format,
            "example": _example,
        }


def _contains_arabic(text):
    return any("\u0600" <= character <= "\u06ff" for character in text)


def format_text(text):
    return text


def find_game_installation(query, drive_roots=None):
    query = query.strip().replace("\\", "/").rsplit("/", 1)[-1]
    target_name = query[:-4] if query.lower().endswith(".exe") else query
    if not target_name:
        return None

    if drive_roots is None:
        if os.name != "nt":
            return None
        drive_roots = (
            Path("{}:\\".format(letter))
            for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ"
            if Path("{}:\\".format(letter)).is_dir()
        )

    common_locations = (
        ("Games",),
        ("SteamLibrary", "steamapps", "common"),
        ("Program Files (x86)", "Steam", "steamapps", "common"),
        ("Program Files", "Epic Games"),
        ("XboxGames",),
    )
    visited_directories = set()
    folder_name_match = None

    def ignore_unavailable_directory(_error):
        return

    def search_root(root):
        nonlocal folder_name_match
        for current, directories, files in os.walk(
            root,
            topdown=True,
            onerror=ignore_unavailable_directory,
            followlinks=False,
        ):
            current_path = Path(current)
            normalized_current = os.path.normcase(os.path.realpath(current))
            if normalized_current in visited_directories:
                directories[:] = []
                continue
            visited_directories.add(normalized_current)
            directories.sort(key=str.casefold)
            is_junction = getattr(os.path, "isjunction", lambda _path: False)
            directories[:] = [
                name
                for name in directories
                if not os.path.islink(os.path.join(current, name))
                and not is_junction(os.path.join(current, name))
            ]

            if current_path.name.casefold() == target_name.casefold():
                folder_name_match = normalized_current
            contains_executable = any(name.lower().endswith(".exe") for name in files)
            if contains_executable and folder_name_match is not None:
                try:
                    if os.path.commonpath((folder_name_match, normalized_current)) == folder_name_match:
                        return current_path
                except ValueError:
                    pass
            for filename in files:
                if filename.lower() == (target_name + ".exe").casefold():
                    return current_path
        return None

    for drive_root in map(Path, drive_roots):
        if not drive_root.is_dir():
            continue
        for relative_parts in common_locations:
            root = drive_root.joinpath(*relative_parts)
            if root.is_dir():
                match = search_root(root)
                if match is not None:
                    return match
        match = search_root(drive_root)
        if match is not None:
            return match
    return None


def translate(language, key, **values):
    text = TRANSLATIONS[language][key]
    return format_text(text.format(**values) if values else text)


def _resolve_game_relative_path(game_directory, relative_path):
    if not isinstance(relative_path, str) or not relative_path or os.path.isabs(relative_path):
        return None
    game_path = os.path.normcase(os.path.realpath(game_directory))
    asset_path = os.path.normcase(os.path.realpath(os.path.join(game_path, relative_path)))
    try:
        if os.path.commonpath((game_path, asset_path)) != game_path:
            return None
    except ValueError:
        return None
    return Path(asset_path)


def _get_desktop_path():
    if winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                desktop = Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0]))
            if desktop.is_dir():
                return desktop
        except OSError:
            pass

    fallback_paths = (Path.home() / "OneDrive" / "Desktop", Path.home() / "Desktop")
    return next((path for path in fallback_paths if path.is_dir()), fallback_paths[-1])


def _get_application_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _get_application_data_directory():
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / APP_TITLE
        return Path.home() / "AppData" / "Local" / APP_TITLE
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_TITLE
    return Path.home() / ".local" / "share" / APP_TITLE


def _library_config_path(game_directory, application_data_directory):
    canonical_path = os.path.normcase(
        os.path.realpath(os.fspath(game_directory))
    )
    config_id = hashlib.sha256(canonical_path.encode("utf-8")).hexdigest()
    return Path(application_data_directory) / "library_configs" / (config_id + ".json")


def _atomic_write_json(path, data, prefix=".config-"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=prefix,
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        temporary_path.replace(path)
    except OSError:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
        raise


@contextmanager
def _config_write_lock(config_path):
    lock_path = Path(str(config_path) + ".write.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(400):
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
            if attempt == 399:
                raise TimeoutError(
                    "Timed out waiting to write the game achievement config."
                )
            time.sleep(0.025)
            continue
        break
    else:
        raise TimeoutError("Timed out waiting to write the game achievement config.")

    try:
        yield
    finally:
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


def _achievements_match_baseline(achievements, baseline):
    if not isinstance(achievements, list) or not isinstance(baseline, list):
        return False
    current = []
    original = []
    for collection, output in ((achievements, current), (baseline, original)):
        for achievement in collection:
            if not isinstance(achievement, dict):
                return False
            item = dict(achievement)
            item.pop("unlocked", None)
            output.append(item)
    return current == original


def _merge_latest_stats(current_stats, latest_stats):
    merged = deepcopy(current_stats)
    if not isinstance(latest_stats, dict):
        return merged

    for key in (
        "total_playtime_seconds",
        "sessions_played",
        "screenshots_taken",
    ):
        latest_value = latest_stats.get(key)
        current_value = merged.get(key, 0)
        if (
            isinstance(latest_value, (int, float))
            and not isinstance(latest_value, bool)
            and isinstance(current_value, (int, float))
            and not isinstance(current_value, bool)
        ):
            merged[key] = max(current_value, latest_value)

    latest_streak = latest_stats.get("streak_days")
    if type(latest_streak) is int and latest_streak >= 0:
        merged["streak_days"] = latest_streak

    latest_days = latest_stats.get("days_played")
    current_days = merged.get("days_played", [])
    if isinstance(latest_days, list) and isinstance(current_days, list):
        merged["days_played"] = sorted(
            {day for day in current_days + latest_days if isinstance(day, str)}
        )

    latest_counts = latest_stats.get("save_mod_counts")
    current_counts = merged.get("save_mod_counts", {})
    if isinstance(latest_counts, dict) and isinstance(current_counts, dict):
        counts = {}
        for path in set(current_counts) | set(latest_counts):
            current_value = current_counts.get(path, 0)
            latest_value = latest_counts.get(path, 0)
            if type(current_value) is int and type(latest_value) is int:
                counts[path] = max(current_value, latest_value)
            elif type(latest_value) is int:
                counts[path] = latest_value
            elif type(current_value) is int:
                counts[path] = current_value
            else:
                counts[path] = 0
        merged["save_mod_counts"] = counts

    latest_date = latest_stats.get("last_played_date")
    current_date = merged.get("last_played_date", "")
    if not isinstance(current_date, str):
        current_date = ""
    if isinstance(latest_date, str) and latest_date > current_date:
        merged["last_played_date"] = latest_date
    latest_boot_time = latest_stats.get("last_boot_time")
    if (
        isinstance(latest_boot_time, (int, float))
        and not isinstance(latest_boot_time, bool)
    ):
        merged["last_boot_time"] = latest_boot_time
    return merged


class AchieveForgeApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1200x820")
        self.resizable(True, True)
        self.minsize(980, 780)
        self.configure(fg_color="#101318")

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.game_directory = None
        self.achievements = []
        self.baseline_achievements = []
        self.enabled = False
        self.theme = "Steam"
        self.language = "en"
        self.sound_path = None
        self.stats = {
            key: value.copy() if isinstance(value, (list, dict)) else value
            for key, value in DEFAULT_STATS.items()
        }
        self.pending_icon_path = None
        self.thumbnail_images = []
        self.condition_key = CONDITION_TYPES[0]
        self.condition_category_key = "Playtime"
        self.compound_enabled = False
        self.compound_op = "AND"
        self.second_condition_category_key = "Playtime"
        self.second_condition_key = CONDITION_CATEGORIES["Playtime"][0]
        self.status_key = "status_initial"
        self.status_args = {}
        self.guide_window = None
        self.tooltip_windows = {}
        self.status_text = tk.StringVar()
        self.application_data_directory = _get_application_data_directory()
        self.background_auto_detect = True
        self.background_auto_detect_error = None
        self.background_daemon_process = None
        try:
            self.background_auto_detect = self._load_background_auto_detect()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.background_auto_detect_error = error
        self.games_library = []
        self.library_error = None
        self.game_search_results = queue.Queue()
        self.game_search_active = False
        try:
            self.games_library = self._load_games_library()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.library_error = error

        self._build_ui()
        self._render_library()
        self._set_status("status_initial")
        self._render_achievements()
        if self.library_error is not None:
            self._show_dialog(
                "showerror",
                "dialog_library_error",
                "library_load_error",
                error=self.library_error,
            )
        if self.background_auto_detect_error is not None:
            messagebox.showerror(
                "Background Auto-Detect Settings Error",
                str(self.background_auto_detect_error),
                parent=self,
            )
        if self.background_auto_detect:
            try:
                self._start_background_daemon()
            except (OSError, ValueError) as error:
                messagebox.showerror(
                    "Background Auto-Detect Error", str(error), parent=self
                )

    def _t(self, key, **values):
        return translate(getattr(self, "language", "en"), key, **values)

    def _label_alignment(self):
        if self.language == "ar":
            return {"anchor": "e", "justify": "right"}
        return {"anchor": "w", "justify": "left"}

    def _background_auto_detect_label(self):
        key = (
            "background_auto_detect_on"
            if getattr(self, "background_auto_detect", True)
            else "background_auto_detect_off"
        )
        return self._t(key)

    def _background_auto_detect_settings_path(self):
        return self.application_data_directory / "background_auto_detect.json"

    def _load_background_auto_detect(self):
        settings_path = self._background_auto_detect_settings_path()
        try:
            with settings_path.open("r", encoding="utf-8") as file:
                settings = json.load(file)
        except FileNotFoundError:
            return True
        if not isinstance(settings, dict) or type(settings.get("enabled")) is not bool:
            raise ValueError("Background auto-detect settings are invalid.")
        return settings["enabled"]

    def _save_background_auto_detect(self, enabled):
        _atomic_write_json(
            self._background_auto_detect_settings_path(),
            {"enabled": bool(enabled)},
            prefix=".background-auto-detect-",
        )

    def _background_daemon_stop_path(self):
        return self.application_data_directory / "background_daemon.stop"

    def _start_background_daemon(self):
        self.application_data_directory.mkdir(parents=True, exist_ok=True)
        stop_path = self._background_daemon_stop_path()
        stop_requested = stop_path.exists()
        try:
            stop_path.unlink()
        except FileNotFoundError:
            pass

        process = getattr(self, "background_daemon_process", None)
        if process is not None and process.poll() is None:
            if stop_requested:
                self.after(500, self._restart_background_daemon_if_needed)
            return

        application_directory = _get_application_directory()
        if getattr(sys, "frozen", False):
            watcher = application_directory / "AchieveForgeWatcher.exe"
            if not watcher.is_file():
                raise ValueError(
                    "Could not find the packaged watcher:\n{}".format(watcher)
                )
            command = [str(watcher), "--daemon"]
        else:
            watcher = application_directory / "watcher.py"
            if not watcher.is_file():
                raise ValueError("Could not find the watcher helper:\n{}".format(watcher))
            python = Path(sys.executable).resolve()
            pythonw = python.with_name("pythonw.exe")
            if pythonw.is_file():
                python = pythonw
            command = [str(python), str(watcher), "--daemon"]

        options = {
            "cwd": str(application_directory),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.background_daemon_process = subprocess.Popen(command, **options)

    def _restart_background_daemon_if_needed(self):
        if not self.background_auto_detect:
            return
        process = getattr(self, "background_daemon_process", None)
        if process is not None and process.poll() is None:
            return
        try:
            self._start_background_daemon()
        except (OSError, ValueError) as error:
            messagebox.showerror(
                "Background Auto-Detect Error", str(error), parent=self
            )

    def _stop_background_daemon(self):
        self.application_data_directory.mkdir(parents=True, exist_ok=True)
        self._background_daemon_stop_path().write_text("stop\n", encoding="utf-8")

    def _on_background_auto_detect_change(self):
        requested_state = bool(self.background_auto_detect_switch.get())
        previous_state = self.background_auto_detect
        try:
            self._save_background_auto_detect(requested_state)
            if requested_state:
                self._start_background_daemon()
            else:
                self._stop_background_daemon()
        except (OSError, ValueError) as error:
            self.background_auto_detect = previous_state
            try:
                self._save_background_auto_detect(previous_state)
            except OSError as settings_error:
                logging.getLogger(__name__).error(
                    "Could not restore background auto-detect settings: %s",
                    settings_error,
                )
            if previous_state:
                self.background_auto_detect_switch.select()
            else:
                self.background_auto_detect_switch.deselect()
            self.background_auto_detect_switch.configure(
                text=self._background_auto_detect_label()
            )
            messagebox.showerror(
                "Background Auto-Detect Error", str(error), parent=self
            )
            return

        self.background_auto_detect = requested_state
        self.background_auto_detect_switch.configure(
            text=self._background_auto_detect_label()
        )

    def _load_games_library(self):
        library_path = self.application_data_directory / "games_library.json"
        try:
            with library_path.open("r", encoding="utf-8") as file:
                games = json.load(file)
        except FileNotFoundError:
            return []
        if not isinstance(games, list):
            raise ValueError(self._t("library_invalid"))
        for game in games:
            if not isinstance(game, dict) or any(
                not isinstance(game.get(key), str) or not game[key].strip()
                for key in ("name", "game_dir", "exe_name")
            ):
                raise ValueError(self._t("library_invalid"))
        for game in games:
            self._backup_game_config_if_missing(Path(game["game_dir"]))
        return [dict(game) for game in games]

    def _backup_game_config_if_missing(self, game_directory):
        central_path = _library_config_path(
            game_directory, self.application_data_directory
        )
        game_config_path = Path(game_directory) / "achievements.json"
        try:
            with game_config_path.open("r", encoding="utf-8") as file:
                config = json.load(file)
        except FileNotFoundError:
            return
        except (OSError, ValueError, json.JSONDecodeError) as error:
            logging.getLogger(__name__).warning(
                "Could not back up the game config from %s: %s",
                game_config_path,
                error,
            )
            return
        if not isinstance(config, dict):
            logging.getLogger(__name__).warning(
                "Could not back up the invalid game config from %s",
                game_config_path,
            )
            return
        try:
            with _config_write_lock(central_path):
                if not central_path.exists():
                    _atomic_write_json(
                        central_path, config, prefix=".library-config-"
                    )
        except OSError as error:
            logging.getLogger(__name__).warning(
                "Could not write the library config backup %s: %s",
                central_path,
                error,
            )

    def _save_games_library(self, games):
        if self.library_error is not None:
            raise ValueError(self._t("library_invalid")) from self.library_error
        library_path = self.application_data_directory / "games_library.json"
        _atomic_write_json(library_path, games, prefix=".games-library-")

    def _same_game_directory(self, first, second):
        return os.path.normcase(os.path.realpath(first)) == os.path.normcase(
            os.path.realpath(second)
        )

    def _upsert_library_game(self, game_directory, exe_name):
        if self.library_error is not None:
            raise ValueError(self._t("library_invalid")) from self.library_error
        game_directory = Path(game_directory).resolve()
        game = {
            "name": game_directory.name,
            "game_dir": str(game_directory),
            "exe_name": exe_name,
        }
        games = [
            item
            for item in self.games_library
            if not self._same_game_directory(item["game_dir"], game_directory)
        ]
        games.append(game)
        self._save_games_library(games)
        self.games_library = games
        self._backup_game_config_if_missing(game_directory)

    def _game_library_progress(self, game):
        game_directory = game["game_dir"]
        if (
            self.game_directory is not None
            and self._same_game_directory(game_directory, self.game_directory)
        ):
            achievements = self.achievements
        else:
            config_path = _library_config_path(
                game_directory, self.application_data_directory
            )
            if not config_path.is_file():
                config_path = Path(game_directory) / "achievements.json"
            try:
                with config_path.open("r", encoding="utf-8") as file:
                    data = json.load(file)
            except FileNotFoundError:
                return 0, 0
            except (OSError, json.JSONDecodeError):
                return None
            if not isinstance(data, dict) or not isinstance(data.get("achievements", []), list):
                return None
            achievements = data.get("achievements", [])
        total = len(achievements)
        unlocked = sum(
            1
            for achievement in achievements
            if isinstance(achievement, dict) and achievement.get("unlocked") is True
        )
        return unlocked, total

    def _render_library(self):
        for child in self.library_list.winfo_children():
            child.destroy()
        if not self.games_library:
            message = (
                self._t("library_progress_unavailable")
                if self.library_error is not None
                else self._t("library_empty")
            )
            ctk.CTkLabel(
                self.library_list,
                text=message,
                font=ctk.CTkFont(size=11),
                text_color="#9299A5",
                wraplength=175,
                **self._label_alignment(),
            ).grid(row=0, column=0, sticky="ew", padx=8, pady=12)
            return

        for index, game in enumerate(self.games_library):
            card = ctk.CTkFrame(
                self.library_list,
                fg_color="#202630",
                corner_radius=9,
                border_width=1,
                border_color="#303744",
            )
            card.grid(row=index, column=0, sticky="ew", padx=2, pady=4)
            card.grid_columnconfigure(0, weight=1)
            selected = (
                self.game_directory is not None
                and self._same_game_directory(game["game_dir"], self.game_directory)
            )
            select_button = ctk.CTkButton(
                card,
                text=format_text("{}\n{}".format(game["name"], game["exe_name"])),
                anchor="e" if self.language == "ar" else "w",
                height=46,
                fg_color="#30394A" if selected else "transparent",
                hover_color="#343D4C",
                text_color="#F0F2F6",
                command=lambda path=game["game_dir"]: self._load_library_game(path),
            )
            select_button.grid(row=0, column=0, sticky="ew", padx=(5, 0), pady=(5, 2))
            remove_button = ctk.CTkButton(
                card,
                text="x",
                width=24,
                height=24,
                corner_radius=6,
                fg_color="#572F37",
                hover_color="#713B46",
                command=lambda path=game["game_dir"]: self._remove_library_game(path),
            )
            remove_button.grid(row=0, column=1, sticky="ne", padx=(0, 5), pady=5)
            self._attach_tooltip(remove_button, "library_remove")

            progress = self._game_library_progress(game)
            if progress is None:
                progress_text = self._t("library_progress_unavailable")
                percentage = 0
                progress_value = 0
            else:
                unlocked, total = progress
                progress_value = unlocked / total if total else 0
                percentage = round(100 * progress_value)
                progress_text = self._t(
                    "library_progress",
                    unlocked=unlocked,
                    total=total,
                    percent=percentage,
                )
            ctk.CTkLabel(
                card,
                text=progress_text,
                font=ctk.CTkFont(size=10),
                text_color="#A3AAB6",
                **self._label_alignment(),
            ).grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 3))
            bar = ctk.CTkProgressBar(
                card,
                height=5,
                progress_color="#6D7CFF",
                fg_color="#303744",
            )
            bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))
            bar.set(progress_value)

    def _render_game_progress(self):
        total = len(self.achievements)
        unlocked = sum(
            1 for achievement in self.achievements
            if achievement.get("unlocked") is True
        )
        progress_value = unlocked / total if total else 0
        percentage = round(100 * progress_value)
        self.progress_percent_label.configure(
            text=self._t("game_progress_percent", percent=percentage)
        )
        self.progress_bar.set(progress_value)

        seconds = int(self.stats.get("total_playtime_seconds", 0))
        playtime = self._t(
            "playtime_format",
            hours=seconds // 3600,
            minutes=(seconds % 3600) // 60,
        )
        count = self._t(
            "game_progress_count",
            unlocked=unlocked,
            total=total,
        )
        self.progress_details_label.configure(
            text="{}   ·   {}".format(count, self._t("game_total_playtime", playtime=playtime))
        )

    def _condition_text(self, condition, part):
        return format_text(self._condition_raw(condition, part))

    def _condition_raw(self, condition, part):
        language = getattr(self, "language", "en")
        return TRANSLATIONS[language]["conditions"][condition][part]

    def _localized_category_values(self):
        return [
            format_text(TRANSLATIONS[self.language]["categories"][category])
            for category in CONDITION_CATEGORIES
        ]

    def _category_key_for_display(self, value):
        if value in CONDITION_CATEGORIES:
            return value
        for category in CONDITION_CATEGORIES:
            translated = TRANSLATIONS[self.language]["categories"][category]
            if value == format_text(translated):
                return category
        return getattr(self, "condition_category_key", "Playtime")

    def _condition_category_for_type(self, condition):
        for category, conditions in CONDITION_CATEGORIES.items():
            if condition in conditions:
                return category
        raise ValueError('Unsupported condition type: "{}".'.format(condition))

    def _localized_condition_values(self, category=None):
        conditions = (
            CONDITION_CATEGORIES[category]
            if category in CONDITION_CATEGORIES
            else CONDITION_TYPES
        )
        return [self._condition_text(condition, "name") for condition in conditions]

    def _condition_key_for_display(self, value, fallback=None):
        if value in CONDITION_TYPES:
            return value
        for condition in CONDITION_TYPES:
            if value == self._condition_text(condition, "name"):
                return condition
        return fallback or getattr(self, "condition_key", CONDITION_TYPES[0])

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=0, minsize=220)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(
            self,
            width=220,
            fg_color="#151A21",
            corner_radius=14,
            border_width=1,
            border_color="#2A313C",
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(12, 8), pady=12)
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            self.sidebar,
            text=self._t("library_heading"),
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#F0F2F6",
            **self._label_alignment(),
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=(14, 8))
        self.library_list = ctk.CTkScrollableFrame(
            self.sidebar,
            fg_color="transparent",
            scrollbar_button_color="#353D49",
            scrollbar_button_hover_color="#4A5565",
        )
        self.library_list.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 8))
        self.library_list.grid_columnconfigure(0, weight=1)

        self.main_area = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color="#353D49",
            scrollbar_button_hover_color="#4A5565",
        )
        self.main_area.grid(row=0, column=1, sticky="nsew", padx=(0, 12), pady=8)
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(5, weight=1, minsize=360)

        header = ctk.CTkFrame(self.main_area, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=28, pady=(8, 4))
        header.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header,
            text=APP_TITLE,
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color="#F3F4F6",
            **self._label_alignment(),
        )
        title.grid(row=0, column=0, sticky="ew")
        subtitle = ctk.CTkLabel(
            header,
            text=self._t("subtitle"),
            font=ctk.CTkFont(size=13),
            text_color="#9299A5",
            **self._label_alignment(),
        )
        subtitle.grid(
            row=1,
            column=0,
            sticky="e" if self.language == "ar" else "w",
            pady=(3, 0),
        )

        header_controls = ctk.CTkFrame(header, fg_color="transparent")
        header_controls.grid(row=0, column=1, rowspan=2, sticky="e", padx=(18, 0))
        language_values = [
            self._t("language_english"),
            self._t("language_arabic"),
        ]
        self.language_switch = ctk.CTkSegmentedButton(
            header_controls,
            values=language_values,
            command=self._on_language_change,
            height=30,
            width=126,
        )
        self.language_switch.set(
            self._t("language_arabic") if self.language == "ar" else self._t("language_english")
        )
        self.language_switch.grid(row=0, column=0, padx=(0, 8), pady=(0, 7))
        self._attach_tooltip(header_controls, "language")
        self.guide_button = ctk.CTkButton(
            header_controls,
            text=self._t("guide_button"),
            command=self._open_guide,
            height=30,
            width=150,
            corner_radius=8,
        )
        self.guide_button.grid(row=0, column=1, pady=(0, 7))
        self._attach_tooltip(self.guide_button, "guide")

        toggle_panel = ctk.CTkFrame(
            header_controls,
            fg_color="#1A1F27",
            corner_radius=14,
            border_width=1,
            border_color="#2A313C",
        )
        toggle_panel.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.enable_switch = ctk.CTkSwitch(
            toggle_panel,
            text=self._t("master_switch"),
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._on_toggle,
            progress_color="#6D7CFF",
            button_color="#E9EBF0",
            button_hover_color="#FFFFFF",
            text_color="#E8EAF0",
        )
        self.enable_switch.grid(row=0, column=0, padx=18, pady=16)
        self.background_auto_detect_switch = ctk.CTkSwitch(
            header_controls,
            text=self._background_auto_detect_label(),
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_background_auto_detect_change,
            progress_color="#6D7CFF",
            button_color="#E9EBF0",
            button_hover_color="#FFFFFF",
            text_color="#E8EAF0",
        )
        self.background_auto_detect_switch.grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )
        if self.background_auto_detect:
            self.background_auto_detect_switch.select()
        else:
            self.background_auto_detect_switch.deselect()

        directory_panel = self._panel(self.main_area, "game_directory")
        directory_panel.grid(row=1, column=0, sticky="ew", padx=28, pady=(0, 6))
        directory_panel.grid_columnconfigure(0, weight=1)
        directory_panel.grid_columnconfigure((1, 3, 4), weight=0)
        directory_panel.grid_columnconfigure(2, weight=1)
        self.directory_entry = ctk.CTkEntry(
            directory_panel,
            height=32,
            placeholder_text=self._t("game_folder_placeholder"),
            state="readonly",
            justify="left",
            fg_color="#11151B",
            border_color="#303744",
            text_color="#DCE0E8",
        )
        self.directory_entry.grid(row=1, column=0, sticky="ew", padx=(16, 10), pady=(0, 6))
        ctk.CTkButton(
            directory_panel,
            text=self._t("browse_game_folder"),
            height=32,
            width=150,
            corner_radius=9,
            command=self._browse_game_folder,
        ).grid(row=1, column=1, padx=(0, 10), pady=(0, 6))
        self.game_search_entry = ctk.CTkEntry(
            directory_panel,
            height=32,
            width=190,
            placeholder_text="Search game .exe or folder...",
            justify="left",
            fg_color="#11151B",
            border_color="#303744",
            text_color="#DCE0E8",
        )
        self.game_search_entry.grid(row=1, column=2, sticky="ew", padx=(0, 4), pady=(0, 6))
        self.game_search_entry.bind(
            "<Return>",
            lambda _event: self._search_game(),
        )
        self.game_search_button = ctk.CTkButton(
            directory_panel,
            text="🔍",
            width=40,
            height=32,
            corner_radius=8,
            command=self._search_game,
        )
        self.game_search_button.grid(row=1, column=3, padx=(0, 8), pady=(0, 6))
        self.shortcut_button = ctk.CTkButton(
            directory_panel,
            text=self._t("create_shortcut"),
            height=32,
            width=160,
            corner_radius=9,
            command=self._create_desktop_shortcut,
        )
        self.shortcut_button.grid(row=1, column=4, padx=(0, 16), pady=(0, 6))
        self._attach_tooltip(self.shortcut_button, "shortcut")

        notification_panel = self._panel(self.main_area, "notification_settings")
        notification_panel.grid(row=2, column=0, sticky="ew", padx=28, pady=(0, 6))
        notification_panel.grid_columnconfigure((0, 1, 2), weight=1)
        self.theme_menu = ctk.CTkOptionMenu(
            notification_panel,
            values=list(NOTIFICATION_THEMES),
            height=32,
            corner_radius=8,
            command=self._on_theme_change,
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
            state="disabled",
        )
        self.theme_menu.set(self.theme)
        self.theme_menu.grid(row=1, column=0, sticky="ew", padx=(16, 8), pady=(0, 6))
        self._attach_tooltip(self.theme_menu, "theme")
        self.sound_button = ctk.CTkButton(
            notification_panel,
            text=self._t("select_sound"),
            height=32,
            corner_radius=8,
            command=self._select_notification_sound,
            state="disabled",
        )
        self.sound_button.grid(row=1, column=1, sticky="ew", padx=8, pady=(0, 6))
        self._attach_tooltip(self.sound_button, "sound")
        self.test_notification_button = ctk.CTkButton(
            notification_panel,
            text=self._t("test_notification"),
            height=32,
            corner_radius=8,
            command=self._test_notification,
            state="disabled",
        )
        self.test_notification_button.grid(row=1, column=2, sticky="ew", padx=(8, 16), pady=(0, 6))
        self._attach_tooltip(self.test_notification_button, "test")

        form_panel = self._panel(self.main_area, "add_achievement")
        form_panel.grid(row=3, column=0, sticky="ew", padx=28, pady=(0, 6))
        form_panel.grid_columnconfigure((0, 1, 2), weight=1)

        self.title_entry = self._form_entry(form_panel, "achievement_title", 0, 0)
        self.description_entry = self._form_entry(form_panel, "description", 0, 1)
        self.title_entry.bind("<KeyRelease>", self._align_entry_text)
        self.description_entry.bind("<KeyRelease>", self._align_entry_text)

        self.condition_category_key = self._condition_category_for_type(self.condition_key)
        self.second_condition_category_key = self._condition_category_for_type(
            self.second_condition_key
        )
        for column, label_key in enumerate(("category", "condition_type", "condition_value")):
            ctk.CTkLabel(
                form_panel,
                text=self._t(label_key),
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#B4BBC7",
                **self._label_alignment(),
            ).grid(
                row=3,
                column=column,
                sticky="ew",
                padx=(16 if column == 0 else 8, 16 if column == 2 else 8),
                pady=(5, 2),
            )

        self.category_menu = ctk.CTkOptionMenu(
            form_panel,
            values=self._localized_category_values(),
            height=30,
            corner_radius=8,
            command=self._on_category_change,
            anchor="e" if self.language == "ar" else "w",
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
        )
        self.category_menu.set(
            format_text(TRANSLATIONS[self.language]["categories"][self.condition_category_key])
        )
        self.category_menu.grid(row=4, column=0, sticky="ew", padx=(16, 8), pady=(0, 4))
        self.condition_menu = ctk.CTkOptionMenu(
            form_panel,
            values=self._localized_condition_values(self.condition_category_key),
            height=30,
            corner_radius=8,
            command=self._on_condition_change,
            anchor="e" if self.language == "ar" else "w",
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
        )
        self.condition_menu.set(self._condition_text(self.condition_key, "name"))
        self.condition_menu.grid(row=4, column=1, sticky="ew", padx=8, pady=(0, 4))
        self._attach_tooltip(self.condition_menu, "condition")
        self.condition_entry = ctk.CTkEntry(
            form_panel,
            height=30,
            corner_radius=8,
            placeholder_text=self._condition_text(self.condition_key, "hint"),
            justify="left",
            fg_color="#11151B",
            border_color="#303744",
            text_color="#E8EAF0",
        )
        self.condition_entry.grid(row=4, column=2, sticky="ew", padx=(8, 16), pady=(0, 4))
        self.condition_entry.bind("<KeyRelease>", self._align_entry_text)
        self.condition_info_box = ctk.CTkFrame(
            form_panel,
            fg_color="#151A21",
            corner_radius=9,
            border_width=1,
            border_color="#303744",
        )
        self.condition_info_box.grid(
            row=5,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=16,
            pady=(2, 6),
        )
        self.condition_info_box.grid_columnconfigure((0, 1, 2), weight=1)
        for column, label_key in enumerate(("what_it_does", "input_format", "example")):
            ctk.CTkLabel(
                self.condition_info_box,
                text=self._t(label_key),
                font=ctk.CTkFont(size=10, weight="bold"),
                text_color="#9299A5",
                **self._label_alignment(),
            ).grid(row=0, column=column, sticky="ew", padx=10, pady=(5, 0))
        self.condition_what_label = ctk.CTkLabel(
            self.condition_info_box,
            text=self._condition_text(self.condition_key, "what"),
            font=ctk.CTkFont(size=10),
            text_color="#D0D5DE",
            **self._label_alignment(),
            wraplength=390,
        )
        self.condition_what_label.grid(row=1, column=0, sticky="new", padx=10, pady=(0, 6))
        self.condition_hint_label = ctk.CTkLabel(
            self.condition_info_box,
            text=self._condition_text(self.condition_key, "format"),
            font=ctk.CTkFont(size=10),
            text_color="#A3AAB6",
            **self._label_alignment(),
            wraplength=390,
        )
        self.condition_hint_label.grid(row=1, column=1, sticky="new", padx=10, pady=(0, 6))
        self.condition_format_label = ctk.CTkLabel(
            self.condition_info_box,
            text=self._condition_text(self.condition_key, "example"),
            font=ctk.CTkFont(size=10),
            text_color="#777F8D",
            **self._label_alignment(),
            wraplength=390,
        )
        self.condition_format_label.grid(row=1, column=2, sticky="new", padx=10, pady=(0, 6))
        self.condition_badge_label = ctk.CTkLabel(
            self.condition_info_box,
            text=self._condition_scope_text(self.condition_key),
            fg_color="#30394A",
            text_color="#C5CEFF",
            corner_radius=6,
            font=ctk.CTkFont(size=10, weight="bold"),
            padx=8,
            pady=3,
        )
        self.condition_badge_label.grid(
            row=2,
            column=0,
            sticky="e" if self.language == "ar" else "w",
            padx=10,
            pady=(0, 6),
        )
        self.compound_variable = tk.BooleanVar(value=self.compound_enabled)
        self.compound_checkbox = ctk.CTkCheckBox(
            form_panel,
            text=self._t("combine_condition"),
            command=self._on_compound_toggle,
            variable=self.compound_variable,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#D0D5DE",
            fg_color="#5969D9",
            hover_color="#7482F0",
            checkbox_width=18,
            checkbox_height=18,
        )
        self.compound_checkbox.grid(
            row=6, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 6)
        )
        self.compound_row = ctk.CTkFrame(form_panel, fg_color="transparent")
        self.compound_row.grid_columnconfigure((0, 1, 2, 3), weight=1)
        for column, label_key in enumerate(
            ("compound_operator", "category", "condition_type", "condition_value")
        ):
            ctk.CTkLabel(
                self.compound_row,
                text=self._t(label_key),
                font=ctk.CTkFont(size=10, weight="bold"),
                text_color="#9299A5",
                **self._label_alignment(),
            ).grid(row=0, column=column, sticky="ew", padx=4, pady=(0, 2))
        self.compound_operator_menu = ctk.CTkOptionMenu(
            self.compound_row,
            values=[self._t("condition_and"), self._t("condition_or")],
            command=self._on_compound_operator_change,
            height=29,
            corner_radius=7,
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
        )
        self.compound_operator_menu.set(
            self._t("condition_or" if self.compound_op == "OR" else "condition_and")
        )
        self.compound_operator_menu.grid(row=1, column=0, sticky="ew", padx=4)
        self.second_category_menu = ctk.CTkOptionMenu(
            self.compound_row,
            values=self._localized_category_values(),
            command=self._on_second_category_change,
            height=29,
            corner_radius=7,
            anchor="e" if self.language == "ar" else "w",
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
        )
        self.second_category_menu.set(
            format_text(
                TRANSLATIONS[self.language]["categories"][
                    self.second_condition_category_key
                ]
            )
        )
        self.second_category_menu.grid(row=1, column=1, sticky="ew", padx=4)
        self.second_condition_menu = ctk.CTkOptionMenu(
            self.compound_row,
            values=self._localized_condition_values(self.second_condition_category_key),
            command=self._on_second_condition_change,
            height=29,
            corner_radius=7,
            anchor="e" if self.language == "ar" else "w",
            fg_color="#252B35",
            button_color="#343C49",
            button_hover_color="#454F60",
            dropdown_fg_color="#202630",
        )
        self.second_condition_menu.set(self._condition_text(self.second_condition_key, "name"))
        self.second_condition_menu.grid(row=1, column=2, sticky="ew", padx=4)
        self.second_condition_entry = ctk.CTkEntry(
            self.compound_row,
            height=29,
            corner_radius=7,
            placeholder_text=self._condition_text(self.second_condition_key, "hint"),
            justify="left",
            fg_color="#11151B",
            border_color="#303744",
            text_color="#E8EAF0",
        )
        self.second_condition_entry.grid(row=1, column=3, sticky="ew", padx=4)
        self.second_condition_entry.bind("<KeyRelease>", self._align_entry_text)
        if self.compound_enabled:
            self.compound_row.grid(
                row=7, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 6)
            )
        self.select_icon_button = ctk.CTkButton(
            form_panel,
            text=self._t("select_icon"),
            height=30,
            corner_radius=8,
            command=self._select_achievement_icon,
            state="disabled",
        )
        self.select_icon_button.grid(row=8, column=0, sticky="ew", padx=(16, 8), pady=(0, 6))
        self._attach_tooltip(self.select_icon_button, "icon")
        ctk.CTkButton(
            form_panel,
            text=self._t("add_achievement_button"),
            height=30,
            corner_radius=9,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._add_achievement,
        ).grid(row=8, column=1, columnspan=2, sticky="ew", padx=(8, 16), pady=(0, 6))
        self._on_condition_change(self.condition_key)
        self._on_second_condition_change(self._condition_text(self.second_condition_key, "name"))

        self.progress_panel = self._panel(self.main_area, "game_progress_heading")
        self.progress_panel.grid(row=4, column=0, sticky="ew", padx=28, pady=(0, 6))
        self.progress_panel.grid_columnconfigure(0, weight=1)
        self.progress_percent_label = ctk.CTkLabel(
            self.progress_panel,
            text=self._t("game_progress_percent", percent=0),
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#F0F2F6",
            **self._label_alignment(),
        )
        self.progress_percent_label.grid(
            row=1, column=0, sticky="ew", padx=16, pady=(3, 5)
        )
        self.progress_bar = ctk.CTkProgressBar(
            self.progress_panel,
            height=10,
            progress_color="#6D7CFF",
            fg_color="#303744",
        )
        self.progress_bar.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 6))
        self.progress_bar.set(0)
        self.progress_details_label = ctk.CTkLabel(
            self.progress_panel,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#A3AAB6",
            **self._label_alignment(),
        )
        self.progress_details_label.grid(
            row=3, column=0, sticky="ew", padx=16, pady=(0, 8)
        )
        list_panel = self._panel(self.main_area, "achievements")
        list_panel.grid(row=5, column=0, sticky="nsew", padx=28, pady=(0, 6))
        list_panel.grid_columnconfigure(0, weight=1)
        list_panel.grid_rowconfigure(1, weight=1, minsize=320)
        self.count_label = ctk.CTkLabel(
            list_panel, text=self._t("count_many", count=0), font=ctk.CTkFont(size=12),
            text_color="#9299A5",
            **self._label_alignment(),
        )
        self.count_label.grid(
            row=0, column=2, sticky="e" if self.language == "ar" else "w",
            padx=16, pady=(0, 8)
        )
        self.achievement_list = ctk.CTkScrollableFrame(
            list_panel,
            height=320,
            fg_color="transparent",
            scrollbar_button_color="#353D49",
            scrollbar_button_hover_color="#4A5565",
        )
        self.achievement_list.grid(row=1, column=0, columnspan=3, sticky="nsew", padx=10)
        self.achievement_list.grid_columnconfigure(0, weight=1)

        footer = ctk.CTkLabel(
            self.main_area,
            textvariable=self.status_text,
            font=ctk.CTkFont(size=11),
            text_color="#9299A5",
            **self._label_alignment(),
        )
        footer.grid(row=6, column=0, sticky="ew", padx=30, pady=(0, 4))

    def _panel(self, parent, heading_key):
        panel = ctk.CTkFrame(
            parent,
            fg_color="#1A1F27",
            corner_radius=14,
            border_width=1,
            border_color="#2A313C",
        )
        panel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            panel,
            text=self._t(heading_key),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#858E9D",
            **self._label_alignment(),
        ).grid(
            row=0,
            column=0,
            columnspan=2 if heading_key == "achievements" else 3,
            sticky="ew",
            padx=16,
            pady=(6, 4),
        )
        return panel

    def _form_entry(self, parent, label_key, row, column):
        left_pad = 16 if column == 0 else 8
        right_pad = 8 if column == 0 else 16
        label = self._t(label_key)
        ctk.CTkLabel(
            parent,
            text=label,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#B4BBC7",
            **self._label_alignment(),
        ).grid(row=1, column=column, sticky="ew", padx=(left_pad, right_pad), pady=(2, 2))
        entry = ctk.CTkEntry(
            parent,
            height=30,
            corner_radius=8,
            placeholder_text=label,
            justify="left",
            fg_color="#11151B",
            border_color="#303744",
            text_color="#E8EAF0",
        )
        entry.grid(row=2, column=column, sticky="ew", padx=(left_pad, right_pad), pady=(0, 4))
        return entry

    def _condition_scope_text(self, condition):
        scope_key = (
            "game_specific"
            if condition in GAME_SPECIFIC_CONDITIONS
            else "universal"
        )
        return self._t(scope_key)

    def _on_category_change(self, category):
        category = self._category_key_for_display(category)
        self.condition_category_key = category
        conditions = CONDITION_CATEGORIES[category]
        if self.condition_key not in conditions:
            self.condition_key = conditions[0]
        self.condition_menu.configure(values=self._localized_condition_values(category))
        self.condition_menu.set(self._condition_text(self.condition_key, "name"))
        self._on_condition_change(self.condition_key)

    def _on_condition_change(self, condition):
        condition = self._condition_key_for_display(condition)
        self.condition_key = condition
        self.condition_category_key = self._condition_category_for_type(condition)
        self.condition_menu.configure(
            values=self._localized_condition_values(self.condition_category_key)
        )
        self.condition_entry.configure(
            placeholder_text=self._condition_text(condition, "hint")
        )
        self.condition_hint_label.configure(
            text=self._condition_text(condition, "format")
        )
        self.condition_what_label.configure(
            text=self._condition_text(condition, "what")
        )
        self.condition_format_label.configure(
            text=self._condition_text(condition, "example")
        )
        self.condition_badge_label.configure(
            text=self._condition_scope_text(condition)
        )
        if condition in NO_VALUE_CONDITIONS:
            self.condition_entry.delete(0, "end")
            self.condition_entry.configure(state="disabled")
        else:
            self.condition_entry.configure(state="normal")

    def _on_second_category_change(self, category):
        category = self._category_key_for_display(category)
        self.second_condition_category_key = category
        conditions = CONDITION_CATEGORIES[category]
        if self.second_condition_key not in conditions:
            self.second_condition_key = conditions[0]
        self.second_condition_menu.configure(
            values=self._localized_condition_values(category)
        )
        self.second_condition_menu.set(
            self._condition_text(self.second_condition_key, "name")
        )
        self._on_second_condition_change(self.second_condition_key)

    def _on_second_condition_change(self, condition):
        condition = self._condition_key_for_display(
            condition, fallback=self.second_condition_key
        )
        self.second_condition_key = condition
        self.second_condition_category_key = self._condition_category_for_type(condition)
        self.second_condition_entry.configure(
            placeholder_text=self._condition_text(condition, "hint")
        )
        if condition in NO_VALUE_CONDITIONS:
            self.second_condition_entry.delete(0, "end")
            self.second_condition_entry.configure(state="disabled")
        else:
            self.second_condition_entry.configure(state="normal")

    def _on_compound_operator_change(self, operator):
        self.compound_op = (
            "OR"
            if operator in ("OR", self._t("condition_or"))
            else "AND"
        )

    def _on_compound_toggle(self):
        self.compound_enabled = bool(self.compound_checkbox.get())
        if self.compound_enabled:
            self.compound_row.grid(
                row=7, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 6)
            )
        else:
            self.compound_row.grid_remove()

    def _set_status(self, key, **values):
        self.status_key = key
        self.status_args = values
        self.status_text.set(self._t(key, **values))

    def _show_dialog(self, kind, title_key, message_key, **values):
        title = self._t(title_key)
        message = self._t(message_key, **values)
        getattr(messagebox, kind)(title, message)

    def _attach_tooltip(self, widget, key):
        widget.bind(
            "<Enter>",
            lambda _event, target=widget, tooltip_key=key: self._show_tooltip(
                target, tooltip_key
            ),
            add="+",
        )
        widget.bind(
            "<Leave>",
            lambda _event, target=widget: self._hide_tooltip(target),
            add="+",
        )

    def _show_tooltip(self, widget, key):
        self._hide_tooltip(widget)
        tooltip = tk.Toplevel(self)
        tooltip.wm_overrideredirect(True)
        tooltip.attributes("-topmost", True)
        text = format_text(TRANSLATIONS[self.language]["tooltips"][key])
        tk.Label(
            tooltip,
            text=text,
            bg="#252B35",
            fg="#F0F2F6",
            padx=8,
            pady=5,
            font=("Segoe UI", 9),
            **self._label_alignment(),
            wraplength=320,
        ).pack()
        tooltip.update_idletasks()
        x = widget.winfo_rootx()
        y = widget.winfo_rooty() + widget.winfo_height() + 4
        tooltip.geometry("+{}+{}".format(x, y))
        self.tooltip_windows[widget] = tooltip

    def _hide_tooltip(self, widget):
        tooltip = self.tooltip_windows.pop(widget, None)
        if tooltip is not None and tooltip.winfo_exists():
            tooltip.destroy()

    def _on_language_change(self, selection):
        language = "ar" if selection == self._t("language_arabic") else "en"
        if language == self.language:
            return
        if self.game_directory is not None:
            try:
                if not self._save_game_data(language=language):
                    self.language_switch.set(
                        self._t("language_arabic") if self.language == "ar"
                        else self._t("language_english")
                    )
                    return
            except (OSError, ValueError) as error:
                self._show_dialog(
                    "showerror",
                    "dialog_save_error",
                    "msg_save_config_error",
                    error=error,
                )
                self.language_switch.set(
                    self._t("language_arabic") if self.language == "ar"
                    else self._t("language_english")
                )
                return
        self.language = language
        self._refresh_ui_language()

    def _refresh_ui_language(self):
        title_value = self.title_entry.get() if hasattr(self, "title_entry") else ""
        description_value = (
            self.description_entry.get() if hasattr(self, "description_entry") else ""
        )
        condition_value = (
            self.condition_entry.get() if hasattr(self, "condition_entry") else ""
        )
        second_condition_value = (
            self.second_condition_entry.get()
            if hasattr(self, "second_condition_entry")
            else ""
        )
        self.compound_enabled = (
            bool(self.compound_checkbox.get())
            if hasattr(self, "compound_checkbox")
            else bool(getattr(self, "compound_enabled", False))
        )
        for tooltip in self.tooltip_windows.values():
            if tooltip.winfo_exists():
                tooltip.destroy()
        self.tooltip_windows.clear()
        for child in self.winfo_children():
            child.destroy()
        self._build_ui()
        self.title_entry.insert(0, title_value)
        self.description_entry.insert(0, description_value)
        if self.condition_key not in NO_VALUE_CONDITIONS:
            self.condition_entry.insert(0, condition_value)
        if self.second_condition_key not in NO_VALUE_CONDITIONS:
            self.second_condition_entry.insert(0, second_condition_value)
        for entry in (
            self.title_entry,
            self.description_entry,
            self.condition_entry,
            self.second_condition_entry,
        ):
            self._set_entry_direction(entry)
        if self.game_directory is not None:
            self.directory_entry.configure(state="normal")
            self.directory_entry.insert(0, str(self.game_directory))
            self.directory_entry.configure(state="readonly")
            self.theme_menu.set(self.theme)
        self._set_notification_controls(self.game_directory is not None)
        self._set_switch(self.enabled)
        if self.pending_icon_path is not None:
            self.select_icon_button.configure(
                text=self._t(
                    "select_icon_named",
                    name=Path(self.pending_icon_path).name,
                )
            )
        self._render_achievements()
        self._set_status(self.status_key, **self.status_args)
        if self.guide_window is not None and self.guide_window.winfo_exists():
            self._render_guide()

    def _open_guide(self):
        if self.guide_window is not None and self.guide_window.winfo_exists():
            self.guide_window.lift()
            return
        self.guide_window = ctk.CTkToplevel(self)
        self.guide_window.title(self._t("guide_title"))
        self.guide_window.geometry("720x620")
        self.guide_window.minsize(620, 520)
        self.guide_window.transient(self)
        self.guide_window.protocol("WM_DELETE_WINDOW", self._close_guide)
        self._render_guide()
        self.guide_window.grab_set()

    def _close_guide(self):
        if self.guide_window is not None:
            self.guide_window.destroy()
            self.guide_window = None

    def _render_guide(self):
        for child in self.guide_window.winfo_children():
            child.destroy()
        self.guide_window.title(self._t("guide_title"))
        self.guide_window.grid_columnconfigure(0, weight=1)
        self.guide_window.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            self.guide_window,
            text=self._t("guide_title"),
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#F3F4F6",
            **self._label_alignment(),
        ).grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 10))
        guide = ctk.CTkScrollableFrame(
            self.guide_window,
            fg_color="transparent",
            scrollbar_button_color="#353D49",
            scrollbar_button_hover_color="#4A5565",
        )
        guide.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        guide.grid_columnconfigure(0, weight=1)

        self._guide_section(guide, 0, "guide_quick_start")
        steps = TRANSLATIONS[self.language]["guide_steps"]
        for index, step in enumerate(steps, 1):
            self._guide_card(
                guide,
                index,
                format_text("{}. {}".format(index, step)),
            )

        section_row = len(steps) + 1
        self._guide_section(guide, section_row, "guide_conditions")
        row = section_row + 1
        for category, conditions in CONDITION_CATEGORIES.items():
            self._guide_category_heading(guide, row, category)
            row += 1
            for condition in conditions:
                self._guide_condition_card(guide, row, condition)
                row += 1
        self._guide_card(guide, row, format_text(self._t("guide_scope_note")))
        row += 1

        self._guide_section(guide, row, "guide_extra")
        row += 1
        for item in TRANSLATIONS[self.language]["guide_extra_items"]:
            self._guide_card(guide, row, format_text("• " + item))
            row += 1
        ctk.CTkLabel(
            guide,
            text=self._t("guide_section_tip"),
            font=ctk.CTkFont(size=11, slant="italic"),
            text_color="#9299A5",
            **self._label_alignment(),
            wraplength=650,
        ).grid(row=row, column=0, sticky="ew", padx=8, pady=(8, 14))

    def _guide_section(self, parent, row, key):
        ctk.CTkLabel(
            parent,
            text=self._t(key),
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#AFC2FF",
            **self._label_alignment(),
        ).grid(row=row, column=0, sticky="ew", padx=6, pady=(12, 6))

    def _guide_category_heading(self, parent, row, category):
        card = ctk.CTkFrame(
            parent,
            fg_color="#252B35",
            corner_radius=8,
            border_width=1,
            border_color="#3A4351",
        )
        card.grid(row=row, column=0, sticky="ew", padx=4, pady=(10, 4))
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card,
            text=format_text(TRANSLATIONS[self.language]["categories"][category]),
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#C5CEFF",
            **self._label_alignment(),
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 2))
        ctk.CTkLabel(
            card,
            text=format_text(
                TRANSLATIONS[self.language]["category_descriptions"][category]
            ),
            font=ctk.CTkFont(size=11),
            text_color="#A3AAB6",
            **self._label_alignment(),
            wraplength=640,
        ).grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

    def _guide_card(self, parent, row, text):
        card = ctk.CTkFrame(
            parent,
            fg_color="#1A1F27",
            corner_radius=9,
            border_width=1,
            border_color="#303744",
        )
        card.grid(row=row, column=0, sticky="ew", padx=4, pady=3)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card,
            text=text,
            font=ctk.CTkFont(size=12),
            text_color="#D0D5DE",
            **self._label_alignment(),
            wraplength=640,
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=10)

    def _guide_condition_card(self, parent, row, condition):
        card = ctk.CTkFrame(
            parent,
            fg_color="#1A1F27",
            corner_radius=9,
            border_width=1,
            border_color="#303744",
        )
        card.grid(row=row, column=0, sticky="ew", padx=4, pady=4)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            card,
            text=self._condition_text(condition, "name"),
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#F0F2F6",
            **self._label_alignment(),
        ).grid(row=0, column=0, sticky="ew", padx=12, pady=(9, 3))
        ctk.CTkLabel(
            card,
            text=self._condition_scope_text(condition),
            fg_color="#30394A",
            text_color="#C5CEFF",
            corner_radius=6,
            font=ctk.CTkFont(size=10, weight="bold"),
            padx=8,
            pady=3,
        ).grid(row=0, column=1, sticky="e", padx=12, pady=(7, 3))
        guide_rows = (
            ("guide_condition_what", "what"),
            ("guide_condition_format", "format"),
            ("guide_condition_example", "example"),
        )
        for index, (template_key, detail_key) in enumerate(guide_rows, 1):
            detail = TRANSLATIONS[self.language]["conditions"][condition][detail_key]
            text = self._t(
                template_key,
                **{detail_key: detail},
            )
            ctk.CTkLabel(
                card,
                text=text,
                font=ctk.CTkFont(size=11),
                text_color="#B7BFCC",
                **self._label_alignment(),
                wraplength=640,
            ).grid(row=index, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 4))
        card.grid_rowconfigure(3, pad=5)

    def _align_entry_text(self, event):
        self._set_entry_direction(event.widget)

    @staticmethod
    def _set_entry_direction(entry):
        entry.configure(justify="right" if _contains_arabic(entry.get()) else "left")

    def _set_notification_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        self.theme_menu.configure(state=state)
        self.sound_button.configure(state=state)
        self.test_notification_button.configure(state=state)
        self.select_icon_button.configure(state=state)

    def _copy_game_asset(self, selected_path, prefix):
        game_directory = self.game_directory.resolve()
        asset_directory = game_directory / ASSET_DIRECTORY
        asset_directory.mkdir(parents=True, exist_ok=True)
        resolved_asset_directory = _resolve_game_relative_path(game_directory, ASSET_DIRECTORY)
        if resolved_asset_directory is None or not resolved_asset_directory.is_dir():
            raise ValueError("The notification asset directory must be inside the game folder.")

        source = Path(selected_path)
        destination = resolved_asset_directory / "{}-{}{}".format(
            prefix,
            uuid.uuid4().hex,
            source.suffix.lower(),
        )
        shutil.copy2(source, destination)
        relative_path = Path(ASSET_DIRECTORY, destination.name).as_posix()
        return relative_path, destination

    def _select_notification_sound(self):
        if self.game_directory is None:
            self._show_dialog(
                "showwarning", "dialog_game_folder_required", "msg_choose_folder_first"
            )
            return
        selected = filedialog.askopenfilename(
            title=self._t("dialog_select_notification_sound"),
            filetypes=((self._t("filetype_audio"), "*.mp3 *.wav"),),
        )
        if not selected:
            return
        if Path(selected).suffix.lower() not in (".mp3", ".wav"):
            self._show_dialog("showerror", "dialog_invalid_sound", "msg_invalid_sound")
            return

        try:
            relative_path, destination = self._copy_game_asset(selected, "notification")
            if not self._save_game_data(sound_path=relative_path):
                destination.unlink()
                return
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror", "dialog_sound_save_error", "msg_sound_save_error", error=error
            )
            return

        self.sound_path = relative_path
        self._set_status("status_sound_saved")

    def _select_achievement_icon(self):
        if self.game_directory is None:
            self._show_dialog(
                "showwarning", "dialog_game_folder_required", "msg_choose_folder_first"
            )
            return
        selected = filedialog.askopenfilename(
            title=self._t("dialog_select_icon"),
            filetypes=((self._t("filetype_images"), "*.png *.jpg *.jpeg"),),
        )
        if not selected:
            return
        if Path(selected).suffix.lower() not in (".png", ".jpg", ".jpeg"):
            self._show_dialog("showerror", "dialog_invalid_icon", "msg_invalid_icon")
            return

        try:
            with Image.open(selected) as image:
                image.verify()
            self.pending_icon_path, _destination = self._copy_game_asset(selected, "icon")
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror", "dialog_icon_save_error", "msg_icon_save_error", error=error
            )
            return

        self.select_icon_button.configure(
            text=self._t("select_icon_named", name=Path(selected).name)
        )
        self._set_status("status_icon_selected")

    def _on_theme_change(self, theme):
        if theme == self.theme:
            return
        try:
            if not self._save_game_data(theme=theme):
                self.theme_menu.set(self.theme)
                return
        except (OSError, ValueError) as error:
            self.theme_menu.set(self.theme)
            self._show_dialog(
                "showerror", "dialog_theme_save_error", "msg_theme_save_error", error=error
            )
            return
        self.theme = theme
        self._set_status("status_theme", theme=theme)

    def _test_notification(self):
        if self.game_directory is None:
            self._show_dialog(
                "showwarning", "dialog_game_folder_required", "msg_choose_folder_first"
            )
            return

        application_directory = _get_application_directory()
        if getattr(sys, "frozen", False):
            watcher = application_directory / "AchieveForgeWatcher.exe"
            command = [str(watcher), "--game-dir", str(self.game_directory.resolve()), "--test"]
            if not watcher.is_file():
                self._show_dialog(
                    "showerror",
                    "dialog_watcher_missing",
                    "msg_watcher_missing_exe",
                    path=watcher,
                )
                return
        else:
            watcher = application_directory / "watcher.py"
            if not watcher.is_file():
                self._show_dialog(
                    "showerror",
                    "dialog_watcher_missing",
                    "msg_watcher_missing_script",
                    path=watcher,
                )
                return
            python = Path(sys.executable).resolve()
            pythonw = python.with_name("pythonw.exe")
            if python.name.lower() != "pythonw.exe" and pythonw.is_file():
                python = pythonw
            command = [
                str(python),
                str(watcher),
                "--game-dir",
                str(self.game_directory.resolve()),
                "--test",
            ]

        try:
            subprocess.Popen(command, cwd=str(application_directory))
        except OSError as error:
            self._show_dialog(
                "showerror", "dialog_test_error", "msg_test_error", error=error
            )

    def _browse_game_folder(self):
        selected = filedialog.askdirectory(title=self._t("dialog_select_folder"))
        if not selected:
            return

        self._select_game_folder(Path(selected).resolve())

    def _search_game(self):
        query = self.game_search_entry.get().strip()
        if not query or self.game_search_active:
            return

        self.game_search_active = True
        self.game_search_button.configure(state="disabled")

        def search():
            try:
                result = find_game_installation(query)
            except OSError as error:
                self.game_search_results.put((None, error))
            else:
                self.game_search_results.put((result, None))

        threading.Thread(target=search, daemon=True).start()
        self.after(100, self._finish_game_search)

    def _finish_game_search(self):
        try:
            result, error = self.game_search_results.get_nowait()
        except queue.Empty:
            self.after(100, self._finish_game_search)
            return

        self.game_search_active = False
        self.game_search_button.configure(state="normal")
        if error is not None:
            messagebox.showerror("Game Search Failed", str(error), parent=self)
        elif result is None:
            messagebox.showerror(
                "Game Not Found",
                "Could not find the game file name you entered. Please enter the correct file name.",
                parent=self,
            )
        else:
            self._select_game_folder(result)

    def _load_library_game(self, game_directory):
        self._select_game_folder(Path(game_directory).resolve())

    def _select_game_folder(self, folder):
        try:
            executables = sorted(
                (
                    item
                    for item in folder.iterdir()
                    if item.is_file() and item.suffix.lower() == ".exe"
                ),
                key=lambda item: item.name.lower(),
            )
        except OSError as error:
            self._show_dialog(
                "showerror", "dialog_folder_error", "msg_folder_error", error=error
            )
            return
        if not executables:
            self._show_dialog(
                "showerror", "dialog_invalid_game_folder", "msg_invalid_game_folder"
            )
            return

        self.game_directory = folder
        previous_language = self.language
        self.directory_entry.configure(state="normal")
        self.directory_entry.delete(0, "end")
        self.directory_entry.insert(0, str(folder))
        self.directory_entry.configure(state="readonly")
        try:
            self._load_game_data()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.game_directory = None
            self.directory_entry.configure(state="normal")
            self.directory_entry.delete(0, "end")
            self.directory_entry.configure(state="readonly")
            self._set_notification_controls(False)
            self._show_dialog(
                "showerror",
                "dialog_data_error",
                "msg_data_error",
                error=error,
            )
            self._set_status("status_load_failed")
            return

        try:
            self._upsert_library_game(folder, executables[0].name)
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror",
                "dialog_library_error",
                "library_save_error",
                error=error,
            )

        if self.language != previous_language:
            self._refresh_ui_language()
        self.pending_icon_path = None
        self.select_icon_button.configure(text=self._t("select_icon"))
        self.theme_menu.set(self.theme)
        self._set_notification_controls(True)
        self._set_switch(self.enabled)
        self._render_achievements()
        self._set_status("status_loaded", folder=folder)

    def _remove_library_game(self, game_directory):
        games = [
            game
            for game in self.games_library
            if not self._same_game_directory(game["game_dir"], game_directory)
        ]
        if len(games) == len(self.games_library):
            return
        try:
            self._save_games_library(games)
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror",
                "dialog_library_error",
                "library_save_error",
                error=error,
            )
            return
        self.games_library = games
        self._render_library()

    def _load_game_data(self):
        data_file = self.game_directory / "achievements.json"
        central_file = _library_config_path(
            self.game_directory, self.application_data_directory
        )
        config_file = central_file if central_file.is_file() else data_file
        if not config_file.exists():
            self.achievements = []
            self.baseline_achievements = []
            self.baseline_game_achievements = []
            self.enabled = False
            self.theme = "Steam"
            self.sound_path = None
            self.stats = {
                key: value.copy() if isinstance(value, (list, dict)) else value
                for key, value in DEFAULT_STATS.items()
            }
            self.language = getattr(self, "language", "en")
            return

        with config_file.open("r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError("achievements.json must contain a JSON object.")

        theme = data.get("theme", "Steam")
        if not isinstance(theme, str) or theme not in NOTIFICATION_THEMES:
            raise ValueError('The "theme" field must be "Steam", "PS5", or "Xbox".')
        language = data.get("language", "en")
        if not isinstance(language, str) or language not in LANGUAGES:
            raise ValueError('The "language" field must be "en" or "ar".')
        sound_path = data.get("sound_path")
        if sound_path is not None and _resolve_game_relative_path(self.game_directory, sound_path) is None:
            raise ValueError('The "sound_path" field must be a relative path inside the game folder.')
        stats = data.get("stats", {})
        if not isinstance(stats, dict):
            raise ValueError('The "stats" field must be a JSON object.')
        total_playtime = stats.get("total_playtime_seconds", 0)
        sessions_played = stats.get("sessions_played", 0)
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
        if type(sessions_played) is not int or sessions_played < 0:
            raise ValueError('"stats.sessions_played" must be a non-negative integer.')
        stats = dict(stats)
        for key, value in DEFAULT_STATS.items():
            if key not in stats:
                stats[key] = value.copy() if isinstance(value, (list, dict)) else value

        achievements = data.get("achievements", [])
        if not isinstance(achievements, list):
            raise ValueError('The "achievements" field must be a JSON array.')
        for achievement in achievements:
            if not isinstance(achievement, dict):
                raise ValueError("Each achievement must be a JSON object.")
            for key in ("id", "title", "description", "condition_type", "condition_value"):
                if not isinstance(achievement.get(key), str):
                    raise ValueError('Each achievement must have a string "{}" field.'.format(key))
            if achievement["condition_type"] not in CONDITION_TYPES:
                raise ValueError(
                    'Unsupported condition type: "{}".'.format(
                        achievement["condition_type"]
                    )
                )
            compound_op = achievement.get("compound_op", "NONE")
            if compound_op not in ("NONE", "AND", "OR"):
                raise ValueError('The "compound_op" field must be "NONE", "AND", or "OR".')
            if compound_op in ("AND", "OR"):
                if (
                    not isinstance(achievement.get("second_condition_type"), str)
                    or achievement["second_condition_type"] not in CONDITION_TYPES
                    or not isinstance(achievement.get("second_condition_value"), str)
                ):
                    raise ValueError(
                        "Compound conditions require a valid second condition type and value."
                    )
            if not isinstance(achievement.get("unlocked", False), bool):
                raise ValueError('The "unlocked" field must be true or false.')
            icon_path = achievement.get("icon_path")
            if icon_path is not None and _resolve_game_relative_path(self.game_directory, icon_path) is None:
                raise ValueError(
                    'The "icon_path" field must be a relative path inside the game folder.'
                )

        enabled = data.get("enabled", False)
        if not isinstance(enabled, bool):
            raise ValueError('The "enabled" field must be true or false.')

        if config_file == data_file:
            backup_data = dict(data)
            backup_data["stats"] = stats
            with _config_write_lock(central_file):
                if not central_file.exists():
                    _atomic_write_json(
                        central_file, backup_data, prefix=".library-config-"
                    )
            game_achievements = achievements
        elif data_file.is_file():
            try:
                with data_file.open("r", encoding="utf-8") as file:
                    game_data = json.load(file)
                game_achievements = (
                    game_data.get("achievements", [])
                    if isinstance(game_data, dict)
                    else None
                )
                if not isinstance(game_achievements, list):
                    game_achievements = None
            except (OSError, ValueError, json.JSONDecodeError) as error:
                logging.getLogger(__name__).warning(
                    "Could not read the game-folder achievement config %s: %s",
                    data_file,
                    error,
                )
                game_achievements = None
        else:
            game_achievements = []

        self.baseline_achievements = deepcopy(achievements)
        self.baseline_game_achievements = deepcopy(game_achievements)
        self.achievements = [dict(item, unlocked=item.get("unlocked", False)) for item in achievements]
        self.enabled = enabled
        self.theme = theme
        self.language = language
        self.sound_path = sound_path
        self.stats = stats

    def _save_game_data(
        self,
        achievements=None,
        enabled=None,
        theme=None,
        sound_path=None,
        language=None,
        reset_achievement_id=None,
    ):
        if self.game_directory is None:
            raise ValueError("Select a game folder before saving achievements.")
        stored_sound_path = self.sound_path if sound_path is None else sound_path
        data = {
            "enabled": self.enabled if enabled is None else enabled,
            "achievements": deepcopy(
                self.achievements if achievements is None else achievements
            ),
            "theme": self.theme if theme is None else theme,
            "language": self.language if language is None else language,
            "stats": deepcopy(self.stats),
        }
        if stored_sound_path is not None:
            data["sound_path"] = stored_sound_path
        data_file = self.game_directory / "achievements.json"
        central_file = _library_config_path(
            self.game_directory, self.application_data_directory
        )
        return self._write_game_config(
            data,
            data_file,
            central_file,
            reset_achievement_id,
        )

    def _write_game_config(
        self, data, data_file, central_file, reset_achievement_id
    ):
        baseline = self.__dict__.get("baseline_achievements", [])
        local_baseline = self.__dict__.get(
            "baseline_game_achievements", baseline
        )
        approved_signature = None
        while True:
            with _config_write_lock(central_file):
                existing_achievements = None
                if data_file.exists():
                    with data_file.open("r", encoding="utf-8") as file:
                        existing_data = json.load(file)
                    if not isinstance(existing_data, dict):
                        raise ValueError("achievements.json must contain a JSON object.")
                    existing_achievements = existing_data.get("achievements", [])
                    if not isinstance(existing_achievements, list):
                        raise ValueError('The "achievements" field must be a JSON array.')

                latest_data = None
                latest_achievements = None
                if central_file.is_file():
                    with central_file.open("r", encoding="utf-8") as file:
                        latest_data = json.load(file)
                    if not isinstance(latest_data, dict):
                        raise ValueError(
                            "The library achievement config must be a JSON object."
                        )
                    latest_achievements = latest_data.get("achievements", [])
                    if not isinstance(latest_achievements, list):
                        raise ValueError(
                            'The "achievements" field must be a JSON array.'
                        )

                has_conflict = (
                    existing_achievements is not None
                    and not _achievements_match_baseline(
                        existing_achievements, local_baseline
                    )
                )
                if latest_achievements is not None:
                    has_conflict = has_conflict or not _achievements_match_baseline(
                        latest_achievements, baseline
                    )
                conflict_signature = json.dumps(
                    [existing_achievements, latest_achievements],
                    sort_keys=True,
                    ensure_ascii=False,
                )
                if has_conflict and conflict_signature != approved_signature:
                    needs_confirmation = True
                else:
                    needs_confirmation = False
                    if latest_data is not None:
                        data["stats"] = _merge_latest_stats(
                            data["stats"], latest_data.get("stats")
                        )
                        latest_unlocked_ids = {
                            item.get("id")
                            for item in latest_achievements
                            if isinstance(item, dict)
                            and item.get("unlocked") is True
                            and isinstance(item.get("id"), str)
                        }
                        for achievement in data["achievements"]:
                            if (
                                achievement.get("id") in latest_unlocked_ids
                                and achievement.get("id") != reset_achievement_id
                            ):
                                achievement["unlocked"] = True

                    _atomic_write_json(
                        central_file, data, prefix=".library-config-"
                    )
                    game_synced = False
                    try:
                        _atomic_write_json(
                            data_file, data, prefix=".achievements-"
                        )
                        game_synced = True
                    except OSError as error:
                        logging.getLogger(__name__).warning(
                            "Could not sync achievement config to %s: %s",
                            data_file,
                            error,
                        )
                    self.baseline_achievements = deepcopy(data["achievements"])
                    if game_synced:
                        self.baseline_game_achievements = deepcopy(
                            data["achievements"]
                        )
                    self.stats = deepcopy(data["stats"])
                    return True

            if needs_confirmation:
                if not messagebox.askyesno(
                    "Confirm Replacement",
                    "The achievements in this file do not match the achievements in the file being added. Do you want to continue replacing it?",
                    parent=self,
                ):
                    return False
                approved_signature = conflict_signature

    def _on_toggle(self):
        requested_state = bool(self.enable_switch.get())
        if self.game_directory is None:
            self.enabled = requested_state
            self._set_status("status_choose_folder_save")
            return
        try:
            if not self._save_game_data(enabled=requested_state):
                self._set_switch(self.enabled)
                return
        except (OSError, ValueError) as error:
            self._set_switch(self.enabled)
            self._show_dialog(
                "showerror",
                "dialog_save_error",
                "msg_save_config_error",
                error=error,
            )
            return

        self.enabled = requested_state
        if self.enabled:
            self._set_status("status_enabled")
        else:
            self._set_status("status_disabled")

    def _create_desktop_shortcut(self):
        if self.game_directory is None:
            self._show_dialog(
                "showwarning", "dialog_game_folder_required", "msg_choose_folder_first"
            )
            return

        game_directory = self.game_directory.resolve()
        try:
            executables = sorted(
                (path for path in game_directory.iterdir() if path.is_file() and path.suffix.lower() == ".exe"),
                key=lambda path: path.name.lower(),
            )
        except OSError as error:
            self._show_dialog(
                "showerror", "dialog_folder_error", "msg_folder_error", error=error
            )
            return
        if not executables:
            self._show_dialog(
                "showerror", "dialog_game_exe_missing", "msg_game_exe_missing"
            )
            return
        if len(executables) == 1:
            game_executable = executables[0]
        else:
            selected = filedialog.askopenfilename(
                title=self._t("dialog_select_exe"),
                initialdir=str(game_directory),
                filetypes=((self._t("filetype_executables"), "*.exe"),),
            )
            if not selected:
                return
            game_executable = Path(selected)
            if game_executable.parent.resolve() != game_directory:
                self._show_dialog(
                    "showerror", "dialog_invalid_exe", "msg_invalid_exe"
                )
                return

        def quote_batch_argument(value):
            return '"{}"'.format(str(value).replace("%", "%%"))

        watcher_command = None
        if not self.background_auto_detect:
            application_directory = _get_application_directory()
            watcher_executable = application_directory / "AchieveForgeWatcher.exe"
            watcher_script = application_directory / "watcher.py"
            if watcher_executable.is_file():
                watcher_command = "{} --game-dir {}".format(
                    quote_batch_argument(watcher_executable),
                    quote_batch_argument(game_directory),
                )
            elif getattr(sys, "frozen", False):
                self._show_dialog(
                    "showerror",
                    "dialog_watcher_missing",
                    "msg_watcher_missing_exe",
                    path=watcher_executable,
                )
                return
            else:
                pythonw = Path(sys.executable).resolve()
                if pythonw.name.lower() != "pythonw.exe":
                    pythonw = pythonw.with_name("pythonw.exe")
                if not pythonw.is_file():
                    self._show_dialog(
                        "showerror",
                        "dialog_python_missing",
                        "msg_python_missing",
                        path=pythonw,
                    )
                    return
                if not watcher_script.is_file():
                    self._show_dialog(
                        "showerror",
                        "dialog_watcher_missing",
                        "msg_watcher_missing_script",
                        path=watcher_script,
                    )
                    return

                watcher_command = "{} {} --game-dir {}".format(
                    quote_batch_argument(pythonw),
                    quote_batch_argument(watcher_script),
                    quote_batch_argument(game_directory),
                )

        desktop = _get_desktop_path()
        if not desktop.is_dir():
            self._show_dialog(
                "showerror",
                "dialog_desktop_missing",
                "msg_desktop_missing",
                path=desktop,
            )
            return

        launcher_path = desktop / "AchieveForge - {}.bat".format(game_executable.stem)
        suffix = 1
        while launcher_path.exists():
            launcher_path = desktop / "AchieveForge - {} ({}).bat".format(game_executable.stem, suffix)
            suffix += 1

        launcher_lines = ["@echo off", "chcp 65001 >nul"]
        if watcher_command is not None:
            launcher_lines.append('start "" {}'.format(watcher_command))
        launcher_lines.append(
            'start "" {}'.format(quote_batch_argument(game_executable.resolve()))
        )
        launcher = "\n".join(launcher_lines) + "\n"
        try:
            launcher_path.write_text(launcher, encoding="utf-8")
        except OSError as error:
            self._show_dialog(
                "showerror",
                "dialog_shortcut_error",
                "msg_shortcut_error",
                error=error,
            )
            return

        self._set_status("status_shortcut_created", path=launcher_path)

    def _set_switch(self, enabled):
        if enabled:
            self.enable_switch.select()
        else:
            self.enable_switch.deselect()

    def _add_achievement(self):
        title = self.title_entry.get().strip()
        description = self.description_entry.get().strip()
        condition_type = self._condition_key_for_display(self.condition_menu.get())
        condition_value = self.condition_entry.get().strip()
        requires_value = condition_type not in NO_VALUE_CONDITIONS
        compound_checkbox = self.__dict__.get("compound_checkbox")
        compound_enabled = (
            bool(compound_checkbox.get())
            if compound_checkbox is not None
            else bool(self.__dict__.get("compound_enabled", False))
        )
        second_condition_type = self.__dict__.get(
            "second_condition_key", CONDITION_CATEGORIES["Playtime"][0]
        )
        second_condition_entry = self.__dict__.get("second_condition_entry")
        second_condition_value = (
            second_condition_entry.get().strip()
            if second_condition_entry is not None
            else ""
        )
        second_requires_value = second_condition_type not in NO_VALUE_CONDITIONS
        if (
            not title
            or not description
            or (requires_value and not condition_value)
            or (
                compound_enabled
                and second_requires_value
                and not second_condition_value
            )
        ):
            self._show_dialog(
                "showwarning",
                "dialog_missing_information",
                "msg_missing_information",
            )
            return
        if self.game_directory is None:
            self._show_dialog(
                "showwarning",
                "dialog_game_folder_required",
                "msg_choose_folder_add",
            )
            return
        if not requires_value:
            condition_value = ""

        achievement = {
            "id": str(uuid.uuid4()),
            "title": title,
            "description": description,
            "condition_type": condition_type,
            "condition_value": condition_value,
            "unlocked": False,
        }
        if compound_enabled:
            achievement.update(
                {
                    "compound_op": self.compound_op,
                    "second_condition_type": second_condition_type,
                    "second_condition_value": (
                        second_condition_value if second_requires_value else ""
                    ),
                }
            )
        if self.pending_icon_path is not None:
            achievement["icon_path"] = self.pending_icon_path
        updated = self.achievements + [achievement]
        try:
            if not self._save_game_data(achievements=updated):
                return
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror",
                "dialog_save_error",
                "msg_save_achievement_error",
                error=error,
            )
            return

        self.achievements = updated
        self.pending_icon_path = None
        self.select_icon_button.configure(text=self._t("select_icon"))
        self.title_entry.delete(0, "end")
        self.description_entry.delete(0, "end")
        self.condition_entry.delete(0, "end")
        if compound_checkbox is not None:
            compound_checkbox.deselect()
            self.compound_variable.set(False)
            self.compound_enabled = False
            self.compound_row.grid_remove()
            second_condition_entry.delete(0, "end")
        self._render_achievements()
        self._set_status("status_added")

    def _update_achievement(self, achievement_id, unlocked=None, delete=False):
        if self.game_directory is None:
            self._show_dialog(
                "showwarning", "dialog_game_folder_required", "msg_choose_folder_first"
            )
            return
        if delete:
            updated = [item for item in self.achievements if item["id"] != achievement_id]
        else:
            updated = [
                dict(item, unlocked=unlocked) if item["id"] == achievement_id else item
                for item in self.achievements
            ]
        try:
            if not self._save_game_data(
                achievements=updated,
                reset_achievement_id=(
                    achievement_id
                    if not delete and unlocked is False
                    else None
                ),
            ):
                return
        except (OSError, ValueError) as error:
            self._show_dialog(
                "showerror",
                "dialog_save_error",
                "msg_update_achievement_error",
                error=error,
            )
            return
        self.achievements = updated
        self._render_achievements()
        self._set_status("status_deleted" if delete else "status_reset")

    def _render_achievements(self):
        for child in self.achievement_list.winfo_children():
            child.destroy()
        self.thumbnail_images = []

        count = len(self.achievements)
        count_key = "count_one" if count == 1 else "count_many"
        self.count_label.configure(text=self._t(count_key, count=count))
        self._render_game_progress()
        self._render_library()
        if not self.achievements:
            ctk.CTkLabel(
                self.achievement_list,
                text=self._t("empty_achievements"),
                font=ctk.CTkFont(size=13),
                text_color="#777F8D",
                anchor="e" if self.language == "ar" else "w",
                justify="right" if self.language == "ar" else "left",
            ).grid(row=0, column=0, pady=36)
            return

        for index, achievement in enumerate(self.achievements):
            card = ctk.CTkFrame(
                self.achievement_list,
                fg_color="#202630",
                corner_radius=11,
                border_width=1,
                border_color="#303744",
            )
            card.grid(row=index, column=0, sticky="ew", padx=4, pady=5)
            card.grid_columnconfigure(0, weight=1)

            content = ctk.CTkFrame(card, fg_color="transparent")
            content.grid(row=0, column=0, sticky="ew", padx=(14, 4), pady=10)
            icon_path = (
                _resolve_game_relative_path(self.game_directory, achievement["icon_path"])
                if achievement.get("icon_path")
                else None
            )
            thumbnail = None
            if icon_path is not None and icon_path.is_file():
                try:
                    with Image.open(icon_path) as image:
                        image = image.convert("RGBA")
                        thumbnail = ctk.CTkImage(
                            light_image=image,
                            dark_image=image,
                            size=(40, 40),
                        )
                except (OSError, ValueError, tk.TclError) as error:
                    self._show_dialog(
                        "showerror",
                        "dialog_icon_preview_error",
                        "msg_icon_preview_error",
                        path=icon_path,
                        error=error,
                    )

            text_column = 0
            if thumbnail is not None:
                self.thumbnail_images.append(thumbnail)
                ctk.CTkLabel(
                    content,
                    image=thumbnail,
                    text="",
                    width=40,
                    height=40,
                ).grid(row=0, column=0, rowspan=3, sticky="nw", padx=(0, 12))
                text_column = 1
            content.grid_columnconfigure(text_column, weight=1)

            title = achievement["title"]
            title_is_rtl = _contains_arabic(title)
            ctk.CTkLabel(
                content,
                text=format_text(title),
                font=ctk.CTkFont(size=15, weight="bold"),
                text_color="#F0F2F6",
                **(
                    {"anchor": "e", "justify": "right"}
                    if self.language == "ar" or title_is_rtl
                    else {"anchor": "w", "justify": "left"}
                ),
            ).grid(row=0, column=text_column, sticky="ew", pady=(0, 3))
            description = achievement["description"]
            description_is_rtl = _contains_arabic(description)
            ctk.CTkLabel(
                content,
                text=format_text(description),
                font=ctk.CTkFont(size=12),
                text_color="#A3AAB6",
                **(
                    {"anchor": "e", "justify": "right"}
                    if self.language == "ar" or description_is_rtl
                    else {"anchor": "w", "justify": "left"}
                ),
                wraplength=500,
            ).grid(row=1, column=text_column, sticky="ew", pady=(0, 9))

            metadata = ctk.CTkFrame(content, fg_color="transparent")
            metadata.grid(
                row=2,
                column=text_column,
                sticky="e" if self.language == "ar" else "w",
                pady=(0, 1),
            )
            ctk.CTkLabel(
                metadata,
                text=self._achievement_condition_text(achievement),
                fg_color="#30394A",
                text_color="#C5CEFF",
                corner_radius=6,
                font=ctk.CTkFont(size=10, weight="bold"),
                padx=8,
                pady=4,
                **self._label_alignment(),
                wraplength=500,
            ).pack(
                side="right" if self.language == "ar" else "left",
                padx=(0, 8),
            )
            unlocked = achievement.get("unlocked", False)
            ctk.CTkLabel(
                metadata,
                text=self._t("unlocked" if unlocked else "locked"),
                fg_color="#1E4939" if unlocked else "#3A3F49",
                text_color="#84E1B7" if unlocked else "#C0C5CE",
                corner_radius=6,
                font=ctk.CTkFont(size=10, weight="bold"),
                padx=8,
                pady=4,
                **self._label_alignment(),
            ).pack(side="right" if self.language == "ar" else "left")

            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.grid(row=0, column=1, sticky="e", padx=(4, 12), pady=10)
            ctk.CTkButton(
                actions,
                text=self._t("reset"),
                width=64,
                height=30,
                corner_radius=7,
                fg_color="#303744",
                hover_color="#424B59",
                command=lambda item_id=achievement["id"]: self._update_achievement(item_id, unlocked=False),
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                actions,
                text=self._t("delete"),
                width=68,
                height=30,
                corner_radius=7,
                fg_color="#572F37",
                hover_color="#713B46",
                command=lambda item_id=achievement["id"]: self._update_achievement(item_id, delete=True),
            ).pack(side="left")

    def _achievement_condition_text(self, achievement):
        def display_condition(condition_type, condition_value):
            name = self._condition_raw(condition_type, "name")
            return (
                name
                if condition_type in NO_VALUE_CONDITIONS
                else "{}: {}".format(name, condition_value)
            )

        first = display_condition(
            achievement["condition_type"], achievement["condition_value"]
        )
        compound_op = achievement.get("compound_op", "NONE")
        if compound_op not in ("AND", "OR"):
            return format_text(first)

        second_type = achievement["second_condition_type"]
        second = display_condition(
            second_type, achievement["second_condition_value"]
        )
        return format_text(
            TRANSLATIONS[self.language]["compound_condition_card"].format(
                first=first,
                op=self._t(
                    "condition_and" if compound_op == "AND" else "condition_or"
                ),
                second=second,
            )
        )


if __name__ == "__main__":
    app = AchieveForgeApp()
    app.mainloop()

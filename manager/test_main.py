import json
import os
import queue
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from main import (
    AchieveForgeApp,
    CONDITION_CATEGORIES,
    CONDITION_TYPES,
    GAME_SPECIFIC_CONDITIONS,
    TRANSLATIONS,
    _atomic_write_json,
    _contains_arabic,
    _library_config_path,
    find_game_installation,
    _resolve_game_relative_path,
    format_text,
    translate,
)


class FakeWidget:
    def __init__(self, value=""):
        self.value = value
        self.options = {}

    def configure(self, **options):
        self.options.update(options)

    def delete(self, _first, _last):
        self.value = ""

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class ManagerNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.game_directory = Path(self.temporary_directory.name)
        self.app = AchieveForgeApp.__new__(AchieveForgeApp)
        self.app.game_directory = self.game_directory
        self.app.achievements = []
        self.app.enabled = False
        self.app.theme = "Xbox"
        self.app.language = "en"
        self.app.sound_path = None
        self.app.stats = {"total_playtime_seconds": 0, "sessions_played": 0}
        self.app.pending_icon_path = None
        self.app.application_data_directory = self.game_directory / "app-data"
        self.app.games_library = []
        self.app.library_error = None

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_asset_copy_and_notification_settings_round_trip(self):
        source = self.game_directory / "source.wav"
        source.write_bytes(b"test sound")

        sound_path, destination = self.app._copy_game_asset(source, "notification")
        self.assertTrue(sound_path.startswith(".achieveforge_assets/"))
        self.assertEqual(destination.read_bytes(), source.read_bytes())

        self.app.sound_path = sound_path
        self.app.stats = {"total_playtime_seconds": 125.5, "sessions_played": 3}
        self.app.language = "ar"
        self.app.achievements = [
            {
                "id": "test",
                "title": "Title",
                "description": "Description",
                "condition_type": "Playtime (Seconds)",
                "condition_value": "60",
                "unlocked": False,
                "icon_path": ".achieveforge_assets/icon.png",
            }
        ]
        self.app._save_game_data()

        self.app.theme = "Steam"
        self.app.language = "en"
        self.app.sound_path = None
        self.app.stats = {"total_playtime_seconds": 0, "sessions_played": 0}
        self.app.achievements = []
        self.app._load_game_data()

        self.assertEqual(self.app.theme, "Xbox")
        self.assertEqual(self.app.language, "ar")
        self.assertEqual(self.app.sound_path, sound_path)
        self.assertEqual(
            self.app.stats,
            {
                "total_playtime_seconds": 125.5,
                "sessions_played": 3,
                "days_played": [],
                "streak_days": 0,
                "last_played_date": "",
                "screenshots_taken": 0,
                "save_mod_counts": {},
                "last_boot_time": 0.0,
            },
        )
        self.assertEqual(self.app.achievements[0]["icon_path"], ".achieveforge_assets/icon.png")

    def test_asset_path_resolver_rejects_parent_directory(self):
        self.assertIsNone(
            _resolve_game_relative_path(self.game_directory, os.path.join("..", "outside.png"))
        )

    def test_arabic_text_detection_uses_raw_arabic_block(self):
        self.assertTrue(_contains_arabic("مرحبا"))
        self.assertFalse(_contains_arabic("Hello"))

    def test_format_text_returns_raw_text_unchanged(self):
        for text in ("Plain text", "مرحبا", "\u202bمرحبا\u202c"):
            self.assertEqual(format_text(text), text)

    def test_translation_catalog_covers_both_languages_and_all_conditions(self):
        english = TRANSLATIONS["en"]
        arabic = TRANSLATIONS["ar"]
        self.assertEqual(set(english), set(arabic))
        self.assertEqual(set(english["conditions"]), set(CONDITION_TYPES))
        for condition in CONDITION_TYPES:
            self.assertEqual(
                set(english["conditions"][condition]),
                set(arabic["conditions"][condition]),
            )

        self.assertEqual(translate("en", "guide_title"), "AchieveForge Guide")
        self.assertEqual(translate("ar", "guide_title"), "دليل AchieveForge")
        self.assertEqual(len(CONDITION_CATEGORIES), 6)
        self.assertEqual(sum(map(len, CONDITION_CATEGORIES.values())), 28)
        self.assertTrue(GAME_SPECIFIC_CONDITIONS.issubset(CONDITION_TYPES))
        self.assertIn("Universal", TRANSLATIONS["en"]["universal"])
        self.assertEqual(
            format_text(TRANSLATIONS["ar"]["universal"]),
            "عام",
        )

    def test_condition_change_updates_hint_and_value_state(self):
        self.app.condition_entry = FakeWidget("stale value")
        self.app.condition_menu = FakeWidget()
        self.app.condition_hint_label = FakeWidget()
        self.app.condition_what_label = FakeWidget()
        self.app.condition_format_label = FakeWidget()
        self.app.condition_badge_label = FakeWidget()

        self.app._on_condition_change("Screenshot Taken")

        self.assertEqual(self.app.condition_entry.value, "")
        self.assertEqual(self.app.condition_entry.options["state"], "disabled")
        self.assertEqual(
            self.app.condition_hint_label.options["text"],
            "Leave Condition Value empty.",
        )
        self.assertEqual(
            self.app.condition_entry.options["placeholder_text"],
            "No value needed (triggers on F12 or PrintScreen)",
        )
        self.assertEqual(
            self.app.condition_badge_label.options["text"],
            "Universal",
        )

        self.app._on_condition_change("Key Combo")
        self.assertEqual(self.app.condition_entry.options["state"], "normal")
        self.assertEqual(
            self.app.condition_hint_label.options["text"],
            "Key names joined by +. Supports F1-F12, A-Z, 0-9, SPACE, ENTER, CTRL, SHIFT, ALT, PRINTSCREEN.",
        )
        self.assertIn("all listed keys", self.app.condition_what_label.options["text"])

    def test_category_selection_cascades_conditions_and_keeps_storage_keys(self):
        self.app.condition_key = "Playtime (Seconds)"
        self.app.condition_category_key = "Playtime"
        self.app.category_menu = FakeWidget()
        self.app.condition_menu = FakeWidget()
        self.app.condition_entry = FakeWidget()
        self.app.condition_hint_label = FakeWidget()
        self.app.condition_what_label = FakeWidget()
        self.app.condition_format_label = FakeWidget()
        self.app.condition_badge_label = FakeWidget()

        self.app._on_category_change("Save System")

        self.assertEqual(self.app.condition_key, "Save File Modified")
        self.assertEqual(
            self.app.condition_menu.options["values"],
            [
                TRANSLATIONS["en"]["conditions"][condition]["name"]
                for condition in CONDITION_CATEGORIES["Save System"]
            ],
        )
        self.assertEqual(
            self.app._condition_key_for_display(self.app.condition_menu.get()),
            "Save File Modified",
        )

    def test_second_category_cascades_the_compound_condition_options(self):
        self.app.second_condition_key = "Playtime (Seconds)"
        self.app.second_condition_category_key = "Playtime"
        self.app.second_condition_menu = FakeWidget()
        self.app.second_condition_entry = FakeWidget()

        self.app._on_second_category_change("Screenshots")

        self.assertEqual(self.app.second_condition_key, "Screenshot Taken")
        self.assertEqual(
            self.app.second_condition_menu.options["values"],
            [
                TRANSLATIONS["en"]["conditions"][condition]["name"]
                for condition in CONDITION_CATEGORIES["Screenshots"]
            ],
        )
        self.assertEqual(self.app.second_condition_entry.options["state"], "disabled")

    def test_achievement_card_text_includes_compound_logic_and_second_condition(self):
        self.app.language = "ar"
        achievement = {
            "condition_type": "Playtime (Seconds)",
            "condition_value": "600",
            "compound_op": "AND",
            "second_condition_type": "Screenshot Taken",
            "second_condition_value": "",
        }

        card_text = self.app._achievement_condition_text(achievement)

        self.assertIn("AND", card_text)
        self.assertIn("مدة اللعب", card_text)
        self.assertIn("التقاط لقطة شاشة", card_text)

    def test_localized_condition_name_maps_to_english_storage_key(self):
        self.app.language = "ar"
        arabic_name = format_text(
            TRANSLATIONS["ar"]["conditions"]["Playtime (Seconds)"]["name"]
        )
        self.assertEqual(
            self.app._condition_key_for_display(arabic_name),
            "Playtime (Seconds)",
        )

    def test_arabic_entry_text_is_right_aligned(self):
        entry = FakeWidget("مرحبا")
        self.app._align_entry_text(type("Event", (), {"widget": entry})())
        self.assertEqual(entry.options["justify"], "right")
        entry.value = "English 123"
        self.app._align_entry_text(type("Event", (), {"widget": entry})())
        self.assertEqual(entry.options["justify"], "left")
        entry.value = ""
        self.app._align_entry_text(type("Event", (), {"widget": entry})())
        self.assertEqual(entry.options["justify"], "left")

    def test_arabic_label_alignment_uses_right_anchor_and_justification(self):
        self.app.language = "ar"
        self.assertEqual(
            self.app._label_alignment(),
            {"anchor": "e", "justify": "right"},
        )
        self.app.language = "en"
        self.assertEqual(
            self.app._label_alignment(),
            {"anchor": "w", "justify": "left"},
        )

    def test_games_library_is_saved_as_a_validated_json_list(self):
        games = [
            {
                "name": "Example Game",
                "game_dir": str(self.game_directory),
                "exe_name": "game.exe",
            }
        ]
        self.app._save_games_library(games)
        self.assertEqual(self.app._load_games_library(), games)

        library_path = self.app.application_data_directory / "games_library.json"
        library_path.write_text(json.dumps({"games": games}), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.app._load_games_library()

    def test_library_upsert_replaces_existing_game_by_directory(self):
        self.app._upsert_library_game(self.game_directory, "first.exe")
        self.app._upsert_library_game(self.game_directory / ".", "updated.exe")

        self.assertEqual(len(self.app.games_library), 1)
        self.assertEqual(self.app.games_library[0]["name"], self.game_directory.name)
        self.assertEqual(self.app.games_library[0]["exe_name"], "updated.exe")
        self.assertTrue(
            (self.app.application_data_directory / "games_library.json").is_file()
        )

    def test_game_search_matches_executable_and_folder_names(self):
        games_directory = self.game_directory / "Games"
        game_folder = games_directory / "Example Game"
        game_folder.mkdir(parents=True)
        (game_folder / "launcher.exe").write_text("", encoding="utf-8")

        self.assertEqual(
            find_game_installation("launcher.EXE", [self.game_directory]),
            game_folder,
        )
        self.assertEqual(
            find_game_installation("example game", [self.game_directory]),
            game_folder,
        )
        self.assertIsNone(
            find_game_installation("missing game", [self.game_directory])
        )

    def test_save_prompts_on_conflict_and_updates_baseline_after_confirmation(self):
        original = {
            "id": "existing",
            "title": "Existing",
            "description": "Description",
            "condition_type": "Playtime (Seconds)",
            "condition_value": "60",
            "unlocked": False,
        }
        data_file = self.game_directory / "achievements.json"
        data_file.write_text(
            json.dumps({"achievements": [original]}), encoding="utf-8"
        )
        self.app.baseline_achievements = []

        with patch("main.messagebox.askyesno", return_value=False) as confirm:
            self.assertFalse(self.app._save_game_data(achievements=[]))
        confirm.assert_called_once_with(
            "Confirm Replacement",
            "The achievements in this file do not match the achievements in the file being added. Do you want to continue replacing it?",
            parent=self.app,
        )
        self.assertEqual(json.loads(data_file.read_text(encoding="utf-8"))["achievements"], [original])
        self.assertEqual(self.app.baseline_achievements, [])

        with patch("main.messagebox.askyesno", return_value=True) as confirm:
            self.assertTrue(self.app._save_game_data(achievements=[]))
        confirm.assert_called_once()
        self.assertEqual(json.loads(data_file.read_text(encoding="utf-8"))["achievements"], [])
        self.assertEqual(self.app.baseline_achievements, [])

    def test_matching_disk_achievements_save_without_conflict_prompt(self):
        original = {
            "id": "existing",
            "title": "Existing",
            "description": "Description",
            "condition_type": "Playtime (Seconds)",
            "condition_value": "60",
            "unlocked": False,
        }
        data_file = self.game_directory / "achievements.json"
        data_file.write_text(
            json.dumps({"achievements": [original]}), encoding="utf-8"
        )
        self.app.baseline_achievements = [original]

        with patch("main.messagebox.askyesno") as confirm:
            self.assertTrue(
                self.app._save_game_data(achievements=[dict(original, unlocked=True)])
            )

        confirm.assert_not_called()
        self.assertEqual(self.app.baseline_achievements, [dict(original, unlocked=True)])

    def test_save_writes_central_backup_and_game_folder_copy(self):
        achievement = {
            "id": "saved",
            "title": "Saved",
            "description": "Description",
            "condition_type": "Playtime (Seconds)",
            "condition_value": "60",
            "unlocked": False,
        }
        self.app.achievements = [achievement]

        self.assertTrue(self.app._save_game_data())

        central_path = _library_config_path(
            self.game_directory, self.app.application_data_directory
        )
        self.assertEqual(
            json.loads(central_path.read_text(encoding="utf-8"))["achievements"],
            [achievement],
        )
        self.assertEqual(
            json.loads(
                (self.game_directory / "achievements.json").read_text(
                    encoding="utf-8"
                )
            )["achievements"],
            [achievement],
        )

    def test_central_backup_succeeds_when_game_folder_is_not_writable(self):
        def write_with_protected_game_folder(path, data, prefix=".config-"):
            if Path(path) == self.game_directory / "achievements.json":
                raise PermissionError("protected game directory")
            return _atomic_write_json(path, data, prefix=prefix)

        with self.assertLogs("main", level="WARNING"):
            with patch(
                "main._atomic_write_json",
                side_effect=write_with_protected_game_folder,
            ):
                self.assertTrue(self.app._save_game_data())

        central_path = _library_config_path(
            self.game_directory, self.app.application_data_directory
        )
        self.assertTrue(central_path.is_file())
        self.assertFalse((self.game_directory / "achievements.json").exists())

    def test_load_prefers_central_backup_and_tracks_local_baseline(self):
        central_path = _library_config_path(
            self.game_directory, self.app.application_data_directory
        )
        central_path.parent.mkdir(parents=True)
        central_achievement = {
            "id": "central",
            "title": "Central",
            "description": "From backup",
            "condition_type": "Playtime (Seconds)",
            "condition_value": "30",
            "unlocked": True,
        }
        central_path.write_text(
            json.dumps({"achievements": [central_achievement]}), encoding="utf-8"
        )
        local_achievement = dict(central_achievement, id="older")
        (self.game_directory / "achievements.json").write_text(
            json.dumps({"achievements": [local_achievement]}), encoding="utf-8"
        )

        self.app._load_game_data()

        self.assertEqual(self.app.achievements[0]["id"], "central")
        self.assertEqual(self.app.baseline_achievements, [central_achievement])
        self.assertEqual(self.app.baseline_game_achievements, [local_achievement])

    def test_save_merges_latest_watcher_stats_and_unlocks_but_allows_reset(self):
        achievement = {
            "id": "tracked",
            "title": "Tracked",
            "description": "Description",
            "condition_type": "Playtime (Seconds)",
            "condition_value": "60",
            "unlocked": False,
        }
        data = {
            "enabled": True,
            "achievements": [dict(achievement, unlocked=True)],
            "stats": {
                "total_playtime_seconds": 100,
                "sessions_played": 2,
                "streak_days": 1,
            },
        }
        local_path = self.game_directory / "achievements.json"
        local_path.write_text(json.dumps(data), encoding="utf-8")
        central_path = _library_config_path(
            self.game_directory, self.app.application_data_directory
        )
        central_path.parent.mkdir(parents=True)
        central_path.write_text(json.dumps(data), encoding="utf-8")
        self.app.baseline_achievements = [achievement]
        self.app.baseline_game_achievements = [achievement]
        self.app.achievements = [achievement]
        self.app.stats = {
            "total_playtime_seconds": 0,
            "sessions_played": 0,
            "streak_days": 5,
        }

        self.assertTrue(self.app._save_game_data())
        saved = json.loads(central_path.read_text(encoding="utf-8"))
        self.assertTrue(saved["achievements"][0]["unlocked"])
        self.assertEqual(saved["stats"]["total_playtime_seconds"], 100)
        self.assertEqual(saved["stats"]["streak_days"], 1)

        self.assertTrue(
            self.app._save_game_data(
                achievements=[achievement],
                reset_achievement_id="tracked",
            )
        )
        saved = json.loads(central_path.read_text(encoding="utf-8"))
        self.assertFalse(saved["achievements"][0]["unlocked"])

    def test_background_auto_detect_setting_defaults_on_and_persists(self):
        self.assertTrue(self.app._load_background_auto_detect())
        self.app._save_background_auto_detect(False)
        self.assertFalse(self.app._load_background_auto_detect())

    def test_background_daemon_starts_hidden_and_stop_signal_is_written(self):
        self.app.background_daemon_process = None
        application_directory = Path(__file__).resolve().parent
        with patch(
            "main._get_application_directory",
            return_value=application_directory,
        ):
            with patch("main.subprocess.Popen") as popen:
                self.app._start_background_daemon()

        command = popen.call_args.args[0]
        self.assertIn("--daemon", command)
        self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)

        self.app._stop_background_daemon()
        self.assertTrue(
            (self.app.application_data_directory / "background_daemon.stop").is_file()
        )

    def test_frozen_manager_starts_packaged_watcher_daemon(self):
        self.app.background_daemon_process = None
        application_directory = self.game_directory / "packaged"
        application_directory.mkdir()
        watcher_executable = application_directory / "AchieveForgeWatcher.exe"
        watcher_executable.write_text("", encoding="utf-8")

        with patch(
            "main._get_application_directory",
            return_value=application_directory,
        ):
            with patch("main.sys.frozen", True, create=True):
                with patch("main.subprocess.Popen") as popen:
                    self.app._start_background_daemon()

        self.assertEqual(
            popen.call_args.args[0],
            [str(watcher_executable), "--daemon"],
        )

    def test_game_search_not_found_shows_requested_english_error(self):
        self.app.game_search_results = queue.Queue()
        self.app.game_search_results.put((None, None))
        self.app.game_search_active = True
        self.app.game_search_button = FakeWidget()

        with patch("main.messagebox.showerror") as showerror:
            self.app._finish_game_search()

        showerror.assert_called_once_with(
            "Game Not Found",
            "Could not find the game file name you entered. Please enter the correct file name.",
            parent=self.app,
        )
        self.assertFalse(self.app.game_search_active)
        self.assertEqual(self.app.game_search_button.options["state"], "normal")

    def test_game_search_result_loads_through_game_selection(self):
        result = self.game_directory / "Found Game"
        self.app.game_search_results = queue.Queue()
        self.app.game_search_results.put((result, None))
        self.app.game_search_active = True
        self.app.game_search_button = FakeWidget()
        selected = []
        self.app._select_game_folder = selected.append

        self.app._finish_game_search()

        self.assertEqual(selected, [result])

    def test_library_and_banner_completion_progress(self):
        self.app.achievements = [
            {"unlocked": True},
            {"unlocked": False},
            {"unlocked": True},
        ]
        game = {
            "name": "Example Game",
            "game_dir": str(self.game_directory),
            "exe_name": "game.exe",
        }
        self.assertEqual(self.app._game_library_progress(game), (2, 3))

        self.app.stats = {"total_playtime_seconds": 3720, "sessions_played": 2}
        self.app.progress_percent_label = FakeWidget()
        self.app.progress_details_label = FakeWidget()
        self.app.progress_bar = FakeWidget()
        self.app._render_game_progress()

        self.assertIn("67%", self.app.progress_percent_label.options["text"])
        self.assertIn("2 / 3", self.app.progress_details_label.options["text"])
        self.assertIn("1h 2m", self.app.progress_details_label.options["text"])
        self.assertEqual(self.app.progress_bar.value, 2 / 3)

    def test_no_value_condition_can_be_saved_without_value(self):
        self.app.title_entry = FakeWidget("Sample")
        self.app.description_entry = FakeWidget("Description")
        self.app.condition_menu = FakeWidget("Screenshot Taken")
        self.app.condition_entry = FakeWidget("")
        self.app.select_icon_button = FakeWidget()
        self.app.status_text = FakeWidget()
        self.app._render_achievements = lambda: None

        self.app._add_achievement()

        with open(self.game_directory / "achievements.json", "r", encoding="utf-8") as file:
            data = json.load(file)
        self.assertEqual(data["achievements"][0]["condition_value"], "")

    def test_compound_condition_is_saved_with_both_internal_condition_keys(self):
        self.app.title_entry = FakeWidget("Combined")
        self.app.description_entry = FakeWidget("Description")
        self.app.condition_menu = FakeWidget("Playtime (Seconds)")
        self.app.condition_entry = FakeWidget("600")
        self.app.compound_enabled = True
        self.app.compound_op = "OR"
        self.app.second_condition_key = "Screenshots Count"
        self.app.second_condition_entry = FakeWidget("5")
        self.app.select_icon_button = FakeWidget()
        self.app.status_text = FakeWidget()
        self.app._render_achievements = lambda: None

        self.app._add_achievement()

        with open(self.game_directory / "achievements.json", "r", encoding="utf-8") as file:
            data = json.load(file)
        achievement = data["achievements"][0]
        self.assertEqual(achievement["compound_op"], "OR")
        self.assertEqual(achievement["second_condition_type"], "Screenshots Count")
        self.assertEqual(achievement["second_condition_value"], "5")


if __name__ == "__main__":
    unittest.main()

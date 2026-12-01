import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from watcher import (
    AchievementWatcher,
    CONDITION_CATEGORIES,
    CONDITION_EVALUATORS,
    GameLibraryDaemon,
    _acquire_daemon_lock,
    game_watcher_lock_path,
    _release_daemon_lock,
    _contains_arabic,
    evaluate_condition,
    get_game_start_time,
    is_game_executable,
    load_config,
    library_config_path,
    main,
    parse_key_combo,
    resolve_save_path,
    TOAST_HEADERS,
    format_text,
    write_config,
)


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.game_directory = self.temporary_directory.name
        self.config_path = os.path.join(self.game_directory, "achievements.json")

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_config(
        self,
        enabled=True,
        unlocked=False,
        condition_type="Playtime (Seconds)",
        condition_value="60",
    ):
        data = {
            "enabled": enabled,
            "achievements": [
                {
                    "id": "test-achievement",
                    "title": "First steps",
                    "description": "Play for a minute.",
                    "condition_type": condition_type,
                    "condition_value": condition_value,
                    "unlocked": unlocked,
                }
            ],
        }
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(data, file)
        return data

    def test_missing_or_disabled_config_is_not_loaded(self):
        self.assertIsNone(load_config(self.config_path))
        self.write_config(enabled=False)
        self.assertIsNone(load_config(self.config_path))

    def test_arabic_detection_uses_raw_text(self):
        self.assertTrue(_contains_arabic("مرحبا"))
        self.assertFalse(_contains_arabic("Achievement"))

    def test_arabic_toast_header_uses_rtl_embedding(self):
        self.assertEqual(
            format_text(TOAST_HEADERS["ar"]["Steam"]),
            "\u202bتم فتح إنجاز!\u202c",
        )

    def test_notification_settings_accept_supported_theme_and_relative_assets(self):
        data = self.write_config()
        data["theme"] = "PS5"
        data["language"] = "en"
        data["sound_path"] = os.path.join("sounds", "unlock.mp3")
        data["stats"] = {"total_playtime_seconds": 0, "sessions_played": 0}
        data["achievements"][0]["icon_path"] = os.path.join("icons", "first.png")
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(data, file)

        loaded = load_config(self.config_path)
        self.assertEqual(
            set(loaded["stats"]),
            {
                "total_playtime_seconds",
                "sessions_played",
                "days_played",
                "streak_days",
                "last_played_date",
                "screenshots_taken",
                "save_mod_counts",
                "last_boot_time",
            },
        )
        self.assertEqual(loaded["achievements"], data["achievements"])

    def test_condition_registry_has_all_conditions_in_six_categories(self):
        self.assertEqual(len(CONDITION_CATEGORIES), 6)
        self.assertEqual(len(CONDITION_EVALUATORS), 28)
        self.assertEqual(
            set().union(*map(set, CONDITION_CATEGORIES.values())),
            set(CONDITION_EVALUATORS),
        )

    def test_new_file_save_log_and_meta_conditions(self):
        save_path = os.path.join(self.game_directory, "saves", "slot.sav")
        log_path = os.path.join(self.game_directory, "logs", "game.log")
        os.makedirs(os.path.dirname(save_path))
        os.makedirs(os.path.dirname(log_path))
        with open(save_path, "wb") as file:
            file.write(b"x" * 2048)
        with open(log_path, "w", encoding="utf-8") as file:
            file.write("KILL KILL score=17")

        achievements = [
            {"id": "master", "category": "rpg", "unlocked": False},
            {"id": "completed", "category": "rpg", "unlocked": True},
        ]
        context = {
            "game_directory": self.game_directory,
            "stats": {
                "streak_days": 3,
                "days_played": ["2026-01-01", "2026-01-02"],
                "save_mod_counts": {"saves/slot.sav": 2},
                "screenshots_taken": 2,
            },
            "session_seconds": 600,
            "active_focus_seconds": 3600,
            "session_unlocked_count": 2,
            "screenshot_pressed": True,
            "key_press_counts": {"A": 2},
            "game_start_time": 0,
            "save_files_at_launch": set(),
            "current_save_files": {os.path.normcase(os.path.realpath(save_path))},
            "launched_after_reboot": True,
            "previous_played_date": (date.today() - timedelta(days=4)).isoformat(),
            "achievements": achievements,
            "achievement": achievements[0],
        }
        cases = (
            ("Consecutive Days Streak", "3"),
            ("Different Days Played", "2"),
            ("Return After Days", "4"),
            ("Save File Created", "saves"),
            ("Save Files Count", "saves|1"),
            ("Save File Size (KB)", "saves/slot.sav|2"),
            ("Save Modified Count", "saves/slot.sav|2"),
            ("Screenshots Count", "2"),
            ("Screenshot After Playtime", "10"),
            ("Session Achievements Count", "2"),
            ("Category Master", "rpg"),
            ("Log Keyword Count", "logs/game.log|KILL|2"),
            ("Numeric Value >=", "logs/game.log|score|17"),
            ("Key Press Count", "A|2"),
            ("Active Focus Playtime", "60"),
            ("Launch After Reboot", ""),
        )
        for condition_type, condition_value in cases:
            with self.subTest(condition=condition_type):
                self.assertTrue(
                    evaluate_condition(condition_type, condition_value, context)
                )
        self.assertTrue(
            evaluate_condition("Achievements Unlocked Count", "1", context)
        )
        self.assertFalse(
            evaluate_condition("Achievements Unlocked Count", "3", context)
        )

    def test_session_start_updates_streak_and_reboot_state(self):
        config = self.write_config()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        config["stats"] = {
            "total_playtime_seconds": 0,
            "sessions_played": 2,
            "days_played": [yesterday],
            "streak_days": 4,
            "last_played_date": yesterday,
            "screenshots_taken": 0,
            "save_mod_counts": {},
            "last_boot_time": 100.0,
        }
        class FakeProcess:
            pid = 123

        watcher = AchievementWatcher(object(), self.game_directory, config)
        with patch("watcher.psutil.boot_time", return_value=200.0):
            watcher._start_session([FakeProcess()])

        self.assertEqual(watcher.stats["streak_days"], 5)
        self.assertEqual(watcher.stats["sessions_played"], 3)
        self.assertEqual(watcher.stats["last_played_date"], date.today().isoformat())
        self.assertEqual(watcher.previous_played_date, yesterday)
        self.assertTrue(watcher.launched_after_reboot)
        self.assertEqual(watcher.stats["last_boot_time"], 200.0)

    def test_save_modified_count_increments_on_each_mtime_change(self):
        save_path = os.path.join(self.game_directory, "saves", "slot.sav")
        os.makedirs(os.path.dirname(save_path))
        with open(save_path, "w", encoding="utf-8") as file:
            file.write("save")
        config = self.write_config(
            condition_type="Save Modified Count",
            condition_value="saves/slot.sav|2",
        )
        watcher = AchievementWatcher(object(), self.game_directory, config)
        watcher._start_session([])
        initial_mtime = watcher.observed_save_mtimes[
            os.path.normcase(os.path.realpath(save_path))
        ]

        for offset in (2, 4):
            os.utime(save_path, (initial_mtime + offset, initial_mtime + offset))
            watcher._scan_save_files()

        self.assertEqual(watcher.stats["save_mod_counts"]["saves/slot.sav"], 2)

    def test_key_and_screenshot_counts_use_press_edges(self):
        data = {
            "enabled": True,
            "achievements": [
                {
                    "id": "key",
                    "title": "Key presses",
                    "description": "",
                    "condition_type": "Key Press Count",
                    "condition_value": "A|2",
                },
                {
                    "id": "photo",
                    "title": "Screenshots",
                    "description": "",
                    "condition_type": "Screenshots Count",
                    "condition_value": "1",
                },
            ],
        }
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(data, file)
        watcher = AchievementWatcher(
            object(), self.game_directory, load_config(self.config_path)
        )
        states = {ord("A"): False, 0x7B: False, 0x2C: False}
        with patch(
            "watcher.is_virtual_key_pressed",
            side_effect=lambda key: states.get(key, False),
        ):
            watcher._sample_inputs(True)
            states.update({ord("A"): True, 0x7B: True})
            watcher._sample_inputs(True)
            watcher._sample_inputs(True)
            states.update({ord("A"): False, 0x7B: False})
            watcher._sample_inputs(True)
            states[ord("A")] = True
            watcher._sample_inputs(True)

        self.assertEqual(watcher.key_press_counts["A"], 2)
        self.assertEqual(watcher.stats["screenshots_taken"], 1)

    def test_compound_conditions_apply_and_or_semantics(self):
        data = {
            "enabled": True,
            "stats": {"sessions_played": 1},
            "achievements": [
                {
                    "id": "or",
                    "title": "OR",
                    "description": "",
                    "condition_type": "Playtime (Seconds)",
                    "condition_value": "10",
                    "compound_op": "OR",
                    "second_condition_type": "Sessions Played",
                    "second_condition_value": "1",
                },
                {
                    "id": "and-false",
                    "title": "AND false",
                    "description": "",
                    "condition_type": "Playtime (Seconds)",
                    "condition_value": "10",
                    "compound_op": "AND",
                    "second_condition_type": "Sessions Played",
                    "second_condition_value": "1",
                },
                {
                    "id": "and-true",
                    "title": "AND true",
                    "description": "",
                    "condition_type": "Playtime (Seconds)",
                    "condition_value": "1",
                    "compound_op": "AND",
                    "second_condition_type": "Sessions Played",
                    "second_condition_value": "1",
                },
            ],
        }
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(data, file)
        watcher = AchievementWatcher(
            object(), self.game_directory, load_config(self.config_path)
        )
        watcher.session_seconds = 2
        unlocked = []
        with patch.object(
            watcher, "_mark_unlocked", side_effect=lambda item: unlocked.append(item["id"]) or True
        ):
            with patch.object(watcher, "_show_toast"):
                with patch("watcher.play_notification_sound"):
                    watcher._check_achievements()

        self.assertEqual(unlocked, ["or", "and-true"])

    def test_notification_settings_reject_invalid_theme_and_escaping_paths(self):
        data = self.write_config()
        for field, value in (
            ("theme", "Nintendo"),
            ("language", "fr"),
            ("sound_path", os.path.join("..", "unlock.wav")),
        ):
            with self.subTest(field=field):
                invalid_data = dict(data)
                invalid_data[field] = value
                with open(self.config_path, "w", encoding="utf-8") as file:
                    json.dump(invalid_data, file)
                with self.assertRaises(ValueError):
                    load_config(self.config_path)

        invalid_data = dict(data)
        invalid_data["achievements"] = [
            dict(data["achievements"][0], icon_path=os.path.join("..", "icon.png"))
        ]
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(invalid_data, file)
        with self.assertRaises(ValueError):
            load_config(self.config_path)

    def test_test_mode_shows_sample_using_disabled_game_config(self):
        config = {
            "enabled": False,
            "theme": "Xbox",
            "language": "ar",
            "sound_path": os.path.join("sounds", "test.wav"),
            "achievements": [],
        }
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(config, file)

        with patch(
            "sys.argv",
            ["watcher.py", "--game-dir", self.game_directory, "--test"],
        ):
            with patch("watcher.set_process_dpi_awareness"):
                with patch("watcher.tk.Tk") as root_factory:
                    with patch("watcher.Toast") as toast:
                        with patch("watcher.play_notification_sound") as play_sound:
                            root = root_factory.return_value
                            toast.side_effect = lambda *args: args[-2](None)
                            self.assertEqual(main(), 0)

        self.assertEqual(toast.call_args.args[3], "Xbox")
        self.assertEqual(toast.call_args.args[6], "ar")
        self.assertEqual(
            os.path.normcase(play_sound.call_args.args[0]),
            os.path.normcase(os.path.join(self.game_directory, "sounds", "test.wav")),
        )
        root.quit.assert_called_once()
        root.mainloop.assert_called_once()

    def test_game_process_must_be_inside_game_directory(self):
        executable = os.path.join(self.game_directory, "bin", "game.exe")
        sibling = self.game_directory + "_backup\\game.exe"
        self.assertTrue(is_game_executable(executable, self.game_directory))
        self.assertFalse(is_game_executable(sibling, self.game_directory))
        self.assertFalse(is_game_executable(os.path.join(self.game_directory, "notes.txt"), self.game_directory))

    def test_game_start_uses_earliest_process_creation_time(self):
        class FakeProcess:
            def __init__(self, start_time):
                self.start_time = start_time

            def create_time(self):
                return self.start_time

        self.assertEqual(get_game_start_time([FakeProcess(20), FakeProcess(10)]), 10)

    def test_key_combo_parser_maps_supported_keys(self):
        self.assertEqual(parse_key_combo("CTRL+SHIFT+K"), (0x11, 0x10, ord("K")))
        self.assertEqual(parse_key_combo("F12+PRINTSCREEN"), (0x7B, 0x2C))
        with self.assertRaises(ValueError):
            parse_key_combo("CTRL+NO_SUCH_KEY")

    def test_save_path_rejects_absolute_and_parent_paths(self):
        self.assertIsNone(resolve_save_path(self.game_directory, "..\\outside.sav"))
        self.assertIsNone(resolve_save_path(self.game_directory, os.path.abspath("outside.sav")))
        expected = os.path.normcase(os.path.realpath(os.path.join(self.game_directory, "saves", "slot.sav")))
        self.assertEqual(resolve_save_path(self.game_directory, "saves/slot.sav"), expected)

    def test_unlock_is_persisted_once(self):
        self.write_config()
        watcher = AchievementWatcher.__new__(AchievementWatcher)
        watcher.config_path = self.config_path
        achievement = {"id": "test-achievement"}

        self.assertTrue(watcher._mark_unlocked(achievement))
        self.assertFalse(watcher._mark_unlocked(achievement))
        with open(self.config_path, "r", encoding="utf-8") as file:
            updated = json.load(file)
        self.assertTrue(updated["achievements"][0]["unlocked"])

    def test_playtime_unlocks_at_threshold(self):
        config = self.write_config()
        watcher = AchievementWatcher(object(), self.game_directory, config)
        watcher.session_seconds = 60

        with patch.object(watcher, "_show_toast"):
            if os.name == "nt":
                with patch("watcher.winsound.MessageBeep"):
                    watcher._check_achievements()
            else:
                watcher._check_achievements()

        self.assertTrue(load_config(self.config_path)["achievements"][0]["unlocked"])

    def test_all_condition_types_are_evaluated(self):
        save_path = os.path.join(self.game_directory, "saves", "slot.sav")
        log_path = os.path.join(self.game_directory, "logs", "game.log")
        os.makedirs(os.path.dirname(save_path))
        os.makedirs(os.path.dirname(log_path))
        with open(save_path, "w", encoding="utf-8") as file:
            file.write("save")
        with open(log_path, "w", encoding="utf-8") as file:
            file.write("VICTORY")
        os.utime(save_path, (100, 100))

        conditions = (
            ("Playtime (Seconds)", "5"),
            ("Total Playtime (Minutes)", "2"),
            ("Sessions Played", "3"),
            ("Key Combo", "CTRL+SHIFT+K"),
            ("Save File Modified", "saves/slot.sav"),
            ("Log / Text Match", "logs/game.log|VICTORY"),
            ("Night Owl (Hour Range)", "23-03"),
            ("Screenshot Taken", ""),
            ("Platinum (All Unlocked)", ""),
        )
        data = {
            "enabled": True,
            "stats": {"total_playtime_seconds": 121, "sessions_played": 5},
            "achievements": [
                {
                    "id": "condition-{}".format(index),
                    "title": condition_type,
                    "description": "Condition test",
                    "condition_type": condition_type,
                    "condition_value": condition_value,
                    "unlocked": False,
                }
                for index, (condition_type, condition_value) in enumerate(conditions)
            ],
        }
        with open(self.config_path, "w", encoding="utf-8") as file:
            json.dump(data, file)
        config = load_config(self.config_path)
        watcher = AchievementWatcher(object(), self.game_directory, config)
        watcher.session_seconds = 10
        watcher.game_start_time = 0

        with patch("watcher.is_virtual_key_pressed", return_value=True) as key_pressed:
            watcher._sample_inputs(True)
            with patch("watcher.datetime") as mocked_datetime:
                mocked_datetime.now.return_value.hour = 2
                with patch.object(watcher, "_mark_unlocked", return_value=True):
                    with patch.object(watcher, "_show_toast"):
                        with patch("watcher.play_notification_sound"):
                            watcher._check_achievements()

        self.assertTrue(all(item["unlocked"] for item in watcher.achievements))
        self.assertIn(0x11, [call.args[0] for call in key_pressed.call_args_list])
        self.assertIn(0x2C, [call.args[0] for call in key_pressed.call_args_list])

    def test_poll_persists_session_and_total_playtime_stats(self):
        self.write_config()

        class FakeRoot:
            def __init__(self):
                self.after_intervals = []

            def after(self, interval, _callback):
                self.after_intervals.append(interval)

            def destroy(self):
                pass

        root = FakeRoot()
        watcher = AchievementWatcher(root, self.game_directory, load_config(self.config_path))
        with patch("watcher.find_game_processes", side_effect=[[object()], [object()]]):
            with patch("watcher.get_game_start_time", return_value=100):
                with patch("watcher.time.time", return_value=130):
                    with patch("watcher.time.monotonic", side_effect=[10, 10.5]):
                        with patch("watcher.psutil.boot_time", return_value=100):
                            with patch.object(watcher, "_check_achievements"):
                                watcher.poll()
                                watcher.poll()

        saved = load_config(self.config_path)["stats"]
        self.assertEqual(saved["sessions_played"], 1)
        self.assertAlmostEqual(saved["total_playtime_seconds"], 30.5)
        self.assertEqual(root.after_intervals, [500, 500])

    def test_save_file_unlocks_only_after_game_start(self):
        save_path = os.path.join(self.game_directory, "saves", "slot.sav")
        os.makedirs(os.path.dirname(save_path))
        with open(save_path, "w", encoding="utf-8") as file:
            file.write("save")
        os.utime(save_path, (101, 101))
        config = self.write_config(
            condition_type="Save File Modified",
            condition_value="saves/slot.sav",
        )
        watcher = AchievementWatcher(object(), self.game_directory, config)
        watcher.game_start_time = 100

        with patch.object(watcher, "_show_toast"):
            if os.name == "nt":
                with patch("watcher.winsound.MessageBeep"):
                    watcher._check_achievements()
            else:
                watcher._check_achievements()

        self.assertTrue(load_config(self.config_path)["achievements"][0]["unlocked"])

    def test_save_file_condition_does_not_unlock_at_game_start_timestamp(self):
        save_path = os.path.join(self.game_directory, "slot.sav")
        with open(save_path, "w", encoding="utf-8") as file:
            file.write("save")
        os.utime(save_path, (100, 100))
        config = self.write_config(
            condition_type="Save File Modified",
            condition_value="slot.sav",
        )
        watcher = AchievementWatcher(object(), self.game_directory, config)
        watcher.game_start_time = 100

        with patch.object(watcher, "_show_toast"):
            watcher._check_achievements()

        self.assertFalse(load_config(self.config_path)["achievements"][0]["unlocked"])

    def test_daemon_backs_up_config_and_launches_one_watcher_per_active_game(self):
        config = self.write_config()
        application_data_directory = os.path.join(
            self.game_directory, "application-data"
        )
        os.makedirs(application_data_directory)
        library_path = os.path.join(
            application_data_directory, "games_library.json"
        )
        with open(library_path, "w", encoding="utf-8") as file:
            json.dump(
                [
                    {
                        "name": "Example",
                        "game_dir": self.game_directory,
                        "exe_name": "game.exe",
                    }
                ],
                file,
            )

        class FakeChild:
            def __init__(self):
                self.running = True

            def poll(self):
                return None if self.running else 0

            def terminate(self):
                self.running = False

            def wait(self, timeout=None):
                return 0

            def kill(self):
                self.running = False

        launched = []

        def fake_process_factory(command, **options):
            launched.append((command, options))
            return FakeChild()

        daemon = GameLibraryDaemon(
            application_data_directory,
            process_factory=fake_process_factory,
        )
        direct_watcher_lock = _acquire_daemon_lock(
            str(game_watcher_lock_path(self.game_directory, application_data_directory))
        )
        with patch("watcher.find_game_processes", return_value=[object()]):
            daemon.poll_once()
            self.assertEqual(launched, [])
            _release_daemon_lock(direct_watcher_lock)
            daemon.poll_once()

        central_path = library_config_path(
            self.game_directory, application_data_directory
        )
        self.assertTrue(os.path.isfile(central_path))
        with open(central_path, "r", encoding="utf-8") as file:
            backed_up = json.load(file)
        self.assertEqual(backed_up["achievements"], config["achievements"])
        self.assertIn("days_played", backed_up["stats"])
        self.assertEqual(len(launched), 1)
        self.assertIn("--game-dir", launched[0][0])
        self.assertIn("--config-path", launched[0][0])
        self.assertEqual(len(daemon.watcher_processes), 1)
        daemon.stop_watchers()

    def test_central_watcher_keeps_working_when_game_folder_sync_is_denied(self):
        config = self.write_config()
        central_path = os.path.join(self.game_directory, "backup", "game.json")
        os.makedirs(os.path.dirname(central_path))
        with open(central_path, "w", encoding="utf-8") as file:
            json.dump(config, file)
        watcher = AchievementWatcher(
            object(),
            self.game_directory,
            config,
            config_path=central_path,
        )
        def write_with_protected_game_folder(path, data):
            if os.path.abspath(path) == self.config_path:
                raise PermissionError("protected game directory")
            return write_config(path, data)

        config["stats"] = {"total_playtime_seconds": 10}
        with self.assertLogs("watcher", level="WARNING"):
            with patch(
                "watcher.write_config",
                side_effect=write_with_protected_game_folder,
            ):
                watcher._write_config(config)

        with open(central_path, "r", encoding="utf-8") as file:
            self.assertEqual(json.load(file)["stats"], {"total_playtime_seconds": 10})

    def test_daemon_lock_prevents_a_second_instance(self):
        lock_path = os.path.join(self.game_directory, "daemon.lock")
        lock_file = _acquire_daemon_lock(lock_path)
        self.assertIsNotNone(lock_file)
        try:
            self.assertIsNone(_acquire_daemon_lock(lock_path))
        finally:
            _release_daemon_lock(lock_file)
        second_lock = _acquire_daemon_lock(lock_path)
        self.assertIsNotNone(second_lock)
        _release_daemon_lock(second_lock)

    def test_daemon_cli_runs_without_a_game_directory(self):
        with patch("watcher.sys.argv", ["watcher.py", "--daemon"]):
            with patch.object(GameLibraryDaemon, "run_forever", return_value=0) as run:
                self.assertEqual(main(), 0)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()

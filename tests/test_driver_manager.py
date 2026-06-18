"""Tests for _driver_manager.py"""
import time
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException

from app._driver_manager import CourseHandler


@pytest.fixture(autouse=True)
def _init_global_config():
    """Ensure global_config is seeded for tests that need it."""
    from app._driver_manager import global_config
    global_config.setdefault("auto_course", {})
    global_config["auto_course"].setdefault("restore_cookies", True)


class TestPretendActive:
    def test_driver_dead_triggers_callback_and_breaks(self):
        """浏览器断开时：调用回调，不再调用 switch_to.window"""
        cb = MagicMock()
        handler = CourseHandler(on_error=cb)
        handler._driver = MagicMock()
        # window_handles 是 property，用 PropertyMock 让它抛异常
        type(handler._driver).window_handles = PropertyMock(
            side_effect=InvalidSessionIdException(
                "session deleted as the browser has closed the connection"
            )
        )

        handler.pretend_active()
        time.sleep(0.3)

        cb.assert_called_once()
        assert "浏览器连接已断开" in cb.call_args[0][0]
        handler._driver.switch_to.window.assert_not_called()

    def test_no_callback_still_safe(self):
        """不设 on_error 也不崩溃"""
        handler = CourseHandler(on_error=None)
        handler._driver = MagicMock()
        type(handler._driver).window_handles = PropertyMock(
            side_effect=InvalidSessionIdException("dead")
        )

        handler.pretend_active()
        time.sleep(0.3)


class TestScriptMonitor:
    def test_consecutive_failures_trigger_callback(self):
        """监控连续 3 次执行脚本失败后触发回调"""
        cb = MagicMock()
        handler = CourseHandler(on_error=cb)
        handler._driver = MagicMock()
        handler._driver.execute_script.side_effect = WebDriverException("no session")

        with patch("app._driver_manager.time.sleep", return_value=None):
            handler._start_script_monitor()
            handler._monitor_thread.join(timeout=5)

        cb.assert_called_once()
        assert "连续" in cb.call_args[0][0]

    def test_monitor_with_alive_script(self):
        """脚本正常存活时，监控不触发回调"""
        cb = MagicMock()
        handler = CourseHandler(on_error=cb)
        handler._driver = MagicMock()
        handler._driver.execute_script.return_value = True

        with patch("app._driver_manager.time.sleep", return_value=None):
            handler._start_script_monitor()
            time.sleep(0.3)
            handler._monitor_active = False
            handler._monitor_thread.join(timeout=2)

        cb.assert_not_called()


class TestRestartBrowser:
    def test_restart_sequence(self):
        """restart_browser 按顺序调用 quit → refresh → launch → inject → mouse"""
        handler = CourseHandler()
        handler._driver = MagicMock()
        handler._driver.window_handles = ["h1"]

        with (
            patch.object(handler, "driver_quit") as m_quit,
            patch.object(handler, "refresh_settings") as m_refresh,
            patch.object(handler, "launch_driver") as m_launch,
            patch.object(handler, "launch_script") as m_inject,
            patch.object(handler, "pretend_active") as m_mouse,
        ):
            handler.restart_browser()

            m_quit.assert_called_once()
            m_refresh.assert_called_once()
            m_launch.assert_called_once()
            m_inject.assert_called_once()
            m_mouse.assert_called_once()

    def test_restart_on_launch_failure_reports_error(self):
        """launch_driver 失败（driver 仍为 None）时调用回调"""
        cb = MagicMock()
        handler = CourseHandler(on_error=cb)
        handler._driver = None

        with patch.object(handler, "driver_quit"), \
             patch.object(handler, "refresh_settings"), \
             patch.object(handler, "launch_driver") as m_launch:
            m_launch.side_effect = None  # launch_driver doesn't throw, just leaves driver=None
            handler.restart_browser()

            cb.assert_called_once()
            assert "重启失败" in cb.call_args[0][0]


class TestDriverQuit:
    def test_sets_driver_to_none(self):
        """driver_quit 后 self._driver 应为 None"""
        handler = CourseHandler()
        mock_driver = MagicMock()
        mock_driver.window_handles = ["h1"]
        handler._driver = mock_driver

        with patch.object(handler, "_cookies_to_str", return_value=""), \
             patch("app._driver_manager.save_config"):
            handler.driver_quit()

        assert handler._driver is None
        mock_driver.quit.assert_called_once()

    def test_driver_quit_with_exception_sets_none(self):
        """window_handles 抛异常时，_driver 仍被置为 None"""
        handler = CourseHandler()
        handler._driver = MagicMock()
        type(handler._driver).window_handles = PropertyMock(
            side_effect=WebDriverException("dead")
        )

        handler.driver_quit()

        assert handler._driver is None

    def test_driver_already_none_is_safe(self):
        """_driver 已经是 None 时调用 driver_quit 不崩溃"""
        handler = CourseHandler()
        handler._driver = None
        handler.driver_quit()


class TestScriptInjection:
    SCRIPT_PATH = str(Path(__file__).resolve().parent.parent / "src" / "main_script" / "script.js")

    def test_continue_flag_injected_when_true(self):
        """continue_after_completion=True 时注入对应 JS 变量"""
        from app._driver_manager import global_config
        global_config.setdefault("auto_course", {})["continue_after_completion"] = True

        with patch("app._driver_manager.get_path_config", return_value=Path(self.SCRIPT_PATH)):
            handler = CourseHandler()
            handler._settings.force_speed = False
            handler._settings.speed = 2.0
            code = handler._init_script()

        assert "globalThis.CONTINUE_AFTER_COMPLETION = true" in code

    def test_continue_flag_injected_when_false(self):
        """continue_after_completion=False 时注入 false"""
        from app._driver_manager import get_path_config, global_config
        global_config.setdefault("auto_course", {})["continue_after_completion"] = False

        with patch("app._driver_manager.get_path_config", return_value=Path(self.SCRIPT_PATH)):
            handler = CourseHandler()
            handler._settings.force_speed = False
            handler._settings.speed = 2.0
            code = handler._init_script()

        assert "globalThis.CONTINUE_AFTER_COMPLETION = false" in code

import logging
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import support

import applog


class _Collector:
    def __init__(self):
        self.calls = []
        self.event = threading.Event()

    def __call__(self, source, exc_type, exc_value, exc_tb, text=""):
        self.calls.append((source, exc_type.__name__, str(exc_value), text))
        self.event.set()


class LoggingSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        self._previous_hooks = (sys.excepthook, threading.excepthook)

    def tearDown(self):
        applog.close_logging()
        applog.restore_exception_hooks(self._previous_hooks)
        self.temp.cleanup()

    def test_configure_logging_writes_rotating_log_with_module_name(self):
        path = applog.configure_logging(self.data_dir)
        self.assertEqual(path, self.data_dir / "logs" / "app.log")
        applog.get_logger("storage").info("hello from the test")
        applog.close_logging()
        text = path.read_text(encoding="utf-8")
        self.assertIn("INFO", text)
        self.assertIn("custom_rpc.storage", text)
        self.assertIn("hello from the test", text)
        self.assertRegex(text.splitlines()[0], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ")
        self.assertIsNone(applog.current_log_path())

    def test_rotating_handler_settings(self):
        applog.configure_logging(self.data_dir)
        handlers = [
            h for h in logging.getLogger(applog.BASE_LOGGER).handlers
            if isinstance(h, logging.handlers.RotatingFileHandler)
        ]
        self.assertEqual(len(handlers), 1)
        self.assertEqual(handlers[0].maxBytes, 1024 * 1024)
        self.assertEqual(handlers[0].backupCount, 3)
        self.assertEqual(applog.MAX_BYTES, 1024 * 1024)
        self.assertEqual(applog.BACKUP_COUNT, 3)

    def test_rotation_creates_backup_and_keeps_logs_bounded(self):
        path = applog.configure_logging(self.data_dir)
        logger = applog.get_logger("rotation")
        line = "x" * 900
        for index in range(1300):
            logger.info("%s-%d", line, index)
        applog.close_logging()
        self.assertTrue(path.exists())
        self.assertTrue(path.with_name("app.log.1").exists())
        self.assertLessEqual(path.stat().st_size, applog.MAX_BYTES)

    def test_unwritable_data_dir_does_not_raise(self):
        blocker = self.data_dir / "logs"
        blocker.write_text("not a folder", encoding="utf-8")
        self.assertIsNone(applog.configure_logging(self.data_dir))
        self.assertTrue(applog.setup_error())
        applog.get_logger("test").error("this must not raise")


class RedactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        self.key = "0123456789abcdef" * 4
        applog.configure_logging(self.data_dir, pairing_key=self.key)

    def tearDown(self):
        applog.close_logging()
        self.temp.cleanup()

    def _log_text(self) -> str:
        applog.close_logging()
        return (self.data_dir / "logs" / "app.log").read_text(encoding="utf-8")

    def test_pairing_key_is_never_written(self):
        applog.get_logger("x").info("key is %s", self.key)
        text = self._log_text()
        self.assertNotIn(self.key, text)
        self.assertIn("[redacted]", text)

    def test_tab_titles_urls_headers_and_hex_secrets_are_redacted(self):
        applog.register_sensitive("Secret Tab Title")
        logger = applog.get_logger("x")
        logger.info("title Secret Tab Title")
        logger.info("page https://example.com/watch?v=123")
        logger.info("X-CustomRPC-Key: abcdef0123456789")
        logger.info("Authorization: Bearer top-secret-value")
        logger.info("pairing_key=mykey123")
        logger.info("hash " + "f" * 64)
        text = self._log_text()
        for leaked in (
            "Secret Tab Title", "example.com", "abcdef0123456789", "top-secret-value",
            "mykey123", "f" * 64,
        ):
            self.assertNotIn(leaked, text)
        self.assertIn("[redacted-url]", text)
        self.assertIn("X-CustomRPC-Key: [redacted]", text)

    def test_unknown_exception_text_is_redacted_in_traceback(self):
        try:
            raise ValueError(f"failed with {self.key} at https://example.com/private")
        except ValueError:
            text = applog.record_exception("test", *sys.exc_info())
        self.assertIn("Traceback", text)
        self.assertNotIn(self.key, text)
        self.assertNotIn("https://example.com/private", text)
        self.assertNotIn(self.key, self._log_text())


class ExceptionHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        applog.configure_logging(self.data_dir, pairing_key="b" * 64)
        self._previous_hooks = (sys.excepthook, threading.excepthook)

    def tearDown(self):
        applog.close_logging()
        applog.restore_exception_hooks(self._previous_hooks)
        self.temp.cleanup()

    def _log_text(self) -> str:
        applog.close_logging()
        return (self.data_dir / "logs" / "app.log").read_text(encoding="utf-8")

    def test_sys_excepthook_logs_traceback_and_reports(self):
        collector = _Collector()
        applog.install_exception_hooks(collector)
        try:
            raise RuntimeError("main boom")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        self.assertEqual(len(collector.calls), 1)
        source, name, message, text = collector.calls[0]
        self.assertEqual(source, "main")
        self.assertEqual(name, "RuntimeError")
        self.assertEqual(message, "main boom")
        self.assertIn("Traceback", text)
        log_text = self._log_text()
        self.assertIn("Unhandled exception (main)", log_text)
        self.assertIn("RuntimeError: main boom", log_text)
        self.assertIn("Traceback", log_text)

    def test_threading_excepthook_logs_traceback(self):
        collector = _Collector()
        applog.restore_exception_hooks((sys.__excepthook__, threading.__excepthook__))
        applog.install_exception_hooks(collector)

        def boom():
            raise KeyError("thread boom")

        worker = threading.Thread(target=boom, name="boom-thread")
        worker.start()
        worker.join(5)
        self.assertTrue(collector.event.wait(5), "thread hook did not report")
        source, name, message, _text = collector.calls[0]
        self.assertEqual(source, "thread:boom-thread")
        self.assertEqual(name, "KeyError")
        log_text = self._log_text()
        self.assertIn("Unhandled exception (thread:boom-thread)", log_text)
        self.assertIn("KeyError: 'thread boom'", log_text)

    def test_keyboard_interrupt_and_system_exit_are_not_reported_as_crashes(self):
        collector = _Collector()
        applog.restore_exception_hooks((lambda *args: None, threading.__excepthook__))
        applog.install_exception_hooks(collector)
        for exc_type in (KeyboardInterrupt, SystemExit):
            try:
                raise exc_type()
            except BaseException:
                sys.excepthook(*sys.exc_info())
        self.assertEqual(collector.calls, [])
        log_text = self._log_text()
        self.assertNotIn("Unhandled exception", log_text)

    def test_tk_callback_exception_is_captured_and_logged(self):
        try:
            import tkinter as tk
        except Exception:  # pragma: no cover - Tk is part of Python on Windows
            self.skipTest("Tkinter is not available")
        try:
            root = tk.Tk()
        except Exception as exc:  # pragma: no cover - headless CI
            self.skipTest(f"Tk could not start: {exc}")
        collector = _Collector()
        try:
            root.withdraw()
            handler = applog.install_tk_exception_hook(root, collector)
            self.assertIs(root.report_callback_exception, handler)

            def failing_callback():
                raise RuntimeError("tk callback boom")

            root.after(0, failing_callback)
            root.after(120, root.quit)
            root.mainloop()
        finally:
            try:
                root.destroy()
            except Exception:
                pass
        self.assertEqual(len(collector.calls), 1)
        source, name, message, text = collector.calls[0]
        self.assertEqual(source, "tk")
        self.assertEqual(name, "RuntimeError")
        self.assertEqual(message, "tk callback boom")
        self.assertIn("Traceback", text)
        log_text = self._log_text()
        self.assertIn("Unhandled exception (tk)", log_text)
        self.assertIn("RuntimeError: tk callback boom", log_text)


if __name__ == "__main__":
    unittest.main()

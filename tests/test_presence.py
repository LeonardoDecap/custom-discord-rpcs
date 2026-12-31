import unittest

import support
from presence import PresenceRuntime
from support import custom_preset, tab


class FakeClient:
    def __init__(self, application_id, fail_update=False):
        self.client_id = str(application_id)
        self.fail_update = fail_update
        self.updates = []
        self.cleared = 0
        self.closed = 0
        self.alive = True

    def is_alive(self):
        return self.alive

    def update(self, fields):
        if self.fail_update:
            raise OSError("simulated Discord update failure")
        self.updates.append(dict(fields))
        return {"name": "Test App", "application_id": self.client_id, "details": fields.get("details", "")}

    def clear(self):
        self.cleared += 1

    def close(self):
        self.closed += 1


class FakeFactory:
    def __init__(self, fail_times=0, fail_update=False):
        self.fail_times = fail_times
        self.fail_update = fail_update
        self.clients = []
        self.calls = []

    def __call__(self, application_id):
        self.calls.append(str(application_id))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ConnectionError("simulated Discord not running")
        client = FakeClient(application_id, fail_update=self.fail_update)
        self.clients.append(client)
        return client


FORTNITE_XBOX = tab(
    "https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2",
    "Fortnite | Xbox Cloud Gaming",
    1,
)


def no_discord():
    """Probe used by idle tests: no Discord pipe, so the state is Disconnected."""
    return False


class PresenceRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()

    def test_connect_update_and_clear_when_trigger_closes(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        result = runtime.tick(1000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(result.preset["name"], "Fortnite")
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(len(factory.clients), 1)
        client = factory.clients[0]
        self.assertEqual(client.client_id, "1578202618239393863")
        self.assertEqual(len(client.updates), 1)
        fields = client.updates[0]
        self.assertEqual(fields["start"], 1000)
        self.assertIn("large_image", fields)
        self.assertNotIn("details", fields)
        self.assertNotIn("state", fields)

        # Closing the tab clears and closes the Discord client.
        closed = runtime.tick(1005.0, self.presets, set(), [], True, False)
        self.assertIsNone(closed.preset)
        self.assertEqual(client.cleared, 1)
        self.assertEqual(client.closed, 1)
        self.assertIsNone(runtime.client)
        self.assertEqual(runtime.discord, "Disconnected")

    def test_switching_presets_reconnects_with_new_timer_and_fields(self):
        first = custom_preset(
            id="first",
            name="First Preset",
            kind="custom",
            source_type="desktop",
            app_path="GameA.exe",
            website_url="",
            details="",
            state="",
            application_id="111111111111111111",
            large_image="",
            small_image="",
            buttons=[],
            integration="custom",
        )
        second = custom_preset(
            id="second",
            name="Second Preset",
            kind="custom",
            source_type="website",
            app_path="",
            website_url="https://minecraft.net/",
            details="Details B",
            state="State B",
            application_id="222222222222222222",
            large_image="cover_b",
            small_image="",
            buttons=[{"label": "Get", "url": "https://example.com/"}],
            integration="custom",
        )
        tab = support.tab("https://minecraft.net/", "Minecraft", 1)
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        result = runtime.tick(1000.0, [first, second], {"gamea.exe"}, [tab], True, False)
        self.assertEqual(result.preset["name"], "First Preset")
        first_client = factory.clients[0]
        self.assertEqual(first_client.client_id, "111111111111111111")
        self.assertEqual(first_client.updates[0]["start"], 1000)

        # Reordering makes the other preset win. It reconnects with its own
        # Application ID, its own fields, and a fresh timer.
        runtime.tick(1010.0, [second, first], {"gamea.exe"}, [tab], True, False)
        self.assertEqual(first_client.cleared, 1)
        self.assertEqual(first_client.closed, 1)
        self.assertEqual(len(factory.clients), 2)
        second_client = factory.clients[1]
        self.assertEqual(second_client.client_id, "222222222222222222")
        fields = second_client.updates[0]
        self.assertEqual(fields["start"], 1010)
        self.assertEqual(fields["details"], "Details B")
        self.assertEqual(fields["state"], "State B")
        self.assertEqual(fields["large_image"], "cover_b")
        self.assertEqual(fields["buttons"][0]["label"], "Get")
        self.assertNotIn("discord.gg", str(fields).lower())

        # Staying on the same preset keeps the timer and the client.
        runtime.tick(1020.0, [second, first], {"gamea.exe"}, [tab], True, False)
        self.assertEqual(len(factory.clients), 2)
        self.assertEqual(second_client.updates[0]["start"], 1010)

        # Reordering back starts a new session for the first preset.
        runtime.tick(1030.0, [first, second], {"gamea.exe"}, [tab], True, False)
        self.assertEqual(second_client.cleared, 1)
        self.assertEqual(len(factory.clients), 3)
        self.assertEqual(factory.clients[2].updates[0]["start"], 1030)

    def test_dropout_within_hold_keeps_presence_then_long_loss_clears(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        runtime.tick(2000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        client = factory.clients[0]
        self.assertEqual(client.client_id, "1578202618239393863")
        self.assertEqual(runtime.engine.group_starts.get("preset:builtin-fortnite-minimal"), 2000)

        # A short gap is held: presence stays up with the same timer.
        held = runtime.tick(2002.0, self.presets, set(), [], True, False)
        self.assertEqual(held.preset["name"], "Fortnite")
        self.assertEqual(held.start, 2000)
        self.assertEqual(client.cleared, 0)

        # The tab stays closed past the hold window: clear and reset the timer.
        runtime.tick(2010.0, self.presets, set(), [], True, False)
        self.assertEqual(client.cleared, 1)
        self.assertEqual(client.closed, 1)
        self.assertIsNone(runtime.client)
        self.assertEqual(runtime.discord, "Disconnected")
        self.assertNotIn("preset:builtin-fortnite-minimal", runtime.engine.group_starts)

        # The tab returns: a fresh session starts a new timer.
        runtime.tick(2020.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.clients), 2)
        self.assertEqual(factory.clients[1].updates[0]["start"], 2020)

    def test_pause_clears_and_resume_keeps_timer(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        runtime.tick(3000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        client = factory.clients[0]
        paused = runtime.tick(3010.0, self.presets, set(), [FORTNITE_XBOX], True, True)
        self.assertTrue(paused.paused)
        self.assertEqual(client.cleared, 1)
        self.assertEqual(client.closed, 1)
        self.assertEqual(runtime.discord, "Paused")
        self.assertIsNone(runtime.client)
        resumed = runtime.tick(3020.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(resumed.preset["name"], "Fortnite")
        self.assertEqual(factory.clients[1].updates[0]["start"], 3000)

    def test_connect_failure_shows_waiting_and_retries_promptly(self):
        factory = FakeFactory(fail_times=1)
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        waiting = runtime.tick(4000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(waiting.preset["name"], "Fortnite")
        self.assertEqual(waiting.start, 4000)
        self.assertEqual(runtime.discord, "Waiting for Discord")
        self.assertEqual(runtime.publication_error, "ConnectionError")
        self.assertEqual(runtime.published_preset, "None")
        self.assertEqual(runtime.retry_delay, 0.5)
        self.assertEqual(len(factory.calls), 1)
        # Before the first short retry window there is no new attempt.
        runtime.tick(4000.4, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 1)
        # After 0.5 seconds it connects and keeps the original timer.
        runtime.tick(4000.6, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 2)
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(runtime.publication_error, "")
        self.assertEqual(runtime.retry_delay, 0.0)
        self.assertEqual(factory.clients[0].updates[0]["start"], 4000)

    def test_update_failure_disconnects_and_retries(self):
        factory = FakeFactory(fail_update=True)
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        runtime.tick(5000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(runtime.discord, "Waiting for Discord")
        self.assertEqual(len(factory.clients), 1)
        client = factory.clients[0]
        self.assertEqual(client.closed, 1)
        self.assertEqual(runtime.publication_error, "OSError")
        factory.fail_update = False
        # Existing client object remains fail_update, so a fresh client is created.
        runtime.tick(5000.4, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.clients), 1)
        runtime.tick(5000.6, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.clients), 2)
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(factory.clients[1].updates[0]["start"], 5000)

    def test_waiting_preserves_timer_and_clears_when_trigger_closes(self):
        factory = FakeFactory(fail_times=5)
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        waiting = runtime.tick(4100.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(waiting.preset["name"], "Fortnite")
        self.assertEqual(waiting.start, 4100)
        self.assertEqual(runtime.discord, "Waiting for Discord")
        self.assertEqual(runtime.published_preset, "None")
        self.assertIsNone(runtime.published_application_id)
        self.assertIsNone(runtime.published_activity)

        # The trigger closes while Discord is still unavailable: stop retrying,
        # clear the timer, and never restore the old presence later.
        closed = runtime.tick(4110.0, self.presets, set(), [], True, False)
        self.assertIsNone(closed.preset)
        self.assertEqual(runtime.discord, "Disconnected")
        self.assertEqual(runtime.engine.group_starts, {})
        calls_after_close = len(factory.calls)
        runtime.tick(4115.0, self.presets, set(), [], True, False)
        self.assertEqual(len(factory.calls), calls_after_close)
        self.assertIsNone(runtime.client)
        self.assertEqual(runtime.published_preset, "None")

        # A new trigger later starts a fresh timer and tries at once.
        reopened = runtime.tick(4120.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(reopened.start, 4120)
        self.assertEqual(len(factory.calls), calls_after_close + 1)

    def test_discord_restart_detected_without_30s_wait_and_reconnects_same_timer(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        first = runtime.tick(4200.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(first.start, 4200)
        self.assertEqual(runtime.discord, "Connected")
        old = factory.clients[0]
        old.alive = False  # Discord closed the pipe before the 30 s refresh.
        factory.fail_times = 1

        reconnecting = runtime.tick(4201.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(reconnecting.preset["name"], "Fortnite")
        self.assertEqual(reconnecting.start, 4200)
        self.assertEqual(runtime.discord, "Reconnecting")
        self.assertEqual(old.closed, 1)
        self.assertEqual(old.cleared, 0, "a dead pipe is closed without a clear frame")
        self.assertEqual(len(factory.calls), 2)
        self.assertEqual(runtime.retry_delay, 0.5)

        runtime.tick(4201.3, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 2)
        runtime.tick(4201.6, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 3)
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(factory.clients[1].updates[0]["start"], 4200)

    def test_retry_now_skips_backoff(self):
        factory = FakeFactory(fail_times=1)
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        runtime.tick(4300.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(runtime.discord, "Waiting for Discord")
        runtime.tick(4300.1, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 1)
        runtime.retry_now()
        runtime.tick(4300.2, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(factory.calls), 2)
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(factory.clients[0].updates[0]["start"], 4300)

    def test_periodic_update_and_shutdown_clear(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        runtime.tick(6000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        client = factory.clients[0]
        self.assertEqual(len(client.updates), 1)
        runtime.tick(6010.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(client.updates), 1, "no update before 30 seconds")
        runtime.tick(6030.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(len(client.updates), 2, "activity refreshed after 30 seconds")
        runtime.shutdown()
        self.assertEqual(client.cleared, 1)
        self.assertEqual(client.closed, 1)
        self.assertIsNone(runtime.client)
        self.assertEqual(runtime.discord, "Disconnected")
        runtime.shutdown()
        self.assertEqual(client.cleared, 1, "second shutdown is idempotent")

    def test_custom_preset_fields_and_no_empty_fields(self):
        preset = custom_preset(
            id="custom-fields",
            name="Fields Preset",
            source_type="desktop",
            app_path="Minecraft.exe",
            website_url="",
            details="",
            state="Building",
            large_image="",
        )
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=no_discord)
        result = runtime.tick(7000.0, [preset], {"minecraft.exe"}, [], True, False)
        self.assertEqual(result.preset["name"], "Fields Preset")
        fields = factory.clients[0].updates[0]
        self.assertEqual(fields, {"start": 7000, "state": "Building"})
        self.assertNotIn("details", fields)
        self.assertNotIn("large_image", fields)

    def test_idle_reports_ready_when_discord_pipe_exists(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=lambda: True)
        idle = runtime.tick(8000.0, self.presets, set(), [], True, False)
        self.assertIsNone(idle.preset)
        self.assertEqual(runtime.discord, "Ready")
        self.assertEqual(factory.calls, [], "no handshake while nothing matches")
        # Discord closes while idle: back to Disconnected.
        runtime.discord_probe = no_discord
        runtime.tick(8000.3, self.presets, set(), [], True, False)
        self.assertEqual(runtime.discord, "Disconnected")
        # A broken probe must never crash the worker.
        def broken_probe():
            raise OSError("probe failed")
        runtime.discord_probe = broken_probe
        runtime.tick(8000.6, self.presets, set(), [], True, False)
        self.assertEqual(runtime.discord, "Disconnected")
        # Paused wins over Ready.
        runtime.discord_probe = lambda: True
        runtime.tick(8000.9, self.presets, set(), [], True, True)
        self.assertEqual(runtime.discord, "Paused")

    def test_ready_idle_connects_when_a_preset_matches(self):
        factory = FakeFactory()
        runtime = PresenceRuntime(client_factory=factory, discord_probe=lambda: True)
        runtime.tick(8100.0, self.presets, set(), [], True, False)
        self.assertEqual(runtime.discord, "Ready")
        active = runtime.tick(8101.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(active.preset["name"], "Fortnite")
        self.assertEqual(runtime.discord, "Connected")
        self.assertEqual(factory.clients[0].updates[0]["start"], 8101)
        # The preset closes and the 4 s hold ends: state goes back to Ready.
        held = runtime.tick(8105.0, self.presets, set(), [], True, False)
        self.assertEqual(held.preset["name"], "Fortnite")
        closed = runtime.tick(8106.0, self.presets, set(), [], True, False)
        self.assertIsNone(closed.preset)
        self.assertEqual(runtime.discord, "Ready")
        self.assertEqual(factory.clients[0].cleared, 1)


if __name__ == "__main__":
    unittest.main()

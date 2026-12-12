"""Verify bounded post-stop observation without weakening initial ownership checks."""
from contextlib import nullcontext
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runnable/src/python"))
from dayz_serverman.adapters.windows.graceful_stop import WindowsGracefulStop
from dayz_serverman.domain.lifecycle import InventorySnapshot, LaunchEvidence, LifecycleFailure, ProcessObservation, canonical_process_path


class StopObservationRaceTests(unittest.TestCase):
    """Only fresh proven absence may complete a stop after transient unknown observations."""

    def adapter(self, snapshots, ticks, *, watch_exit=None):
        """Inject deterministic process observations and a bounded monotonic clock."""
        inventory=Mock()
        inventory.candidates=Mock(side_effect=snapshots)
        runner=Mock(return_value=subprocess.CompletedProcess([],0,"",""))
        adapter=WindowsGracefulStop(inventory,runner=runner,clock=Mock(side_effect=ticks),
                                   sleeper=Mock(),timeout_seconds=1,watch_exit=watch_exit)
        return adapter,runner

    def test_unknown_during_exit_waits_for_fresh_proven_absence(self):
        """Send one stop request and wait through the exiting process's unreadable interval."""
        evidence=LaunchEvidence(321,canonical_process_path("DayZServer_x64.exe"),100,"token","handle")
        running=InventorySnapshot((ProcessObservation(321,"DayZServer_x64.exe",100),))
        adapter,runner=self.adapter([running,InventorySnapshot((),False),InventorySnapshot(())],[0,0,0.5])
        adapter.request_stop(evidence)
        runner.assert_called_once()

    def test_process_disappearance_does_not_hide_a_shutdown_crash(self):
        evidence = LaunchEvidence(321, canonical_process_path("DayZServer_x64.exe"), 100, "token", "handle")
        running = InventorySnapshot((ProcessObservation(321, evidence.executable_path, 100),))
        crash = LifecycleFailure("STOP_METHOD_UNPROVEN", "DayZ exited with Windows code 0xC0000005.")
        verify = Mock(side_effect=crash)
        watch = Mock(return_value=nullcontext(verify))
        adapter, runner = self.adapter([running, InventorySnapshot(())], [0, 0], watch_exit=watch)

        with self.assertRaisesRegex(LifecycleFailure, "0xC0000005"):
            adapter.request_stop(evidence)

        watch.assert_called_once_with(evidence)
        runner.assert_called_once()
        verify.assert_called_once()

    def test_shutdown_crash_code_reaches_the_caller(self):
        """A crash while closing is returned after the process is proven absent."""
        evidence = LaunchEvidence(321, canonical_process_path("DayZServer_x64.exe"), 100, "token", "handle")
        running = InventorySnapshot((ProcessObservation(321, evidence.executable_path, 100),))
        watch = Mock(return_value=nullcontext(Mock(return_value=0xC0000005)))
        adapter, _ = self.adapter([running, InventorySnapshot(())], [0, 0], watch_exit=watch)

        self.assertEqual(adapter.request_stop(evidence), 0xC0000005)

    def test_persistent_unknown_remains_a_failure_at_deadline(self):
        """Never equate an inaccessible live process with a successful stop."""
        evidence=LaunchEvidence(321,canonical_process_path("DayZServer_x64.exe"),100,"token","handle")
        running=InventorySnapshot((ProcessObservation(321,"DayZServer_x64.exe",100),))
        adapter,runner=self.adapter([running,InventorySnapshot((),False)],[0,0,1])
        with self.assertRaises(LifecycleFailure) as raised:
            adapter.request_stop(evidence)
        self.assertEqual(raised.exception.code,"PROCESS_STATE_UNKNOWN")
        runner.assert_called_once()

    def test_unproven_initial_ownership_never_sends_stop(self):
        """An incomplete preflight inventory blocks signalling entirely."""
        evidence=LaunchEvidence(321,canonical_process_path("DayZServer_x64.exe"),100,"token","handle")
        adapter,runner=self.adapter([InventorySnapshot((),False)],[])
        with self.assertRaises(LifecycleFailure):
            adapter.request_stop(evidence)
        runner.assert_not_called()

    def test_reused_process_identity_during_wait_fails_immediately(self):
        """A replaced process is an ownership failure, not transient uncertainty."""
        evidence=LaunchEvidence(321,canonical_process_path("DayZServer_x64.exe"),100,"token","handle")
        running=InventorySnapshot((ProcessObservation(321,"DayZServer_x64.exe",100),))
        changed=InventorySnapshot((ProcessObservation(321,"DayZServer_x64.exe",200),))
        adapter,runner=self.adapter([running,changed],[0,0])
        with self.assertRaises(LifecycleFailure) as raised:
            adapter.request_stop(evidence)
        self.assertEqual(raised.exception.code,"PROCESS_OWNERSHIP_UNPROVEN")
        runner.assert_called_once()


if __name__=="__main__":
    unittest.main()

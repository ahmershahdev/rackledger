from ansible.plugins.callback import CallbackBase

from rackledger.ansible_callback import configured_recorder

DOCUMENTATION = """
name: rackledger
type: notification
short_description: Record completed tasks in RackLedger
requirements:
  - enabled in callbacks_enabled
  - RackLedger Python package installed
"""


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "rackledger"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self):
        super().__init__()
        self.recorder = configured_recorder()

    def v2_playbook_on_task_start(self, task, is_conditional):
        self.recorder.start(task._uuid)

    def _record(self, result, state, error=None):
        try:
            self.recorder.record(
                result._host.get_name(), result._task._uuid, result._task.get_name(), state, error
            )
        except Exception as exc:
            self._display.warning(f"RackLedger could not record task: {type(exc).__name__}")

    def v2_runner_on_ok(self, result):
        self._record(result, "succeeded")

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._record(result, "failed", "Ansible task failed")

    def v2_runner_on_unreachable(self, result):
        self._record(result, "failed", "Ansible host unreachable")

    def v2_runner_on_skipped(self, result):
        self._record(result, "skipped")

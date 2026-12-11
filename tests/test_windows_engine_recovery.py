# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the Windows pipe reader and worker replacement with real pipes."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

import server


WORKER = """
import json, os, sys
for line in sys.stdin:
    request = json.loads(line)
    if os.environ.get("SPEKTRAFILM_BACKEND") != "cpu":
        sys.exit(23)
    print(json.dumps(dict(ok=True, backend="CPU", pid=os.getpid(),
                          request=request)), flush=True)
"""


class WindowsEngineRecoveryTests(unittest.TestCase):
    def test_export_survives_worker_exit_and_reuses_cpu_process(self):
        popen = subprocess.Popen

        def launch(args, **kwargs):
            if os.name != "nt":
                kwargs.pop("creationflags")
            return popen([sys.executable, "-c", WORKER], **kwargs)

        client = server.RustEngineClient(Path("worker"))
        self.addCleanup(client.close)
        request = dict(input="D800.tif", output="photo.jpg", quality=94)
        with mock.patch.object(server, "IS_WINDOWS", True), \
             mock.patch.dict(os.environ, SPEKTRAFILM_BACKEND="wgpu"), \
             mock.patch.object(server.subprocess, "Popen", side_effect=launch) as start:
            first = client.render(request)
            second = client.render(dict(input="D700.tif", output="next.jpg"))
        self.assertEqual(start.call_count, 2)
        self.assertEqual(first["request"], dict(request, command="render", id=2))
        self.assertEqual(first["pid"], second["pid"])
        self.assertIn("using CPU", first["fallback_reason"])

    def test_worker_exited_between_requests(self):
        client = server.RustEngineClient(Path("worker"))
        client.process = mock.Mock()
        client.process.poll.return_value = 23
        with mock.patch.object(server, "IS_WINDOWS", True), \
             mock.patch.object(server.subprocess, "Popen") as start, \
             mock.patch.object(server, "PipeLineReader"):
            client._start()
        self.assertEqual(start.call_args.kwargs["env"]["SPEKTRAFILM_BACKEND"], "cpu")

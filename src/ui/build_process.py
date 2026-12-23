"""Own and cancel only the compiler process tree started by this Launcher."""

import os
import signal
import subprocess
import sys
import threading


class BuildProcess:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancelled = False
        self.process = None

    def run(self, command, *, capture_output, timeout, **options):
        with self.lock:
            if self.cancelled:
                raise OSError("Compilation cancelled")
            self.process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE if capture_output else None,
                stderr=subprocess.PIPE if capture_output else None,
                start_new_session=sys.platform != "win32",
                creationflags=(
                    subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
                    if sys.platform == "win32"
                    else 0
                ),
                **options,
            )
            process = self.process
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.cancel()
            process.communicate()
            raise
        if self.cancelled:
            raise OSError("Compilation cancelled")
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def cancel(self):
        with self.lock:
            self.cancelled = True
            process = self.process
        if process is None or process.poll() is not None:
            return
        if sys.platform == "win32":
            # Exact owned PID, including gcc/assembler children; never match by name.
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)

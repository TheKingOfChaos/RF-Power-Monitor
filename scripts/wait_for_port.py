"""PlatformIO post-upload hook: wait for the Pico's USB serial port to return.

After flashing, the Pico reboots and its USB CDC port disappears for 1-2 s.
`pio test` opens the port immediately and fails with "could not open port".
This waits until the port is listed again before the test runner continues.

The port is the one given with --upload-port, else test_port or upload_port
from platformio.ini (platformio.local.ini). --test-port alone is not visible
here: give --upload-port too when overriding the ini's port.
"""

import re
import time

try:
    Import("env")  # noqa: F821  (provided by PlatformIO/SCons)
except NameError:  # imported by the unit tests (test/tools), not run by SCons
    env = None

TIMEOUT_S = 15
SETTLE_S = 1.0


def _serial(port):
    """True for a serial port name (COMn, /dev/...), not a BOOTSEL drive."""
    return bool(port) and re.match(r"^(COM\d+|/dev/.+)$", port, re.IGNORECASE) is not None


def port_to_wait_for(env_port, test_port, upload_port):
    """The serial port to wait for, or "" for none.

    env_port is UPLOAD_PORT as PlatformIO set it before the upload: --upload-port
    from the command line, else upload_port from the ini. A value that differs
    from the ini's upload_port came from the command line and wins.
    """
    env_port = env_port or ""
    if _serial(env_port) and env_port.upper() != (upload_port or "").upper():
        return env_port
    for port in (test_port, upload_port, env_port):
        if _serial(port):
            return port
    return ""


def wait_for_port(source, target, env):
    from serial.tools import list_ports

    port = port_to_wait_for(ENV_PORT, env.GetProjectOption("test_port", ""),
                            env.GetProjectOption("upload_port", ""))
    if not port:
        return

    deadline = time.time() + TIMEOUT_S
    time.sleep(SETTLE_S)  # Let the old port vanish first
    while time.time() < deadline:
        if any(p.device.upper() == port.upper() for p in list_ports.comports()):
            time.sleep(SETTLE_S)
            return
        time.sleep(0.2)
    print("wait_for_port: %s did not reappear within %d s" % (port, TIMEOUT_S))


if env is not None:
    # Read now: the upload may replace UPLOAD_PORT with the BOOTSEL drive it found
    ENV_PORT = env.get("UPLOAD_PORT", "")
    env.AddPostAction("upload", wait_for_port)

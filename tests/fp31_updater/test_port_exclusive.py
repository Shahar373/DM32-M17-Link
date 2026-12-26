# SPDX-License-Identifier: MIT
"""The flasher's port and the SDK's port refuse each other (S8-32 case d). A pseudo terminal, not a radio: HOST."""
import os

import pytest

from m17link_updater.errors import UpdateError
from m17link_updater.tool import FlashTool

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Windows opens a COM port exclusively by itself")


@pytest.fixture
def tty():
    master, slave = os.openpty()
    yield os.ttyname(slave)
    os.close(master)
    os.close(slave)


def test_the_flashers_port_is_exclusive_both_ways(tty, rf_root):
    serial = pytest.importorskip("serial")
    tool = FlashTool(rf_root)
    port = tool.serial_port(tty)
    with pytest.raises(serial.SerialException):
        serial.Serial(tty, exclusive=True)
    with pytest.raises(UpdateError, match="port_unavailable"):
        tool.serial_port(tty)
    port.close()
    other = serial.Serial(tty, exclusive=True)
    with pytest.raises(UpdateError, match="port_unavailable"):
        tool.serial_port(tty)
    other.close()

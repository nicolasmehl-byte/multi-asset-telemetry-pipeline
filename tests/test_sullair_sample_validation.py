import contextlib
import io
import unittest
from unittest.mock import Mock, patch

import main


class FakeModbusSocket:
    values = {
        0: 0,
        6: 11,
        7: 2816,
        10: 1800,
        11: 1600,
        68: 1,
        69: 5,
        78: 0,
        79: 0,
    }

    def __init__(self, missing_register=None):
        self.missing_register = missing_register
        self.requested_address = None

    def settimeout(self, _timeout):
        pass

    def connect(self, _address):
        pass

    def sendall(self, request):
        self.requested_address = int.from_bytes(request[8:10], "big")

    def recv(self, _size):
        if self.requested_address == self.missing_register:
            return b"\x00\x01\x00\x00\x00\x03\x01\x84\x02"
        value = self.values[self.requested_address]
        return (
            b"\x00\x01\x00\x00\x00\x05\x01\x04\x02"
            + value.to_bytes(2, "big")
        )

    def close(self):
        pass


class SullairSampleValidationTests(unittest.TestCase):
    def _run_cycle(self, missing_register=None):
        fake_socket = FakeModbusSocket(missing_register)
        save_reading = Mock()
        with (
            patch.object(main.socket, "socket", return_value=fake_socket),
            patch.object(main.time, "sleep"),
            patch.object(main, "save_reading", save_reading),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            main.ciclo_sullair()
        return save_reading

    def test_missing_shutdown_or_warning_register_discards_sample(self):
        for register in (0, 6, 78, 79):
            with self.subTest(register=register):
                save_reading = self._run_cycle(missing_register=register)
                save_reading.assert_not_called()

    def test_complete_sample_is_saved(self):
        save_reading = self._run_cycle()
        save_reading.assert_called_once()


if __name__ == "__main__":
    unittest.main()

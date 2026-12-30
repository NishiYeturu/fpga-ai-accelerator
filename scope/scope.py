"""Basys 3 oscilloscope. Launch the viewer, run offline tests or check the board."""
import argparse
from contextlib import contextmanager, ExitStack
from pathlib import Path
import queue
import sys
import threading

from acquisition import board_check, collect, HINT
from spectrum import check_demos
import fault_link
from diagnostics import diagnose


@contextmanager
def open_board(selected):
    from windows_uart import board_ports, session
    choices = board_ports()
    if selected is None and len(choices) != 1:
        raise ValueError("Connect one Basys 3 on its PROG port. Detected " +
                         (", ".join(choices) or "no FTDI channel B") +
                         ". Use --port COM3 to choose a board.")
    port = selected or choices[0]
    if port not in choices:
        raise ValueError("Expected an active FTDI channel B port.")
    try:
        with session(port) as exchange:
            yield port, exchange
    except OSError as exc:
        if isinstance(exc, PermissionError) or getattr(exc,"winerror",None) == 5:
            raise OSError(f"Windows denied access to {port}. Disconnect any other scope "
                          "or serial app using this port, then click Connect FPGA again.") from exc
        raise OSError(f"{port} unavailable. {HINT}\n{exc}") from exc


class Worker:
    """Only this thread owns the serial port. The UI never waits on UART."""
    def __init__(self, selected=None):
        self.selected = selected
        self.inbox = queue.Queue()
        self.outbox = queue.Queue()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        with ExitStack() as stack:
            link = port = None
            while True:
                command, tag, args = self.inbox.get()
                if command == "quit":
                    return
                try:
                    record = None
                    if command == "connect":
                        stack.close()
                        port, link = stack.enter_context(open_board(self.selected))
                        board_check(link, port)
                        check_demos(link, port)
                        fault_link.board_check(link, port)
                    elif command == "diagnose":
                        record = diagnose(*args, exchange=link, port=port)
                    elif command == "disconnect":
                        stack.close()
                        port = link = None
                    elif command == "capture":
                        record = collect(*args[:2], exchange=link, port=port,
                                         trigger=args[2] if len(args) > 2 else None)
                    else:
                        raise ValueError("Unknown command")
                    self.outbox.put((command, tag, port, record, None))
                except Exception as exc:
                    stack.close()
                    port = link = None
                    self.outbox.put((command, tag, None, None, str(exc)))

    def send(self, command, tag, *args):
        self.inbox.put((command, tag, args))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=str.upper)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--self-test",action="store_true")
    options.add_argument("--list",action="store_true")
    options.add_argument("--check-board",action="store_true")
    args = p.parse_args()
    if args.self_test:
        import unittest
        suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent),
                                                    pattern="test_*.py")
        tests = unittest.TextTestRunner(verbosity=2).run(suite)
        return int(not tests.wasSuccessful() or not tests.testsRun)
    if args.list:
        from windows_uart import board_ports
        print("FTDI channel B ports:", ", ".join(board_ports()) or "none")
        return 0
    if args.check_board:
        with open_board(args.port) as (port, exchange):
            print("Basys 3 /",port,"/ 1 Mbaud / digital test only",flush=True)
            board_check(exchange,port,print)
            check_demos(exchange,port,print)
            fault_link.board_check(exchange,port,print)
            print("PASS - waveform and anomaly models, trigger, UART RX and host FFT.")
            print("External analog acquisition was not tested.")
        return 0
    from viewer import launch
    launch(Worker(args.port))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ImportError, ValueError, OSError) as e:
        sys.exit(f"STOP - {e}")

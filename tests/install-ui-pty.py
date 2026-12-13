"""Real terminal smoke tests (macOS/Linux, Python 3 + Node); isolated HOME, no network."""
import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import signal
import shutil
import struct
import subprocess
import tempfile
import termios
import time

CLI = str(Path(__file__).resolve().parents[1] / 'install.mjs')
NODE = shutil.which('node')


class Terminal:
    def __init__(self, home, *args):
        assert NODE is not None, 'Node.js is required for terminal tests'
        self.master, slave = pty.openpty()
        self.original_flags = termios.tcgetattr(slave)[3]
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 45, 140, 0, 0))
        env = {**os.environ, 'HOME': home, 'LC_ALL': 'C',
               'PATH': str(Path(home) / 'bin') + os.pathsep + os.environ.get('PATH', '')}
        env.pop('PI_CODING_AGENT_DIR', None)
        self.process = subprocess.Popen([NODE, CLI, '--lang', 'en', *args], stdin=slave,
                                        stdout=slave, stderr=slave, env=env)
        os.close(slave)

    def screen(self, expected):
        output = b''
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.1)[0]:
                try:
                    output += os.read(self.master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
            # Wait for the footer, not just the first title bytes of a redraw.
            text = output.decode(errors='replace')
            if expected in text and not select.select([self.master], [], [], 0.1)[0]:
                return text
        # Explicit CLI commands may exit immediately after printing the result;
        # EIO means the PTY closed, not that the expected output was missing.
        text = output.decode(errors='replace')
        if expected in text:
            return text
        raise AssertionError((expected, text))

    def send(self, keys, expected):
        os.write(self.master, keys.encode())
        return self.screen(expected)

    def finish(self):
        os.write(self.master, b'\r')
        # Drain the PTY so terminal shutdown can flush output before process exit.
        output = b''
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if select.select([self.master], [], [], 0.1)[0]:
                try:
                    chunk = os.read(self.master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output += chunk
            elif self.process.poll() is not None:
                break
        assert self.process.wait(timeout=5) == 0
        assert b'\x1b[2J' not in output, 'exit must not clear execution logs'
        assert termios.tcgetattr(self.master)[3] == self.original_flags

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
        self.process.wait(timeout=5)
        os.close(self.master)


with tempfile.TemporaryDirectory(prefix='agent-kit-ui-') as home:
    terminal = Terminal(home)
    try:
        terminal.screen('Esc Back')
        terminal.send('\r', 'Enter Preview')
        terminal.send('\x1b[B\x1b[B ', '[✓] Shared tmux skill')
        terminal.send('\x1b', 'Backups and restore')
        terminal.send('\r', '[✓] Shared tmux skill')  # state survives returning home
        terminal.send('\x1b[A\x1b[A\x1b[D', '▸ All components')
        terminal.send(' ', '[✓] ▸ All components')  # includes hidden descendants
        terminal.send(' ', '[ ] ▸ All components')
        terminal.send('\x1b', 'Backups and restore')
        terminal.send('\x1b[B\x1b[B\r', 'No backups yet')
        terminal.send('\x1b', 'Backups and restore')
        os.write(terminal.master, b'\x03')
        assert terminal.process.wait(timeout=5) == 0
        assert termios.tcgetattr(terminal.master)[3] == terminal.original_flags, 'raw mode must be restored'
        assert not (Path(home) / '.local').exists(), 'navigation must never create backups'
    finally:
        terminal.close()

    terminal = Terminal(home, 'install')
    try:
        screen = terminal.screen('Enter Preview')
        # Locate the real catalog row, so adding new packages does not break navigation.
        rows = screen.split('\x1b[H')[-1].splitlines()[2:-2]
        index = next(i for i, row in enumerate(rows) if 'Codex snippet' in row)
        terminal.send('\x1b[B' * index + ' ', '[✓] Codex snippet')
        terminal.send('\r', 'Installation mode')
        terminal.send('\r', 'Plan and checks')
        terminal.send('\r', 'Type yes, then Enter.')
        terminal.send('\x1b', 'Plan and checks')
        assert not (Path(home) / '.codex').exists(), 'returning from confirmation is read-only'
        terminal.send('\r', 'Type yes, then Enter.')
        terminal.send('yes\r', 'Press Enter to exit')
        target = Path(home) / '.codex/agent-kit-preferences.toml'
        assert target.is_file()
        terminal.finish()
    finally:
        terminal.close()

    # Reopen the menu for recovery; successful installation exits instead of redrawing.
    terminal = Terminal(home)
    try:
        terminal.screen('Backups and restore')
        terminal.send('\x1b[B\x1b[B\r', 'install  done  1')
        terminal.send('\r', 'Whole-file restore')
        terminal.send('\r', 'Type yes, then Enter.')
        terminal.send('yes\r', 'Press Enter to return')
        assert not target.exists()
        terminal.send('\r', 'restore  done  1')
        terminal.send('\x1b', 'Backups and restore')
        os.write(terminal.master, b'\x03')
        assert terminal.process.wait(timeout=5) == 0
    finally:
        terminal.close()

    # A conflict is opt-in, still needs typed confirmation, and is recoverable.
    target.write_text('original local content')
    terminal = Terminal(home, 'install')
    try:
        screen = terminal.screen('Enter Preview')
        rows = screen.split('\x1b[H')[-1].splitlines()[2:-2]
        index = next(i for i, row in enumerate(rows) if 'Codex snippet' in row)
        terminal.send('\x1b[B' * index + ' ', '[✓] Codex snippet')
        terminal.send('\r', 'Installation mode')
        terminal.send('\r', 'Plan and checks')
        terminal.send('\r', 'Resolve installation conflicts')
        terminal.send('\r', 'Plan and checks')  # default refuses overwrite
        assert target.read_text() == 'original local content'
        terminal.send('\r', 'Resolve installation conflicts')
        terminal.send('\x1b[B\r', 'Type yes, then Enter.')
        terminal.send('\x1b', 'Plan and checks')
        assert target.read_text() == 'original local content'
        terminal.send('\r', 'Resolve installation conflicts')
        terminal.send('\x1b[B\r', 'Type yes, then Enter.')
        terminal.send('yes\r', 'Press Enter to exit')
        terminal.finish()
        assert target.read_bytes() == (Path(CLI).parent / 'codex/config.toml.example').read_bytes()
        batches = sorted((Path(home) / '.local/state/agent-kit/backups').glob('*/manifest.json'))
        assert NODE is not None
        subprocess.run([NODE, CLI, 'restore', batches[-1].parent.name, '--yes'],
                       env={**os.environ, 'HOME': home}, check=True, capture_output=True)
        assert target.read_text() == 'original local content'
    finally:
        terminal.close()

    terminal = Terminal(home, 'install')
    try:
        terminal.screen('Enter Preview')
        fcntl.ioctl(terminal.master, termios.TIOCSWINSZ, struct.pack('HHHH', 12, 60, 0, 0))
        os.kill(terminal.process.pid, signal.SIGWINCH)
        terminal.screen('Esc Back')
        screen = terminal.send('\x1b[B' * 100, 'Codex snippet')
        last = screen.split('\x1b[H')[-1]
        assert len(last.splitlines()) <= 12, 'scrolling must stay within terminal height'
        assert 'Esc Back' in last, 'key hints remain visible in narrow terminals'
        os.write(terminal.master, b'\x03')
        assert terminal.process.wait(timeout=5) == 0
        assert termios.tcgetattr(terminal.master)[3] == terminal.original_flags
    finally:
        terminal.close()

# Downgrades require a real typed yes, including with both bypass flags present.
with tempfile.TemporaryDirectory(prefix='agent-kit-downgrade-') as home:
    bin_dir = Path(home) / 'bin'
    bin_dir.mkdir()
    (bin_dir / 'pi').write_text('#!/bin/sh\nexit 0\n')
    (bin_dir / 'pi').chmod(0o700)
    target = Path(home) / '.pi/agent/extensions/skill-mentions.ts'
    target.parent.mkdir(parents=True)
    original = '// @version 99.0.0\n// installed newer version\n'
    target.write_text(original)
    for answer in ['no', 'yes']:
        terminal = Terminal(home, 'install', 'skill-mentions', '--yes', '--replace')
        try:
            screen = terminal.screen('Type yes to proceed:')
            assert 'WARNING:' in screen and 'will downgrade 99.0.0' in screen
            assert target.read_text() == original
            assert not (Path(home) / '.local').exists()
            terminal.send(answer + '\r', 'Cancelled' if answer == 'no' else 'Completed:')
            assert terminal.process.wait(timeout=5) == 0
            if answer == 'no':
                assert target.read_text() == original
                assert not (Path(home) / '.local').exists()
            else:
                assert target.read_bytes() == (Path(CLI).parent / 'pi/extensions/skill-mentions.ts').read_bytes()
        finally:
            terminal.close()

    # Restore intentionally ignores release ordering and restores the version too.
    batch = next((Path(home) / '.local/state/agent-kit/backups').glob('*/manifest.json'))
    subprocess.run([NODE, CLI, 'restore', batch.parent.name, '--yes'],
                   env={**os.environ, 'HOME': home}, check=True, capture_output=True)
    assert target.read_text() == original

    # Menu uses the same warning and its ordinary typed confirmation, no conflict detour.
    terminal = Terminal(home, 'install', '--yes', '--replace')
    try:
        screen = terminal.screen('Enter Preview')
        rows = screen.split('\x1b[H')[-1].splitlines()[2:-2]
        index = next(i for i, row in enumerate(rows) if 'Pi extension skill-mentions' in row)
        terminal.send('\x1b[B' * index + ' ', '[✓] Pi extension skill-mentions')
        terminal.send('\r', 'Installation mode')
        screen = terminal.send('\r', 'Plan and checks')
        assert 'WARNING:' in screen and 'will downgrade 99.0.0' in screen
        terminal.send('\r', 'Type yes, then Enter.')
        terminal.send('\x1b', 'Plan and checks')
        assert target.read_text() == original
        terminal.send('\r', 'Type yes, then Enter.')
        terminal.send('yes\r', 'Press Enter to exit')
        terminal.finish()
        assert target.read_bytes() == (Path(CLI).parent / 'pi/extensions/skill-mentions.ts').read_bytes()
    finally:
        terminal.close()

print('Installer terminal checks passed (navigation, selection, confirmation, install, restore, downgrade gates, resize, cleanup).')

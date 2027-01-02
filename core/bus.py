"""NATS JetStream transport between agents, and the local nats-server TAKAMA owns.

One work-queue stream; one durable pull consumer per agent, filtered to its own inbox.
The server listens on loopback only and asks for a password. It stays in the server's mode-600 files: never on a
command line, never given to a model.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from core import messaging
from core import process_identity

log = logging.getLogger("takama.bus")


def default_home():
    system = platform.system()
    if system == 'Darwin':
        return Path.home() / 'Library/Application Support/TAKAMA/nats'
    if system == 'Windows':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'TAKAMA/nats'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'TAKAMA/nats'


HOME = default_home()
PORT = 4299
STREAM = "TAKAMA_INBOX"


# -- server process --------------------------------------------------------------------------------

def port_free(port):
    """True when nothing listens on the port. SO_REUSEADDR, so one still in TIME_WAIT counts as free."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def read_credentials(home=HOME):
    text = (Path(home) / "auth.conf").read_text(encoding="utf-8")
    user = re.search(r'user:\s*"?([A-Za-z0-9_-]+)"?', text)
    password = re.search(r'password:\s*"([^"]+)"', text)
    if not user or not password:
        raise ValueError("NATS auth file is incomplete")
    return user.group(1), password.group(1)


def write_config(home, port, *, store_dir=None, max_file="1GB"):
    """Loopback-only config with a freshly generated password."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    password = secrets.token_urlsafe(32)
    old = os.umask(0o077)
    try:
        (home / "auth.conf").write_text('authorization {\n  user: takama\n  password: "' + password + '"\n}\n',
                                        encoding="utf-8")
        (home / "nats.conf").write_text(
            "listen: 127.0.0.1:" + str(port) + "\nserver_name: takama-local\nmax_payload: 256KB\n"
            "jetstream {\n  store_dir: \"" + str(store_dir or home / "data") + "\"\n  max_file_store: " + max_file
            + "\n  max_memory_store: 64MB\n}\ninclude ./auth.conf\n", encoding="utf-8")
    finally:
        os.umask(old)
    return home / "nats.conf"


class NatsServer:
    """TAKAMA's own server: a new child, or a survivor whose identity was verified. Never another listener."""

    def __init__(self, home=HOME, port=PORT, binary=None):
        self.home, self.port = Path(home), port
        self.binary = Path(binary) if binary else self.home / 'bin' / (
            'nats-server.exe' if platform.system() == 'Windows' else 'nats-server')
        self.process = None
        self._adopted = None
        self.recovery = {'state': 'not-started', 'reason': None}

    @property
    def ownership_path(self):
        return self.home / 'owner.json'

    @contextmanager
    def _ownership_lock(self):
        """One host at a time starts the server or takes it over."""
        with (self.home / 'owner.lock').open('a+b') as handle:
            os.chmod(self.home / 'owner.lock', 0o600)
            if os.name == 'nt':
                import msvcrt
                handle.seek(0)
                handle.write(b'0')
                handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def _metadata(self):
        paths = {'binary': self.binary, 'config': self.home / 'nats.conf', 'auth': self.home / 'auth.conf'}
        return {'port': self.port, **{name: {'path': str(path.resolve()),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest()} for name, path in paths.items()}}

    def _read_owner(self):
        if not self.ownership_path.exists():
            return None
        if self.ownership_path.is_symlink() or self.ownership_path.stat().st_size > 16384:
            raise RuntimeError('NATS ownership record is unsafe; recovery held')
        try:
            record = json.loads(self.ownership_path.read_text(encoding='utf-8'))
            if not isinstance(record, dict) or record.get('version') != 1:
                raise ValueError('unknown record')
            return record
        except (ValueError, OSError):
            raise RuntimeError('NATS ownership record cannot be verified; recovery held') from None

    def _save_owner(self, record):
        descriptor, name = tempfile.mkstemp(prefix='.owner-', dir=self.home)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
                json.dump(record, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.ownership_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _identity(pid):
        identity = process_identity.capture_process_identity(pid)
        if identity.get('captured_status') != 'alive' or not identity.get('creation_time_100ns'):
            raise RuntimeError('NATS process birth identity unavailable; recovery held')
        return {'pid': pid, 'process_identity': identity}

    def _listener_owned(self, pid):
        """Whether this process listens on the port. False when the system cannot say."""
        if platform.system() == 'Linux':
            try:
                descriptors = {os.readlink(p) for p in (Path('/proc') / str(pid) / 'fd').iterdir()}
                address = '0100007F:' + format(self.port, '04X')
                for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
                    fields = line.split()
                    if fields[1] == address and fields[3] == '0A' and 'socket:[' + fields[9] + ']' in descriptors:
                        return True
            except (OSError, IndexError):
                pass
            return False
        if platform.system() == 'Windows':
            result = subprocess.run(['netstat', '-ano', '-p', 'tcp'], capture_output=True,
                                    text=True, timeout=2, check=False)
            return result.returncode == 0 and any(
                len(parts) == 5 and parts[0] == 'TCP' and parts[1] == '127.0.0.1:' + str(self.port)
                and parts[3] == 'LISTENING' and parts[4] == str(pid)
                for parts in (line.split() for line in result.stdout.splitlines()))
        binary = '/usr/sbin/lsof' if Path('/usr/sbin/lsof').is_file() else shutil.which('lsof')
        if not binary:
            return False
        result = subprocess.run([binary, '-nP', '-a', '-p', str(pid),
                                 '-iTCP@127.0.0.1:' + str(self.port), '-sTCP:LISTEN', '-Fpn'],
                                capture_output=True, text=True, timeout=2, check=False)
        lines = result.stdout.splitlines()
        return result.returncode == 0 and ('p' + str(pid)) in lines and (
            'n127.0.0.1:' + str(self.port)) in lines

    # -- starting and stopping ---------------------------------------------------------------------

    def _recover(self, record, metadata):
        """Take over a verified survivor of a dead host. False when there is none; raises when it is uncertain."""
        observed = process_identity.classify_entry(record)
        if observed['recovery_state'] in ('process_missing', 'pid_reused'):
            return False
        if not observed['identity_verified'] or record.get('metadata') != metadata:
            raise RuntimeError('NATS survivor identity or configuration changed; recovery held')
        owner = process_identity.classify_entry(record.get('owner'))
        if owner['recovery_state'] not in ('process_missing', 'pid_reused'):
            raise RuntimeError('NATS owner is still live or uncertain; recovery held')
        if not self._listener_owned(record['pid']):
            raise RuntimeError('NATS survivor does not own the expected loopback listener; recovery held')
        if not process_identity.classify_entry(record)['identity_verified']:
            raise RuntimeError('NATS process identity changed during recovery; held')
        record = dict(record, owner=self._identity(os.getpid()), state='recovered')
        self._save_owner(record)
        self._adopted = record
        self.recovery = {'state': 'recovered', 'reason': 'reconnected to verified TAKAMA-owned survivor'}
        return True

    @property
    def url(self):
        return "nats://127.0.0.1:" + str(self.port)

    def start(self, timeout=5.0):
        """Recover a survivor or start a child. Its identity is saved before waiting for it to answer."""
        if not self.binary.is_file():
            raise RuntimeError("nats-server is not installed at " + str(self.binary))
        if self.alive():
            return self
        try:
            with self._ownership_lock():
                metadata = self._metadata()
                record = self._read_owner()
                if record and self._recover(record, metadata):
                    return self
                if not port_free(self.port):
                    raise RuntimeError("port " + str(self.port) + " has no verified TAKAMA owner; recovery held")
                self._adopted = None
                self.process = subprocess.Popen([str(self.binary), "-c", str(self.home / "nats.conf")],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                try:
                    record = {'version': 1, **self._identity(self.process.pid),
                              'owner': self._identity(os.getpid()), 'metadata': metadata, 'state': 'started'}
                    self._save_owner(record)
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        if self.process.poll() is not None:
                            raise RuntimeError('nats-server exited during start')
                        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                            if (probe.connect_ex(('127.0.0.1', self.port)) == 0
                                    and self._listener_owned(self.process.pid)):
                                self.recovery = {'state': 'started', 'reason': 'new TAKAMA-owned child'}
                                return self
                        time.sleep(0.05)
                    raise RuntimeError('nats-server did not start listening')
                except Exception:
                    self.stop()
                    raise
        except Exception as exc:
            self.recovery = {'state': 'held', 'reason': str(exc)[:200]}
            raise

    def alive(self):
        if self._adopted is not None:
            return process_identity.classify_entry(self._adopted)['identity_verified']
        return self.process is not None and self.process.poll() is None

    def stop(self, timeout=5.0):
        """Stop the server. A recovered one gets SIGTERM only after its identity is checked, and is never killed."""
        if self._adopted is not None:
            observed = process_identity.classify_entry(self._adopted)
            if observed['recovery_state'] in ('process_missing', 'pid_reused'):
                return True
            if not observed['identity_verified']:
                self.recovery = {'state': 'held', 'reason': 'cannot verify recovered NATS identity for stop'}
                return False
            try:
                os.kill(self._adopted['pid'], signal.SIGTERM)
            except ProcessLookupError:
                return True
            except OSError:
                self.recovery = {'state': 'held', 'reason': 'recovered NATS could not be stopped'}
                return False
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                observed = process_identity.classify_entry(self._adopted)
                if observed['recovery_state'] in ('process_missing', 'pid_reused'):
                    return True
                if not observed['identity_verified']:
                    break
                time.sleep(0.05)
            self.recovery = {'state': 'held', 'reason': 'recovered NATS stop remains unverified'}
            return False
        if self.process is None or self.process.poll() is not None:
            return True
        self.process.terminate()
        try:
            self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout)
        return True


# -- transport -------------------------------------------------------------------------------------

class NatsDelivery:
    def __init__(self, msg, item):
        self._msg, self.envelope = msg, item

    async def ack(self):
        await self._msg.ack_sync()

    async def nak(self, delay=None):
        await self._msg.nak(delay=delay)


class NatsInbox:
    def __init__(self, agent_id, subscription):
        self.agent_id, self._sub = agent_id, subscription

    async def fetch(self, maximum, timeout):
        """Waiting deliveries. A malformed one is ended here, so it is not sent again."""
        import nats.errors
        try:
            msgs = await self._sub.fetch(maximum, timeout=max(timeout, 0.01))
        except (asyncio.TimeoutError, nats.errors.TimeoutError):
            return []
        out = []
        for msg in msgs:
            try:
                item = messaging.decode(msg.data)
                if item["to"] != self.agent_id:
                    raise ValueError("envelope addressed to another agent")
            except (ValueError, UnicodeError) as exc:
                log.warning("terminating malformed delivery for %s: %s", self.agent_id, exc)
                await msg.term()
                continue
            out.append(NatsDelivery(msg, item))
        return out


class NatsTransport:
    def __init__(self, nc, js, install, *, stream, ack_wait):
        self.nc, self.js, self.install, self.stream, self.ack_wait = nc, js, install, stream, ack_wait

    @classmethod
    async def connect(cls, url, user, password, install, *, stream=STREAM, max_msgs=100_000,
                      max_bytes=256 * 1024 * 1024, duplicate_window=3600.0, ack_wait=60.0):
        """Connect and bring the stream up to date. Refuses another address, or an invalid install token."""
        import nats
        from nats.js.api import DiscardPolicy, RetentionPolicy, StorageType, StreamConfig
        if not url.startswith("nats://127.0.0.1:"):
            raise ValueError("TAKAMA connects only to its loopback server")
        messaging.subject(install, "agt_placeholder")

        async def refuse_discovered():
            log.error("server advertised another address; TAKAMA ignores cluster discovery")

        nc = await nats.connect(url, user=user, password=password, name="takama", connect_timeout=2,
                                allow_reconnect=True, max_reconnect_attempts=-1, reconnect_time_wait=1,
                                dont_randomize=True, discovered_server_cb=refuse_discovered)
        js = nc.jetstream()
        config = StreamConfig(name=stream, subjects=["takama." + install + ".inbox.>"],
                              retention=RetentionPolicy.WORK_QUEUE, storage=StorageType.FILE,
                              discard=DiscardPolicy.NEW, max_msgs=max_msgs, max_bytes=max_bytes,
                              max_age=0, duplicate_window=duplicate_window)
        try:
            await js.stream_info(stream)
            await js.update_stream(config)
        except Exception as exc:
            if type(exc).__name__ != "NotFoundError":
                raise
            await js.add_stream(config)
        return cls(nc, js, install, stream=stream, ack_wait=ack_wait)

    async def open_inbox(self, agent_id):
        from nats.js.api import AckPolicy, ConsumerConfig
        subject = messaging.subject(self.install, agent_id)
        await self.js.add_consumer(self.stream, ConsumerConfig(
            durable_name=agent_id, filter_subject=subject, ack_policy=AckPolicy.EXPLICIT,
            ack_wait=self.ack_wait, max_ack_pending=8, max_deliver=-1))
        sub = await self.js.pull_subscribe_bind(durable=agent_id, stream=self.stream)
        return NatsInbox(agent_id, sub)

    async def publish(self, item):
        import nats.errors
        from nats.js.errors import APIError
        data = messaging.encode(item)
        if not self.nc.is_connected:
            raise messaging.TransportDown("NATS is not connected")
        try:
            ack = await self.js.publish(messaging.subject(self.install, item["to"]), data,
                                        stream=self.stream, headers={"Nats-Msg-Id": item["id"]}, timeout=5)
        except APIError as exc:
            if "maximum" in str(exc).lower():
                raise messaging.Backpressure(str(exc)) from exc
            raise
        except (nats.errors.TimeoutError, nats.errors.ConnectionClosedError, nats.errors.NoRespondersError) as exc:
            raise messaging.TransportDown(type(exc).__name__) from exc
        return {"seq": ack.seq, "duplicate": bool(ack.duplicate)}

    async def close(self):
        """Close without draining, which can stall; unacknowledged deliveries come back."""
        await self.nc.close()

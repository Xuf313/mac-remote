import asyncio
import json
import logging
import os

log = logging.getLogger("remote")


class ControlChannel:
    def __init__(self, read_descriptor=None, write_descriptor=None):
        self.read_descriptor = read_descriptor
        self.write_descriptor = write_descriptor
        self.status = {}
        self.handlers = {}
        self.reader_task = None

    @classmethod
    def from_environment(cls):
        descriptors = os.environ.get("MAC_REMOTE_CONTROL_FDS", "")
        try:
            read_descriptor, write_descriptor = (int(part) for part in descriptors.split(","))
        except ValueError:
            return cls()
        return cls(read_descriptor, write_descriptor)

    def active(self):
        return self.write_descriptor is not None

    def publish(self, **fields):
        self.status.update(fields)
        if not self.active():
            return
        line = (json.dumps(self.status) + "\n").encode()
        try:
            os.write(self.write_descriptor, line)
        except OSError:
            self.write_descriptor = None

    async def start(self, app):
        if self.read_descriptor is None:
            return
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(self.read_descriptor, "rb", 0))
        self.reader_task = asyncio.create_task(self.read_commands(reader))
        self.publish()

    async def read_commands(self, reader):
        while True:
            line = await reader.readline()
            if not line:
                log.info("Menu bar app is gone, stopping")
                os._exit(0)
            handler = self.handlers.get(line.decode("utf-8", "replace").strip())
            if handler is None:
                continue
            try:
                await handler()
            except Exception:
                log.exception("Menu bar command failed")

import asyncio
import logging
from threading import Lock

from PySide6.QtCore import QThread, Signal

from localmind.services.ollama_client import OllamaError


class AsyncWorker(QThread):
    chunk = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.result = None
        self.error = None
        self.stopped = False
        self.parts = []
        self._lock = Lock()
        self._execution = None

    def cancel(self):
        with self._lock:
            if self.stopped:
                return
            self.stopped = True
            if self._execution:
                loop, task = self._execution
                loop.call_soon_threadsafe(task.cancel)

    def publish(self, text):
        self.parts.append(text)
        self.chunk.emit(text)

    async def execute(self):
        with self._lock:
            if self.stopped:
                return
            self._execution = asyncio.get_running_loop(), asyncio.current_task()
        try:
            self.result = await self.operation(self.publish)
        finally:
            with self._lock:
                self._execution = None

    def run(self):
        try:
            asyncio.run(self.execute())
        except asyncio.CancelledError:
            pass
        except OllamaError as error:
            logging.warning("Ollama operation failed (%s)", type(error).__name__)
            self.error = error
        except Exception:
            logging.warning("Unexpected Ollama worker failure")
            self.error = OllamaError("An unexpected error occurred.")

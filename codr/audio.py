"""Optional GStreamer playback and PCM generation in a background worker."""

import threading
import time

from gi.repository import GLib

PRESET_NAMES = ("Soft tone", "Dark noise", "Rain")


class AudioPlayer:
    def __init__(self, on_change, preset=0, volume=50, sink="autoaudiosink"):
        self.on_change = on_change
        self.preset, self.volume, self.sink = preset, volume, sink
        self.enabled = False
        self.status = "Off"
        self.error = None
        self._condition = threading.Condition()
        self._thread = None
        self._closing = False

    def _notify(self):
        def deliver():
            if not self._closing:
                self.on_change()
            return False
        GLib.idle_add(deliver)

    def configure(self, preset=None, volume=None, enabled=None):
        if preset is not None and (type(preset) is not int or preset not in range(3)):
            raise ValueError("invalid sound preset")
        if volume is not None and (type(volume) is not int or not 0 <= volume <= 100):
            raise ValueError("invalid sound volume")
        with self._condition:
            if self._closing:
                return
            if preset is not None:
                self.preset = preset
            if volume is not None:
                self.volume = volume
            if enabled is not None:
                self.enabled = bool(enabled)
                if self.enabled:
                    self.error = None
                    if self._thread is None:
                        self._thread = threading.Thread(target=self._worker, name="codr-audio", daemon=True)
                        self._thread.start()
            self._condition.notify_all()

    def _worker(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self.enabled or self._closing)
                if self._closing:
                    return
            try:
                self._play()
            except Exception as exc:
                with self._condition:
                    self.error = f"Sound unavailable: {exc}"
                    self.enabled = False
                    self.status = "Off"
                self._notify()

    def _play(self):
        self.status = "Starting…"
        self._notify()
        try:
            import gi
            gi.require_version("Gst", "1.0")
            gi.require_version("GstController", "1.0")
            from gi.repository import Gst, GstController
            from .synthesis import SoundGraph
        except (ImportError, ValueError) as exc:
            raise RuntimeError("install GStreamer audio dependencies") from exc
        Gst.init(None)
        sink = Gst.ElementFactory.make(self.sink)
        if sink is None:
            raise RuntimeError("missing GStreamer audio output plug-in")
        if sink.find_property("sync"):
            sink.set_property("sync", True)
        graph = SoundGraph(Gst, GstController, sink)
        bus = graph.pipeline.get_bus()
        try:
            if graph.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("cannot start audio output")
            stop_deadline = None
            close_deadline = None
            while True:
                with self._condition:
                    enabled, preset, volume, closing = self.enabled, self.preset, self.volume, self._closing
                now = time.monotonic()
                if closing:
                    close_deadline = close_deadline or now + 0.6
                stop_deadline = None if enabled else (stop_deadline or now + 2.2)
                if (close_deadline and now >= close_deadline) or (stop_deadline and now >= stop_deadline):
                    break
                message = bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.LATENCY)
                if message:
                    if message.type == Gst.MessageType.ERROR:
                        raise RuntimeError(message.parse_error()[0].message)
                    graph.pipeline.recalculate_latency()
                silent = graph.update(preset, volume, enabled, closing)
                if (not enabled or closing) and silent:
                    # Let the final quiet samples pass through the output queue.
                    with self._condition:
                        self._condition.wait(timeout=graph.drain_seconds())
                        if self.enabled and not self._closing:
                            continue
                    break
                state = graph.pipeline.get_state(0)[1]
                status = ("Playing" if state == Gst.State.PLAYING else "Starting…") if enabled else "Stopping…"
                if self.status != status:
                    self.status = status
                    self._notify()
                with self._condition:
                    self._condition.wait(timeout=0.02)
        finally:
            graph.close()
            self.status = "Off"
            self._notify()

    def close(self):
        with self._condition:
            self._closing = True
            self.enabled = False
            self._condition.notify_all()
        if self._thread:
            self._thread.join(timeout=1)

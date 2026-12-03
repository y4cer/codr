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
            from gi.repository import Gst
            from .synthesis import Mixer, RATE
        except (ImportError, ValueError) as exc:
            raise RuntimeError("install NumPy, SciPy and GStreamer audio dependencies") from exc
        Gst.init(None)
        pipeline = Gst.Pipeline.new("codr-sound")
        source = Gst.ElementFactory.make("appsrc", "source")
        convert = Gst.ElementFactory.make("audioconvert")
        resample = Gst.ElementFactory.make("audioresample")
        sink = Gst.ElementFactory.make(self.sink)
        if any(element is None for element in (source, convert, resample, sink)):
            raise RuntimeError("missing GStreamer audio plug-ins")
        if sink.find_property("sync"):
            sink.set_property("sync", True)
        source.set_property("caps", Gst.Caps.from_string(
            'audio/x-raw,format=F32LE,layout=interleaved,rate=48000,channels=2,channel-mask=(bitmask)0x3'))
        source.set_property("format", Gst.Format.TIME)
        source.set_property("is-live", True)
        source.set_property("max-bytes", 96000)
        for element in (source, convert, resample, sink):
            pipeline.add(element)
        if not (source.link(convert) and convert.link(resample) and resample.link(sink)):
            raise RuntimeError("cannot connect audio output")
        bus = pipeline.get_bus()
        try:
            mixer = Mixer(self.preset)
            frame = 0
            close_deadline = None
            stop_deadline = None
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("cannot start audio output")
            while True:
                with self._condition:
                    enabled, preset, volume, closing = self.enabled, self.preset, self.volume, self._closing
                if closing:
                    close_deadline = close_deadline or time.monotonic() + 0.6
                    if time.monotonic() >= close_deadline:
                        break
                if not enabled:
                    stop_deadline = stop_deadline or time.monotonic() + 2.2
                    if time.monotonic() >= stop_deadline:
                        break
                else:
                    stop_deadline = None
                message = bus.pop_filtered(Gst.MessageType.ERROR)
                if message:
                    raise RuntimeError(message.parse_error()[0].message)
                if not enabled and mixer.silent:
                    source.emit("end-of-stream")
                    bus.timed_pop_filtered(Gst.SECOND // 2, Gst.MessageType.EOS | Gst.MessageType.ERROR)
                    break
                # Bound the queue even if the device stops consuming buffers.
                if source.get_property("current-level-bytes") >= 57600:
                    with self._condition:
                        self._condition.wait(timeout=0.01)
                    continue
                samples = mixer.render(2048, preset, volume, enabled, closing)
                raw = samples.tobytes()
                buffer = Gst.Buffer.new_allocate(None, len(raw), None)
                buffer.fill(0, raw)
                buffer.pts = frame * Gst.SECOND // RATE
                buffer.duration = len(samples) * Gst.SECOND // RATE
                frame += len(samples)
                if source.emit("push-buffer", buffer) != Gst.FlowReturn.OK:
                    raise RuntimeError("audio output stopped accepting samples")
                status = "Playing" if enabled else "Stopping…"
                if self.status != status:
                    self.status = status
                    self._notify()
        finally:
            pipeline.set_state(Gst.State.NULL)
            self.status = "Off"
            self._notify()

    def close(self):
        with self._condition:
            self._closing = True
            self.enabled = False
            self._condition.notify_all()
        if self._thread:
            self._thread.join(timeout=1)

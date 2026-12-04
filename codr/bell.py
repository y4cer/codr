"""A short procedural timer bell, independent of background sound playback."""

from array import array
import math
import sys
import threading
import time

RATE = 48_000
DURATION = 1.4


def bell_pcm():
    """One rounded strike with independently decaying, slightly inharmonic partials."""
    samples = array('f')
    frames = round(RATE * DURATION)
    for i in range(frames):
        t = i / RATE
        attack = math.sin(min(t / .008, 1) * math.pi / 2) ** 2
        release = min((frames - 1 - i) / (RATE * .04), 1)
        tone = (.14 * math.sin(math.tau * 880 * t) * math.exp(-3.5 * t)
                + .06 * math.sin(math.tau * 1763 * t) * math.exp(-5 * t)
                + .025 * math.sin(math.tau * 2350 * t) * math.exp(-7 * t))
        samples.append(tone * attack * release)
    if sys.byteorder != 'little':
        samples.byteswap()
    return samples.tobytes()


class TimerBell:
    def __init__(self, sink='autoaudiosink'):
        self.sink = sink
        self.error = None
        self._thread = None
        self._closed = threading.Event()

    def ring(self):
        if self._closed.is_set() or (self._thread and self._thread.is_alive()):
            return
        self.error = None
        self._thread = threading.Thread(target=self._worker, name='codr-bell', daemon=True)
        self._thread.start()

    def _worker(self):
        try:
            self._play()
        except Exception as exc:
            self.error = f'Timer bell unavailable: {exc}'
            print(self.error, file=sys.stderr, flush=True)

    def _play(self):
        import gi
        gi.require_version('Gst', '1.0')
        from gi.repository import Gst
        Gst.init(None)
        pcm = bell_pcm()
        if self._closed.is_set():
            return
        pipeline = Gst.parse_launch('appsrc name=source ! audioconvert ! audioresample ! identity name=output')
        try:
            sink = Gst.ElementFactory.make(self.sink)
            if sink is None:
                raise RuntimeError('missing GStreamer audio output plug-in')
            if sink.find_property('sync'):
                sink.set_property('sync', True)
            pipeline.add(sink)
            if not pipeline.get_by_name('output').link(sink):
                raise RuntimeError('cannot connect audio output')
            source = pipeline.get_by_name('source')
            source.set_property('caps', Gst.Caps.from_string(
                'audio/x-raw,format=F32LE,layout=interleaved,rate=48000,channels=1'))
            source.set_property('format', Gst.Format.TIME)
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError('cannot start audio output')
            buffer = Gst.Buffer.new_allocate(None, len(pcm), None)
            buffer.fill(0, pcm)
            buffer.pts = 0
            buffer.duration = (len(pcm) // 4) * Gst.SECOND // RATE
            if source.emit('push-buffer', buffer) != Gst.FlowReturn.OK:
                raise RuntimeError('cannot send timer bell')
            source.emit('end-of-stream')
            bus = pipeline.get_bus()
            deadline = time.monotonic() + 5
            while not self._closed.is_set():
                message = bus.timed_pop_filtered(50 * Gst.MSECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
                if message:
                    if message.type == Gst.MessageType.ERROR:
                        raise RuntimeError(message.parse_error()[0].message)
                    return
                if time.monotonic() >= deadline:
                    raise RuntimeError('audio output timed out')
        finally:
            pipeline.set_state(Gst.State.NULL)

    def close(self):
        self._closed.set()
        if self._thread:
            self._thread.join(timeout=1)

"""Native GStreamer synthesis: no Python loops over live audio samples."""

import ctypes as C
import ctypes.util
from functools import lru_cache
import math
import random

RATE = 48_000
GAINS = (0.0672324468481692, 0.05201736985096775, 0.032814680902810534)
TONE_AMPLITUDE = 0.7 * 10 ** (7 / 20) * GAINS[0]
STEREO = 'audio/x-raw,format=F32LE,rate=48000,channels=2,channel-mask=(bitmask)0x3'


class Complex(C.Structure):
    _fields_ = [("r", C.c_double), ("i", C.c_double)]


@lru_cache(maxsize=8)
def noise_kernel(power, low, high, length=4096):
    """Windowed, unit-energy FIR matching the approved noise power spectrum.

    libgstfft is part of the existing GStreamer base libraries. Its inverse FFT
    is unscaled; the final energy normalization accounts for that convention.
    """
    if length <= 0 or length % 2:
        raise ValueError("filter length must be positive and even")
    weights = []
    for i in range(length // 2 + 1):
        f = i * RATE / length
        value = max(f, low) ** (-power / 2) * f / math.sqrt(f*f + low*low)
        weights.append(value / math.sqrt(1 + (f / high) ** 4))
    return _fir_kernel(weights, length)


@lru_cache(maxsize=1)
def drop_kernel():
    # Average the power responses of the original random one-pole lowpasses
    # (800–2200 Hz), each followed by the same 154 Hz DC blocker.
    length = 4096
    poles = [math.exp(-math.tau * (800 + (i + .5) * 1400 / 16) / RATE) for i in range(16)]
    weights = []
    for i in range(length // 2 + 1):
        angle = math.tau * i / length
        z = complex(math.cos(angle), -math.sin(angle))
        highpass = abs(.99 * (1 - z) / (1 - .98 * z)) ** 2
        power = sum(abs((1 - p) / (1 - p * z)) ** 2 for p in poles) / len(poles)
        weights.append(math.sqrt(power * highpass))
    return _fir_kernel(weights, length)


def _fir_kernel(weights, length):
    path = ctypes.util.find_library('gstfft-1.0')
    if not path:
        raise RuntimeError('install GStreamer base libraries (libgstfft-1.0)')
    lib = C.CDLL(path)
    lib.gst_fft_f64_new.argtypes = [C.c_int, C.c_int]
    lib.gst_fft_f64_new.restype = C.c_void_p
    lib.gst_fft_f64_inverse_fft.argtypes = [C.c_void_p, C.POINTER(Complex), C.POINTER(C.c_double)]
    lib.gst_fft_f64_inverse_fft.restype = None
    lib.gst_fft_f64_free.argtypes = [C.c_void_p]
    lib.gst_fft_f64_free.restype = None
    spectrum = (Complex * (length // 2 + 1))()
    for value, weight in zip(spectrum, weights):
        value.r = weight
    samples = (C.c_double * length)()
    plan = lib.gst_fft_f64_new(length, True)
    if not plan:
        raise RuntimeError('cannot allocate audio filter')
    try:
        lib.gst_fft_f64_inverse_fft(plan, spectrum, samples)
    finally:
        lib.gst_fft_f64_free(plan)
    centre = length // 2
    kernel = [samples[(i + centre) % length] * (0.5 - 0.5 * math.cos(math.tau * i / length))
              for i in range(length)]
    energy = math.sqrt(sum(x*x for x in kernel))
    return tuple(x / energy for x in kernel)


class Envelope:
    """Small bounded timeline; GStreamer interpolates and applies it natively."""

    def __init__(self, element, GstController):
        self.source = GstController.InterpolationControlSource.new()
        self.source.set_property('mode', GstController.InterpolationMode.LINEAR)
        binding = GstController.DirectControlBinding.new_absolute(element, 'volume', self.source)
        element.add_control_binding(binding)
        self.start = self.end = 0
        self.initial = self.target = 0.0
        self.source.set(0, 0)
        self.points = [0]

    def value(self, now):
        if now >= self.end:
            return self.target
        fraction = max(0, (now - self.start) / max(1, self.end - self.start))
        return self.initial + fraction * (self.target - self.initial)

    def ramp(self, now, target, duration):
        if target == self.target and self.end - now <= duration:
            return
        self.initial = self.value(now)
        self.start, self.end, self.target = now, now + duration, target
        self.source.set(now, self.initial)
        # Keep the interpolation point preceding the history window.
        old = [t for t in self.points if t < now - 1_000_000_000]
        keep_before = max(old) if old else None
        retained = []
        for timestamp in self.points:
            if timestamp > now or (timestamp < now - 1_000_000_000 and timestamp != keep_before):
                self.source.unset(timestamp)
            else:
                retained.append(timestamp)
        self.source.set(self.end, target)
        self.points = sorted(set(retained + [now, self.end]))


class RainEnvelope:
    """Rounded random splashes as a Gaussian noise variance envelope, not tones."""

    def __init__(self, control, seed=None):
        self.control = control
        self.rng = random.Random(seed)
        self.next_drop = self.rng.expovariate(45)
        self.drops = []
        self.frame = 0
        self.points = []

    def extend(self, start, end):
        # Keep the preceding point for interpolation at the buffer boundary.
        for timestamp in self.points:
            if timestamp < start - 2_000_000:
                self.control.unset(timestamp)
        self.points = [t for t in self.points if t >= start - 2_000_000]
        if self.frame * 2_000_000 < start:
            self.frame = start // 2_000_000
            self.drops.clear()
            self.next_drop = self.frame * .002 + self.rng.expovariate(45)
        while self.frame * 2_000_000 < end + 2_000_000:
            t = self.frame * 0.002
            while self.next_drop <= t:
                self.drops.append((self.next_drop, self.rng.uniform(.006, .012),
                                   self.rng.uniform(.015, .035), self.rng.uniform(.4, 1)))
                self.next_drop += self.rng.expovariate(45)
            self.drops = [drop for drop in self.drops if t - drop[0] < drop[2] * 8]
            energy = 0.0
            for onset, attack, decay, amplitude in self.drops:
                age = t - onset
                envelope = math.sin(min(age / attack, 1) * math.pi / 2) ** 2
                envelope *= math.exp(-age / decay) * amplitude
                energy += envelope * envelope
            timestamp = self.frame * 2_000_000
            # Expected envelope RMS for 45 events/s with these distributions.
            self.control.set(timestamp, math.sqrt(energy / 0.1898807))
            self.points.append(timestamp)
            self.frame += 1


class SoundGraph:
    """All oscillators, filters, mixing and gain run in native streaming threads."""

    def __init__(self, Gst, GstController, sink):
        self.Gst = Gst
        # Mix each preset into 10 ms blocks before applying its fade. FIR output
        # buffers can be much larger, and the generators render ahead of playback.
        presets = ' '.join(
            f'audiomixer name=preset{i} ! {STEREO} ! volume name=fade{i} volume=0 ! mix.'
            for i in range(len(GAINS)))
        self.pipeline = Gst.parse_launch(
            f'audiomixer name=mix ! {STEREO} '
            f'! volume name=master volume=0 ! audioconvert ! audioresample ! identity name=output {presets}')
        self.pipeline.add(sink)
        if not self.pipeline.get_by_name('output').link(sink):
            raise RuntimeError('cannot connect audio output')
        self.master = Envelope(self.pipeline.get_by_name('master'), GstController)
        self.preset_mixers = [self.pipeline.get_by_name(f'preset{i}') for i in range(len(GAINS))]
        self.block_duration = self.preset_mixers[0].get_property('output-buffer-duration')
        self.fades = [Envelope(self.pipeline.get_by_name(f'fade{i}'), GstController)
                      for i in range(len(GAINS))]
        self.last = None
        try:
            self._tone(215, -1, GstController)
            self._tone(225, 1, GstController)
            self._noise(0, GAINS[0] * .12, 1, 60, 850, GstController)
            self._noise(1, GAINS[1], 2, 45, 1800, GstController)
            # Mean gain of the slow envelope in the earlier two-second grains.
            self._noise(2, GAINS[2] * .65 * 1.06, .6, 250, 4600, GstController)
            self._noise(2, GAINS[2] * .18 * 1.06, 1.6, 70, 1100, GstController)
            self._noise(2, GAINS[2] * .16, 0, 154, 1400, GstController, drops=True)
        except Exception:
            self.pipeline.set_state(Gst.State.NULL)
            raise

    def _branch(self, description, preset, gain, GstController, kernel=None, drops=False):
        Gst = self.Gst
        branch = Gst.parse_bin_from_description(description + ' ! queue', True)
        if kernel is not None:
            filter_element = branch.get_by_name('filter')
            filter_element.set_property('kernel', list(kernel))
            filter_element.set_property('latency', len(kernel) // 2)
        self.pipeline.add(branch)
        if not branch.link(self.preset_mixers[preset]):
            raise RuntimeError('cannot connect sound generator')
        branch.get_static_pad('src').get_peer().set_property('volume', gain)
        if drops:
            element = branch.get_by_name('drops')
            rain = RainEnvelope(Envelope(element, GstController).source)

            def schedule_drops(_pad, info):
                buffer = info.get_buffer()
                rain.extend(buffer.pts, buffer.pts + buffer.duration)
                return Gst.PadProbeReturn.OK

            element.get_static_pad('sink').add_probe(Gst.PadProbeType.BUFFER, schedule_drops)

    def _tone(self, frequency, pan, GstController):
        self._branch(
            f'audiotestsrc samplesperbuffer=1920 wave=sine freq={frequency} volume=1 '
            '! audio/x-raw,format=F32LE,rate=48000,channels=1 '
            f'! audiopanorama method=simple panorama={pan} ! {STEREO}',
            0, TONE_AMPLITUDE, GstController)

    def _noise(self, preset, gain, power, low, high, GstController, drops=False):
        # One shared centre and independent sides, as in the listening previews.
        correlation = .81033 if drops else .85**2 / (.85**2 + .3**2)
        common, side = math.sqrt(correlation), math.sqrt(1 - correlation)
        matrix = f'<<(float){common},(float){side},(float)0>,<(float){common},(float)0,(float){side}>>'
        self._branch(
            'audiotestsrc samplesperbuffer=1920 wave=gaussian-noise volume=1 '
            '! audio/x-raw,format=F32LE,rate=48000,channels=3,channel-mask=(bitmask)0x0 '
            '! audiofirfilter name=filter '
            f'! audioconvert mix-matrix="{matrix}" ! {STEREO}'
            + (' ! volume name=drops' if drops else ''),
            preset, gain, GstController, drop_kernel() if drops else noise_kernel(power, low, high), drops)

    def update(self, preset, volume, enabled, closing=False):
        Gst = self.Gst
        clock = self.pipeline.get_clock()
        now = max(0, clock.get_time() - self.pipeline.get_base_time()) if clock else 0
        desired = (preset, volume, enabled, closing)
        if desired != self.last:
            # Start all fades after the last block any preset has already mixed.
            start = now
            for mixer in self.preset_mixers:
                valid, position = mixer.query_position(Gst.Format.TIME)
                if valid:
                    start = max(start, position + self.block_duration)
            duration = int((.08 if closing else 1.5) * Gst.SECOND)
            if self.last and enabled and self.last[2] and volume != self.last[1]:
                duration = int(.05 * Gst.SECOND)
            for i, fade in enumerate(self.fades):
                fade.ramp(start, 1 if i == preset else 0, int(1.5 * Gst.SECOND))
            self.master.ramp(start, volume / 100 if enabled and not closing else 0, duration)
            self.last = desired
        return now >= self.master.end and self.master.target == 0

    def drain_seconds(self):
        query = self.Gst.Query.new_latency()
        if self.pipeline.query(query):
            _live, minimum, _maximum = query.parse_latency()
            return min(0.5, minimum / self.Gst.SECOND + .05)
        return .4

    def close(self):
        self.pipeline.set_state(self.Gst.State.NULL)

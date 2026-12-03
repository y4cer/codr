"""Procedural sound textures shared by the preview renderer and live mixer."""

import numpy as np
from scipy import signal

RATE = 48_000


def unit_rms(audio):
    return audio / max(float(np.sqrt(np.mean(audio * audio))), 1e-12)


def colored_noise(rng, frames, power, low, high):
    """Finite noise texture with a 1/f**power power spectrum between cutoffs."""
    frequencies = np.fft.rfftfreq(frames, 1 / RATE)
    shape = np.maximum(frequencies, low) ** (-power / 2)
    shape *= frequencies / np.sqrt(frequencies**2 + low**2)
    shape /= np.sqrt(1 + (frequencies / high) ** 4)
    spectrum = np.fft.rfft(rng.standard_normal(frames)) * shape
    return unit_rms(np.fft.irfft(spectrum, n=frames))


def noise_bed(rng, frames, power, low, high):
    # A shared centre keeps the bed cohesive; independent sides provide width.
    centre = colored_noise(rng, frames, power, low, high)
    sides = [colored_noise(rng, frames, power, low, high) for _ in range(2)]
    return unit_rms(np.column_stack([0.85 * centre + 0.3 * side for side in sides]))


def soft_tone(rng, frames, tone_gain_db=7):
    time = np.arange(frames) / RATE
    tones = np.sin(2 * np.pi * time[:, None] * np.array([215, 225]))
    bed = noise_bed(rng, frames, 1, 60, 850)
    return 0.7 * 10 ** (tone_gain_db / 20) * tones + 0.12 * bed


def dark_noise(rng, frames):
    return noise_bed(rng, frames, 2, 45, 1800)


def water_drop(rng):
    """A diffuse noise splash with rounded edges, without pitched resonances."""
    decay = rng.uniform(0.015, 0.035)
    t = np.arange(int(decay * 8 * RATE)) / RATE
    attack = rng.uniform(0.006, 0.012)
    envelope = np.sin(np.minimum(t / attack, 1) * np.pi / 2) ** 2
    envelope *= np.exp(-t / decay)
    pole = np.exp(-2 * np.pi * rng.uniform(800, 2200) / RATE)
    splash = signal.lfilter([1 - pole], [1, -pole], rng.standard_normal(len(t)))
    splash = signal.lfilter([0.99, -0.99], [1, -0.98], splash)
    drop = splash * envelope * rng.uniform(0.4, 1.0)
    # Remove even the small residual at the end of each finite droplet.
    tail = min(int(0.01 * RATE), len(drop))
    drop[-tail:] *= np.cos(np.linspace(0, np.pi / 2, tail)) ** 2
    drop[-1] = 0
    return drop


def window_rain(rng, frames):
    time = np.arange(frames) / RATE
    bed = noise_bed(rng, frames, 0.6, 250, 4600)
    distant = noise_bed(rng, frames, 1.6, 70, 1100)
    # Slow, shallow changes; no regular amplitude pulse at the beat frequency.
    movement = 1 + 0.07 * np.sin(2 * np.pi * 0.037 * time + 0.4)
    movement += 0.04 * np.sin(2 * np.pi * 0.083 * time + 2.1)
    rain = (0.65 * bed + 0.18 * distant) * movement[:, None]
    drops = np.zeros_like(rain)
    arrival = 0.0
    while True:
        arrival += rng.exponential(1 / 45)
        start = int(arrival * RATE)
        if start >= frames:
            break
        grain = water_drop(rng)[:frames - start]
        # Restrained stereo spread keeps the droplets inside the ambient bed.
        pan = rng.uniform(0.15, 0.85) * np.pi / 2
        drops[start:start + len(grain)] += grain[:, None] * [np.cos(pan), np.sin(pan)]
    return rain + 0.16 * unit_rms(drops)


# Fixed calibration from the approved previews: tone v4, noise v1, rain v3.
# No per-output-block normalization, which would pump the volume.
GAINS = (0.0672324468481692, 0.05201736985096775, 0.032814680902810534)


class Texture:
    """Fresh overlapping noise grains, with bounded memory and no looped asset."""

    def __init__(self, preset, rng):
        self.preset, self.rng = preset, rng
        self.hop = RATE
        angle = np.linspace(0, np.pi / 2, self.hop, endpoint=False)[:, None]
        self.fade_in, self.fade_out = np.sin(angle), np.cos(angle)
        self.tail = self.generate()[self.hop:]
        self.buffer = np.empty((0, 2))
        self.offset = 0

    def generate(self):
        if self.preset == 0:
            return 0.12 * noise_bed(self.rng, 2 * self.hop, 1, 60, 850)
        synth = dark_noise if self.preset == 1 else window_rain
        return synth(self.rng, 2 * self.hop)

    def read(self, frames):
        parts = []
        while frames:
            if self.offset == len(self.buffer):
                grain = self.generate()
                self.buffer = self.tail * self.fade_out + grain[:self.hop] * self.fade_in
                self.tail = grain[self.hop:]
                self.offset = 0
            take = min(frames, len(self.buffer) - self.offset)
            parts.append(self.buffer[self.offset:self.offset + take])
            self.offset += take
            frames -= take
        return np.concatenate(parts)


class Ramp:
    def __init__(self, value=0.0):
        self.value = self.target = value
        self.remaining, self.step = 0, 0.0

    def read(self, frames, target, seconds):
        if target != self.target or self.remaining > round(seconds * RATE):
            self.target = target
            self.remaining = max(1, round(seconds * RATE))
            self.step = (target - self.value) / self.remaining
        count = min(frames, self.remaining)
        values = np.full(frames, self.target)
        values[:count] = self.value + self.step * np.arange(1, count + 1)
        self.remaining -= count
        self.value = float(values[-1])
        return values


class Mixer:
    """Worker-owned synthesis; modes crossfade, volume changes never step."""

    def __init__(self, preset=0, seed=None):
        self.seeds = np.random.SeedSequence(seed).spawn(3)
        self.textures = {}
        self.weights = [Ramp(float(i == preset)) for i in range(3)]
        self.volume = Ramp()
        self.phase = np.zeros(2)

    def render(self, frames, preset, volume, enabled, closing=False):
        output = np.zeros((frames, 2))
        angles = self.phase + np.arange(frames)[:, None] * (2 * np.pi * np.array([215, 225]) / RATE)
        self.phase = (self.phase + frames * 2 * np.pi * np.array([215, 225]) / RATE) % (2 * np.pi)
        for i, ramp in enumerate(self.weights):
            weights = ramp.read(frames, float(i == preset), 1.5)
            if not np.any(weights):
                continue
            if i not in self.textures:
                self.textures[i] = Texture(i, np.random.default_rng(self.seeds[i]))
            layer = self.textures[i].read(frames).copy()
            if i == 0:
                layer += 0.7 * 10 ** (7 / 20) * np.sin(angles)
            output += layer * (GAINS[i] * weights[:, None])
        target = volume / 100 if enabled else 0.0
        duration = 1.5
        if closing:
            duration = 0.08
        elif enabled and self.volume.target > 0 and target != self.volume.target:
            duration = 0.05
        output *= self.volume.read(frames, target, duration)[:, None]
        # A final safety ceiling; normal presets retain ample headroom below it.
        return np.clip(output, -0.5, 0.5).astype('<f4')

    @property
    def silent(self):
        return self.volume.value == 0 and self.volume.remaining == 0



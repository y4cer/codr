#!/usr/bin/env python3
"""Render three offline listening sketches; no recordings or runtime integration.

Run with system Python, NumPy, SciPy and GStreamer (including rganalysis).
The FFT noise generator is for offline previews, not a streaming implementation.
"""

import argparse
import hashlib
import json
from pathlib import Path
import wave

import gi
import numpy as np
from scipy import signal

gi.require_version("Gst", "1.0")
from gi.repository import Gst

RATE = 48_000
PRESETS = (
    ("01-soft-tone", "Мягкий тон · версия 2", "215 Гц слева, 225 Гц справа; приглушённый фон, более отчётливые синусы. Слушай в наушниках."),
    ("02-dark-noise", "Тёмный шум", "Низкий ровный фон без тонов и отдельных событий."),
    ("03-window-rain", "Дождь за окном · версия 2", "Мягкий дождь и отдельные водяные капли с коротким затухающим призвуком, без грома."),
)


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


def soft_tone(rng, frames):
    time = np.arange(frames) / RATE
    tones = np.sin(2 * np.pi * time[:, None] * np.array([215, 225]))
    bed = noise_bed(rng, frames, 1, 60, 850)
    return 0.7 * tones + 0.12 * bed


def dark_noise(rng, frames):
    return noise_bed(rng, frames, 2, 45, 1800)


def water_drop(rng):
    """A softened impact followed by a short, slightly rising bubble resonance."""
    frequency = rng.uniform(950, 2600)
    decay = rng.uniform(0.018, 0.045)
    t = np.arange(int(decay * 8 * RATE)) / RATE
    attack = rng.uniform(0.0025, 0.005)
    envelope = np.sin(np.minimum(t / attack, 1) * np.pi / 2) ** 2
    envelope *= np.exp(-t / decay)
    # Integrate the changing frequency: retain a continuous phase throughout.
    rise = rng.uniform(0.03, 0.08)
    phase = 2 * np.pi * frequency * (t + rise * (t - 0.025 * (1 - np.exp(-t / 0.025))))
    bubble = np.sin(phase) * envelope
    pole = np.exp(-2 * np.pi * rng.uniform(900, 1800) / RATE)
    impact = signal.lfilter([1 - pole], [1, -pole], rng.standard_normal(len(t)))
    impact *= (1 - np.exp(-t / 0.002)) ** 2 * np.exp(-t / 0.006)
    drop = (0.75 * bubble + 0.35 * impact) * rng.uniform(0.4, 1.0)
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
        arrival += rng.exponential(1 / 14)
        start = int(arrival * RATE)
        if start >= frames:
            break
        grain = water_drop(rng)[:frames - start]
        # Restrained stereo spread keeps the droplets inside the ambient bed.
        pan = rng.uniform(0.15, 0.85) * np.pi / 2
        drops[start:start + len(grain)] += grain[:, None] * [np.cos(pan), np.sin(pan)]
    return rain + 0.22 * unit_rms(drops)


def fade(audio):
    envelope = np.ones(len(audio))
    attack, release = 3 * RATE, 3 * RATE
    envelope[:attack] = np.sin(np.linspace(0, np.pi / 2, attack)) ** 2
    envelope[-release:] = np.sin(np.linspace(np.pi / 2, 0, release)) ** 2
    envelope[-1] = 0
    return audio * envelope[:, None]


def replay_gain(audio):
    """Analyze silently. Result is a relative gain, not headphone SPL or LUFS."""
    pipeline = Gst.parse_launch(
        'appsrc name=src format=time block=true max-bytes=65536 '
        'caps="audio/x-raw,format=F32LE,layout=interleaved,rate=48000,'
        'channels=2,channel-mask=(bitmask)0x3" '
        '! rganalysis ! fakesink sync=false'
    )
    source = pipeline.get_by_name("src")
    bus = pipeline.get_bus()
    gain = None
    pipeline.set_state(Gst.State.PLAYING)
    try:
        for start in range(0, len(audio), 4096):
            raw = audio[start:start + 4096].astype("<f4").tobytes()
            buffer = Gst.Buffer.new_allocate(None, len(raw), None)
            buffer.fill(0, raw)
            buffer.pts = start * Gst.SECOND // RATE
            buffer.duration = (len(raw) // 8) * Gst.SECOND // RATE
            if source.emit("push-buffer", buffer) != Gst.FlowReturn.OK:
                raise RuntimeError("GStreamer rejected an analysis buffer")
        source.emit("end-of-stream")
        while True:
            message = bus.timed_pop_filtered(
                10 * Gst.SECOND, Gst.MessageType.TAG | Gst.MessageType.ERROR | Gst.MessageType.EOS
            )
            if message is None:
                raise RuntimeError("ReplayGain analysis timed out")
            if message.type == Gst.MessageType.ERROR:
                raise RuntimeError(str(message.parse_error()))
            if message.type == Gst.MessageType.TAG:
                found, value = message.parse_tag().get_double(Gst.TAG_TRACK_GAIN)
                if found:
                    gain = value
            if message.type == Gst.MessageType.EOS:
                if gain is None:
                    raise RuntimeError("ReplayGain result missing")
                return gain
    finally:
        pipeline.set_state(Gst.State.NULL)


def write_preview_page(directory):
    versions = {
        name: hashlib.sha256((directory / f"{name}.wav").read_bytes()).hexdigest()[:12]
        for name, _, _ in PRESETS
    }
    cards = "\n".join(
        f'<article><h2>{title}</h2><p>{description}</p>'
        f'<audio controls preload="metadata" src="{name}.wav?v={versions[name]}"></audio></article>'
        for name, title, description in PRESETS
    )
    page = """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>codr · три звука</title><style>
body{background:#191d25;color:#e8e7df;font:17px/1.5 system-ui;max-width:640px;margin:48px auto;padding:0 24px}
h1{font-size:30px}h2{font-size:21px;margin:0}p{color:#b4bdc7}
article{background:#242b35;border:1px solid #394451;border-radius:16px;padding:24px;margin:20px 0}
audio{width:100%;margin-top:8px}small{color:#b4bdc7}
</style><h1>Три звука для codr</h1>
<p>По 30 секунд. Сравни на одной громкости: какой фон приятнее и что хочется изменить?</p>
""" + cards + """
<small>Тон, шум и капли сгенерированы программно. Ничего не запускается автоматически.</small>
<script>
const players = [...document.querySelectorAll('audio')];
players.forEach(player => {
  player.volume = 0.5;
  player.addEventListener('play', () => players.forEach(other => {
    if (other !== player) other.pause();
  }));
});
</script></html>
"""
    (directory / "index.html").write_text(page, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "audio-preview")
    parser.add_argument("--seed", type=int, default=443)
    args = parser.parse_args()
    Gst.init(None)
    if Gst.ElementFactory.find("rganalysis") is None:
        parser.error("GStreamer rganalysis is required (gst-plugins-good)")
    args.output.mkdir(parents=True, exist_ok=True)
    sounds = []
    for seed, synth in zip(np.random.SeedSequence(args.seed).spawn(3), (soft_tone, dark_noise, window_rain)):
        audio = fade(synth(np.random.default_rng(seed), 30 * RATE))
        audio = unit_rms(audio) * 0.05
        # ReplayGain matches perceived level approximately; keep a quiet preamp.
        audio *= 10 ** ((replay_gain(audio) - 12) / 20)
        sounds.append(audio)
    # One shared attenuation preserves matching if any sound needs peak headroom.
    peak = max(float(np.max(np.abs(audio))) for audio in sounds)
    attenuation = min(1.0, 10 ** (-6 / 20) / peak)
    measurements = {}
    for (name, _, _), audio in zip(PRESETS, sounds):
        audio *= attenuation
        if not np.isfinite(audio).all():
            raise RuntimeError("Non-finite samples")
        pcm = np.rint(audio * 32767).astype("<i2")
        with wave.open(str(args.output / f"{name}.wav"), "wb") as output:
            output.setnchannels(2)
            output.setsampwidth(2)
            output.setframerate(RATE)
            output.writeframes(pcm.tobytes())
        measurements[name] = {
            "seconds": len(audio) / RATE,
            "peak_dbfs": round(float(20 * np.log10(np.max(np.abs(audio)))), 3),
            "rms_dbfs": round(float(10 * np.log10(np.mean(audio**2))), 3),
            "replay_gain_db": round(replay_gain(pcm.astype(float) / 32768), 3),
        }
    (args.output / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n")
    write_preview_page(args.output)
    print(json.dumps(measurements, indent=2))
    print(args.output / "index.html")


if __name__ == "__main__":
    main()

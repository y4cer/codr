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
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codr.synthesis import RATE, unit_rms, soft_tone, dark_noise, window_rain

gi.require_version("Gst", "1.0")
from gi.repository import Gst

PRESETS = (
    ("01-soft-tone", "Мягкий тон · версия 4", "Синусы 215/225 Гц ещё на 3 дБ громче версии 3, громкость фона сохранена. Слушай в наушниках."),
    ("02-dark-noise", "Тёмный шум", "Низкий ровный фон без тонов и отдельных событий."),
    ("03-window-rain", "Дождь за окном · версия 3", "Ровный дождь с мягкими шумовыми всплесками. Тональные призвуки убраны."),
)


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
        reference = audio
        if synth is soft_tone:
            # Calibrate against v2 so normalization does not undo the tone boost.
            reference = fade(soft_tone(np.random.default_rng(seed), 30 * RATE, tone_gain_db=0))
        scale = 0.05 / max(float(np.sqrt(np.mean(reference**2))), 1e-12)
        gain = 10 ** ((replay_gain(reference * scale) - 12) / 20)
        audio *= scale * gain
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

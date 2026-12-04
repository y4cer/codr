#!/usr/bin/env python3
"""Record the three native procedural presets silently into local listening previews.

Uses the same GStreamer graph as the GUI; no scientific Python packages or assets.
"""

from array import array
import argparse
import hashlib
import json
import math
import time
from pathlib import Path
import wave

import gi
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from codr.synthesis import RATE, SoundGraph

gi.require_version("Gst", "1.0")
gi.require_version("GstController", "1.0")
from gi.repository import Gst, GstController

PRESETS = (
    ("01-soft-tone", "Мягкий тон", "Синусы 215/225 Гц с одобренным усилением и мягким фоном. Слушай в наушниках."),
    ("02-dark-noise", "Тёмный шум", "Низкий ровный фон без тонов и отдельных событий."),
    ("03-window-rain", "Дождь за окном", "Ровный дождь с мягкими шумовыми всплесками. Тональные призвуки убраны."),
)


def record(preset, seconds):
    sink = Gst.ElementFactory.make("appsink")
    sink.set_property("sync", True)
    sink.set_property("max-buffers", 8)
    graph = SoundGraph(Gst, GstController, sink)
    audio = array('f')
    graph.update(preset, 100, True)
    graph.pipeline.set_state(Gst.State.PLAYING)
    try:
        deadline = time.monotonic() + seconds + 10
        while len(audio) < seconds * RATE * 2:
            if time.monotonic() > deadline:
                raise RuntimeError("recording timed out")
            graph.update(preset, 100, len(audio) < (seconds - 1.5) * RATE * 2)
            message = graph.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.LATENCY)
            if message:
                if message.type == Gst.MessageType.ERROR:
                    raise RuntimeError(str(message.parse_error()))
                graph.pipeline.recalculate_latency()
            sample = sink.emit("try-pull-sample", Gst.SECOND // 10)
            if sample:
                buffer = sample.get_buffer()
                values = array('f')
                values.frombytes(buffer.extract_dup(0, buffer.get_size()))
                if sys.byteorder != 'little':
                    values.byteswap()
                audio.extend(values)
        return audio[:int(seconds * RATE * 2)]
    finally:
        graph.close()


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
        for start in range(0, len(audio), 8192):
            raw = audio[start:start + 8192]
            if sys.byteorder != 'little':
                raw.byteswap()
            raw = raw.tobytes()
            buffer = Gst.Buffer.new_allocate(None, len(raw), None)
            buffer.fill(0, raw)
            buffer.pts = (start // 2) * Gst.SECOND // RATE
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


def write_preview_page(directory, seconds=30):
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
<p>По SECONDS секунд. Сравни на одной громкости: какой фон приятнее и что хочется изменить?</p>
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
    (directory / "index.html").write_text(page.replace("SECONDS", str(seconds)), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "audio-preview")
    parser.add_argument("--seconds", type=int, default=30)
    args = parser.parse_args()
    Gst.init(None)
    if Gst.ElementFactory.find("rganalysis") is None:
        parser.error("GStreamer rganalysis is required (gst-plugins-good)")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.seconds < 4:
        parser.error("--seconds must be at least 4")
    measurements = {}
    for preset, (name, _, _) in enumerate(PRESETS):
        audio = record(preset, args.seconds)
        if not all(math.isfinite(x) for x in audio):
            raise RuntimeError("Non-finite samples")
        peak = max(map(abs, audio))
        if peak >= 1:
            raise RuntimeError("Clipped preview")
        pcm = array('h', (round(x * 32767) for x in audio))
        if sys.byteorder != 'little':
            pcm.byteswap()
        with wave.open(str(args.output / f"{name}.wav"), "wb") as output:
            output.setnchannels(2)
            output.setsampwidth(2)
            output.setframerate(RATE)
            output.writeframes(pcm.tobytes())
        measurements[name] = {
            "seconds": len(audio) / (2 * RATE),
            "peak_dbfs": round(20 * math.log10(peak), 3),
            "rms_dbfs": round(10 * math.log10(sum(x*x for x in audio) / len(audio)), 3),
            "replay_gain_db": round(replay_gain(audio), 3),
        }
        print(name, measurements[name], flush=True)
    (args.output / "measurements.json").write_text(json.dumps(measurements, indent=2) + "\n")
    write_preview_page(args.output, args.seconds)
    print(json.dumps(measurements, indent=2))
    print(args.output / "index.html")


if __name__ == "__main__":
    main()

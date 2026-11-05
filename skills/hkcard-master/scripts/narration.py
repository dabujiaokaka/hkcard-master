"""Generate real narration, frame-aligned scene timing, and a voiced WebM.

Python stdlib + edge-tts (Edge generation only), FFmpeg and FFprobe on PATH.
Never records browser speechSynthesis. Never marks a user's draft approved.
"""
import argparse
import asyncio
import hashlib
import json
import math
import subprocess
import wave
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def run(args):
    return subprocess.run(args, check=True, capture_output=True)


def scenes_at(path):
    data = read(path)
    scenes = data["scenes"] if isinstance(data, dict) else data
    if not scenes or any(not isinstance(s.get("text"), str) or not s["text"].strip() for s in scenes):
        raise ValueError("Each scene needs nonempty text; include the outro.")
    ids = [s["id"] for s in scenes]
    if len(ids) != len(set(ids)):
        raise ValueError("Scene IDs must be unique")
    return scenes


def digest(scenes):
    # Only narration identity affects script approval, not later visual design.
    payload = [{"id": s["id"], "text": s["text"]} for s in scenes]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


async def edge(text, voice, rate, output):
    import edge_tts
    voices = await edge_tts.list_voices()
    if voice not in {v["ShortName"] for v in voices}:
        raise ValueError(f"Voice unavailable: {voice}")
    staged = output.with_name(output.name + ".partial")
    await edge_tts.Communicate(text, voice=voice, rate=rate, pitch="+0Hz").save(str(staged))
    if not staged.exists() or staged.stat().st_size == 0:
        raise RuntimeError("No audio returned")
    probe(staged)
    staged.rename(output)


def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]).stdout)


def new_dir(path):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=False)
    return path


def build(args):
    scenes = scenes_at(args.scenes)
    approval = read(args.approval)
    if (approval.get("status") != "approved" or approval.get("script_sha256") != digest(scenes)
            or not approval.get("user_confirmation")):
        raise ValueError("Script needs user approval matching this exact narration version")
    if args.provider == "import" and any(not s.get("audio") for s in scenes):
        raise ValueError("Import requires a real audio file for every scene")
    out = new_dir(args.out)
    timeline, chunks, start_frame = [], [], 0
    for i, scene in enumerate(scenes, 1):
        source = out / f"{i:02d}-source.mp3"
        if args.provider == "edge":
            asyncio.run(edge(scene["text"], args.voice, args.rate, source))
        else:
            source = Path(scene["audio"])
            if not source.is_absolute():
                source = Path(args.scenes).resolve().parent / source
        if not source.is_file():
            raise ValueError(f"Missing audio for scene {scene['id']}")
        raw = run(["ffmpeg", "-v", "error", "-i", str(source), "-vn", "-ar", "48000", "-ac", "1", "-f", "s16le", "pipe:1"]).stdout
        if not raw or len(raw) % 2:
            raise ValueError("Invalid or empty decoded audio")
        samples = len(raw) // 2
        frames = math.ceil(samples / 1920)  # 48000 Hz / 25 fps
        padded = raw + bytes((frames * 1920 - samples) * 2)
        wav = out / f"{i:02d}.wav"
        with wave.open(str(wav), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            f.writeframes(padded)
        timeline.append({"id": scene["id"], "text": scene["text"], "audio": wav.name,
                         "start": start_frame / 25, "end": (start_frame + frames) / 25,
                         "duration": frames / 25, "decoded_duration": samples / 48000,
                         "frame_padding": frames / 25 - samples / 48000,
                         "frames": frames, "audio_sha256": hashlib.sha256(padded).hexdigest()})
        start_frame += frames
        chunks.append(padded)
    with wave.open(str(out / "配音.wav"), "wb") as f:
        f.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        for chunk in chunks:
            f.writeframes(chunk)
    manifest = {"provider": args.provider, "voice": args.voice if args.provider == "edge" else "imported",
                "rate": args.rate if args.provider == "edge" else "original", "fps": 25,
                "script_sha256": digest(scenes), "duration": start_frame / 25,
                "frames": start_frame, "scenes": timeline}
    write(out / "配音时间轴.json", manifest)
    (out / "narration-timing.js").write_text("window.narrationSceneDurations=" + json.dumps([s["duration"] for s in timeline]) + ";\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "duration": start_frame / 25, "scenes": len(scenes)}, ensure_ascii=False))


def mux(args):
    timeline = read(args.timing)
    video, audio = Path(args.video).resolve(), Path(args.audio).resolve()
    output = Path(args.out).resolve()
    if output.exists():
        raise ValueError("Output already exists; choose a new version")
    v = probe(video)
    streams = [s for s in v["streams"] if s["codec_type"] == "video"]
    if len(streams) != 1 or streams[0]["r_frame_rate"] != "25/1":
        raise ValueError("Expected 25 fps video")
    for media in [v, probe(audio)]:
        if abs(float(media["format"]["duration"]) - timeline["duration"]) > 0.041:
            raise ValueError("Audio/video does not match measured narration timeline")
    count = json.loads(run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames", "-of", "json", str(video)]).stdout)
    if int(count["streams"][0]["nb_read_frames"]) != timeline["frames"]:
        raise ValueError("Decoded video frame count does not match narration")
    # No -shortest: a mismatch must fail, not silently cut speech.
    staged = output.with_name(output.stem + ".partial.webm")
    run(["ffmpeg", "-v", "error", "-n", "-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "libopus", "-b:a", "128k", str(staged)])
    info = probe(staged)
    if len([s for s in info["streams"] if s["codec_type"] == "audio"]) != 1:
        raise RuntimeError("Muxed output has no audio")
    if abs(float(info["format"]["duration"]) - timeline["duration"]) > 0.08:
        raise RuntimeError("Muxed duration mismatch")
    run(["ffmpeg", "-v", "error", "-i", str(staged), "-map", "0:a:0", "-f", "null", "-"])
    staged.rename(output)
    print(json.dumps({"output": str(output), "duration": info["format"]["duration"], "audio": "opus"}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    draft = sub.add_parser("draft", help="Create a pending review snapshot; never approves it")
    draft.add_argument("--scenes", required=True)
    draft.add_argument("--out", required=True)
    sample = sub.add_parser("sample", help="Generate one review sample, not the full video")
    sample.add_argument("--text-file", required=True)
    sample.add_argument("--out", required=True)
    sample.add_argument("--voice", default="zh-CN-XiaoxiaoNeural")
    sample.add_argument("--rate", default="+0%")
    b = sub.add_parser("build")
    b.add_argument("--scenes", required=True)
    b.add_argument("--approval", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--provider", choices=["edge", "import"], default="import")
    b.add_argument("--voice", default="zh-CN-XiaoxiaoNeural")
    b.add_argument("--rate", default="+0%")
    m = sub.add_parser("mux")
    for name in ["video", "audio", "timing", "out"]:
        m.add_argument("--" + name, required=True)
    args = p.parse_args()
    if args.command == "draft":
        if Path(args.out).exists():
            raise ValueError("Review snapshot exists; use a new revision")
        write(args.out, {"status": "pending", "script_sha256": digest(scenes_at(args.scenes)), "user_confirmation": None})
    elif args.command == "sample":
        out = Path(args.out).resolve()
        if out.exists():
            raise ValueError("Sample exists; use a new version")
        out.parent.mkdir(parents=True, exist_ok=True)
        asyncio.run(edge(Path(args.text_file).read_text(encoding="utf-8-sig"), args.voice, args.rate, out))
        print(json.dumps({"output": str(out), "duration": probe(out)["format"]["duration"]}, ensure_ascii=False))
    elif args.command == "build":
        build(args)
    else:
        mux(args)


if __name__ == "__main__":
    main()

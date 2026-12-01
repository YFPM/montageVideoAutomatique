"""Analyse et export des enregistrements OBS."""
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
import json
import re
import shutil
import subprocess
import tempfile


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str = ""


def run(program, *args, cwd=None):
    result = subprocess.run(
        [program, *map(str, args)], cwd=cwd, capture_output=True,
        encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-1800:] or f"Erreur {program}")
    return result.stdout, result.stderr


def dependencies():
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            raise RuntimeError(f"{name} est introuvable dans le PATH.")
    filters, _ = run("ffmpeg", "-hide_banner", "-filters")
    encoders, _ = run("ffmpeg", "-hide_banner", "-encoders")
    if " subtitles " not in filters or "libx264" not in encoders:
        raise RuntimeError("FFmpeg doit inclure libass (subtitles) et libx264.")
    if find_spec("faster_whisper") is None:
        raise RuntimeError("Installe Faster-Whisper via Lancer-MontageVideo.bat.")


def probe(source):
    raw, _ = run("ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", source)
    info = json.loads(raw)
    if not any(s["codec_type"] == "video" for s in info["streams"]):
        raise ValueError("Le fichier ne contient aucune piste vidéo.")
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not audio:
        raise ValueError("Le fichier ne contient aucune piste audio.")
    return float(info["format"]["duration"]), [
        f"{i + 1} — {s.get('tags', {}).get('title') or s['codec_name']}"
        for i, s in enumerate(audio)
    ]


def transcribe(wav, report):
    import ctranslate2
    from faster_whisper import WhisperModel

    try:
        use_cuda = ctranslate2.get_cuda_device_count() > 0
    except RuntimeError:
        use_cuda = False
    devices = [("cuda", "float16"), ("cpu", "int8")] if use_cuda else [("cpu", "int8")]
    for device, precision in devices:
        report(f"Transcription ({device.upper()})…")
        try:
            model = WhisperModel("base", device=device, compute_type=precision,
                                 download_root=str(Path(__file__).resolve().parent / "modeles"))
            segments, _ = model.transcribe(str(wav), vad_filter=True, beam_size=3)
            return [Segment(s.start, s.end, s.text.strip()) for s in segments if s.text.strip()]
        except (RuntimeError, OSError):
            if device == "cpu":
                raise
            report("CUDA indisponible. Reprise sur CPU…")


def analyze(source, mic, start, end, report):
    with tempfile.TemporaryDirectory(prefix="montage-video-") as directory:
        wav = Path(directory) / "voix.wav"
        report("Extraction de la piste voix…")
        run("ffmpeg", "-nostdin", "-v", "error", "-ss", start, "-i", source,
            "-t", end - start, "-map", f"0:a:{mic}", "-af", "aresample=async=1:first_pts=0",
            "-ac", 1, "-ar", 16000, wav)
        _, log = run("ffmpeg", "-hide_banner", "-nostdin", "-i", wav,
                     "-af", "silencedetect=n=-35dB:d=1.2", "-f", "null", "-")
        silences = []
        silence_start = None
        for kind, value in re.findall(r"silence_(start|end):\s*([0-9.]+)", log):
            if kind == "start":
                silence_start = float(value)
            elif silence_start is not None:
                silences.append(Segment(start + silence_start, min(end, start + float(value))))
                silence_start = None
        transcript = [Segment(start + s.start, min(end, start + s.end), s.text)
                      for s in transcribe(wav, report) if start + s.start < end]
    return transcript, silences, suggest(transcript, silences, start, end)


def suggest(transcript, silences, start, end):
    groups = []
    for line in transcript:
        if groups and line.end - groups[-1][0].start <= 40:
            previous = groups[-1][-1]
            quiet = any(s.start < line.start and s.end > previous.end for s in silences)
            if line.start - previous.end < 3 and not quiet:
                groups[-1].append(line)
                continue
        groups.append([line])
    picks = []
    keywords = re.compile(r"\b(boss|drop|loot|pvp|incroyable|enfin|rare|victoire|gg|mort)\b", re.I)
    for group in groups:
        phrase = " ".join(line.text for line in group)
        hits = len(keywords.findall(phrase))
        score = hits * 4 + min(4, len(phrase.split()) / 12) + min(2, phrase.count("!"))
        reason = "Mot-clé ou réaction" if hits or "!" in phrase else "Passage parlé"
        clip_start = max(start, group[0].start - 2, picks[-1][0].end if picks else start)
        clip_end = min(end, group[-1].end + 2, clip_start + 55)
        if clip_end > clip_start:
            picks.append((Segment(clip_start, clip_end, phrase), score, reason))
    return picks


def timestamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write_srt(path, transcript, start, end):
    blocks = []
    for line in transcript:
        left, right = max(start, line.start), min(end, line.end)
        if right > left:
            blocks.append(f"{len(blocks) + 1}\n{timestamp(left-start)} --> {timestamp(right-start)}\n{line.text}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")
    return bool(blocks)


def video_encoder():
    encoders, _ = run("ffmpeg", "-hide_banner", "-encoders")
    for encoder in ("h264_nvenc", "h264_qsv", "h264_amf"):
        if encoder not in encoders:
            continue
        try:
            run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=1280x720",
                "-frames:v", 1, "-c:v", encoder, "-f", "null", "-")
            return encoder
        except RuntimeError:
            continue
    return "libx264"


def render(source, clip, audio, output, folder, encoder, vertical=False, transcript=(), preview=False):
    if vertical:
        # Garde le HUD et les bords du jeu à l'écran avec un fond flouté.
        video = ("[0:v:0]split=2[bg][fg];"
                 "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24[back];"
                 "[fg]scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2[front];"
                 "[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30")
        if write_srt(folder / "captions.srt", transcript, clip.start, clip.end):
            video += ",subtitles=captions.srt:force_style='FontSize=17,Outline=2,MarginV=72'"
    else:
        width, height = (640, 360) if preview else (1920, 1080)
        video = (f"[0:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease:"
                 f"force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30")
    tracks = []
    for index, gain in audio:
        tracks.append(f"[0:a:{index}]aresample=async=1:first_pts=0,volume={gain}dB[a{index}]")
    mix = "".join(f"[a{index}]" for index, _ in audio)
    mix += (f"amix=inputs={len(audio)}:duration=longest:normalize=0,"
            "alimiter=limit=0.95:latency=1,apad[outa]")
    filters = video + "[outv];" + ";".join(tracks) + ";" + mix
    quality = ["-preset", "veryfast", "-crf", "20"] if encoder == "libx264" else ["-b:v", "10M"]
    run("ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", clip.start, "-i", source,
        "-t", clip.end - clip.start, "-filter_complex_threads", 2, "-filter_complex", filters,
        "-map", "[outv]", "-map", "[outa]", "-c:v", encoder, *quality,
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", 48000,
        "-ac", 2, "-movflags", "+faststart", output, cwd=folder)


def export(source, clips, audio, transcript, destination, youtube, shorts, report):
    # Le dossier est inédit à chaque export. Aucun chemin source n'est une cible d'écriture.
    source = Path(source).resolve(strict=True)
    destination = Path(tempfile.mkdtemp(prefix="Montage Vidéo Automatique-", dir=Path(destination).resolve()))
    encoder = video_encoder()
    with tempfile.TemporaryDirectory(prefix="travail-", dir=destination) as directory:
        folder = Path(directory)
        outputs = []
        for label, vertical in (("YouTube", False), ("Short", True)):
            if (vertical and not shorts) or (not vertical and not youtube):
                continue
            names = [f"{label}-{index:03}.mp4" for index in range(1, len(clips) + 1)]
            while True:
                try:
                    for index, (clip, name) in enumerate(zip(clips, names), 1):
                        report(f"{label} {index}/{len(clips)} ({encoder})…")
                        render(source, clip, audio, folder / name, folder, encoder, vertical, transcript)
                    break
                except RuntimeError:
                    if encoder == "libx264":
                        raise
                    encoder = "libx264"
                    report("Encodage matériel indisponible. Reprise sur CPU…")
            if vertical:
                outputs.extend(names)
            else:
                (folder / "concat.txt").write_text("".join(f"file '{name}'\n" for name in names), encoding="ascii")
                run("ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", 1,
                    "-i", "concat.txt", "-c", "copy", "-movflags", "+faststart", "YouTube.mp4", cwd=folder)
                outputs.append("YouTube.mp4")
        for name in outputs:
            (folder / name).rename(destination / name)
        write_srt(destination / "Transcription-source.srt", transcript, 0, float("inf"))
    return destination

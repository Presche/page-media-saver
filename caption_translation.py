"""Translate timed English captions on the host using installed Argos language packs."""

import argparse
from functools import lru_cache
import hashlib
import html
from importlib.util import find_spec
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener
import zipfile


ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / ".caption-models"
# Versioned packages published by Argos Open Tech. No subtitle text goes to this host.
MODEL_BASE = "https://data.argosopentech.com/argospm/v1/"
MODELS = {
    "zh-Hans": ("translate-en_zh-1_9", "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab"),
    "nl": ("translate-en_nl-1_8", "91406f040619fb519e16af9c304709e9f3195297e626eec6924d62c7c981a33b"),
}
MODEL_FILES = ("model/model.bin", "model/config.json", "model/shared_vocabulary.json",
               "sentencepiece.model", "metadata.json", "README.md")
CAPTION_LIMIT = 2 * 1024 * 1024
TIME = r"(?:(?:\d{2,7}):)?[0-5]\d:[0-5]\d[.,]\d{3}"
TIMING = re.compile(rf"^({TIME})[ \t]+-->[ \t]+({TIME})(?:[ \t]+.*)?$")
WORD_TIME = re.compile(rf"<{TIME}>")
MUSIC_MARKS = "♪♫♩♬"


def language_tag(value):
    # YouTube appends the original language and track ID to some translated rendition names.
    return re.sub(r"-(?:[a-z]{2,3}-)?[\w-]{11}$", "", value, flags=re.ASCII | re.IGNORECASE).lower()


def supported_target(value):
    return {"zh": "zh-Hans", "zh-hans": "zh-Hans", "zh-cn": "zh-Hans", "zh-sg": "zh-Hans",
            "nl": "nl", "nl-nl": "nl"}.get(language_tag(value))


@lru_cache(maxsize=1)
def python_runner():
    if all(find_spec(name) for name in ("ctranslate2", "sentencepiece", "py3langid")):
        return sys.executable
    # Also support launching app.py with the system Python after setting up the project venv.
    folder = ROOT / ".venv"
    executable = folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if executable.is_file() and executable != Path(sys.executable):
        try:
            probe = subprocess.run([str(executable), "-E", "-c",
                "from importlib.util import find_spec as f; raise SystemExit(not all(map(f, ('ctranslate2','sentencepiece','py3langid'))))"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            if probe.returncode == 0:
                return str(executable)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def model_path(target):
    return MODEL_DIR / MODELS[target][0]


def installed(target):
    return target in MODELS and (model_path(target) / "model/model.bin").is_file() and bool(python_runner())


def install_model(target, proxy=None, archive=None):
    package, expected = MODELS[target]
    location = model_path(target)
    if all((location / name).is_file() for name in MODEL_FILES):
        return location
    MODEL_DIR.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=MODEL_DIR) as temp:
        temp = Path(temp)
        if archive is None:
            archive = temp / "download.argosmodel"
            opener = build_opener(ProxyHandler({"https": proxy})) if proxy else build_opener()
            with opener.open(MODEL_BASE + package + ".argosmodel", timeout=60) as src, archive.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        digest = hashlib.sha256()
        with archive.open("rb") as src:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError("The downloaded language package failed its SHA-256 check.")
        staged = temp / package
        with zipfile.ZipFile(archive) as model:
            for name in MODEL_FILES:
                destination = staged / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                with model.open(package + "/" + name) as src, destination.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        try:
            staged.rename(location)
        except OSError:
            if not all((location / name).is_file() for name in MODEL_FILES):
                raise
    return location


def read_cues(data):
    if len(data) > CAPTION_LIMIT:
        raise ValueError("Caption file too large")
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    rolling = bool(WORD_TIME.search(text))
    cues = []
    pending_timing = None
    # A line containing a space is common inside rolling captions and is not a cue separator.
    for block in re.split(r"\n{2,}", text.strip()):
        lines = block.splitlines()
        if not lines or lines[0].split(maxsplit=1)[:1] in (["WEBVTT"], ["NOTE"], ["STYLE"], ["REGION"]):
            pending_timing = None
            continue
        index = 0 if "-->" in lines[0] else 1
        timing = TIMING.fullmatch(lines[index]) if index < len(lines) else None
        if timing:
            pending_timing = " --> ".join(value.replace(",", ".") for value in timing.groups())
            lines = lines[index + 1:]
        elif pending_timing is None or "-->" in block:
            raise ValueError("Invalid subtitle timing")
        # After an MP4 round trip a blank first line can separate the timing from its payload.
        # Rolling YouTube captions carry the previous line into the next cue. Translate
        # each line once in that case, keeping both its original appearances and timings.
        rows = [html.unescape(re.sub(r"<[^<>\n]+>", "", row)).strip() for row in lines]
        rows = [row for row in rows if row]
        if rows:
            cues.append((pending_timing, rows if rolling else [" ".join(rows)]))
            pending_timing = None
    if not 0 < len(cues) <= 20000:
        raise ValueError("Invalid subtitle cue count")
    return cues


def spoken_phrase(row):
    if not any(char.isalpha() for char in row):
        return "", row, ""
    # OPUS can copy a whole sung line verbatim when its music marks or all-caps styling
    # are passed to the model. Restore the caption notation around the translated words.
    start = len(row) - len(row.lstrip(MUSIC_MARKS + "-–— \t"))
    end = len(row.rstrip(MUSIC_MARKS + " \t"))
    prefix, body, suffix = row[:start], row[start:end], row[end:]
    body = " ".join(re.sub(rf"[{MUSIC_MARKS}]+", " ", body).split())
    if body.isupper() and len(re.findall(r"[A-Za-z]+", body)) > 1:
        body = re.sub(r"[a-z]", lambda m: m[0].upper(), body.lower(), count=1)
        body = re.sub(r"\bi\b", "I", body)
    return prefix, body, suffix


def verify_language(original, translated, target):
    # Short names, signs and isolated interjections do not identify a language reliably.
    if len(original) < 10:
        return
    sample = " ".join(translated)[:16000]
    if sum(ch.isalpha() for ch in sample) < 240:
        return
    from py3langid.langid import LanguageIdentifier, MODEL_FILE
    identifier = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
    detected, confidence = identifier.classify(sample)
    if detected != target.split("-")[0] and confidence > 0.99 and identifier.classify(" ".join(original)[:16000])[0] == "en":
        raise ValueError("Translated caption text did not match the selected language")


def translate_vtt(data, target):
    import ctranslate2
    import sentencepiece

    cues = read_cues(data)
    path = model_path(target)
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(path / "sentencepiece.model"))
    model = ctranslate2.Translator(str(path / "model"), device="cpu", compute_type="int8", intra_threads=4)
    rows_to_translate = {row: spoken_phrase(row) for _, rows in cues for row in rows}
    phrases = {body: [] for _, body, _ in rows_to_translate.values()}
    inputs = []
    for row, output in phrases.items():
        if not any(ch.isalpha() for ch in row):
            output.append(row)
            continue
        tokens = tokenizer.encode(row, out_type=str)
        inputs.extend((row, tokens[i:i+128]) for i in range(0, len(tokens), 128))
    for i in range(0, len(inputs), 24):
        batch = inputs[i:i+24]
        results = model.translate_batch([tokens for _, tokens in batch], beam_size=3,
                                        max_input_length=0, max_decoding_length=256)
        for (row, _), result in zip(batch, results, strict=True):
            # These packages have a shared model vocabulary and a source SentencePiece tokenizer.
            value = "".join(result.hypotheses[0]).replace("▁", " ").strip()
            if not value:
                raise ValueError("Empty translation")
            phrases[row].append(value)
    del model, tokenizer
    words = {row: " ".join(parts) for row, parts in phrases.items()}
    if not all(words.values()):
        raise ValueError("Empty translation")
    verify_language(words.keys(), words.values(), target)
    translated = {row: html.escape(before + words[body] + after, quote=False)
                  for row, (before, body, after) in rows_to_translate.items()}
    blocks = [timing + "\n" + "\n".join(translated[row] for row in rows) for timing, rows in cues]
    result = ("WEBVTT\n\nNOTE Local machine translation: en -> " + target + "\n\n" +
              "\n\n".join(blocks) + "\n").encode("utf-8")
    if len(result) > CAPTION_LIMIT:
        raise ValueError("Translated caption file too large")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser("install", help="Install the verified English-to-Chinese and Dutch packs")
    install.add_argument("--proxy", help="HTTP proxy URL for downloading packages")
    worker = commands.add_parser("translate", help=argparse.SUPPRESS)
    worker.add_argument("target", choices=MODELS)
    worker.add_argument("input", type=Path)
    worker.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "install":
        for lang in MODELS:
            print(install_model(lang, proxy=args.proxy), flush=True)
    else:
        args.output.write_bytes(translate_vtt(args.input.read_bytes(), args.target))

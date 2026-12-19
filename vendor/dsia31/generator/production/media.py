"""Decode approved renders and run OCR on their actual pixels."""

import hashlib
import csv
import io
import json
import os
import re
import shutil
import subprocess
import time
import tempfile
import threading
import wave
from decimal import Decimal
from pathlib import Path

MEDIA_SLOTS = threading.BoundedSemaphore(3)


def preflight(dataset):
    """Check the real decoders and OCR against representative bundled inputs."""
    deadline = time.monotonic() + 30
    for label, command in (
        ('FFmpeg', [ffmpeg_command(), '-version']),
        ('Tesseract', ['tesseract', '--version']),
    ):
        try:
            execute(command, deadline)
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError(f'{label} is not runnable: {error}') from None
    media = dataset / 'media'
    for label, suffixes in (('image', {'.jpg', '.jpeg', '.png'}), ('video', {'.mp4'})):
        path = next((item for item in media.rglob('*') if item.is_file() and item.suffix.lower() in suffixes), None)
        if path is None:
            raise RuntimeError(f'No dataset {label} found under {media}')
        try:
            if label == 'image':
                inspect_top_crop(path, 100, deadline)
            else:
                frame = render_frame(path, 'format=rgb24', deadline)
                if not frame.stdout:
                    raise ValueError('no frame returned')
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            raise RuntimeError(f'Could not decode dataset {label} {path.name}: {error}') from None


def ffmpeg_command():
    available = shutil.which('ffmpeg')
    if available:
        return available
    try:
        import imageio_ffmpeg
    except ImportError:
        raise OSError('FFmpeg is unavailable') from None
    return imageio_ffmpeg.get_ffmpeg_exe()


def execute(command, deadline, data=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not MEDIA_SLOTS.acquire(timeout=remaining):
        raise TimeoutError('Media inspection deadline reached')
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Media inspection deadline reached')
        environment = {**os.environ, 'OMP_THREAD_LIMIT': '1'}
        return subprocess.run(command, input=data, capture_output=True, check=True, timeout=remaining, env=environment)
    finally:
        MEDIA_SLOTS.release()


def ocr_png(pixels, deadline):
    tokens = execute(['tesseract', 'stdin', 'stdout', '-l', 'eng', '--psm', '11', 'tsv'], deadline, pixels)
    return {'render_sha256': hashlib.sha256(pixels).hexdigest(), 'ocr_tsv': tokens.stdout.decode('utf-8')}


def render_frame(path, filters, deadline):
    return execute([
        ffmpeg_command(), '-nostdin', '-hide_banner', '-loglevel', 'info', '-threads', '1', '-i', str(path),
        '-map', '0:v:0', '-filter_threads', '1', '-vf', filters, '-frames:v', '1', '-c:v', 'png', '-threads', '1',
        '-f', 'image2pipe', 'pipe:1',
    ], deadline)


def inspect_top_crop(path, top_percent, deadline):
    filters = f'format=rgb24,crop=iw:floor(ih*{top_percent}/100):0:0:exact=1'
    def inspect():
        frame = render_frame(path, filters, deadline)
        if not frame.stdout:
            raise ValueError('Crop could not be decoded')
        return ocr_png(frame.stdout, deadline)
    return cached_inspection(path, ('crop-v1', filters), inspect)


def cached_inspection(path, parameters, inspect):
    cache = os.environ.get('CAMPAIGN_MEDIA_CACHE')
    if not cache:
        return inspect()
    with path.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256')
    digest.update(json.dumps(parameters).encode())
    folder = Path(cache)
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / (digest.hexdigest() + '.json')
    try:
        return json.loads(destination.read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        result = inspect()
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, delete=False) as temporary:
        json.dump(result, temporary)
    try:
        os.replace(temporary.name, destination)
    finally:
        Path(temporary.name).unlink(missing_ok=True)
    return result


def cropped_address_check(original, cropped):
    """Verify that an OCR-visible plot/address line lies outside the exact crop."""
    def read(tsv):
        rows = list(csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE))
        height = next(int(row['height']) for row in rows if row['level'] == '1')
        groups = {}
        for row in rows:
            if row['level'] == '5' and row['text']:
                key = tuple(row[field] for field in ('page_num', 'block_num', 'par_num', 'line_num'))
                groups.setdefault(key, []).append(row)
        address = []
        for words in groups.values():
            line = ' '.join(row['text'] for row in words)
            if re.search(r'\b(?:plot|address)\s*(?:no\.?\s*)?[#.,-]?\s*\d', line, re.I):
                address.append({'text': line, 'top_px': min(int(row['top']) for row in words)})
        return height, address

    try:
        _, full_addresses = read(original)
        crop_height, crop_addresses = read(cropped)
    except (KeyError, TypeError, ValueError, StopIteration):
        return None
    if full_addresses and not crop_addresses and all(line['top_px'] >= crop_height for line in full_addresses):
        return {'crop_height_px': crop_height, 'excluded_address_lines': full_addresses}
    return None


def window_frames(path, start_ms, end_ms, deadline, sample_count=3):
    frames = []
    for offset in range(sample_count):
        target_ms = start_ms + (end_ms - start_ms - 1) * offset // max(1, sample_count - 1)
        start, end = Decimal(target_ms) / 1000, Decimal(end_ms) / 1000
        picture = render_frame(path, f'trim=start={start}:end={end},showinfo', deadline)
        stamp = re.search(rb'\bpts_time:([-\d.e+]+)', picture.stderr)
        if not picture.stdout or not stamp:
            continue
        actual_ms = Decimal(stamp.group(1).decode('ascii')) * 1000
        if target_ms <= actual_ms < end_ms and all(stamp_ms != float(actual_ms) for stamp_ms, _ in frames):
            frames.append((float(actual_ms), picture.stdout))
    return frames


def inspect_window(path, start_ms, end_ms, deadline):
    def inspect():
        return [{'timestamp_ms': stamp, **ocr_png(pixels, deadline)}
                for stamp, pixels in window_frames(path, start_ms, end_ms, deadline)]
    return cached_inspection(path, ('window-ocr-v1', start_ms, end_ms), inspect)


def audio_window(path, start_ms, end_ms, deadline):
    start, duration = Decimal(start_ms) / 1000, Decimal(end_ms - start_ms) / 1000
    samples = execute([
        ffmpeg_command(), '-nostdin', '-loglevel', 'error', '-ss', str(start), '-i', str(path),
        '-t', str(duration), '-map', '0:a:0', '-ac', '1', '-ar', '16000',
        '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1',
    ], deadline).stdout
    # Normalize to the requested duration: decoder delay may otherwise return a short clip.
    target_bytes = int(duration * 16000) * 2
    samples = samples[:target_bytes]
    if len(samples) < target_bytes:
        samples += b'\x00' * (target_bytes - len(samples))
    # Wrap the bounded PCM in a WAV with real length fields for upload.
    result = io.BytesIO()
    with wave.open(result, 'wb') as canonical:
        canonical.setnchannels(1)
        canonical.setsampwidth(2)
        canonical.setframerate(16000)
        canonical.writeframes(samples)
    return result.getvalue()


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Verify local campaign media dependencies.')
    parser.add_argument('dataset', type=Path)
    args = parser.parse_args()
    try:
        preflight(args.dataset)
    except (OSError, RuntimeError) as error:
        parser.exit(1, f'Media preflight failed: {error}\n')
    print('Media preflight passed: image, OCR, and video.')

#!/usr/bin/env python3
"""Sync external WAV to video by cross-correlating audio tracks, then replace camera audio."""

import subprocess
import sys
import numpy as np
import librosa
import tempfile
import os

VIDEO = "input/IMG_8302.MOV"
WAV   = "input/DJI_50_20260414_082539.WAV"
OUT   = "output/synced_output.mov"

SR = 16000  # downsample for fast correlation

def extract_audio_array(path, sr=SR):
    """Use ffmpeg to pipe audio as float32 PCM, then load with numpy."""
    cmd = [
        "ffmpeg", "-y", "-i", path,
        "-ac", "1", "-ar", str(sr),
        "-f", "f32le", "-"
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        print("ffmpeg error:", result.stderr.decode()[-500:])
        sys.exit(1)
    return np.frombuffer(result.stdout, dtype=np.float32)


def find_offset(ref, query, sr=SR):
    """
    Find how many seconds into `ref` the `query` audio starts.
    Uses normalized cross-correlation on the envelope.
    Returns offset_seconds (positive = query starts later in ref).
    """
    # Use onset strength envelope for robustness
    ref_env   = librosa.onset.onset_strength(y=ref,   sr=sr)
    query_env = librosa.onset.onset_strength(y=query, sr=sr)

    # Pad shorter to length of longer
    n = len(ref_env) + len(query_env) - 1
    R = np.fft.rfft(ref_env,   n=n)
    Q = np.fft.rfft(query_env, n=n)
    corr = np.fft.irfft(R * np.conj(Q), n=n)

    # Find peak
    peak = int(np.argmax(corr))
    if peak >= len(ref_env):
        peak -= n

    hop = 512  # librosa default hop length
    offset_frames = peak
    offset_seconds = offset_frames * hop / sr
    return offset_seconds


def main():
    os.makedirs("output", exist_ok=True)

    print("Extracting camera audio from video…")
    cam_audio = extract_audio_array(VIDEO)

    print("Loading external WAV…")
    ext_audio = extract_audio_array(WAV)

    print(f"Camera audio duration:   {len(cam_audio)/SR:.2f}s")
    print(f"External audio duration: {len(ext_audio)/SR:.2f}s")

    print("Cross-correlating to find sync offset…")
    offset = find_offset(cam_audio, ext_audio)
    print(f"Detected offset: {offset:+.3f}s  (external audio starts this far into camera audio)")

    # Build ffmpeg command to mux synced audio
    # If offset > 0: external audio needs to be delayed by offset seconds
    # If offset < 0: we need to trim the start of the external audio by |offset|
    if offset >= 0:
        # Delay external audio
        audio_filter = f"[1:a]adelay={int(offset*1000)}|{int(offset*1000)}[a]"
        cmd = [
            "ffmpeg", "-y",
            "-i", VIDEO,
            "-i", WAV,
            "-filter_complex", audio_filter,
            "-map", "0:v",
            "-map", "-0:a",   # explicitly strip all camera audio streams
            "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "256k",
            "-shortest",
            OUT
        ]
    else:
        # Trim start of external audio
        trim_s = abs(offset)
        audio_filter = f"[1:a]atrim=start={trim_s:.4f},asetpts=PTS-STARTPTS[a]"
        cmd = [
            "ffmpeg", "-y",
            "-i", VIDEO,
            "-i", WAV,
            "-filter_complex", audio_filter,
            "-map", "0:v",
            "-map", "-0:a",   # explicitly strip all camera audio streams
            "-map", "[a]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "256k",
            "-shortest",
            OUT
        ]

    print(f"\nRunning ffmpeg…\n  {' '.join(cmd)}\n")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("ffmpeg error:\n", result.stderr[-1000:])
        sys.exit(1)

    print(f"\nDone! Output: {OUT}")
    # Quick verify
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", OUT],
        capture_output=True, text=True
    )
    print(f"Output duration: {float(probe.stdout.strip()):.2f}s")


if __name__ == "__main__":
    main()

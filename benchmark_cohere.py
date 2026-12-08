import json
import os
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")

import jiwer
import numpy as np
import psutil
import soundfile as sf
import torch
from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor


def get_rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)


def normalize_text(text: str) -> str:
    transform = jiwer.Compose([
        jiwer.ToLowerCase(),
        jiwer.RemovePunctuation(),
        jiwer.RemoveMultipleSpaces(),
        jiwer.Strip(),
    ])
    return transform(text)


def load_en_samples(snapshot_dir: Path):
    samples_path = snapshot_dir / "tests" / "samples.json"
    data = json.loads(samples_path.read_text(encoding="utf-8"))
    en_samples = [s for s in data["samples"] if s["language"] == "en"]
    loaded = []
    for s in en_samples:
        wav_path = snapshot_dir / "tests" / s["audio"]
        audio, sr = sf.read(str(wav_path), dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        loaded.append({
            "sample_id": s["sample_id"],
            "duration_s": s["duration_s"],
            "reference": s["reference"],
            "audio": audio,
            "sr": sr,
        })
    return loaded


def bench_faster_whisper(samples):
    print("\n=== Benchmarking faster-whisper (tiny.en, INT8, CPU) ===")
    rss_before = get_rss_mb()
    t0 = time.perf_counter()
    model = WhisperModel("tiny.en", device="cpu", compute_type="int8", local_files_only=True)
    load_s = time.perf_counter() - t0
    rss_after = get_rss_mb()

    # Warmup on 1s silence
    t_sil = time.perf_counter()
    segs, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="en", beam_size=1)
    list(segs)
    silence_ms = (time.perf_counter() - t_sil) * 1000

    results = []
    for s in samples:
        t_start = time.perf_counter()
        segs, _ = model.transcribe(s["audio"], language="en", beam_size=1)
        hyp = " ".join(seg.text.strip() for seg in segs if seg.text).strip()
        elapsed_s = time.perf_counter() - t_start
        rtf = elapsed_s / s["duration_s"]
        wer_norm = jiwer.wer(normalize_text(s["reference"]), normalize_text(hyp))
        cer_norm = jiwer.cer(normalize_text(s["reference"]), normalize_text(hyp))
        results.append({
            "sample_id": s["sample_id"],
            "duration_s": s["duration_s"],
            "latency_ms": round(elapsed_s * 1000, 1),
            "rtf": round(rtf, 4),
            "wer": round(wer_norm, 4),
            "cer": round(cer_norm, 4),
            "hypothesis": hyp,
        })

    # Short 3s slice benchmark (typical dictation)
    short_audio = samples[0]["audio"][: 16000 * 3]
    t_short = time.perf_counter()
    segs, _ = model.transcribe(short_audio, language="en", beam_size=1)
    list(segs)
    short_3s_ms = (time.perf_counter() - t_short) * 1000

    return {
        "engine": "faster-whisper (tiny.en INT8)",
        "load_s": round(load_s, 3),
        "rss_delta_mb": round(rss_after - rss_before, 1),
        "rss_total_mb": round(rss_after, 1),
        "silence_1s_ms": round(silence_ms, 1),
        "short_3s_ms": round(short_3s_ms, 1),
        "samples": results,
    }


def bench_cohere(snapshot_dir: Path, samples, dtype=torch.float32, dynamic_int8=False, transcript_mode="clean"):
    label = f"cohere-transcribe-2.0-nano ({'int8-dyn' if dynamic_int8 else str(dtype).replace('torch.', '')}, {transcript_mode})"
    print(f"\n=== Benchmarking {label} ===")
    rss_before = get_rss_mb()
    t0 = time.perf_counter()
    processor = AutoProcessor.from_pretrained(str(snapshot_dir), local_files_only=True)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        str(snapshot_dir),
        dtype=dtype,
        local_files_only=True,
    )
    model.eval()
    if dynamic_int8:
        model = torch.ao.quantization.quantize_dynamic(
            model, {torch.nn.Linear}, dtype=torch.qint8
        )
    load_s = time.perf_counter() - t0
    rss_after = get_rss_mb()

    def run_one(audio_arr, sr=16000):
        inputs = processor.apply_transcription_request(
            audio=audio_arr,
            language="en",
            transcript_mode=transcript_mode,
        )
        inputs = {
            k: v.to(dtype=dtype) if isinstance(v, torch.Tensor) and v.is_floating_point() else v
            for k, v in inputs.items()
        }
        with torch.inference_mode():
            generated_ids = model.generate(**inputs, max_new_tokens=256)
        return processor.batch_decode(generated_ids, skip_special_tokens=True)[0].strip()

    # Warmup on 1s silence
    t_sil = time.perf_counter()
    _ = run_one(np.zeros(16000, dtype=np.float32))
    silence_ms = (time.perf_counter() - t_sil) * 1000

    results = []
    for s in samples:
        t_start = time.perf_counter()
        hyp = run_one(s["audio"], s["sr"])
        elapsed_s = time.perf_counter() - t_start
        rtf = elapsed_s / s["duration_s"]
        wer_norm = jiwer.wer(normalize_text(s["reference"]), normalize_text(hyp))
        cer_norm = jiwer.cer(normalize_text(s["reference"]), normalize_text(hyp))
        results.append({
            "sample_id": s["sample_id"],
            "duration_s": s["duration_s"],
            "latency_ms": round(elapsed_s * 1000, 1),
            "rtf": round(rtf, 4),
            "wer": round(wer_norm, 4),
            "cer": round(cer_norm, 4),
            "hypothesis": hyp,
        })

    # Short 3s slice benchmark (typical dictation)
    short_audio = samples[0]["audio"][: 16000 * 3]
    t_short = time.perf_counter()
    _ = run_one(short_audio)
    short_3s_ms = (time.perf_counter() - t_short) * 1000

    return {
        "engine": label,
        "load_s": round(load_s, 3),
        "rss_delta_mb": round(rss_after - rss_before, 1),
        "rss_total_mb": round(rss_after, 1),
        "silence_1s_ms": round(silence_ms, 1),
        "short_3s_ms": round(short_3s_ms, 1),
        "samples": results,
    }


def main():
    snapshot_dir = Path(
        snapshot_download(
            "CohereLabs/cohere-transcribe-2.0-nano",
            local_files_only=True,
            allow_patterns=["*.json", "*.safetensors", "*.jinja", "alignment_tokenizer/*", "tests/samples.json", "tests/audio/en_us-*.wav"],
        )
    )
    samples = load_en_samples(snapshot_dir)
    print(f"Loaded {len(samples)} English test samples from {snapshot_dir}")
    for s in samples:
        print(f"  - {s['sample_id']}: {s['duration_s']}s | ref='{s['reference'][:70]}...'")

    fw_res = bench_faster_whisper(samples)
    cohere_fp32_clean = bench_cohere(snapshot_dir, samples, dtype=torch.float32, dynamic_int8=False, transcript_mode="clean")
    cohere_int8_clean = bench_cohere(snapshot_dir, samples, dtype=torch.float32, dynamic_int8=True, transcript_mode="clean")

    summary = {
        "cpu": os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "torch_threads": torch.get_num_threads(),
        "results": [fw_res, cohere_fp32_clean, cohere_int8_clean],
    }
    out_path = Path("benchmark_results.json")
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved benchmark_results.json")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

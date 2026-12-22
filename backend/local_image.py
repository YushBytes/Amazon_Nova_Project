"""Local text-to-image generation for replacement assets (ADR 0026).

Latent Consistency Model distilled from Dreamshaper v7 (LCM_Dreamshaper_v7,
MIT on its model card), as ONNX files run by onnxruntime on the CPU - the
runtime ADR 0019/0020 already pin. 4 denoising steps at 512x512.

The files are fetched once at a PINNED revision and every one is checked
against the SHA-256 the hub publishes for it (recorded below); a missing or
altered file is refused (fail closed), exactly like ADR 0019.

The pipeline is small enough to own: a CLIP byte-level BPE tokenizer, the
text encoder, the LCM scheduler (Luo et al. 2023, boundary-condition
scalings with sigma_data 0.5 and timestep scaling 10, guidance embedding
w = scale - 1), the UNet and the VAE decoder.

What it is: a generator of a REPLACEMENT image from the owner's words,
composited over the approved region as an overlay. What it is not: an
inpainting model - it does not see the frame and does not blend edges.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

REPO = "TheyCallMeHex/LCM-Dreamshaper-V7-ONNX"
REVISION = "4029a217f9cdc0437f395738d3ab686bb910ceea"
MODEL_ID = f"lcm-dreamshaper-v7-onnx@{REVISION[:7]}"
FILES = {
    "text_encoder/model.onnx": "fefe95eab6542e5fb7642b3f592489176836cc3fd49196b924a63760602c8c4a",
    "unet/model.onnx": "f3e9a08a3e5b943046bf90a513c492cf4c6e31e26229062af8eb4ad2ddf172b5",
    "unet/model.onnx_data": "ef99ccc336de0e79f247fcb3d1398b3f3d1a02796916b88a351d7a83f570a31a",
    "vae_decoder/model.onnx": "ec5298d7bfa592d492d36b42d17f794fcdb9175e2aac366956d40f3f38d13ca1",
}
# Small text files: the hub publishes git (not LFS) hashes, so these are the
# SHA-256 values measured once from the pinned revision.
TEXT_FILES = {
    "tokenizer/vocab.json": "e089ad92ba36837a0d31433e555c8f45fe601ab5c221d4f607ded32d9f7a4349",
    "tokenizer/merges.txt": "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a",
}
SIZE = 512
STEPS = 4
GUIDANCE = 8.0
MAX_INSTRUCTION = 300


class ImageModelUnavailable(RuntimeError):
    """The pinned model is missing, altered or failed to load."""


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_model_dir(directory: Path) -> None:
    for name, expected in {**FILES, **{k: v for k, v in TEXT_FILES.items() if v}}.items():
        path = directory / name
        if not path.is_file():
            raise ImageModelUnavailable(f"missing model file {name}")
        if _sha256(path) != expected:
            raise ImageModelUnavailable(f"checksum mismatch for {name}")
    for name in TEXT_FILES:
        if not (directory / name).is_file():
            raise ImageModelUnavailable(f"missing model file {name}")


def fetch_model(cache_dir: str | None = None) -> Path:
    from huggingface_hub import snapshot_download

    path = Path(snapshot_download(REPO, revision=REVISION, cache_dir=cache_dir,
                                  allow_patterns=[*FILES, *TEXT_FILES]))
    verify_model_dir(path)
    return path


def model_dir() -> Path:
    import config

    explicit = config.load_image_model_dir()
    if explicit:
        return Path(explicit)
    from huggingface_hub import snapshot_download

    try:
        return Path(snapshot_download(REPO, revision=REVISION, local_files_only=True,
                                      cache_dir=config.load_image_cache_dir(),
                                      allow_patterns=[*FILES, *TEXT_FILES]))
    except Exception as exc:
        raise ImageModelUnavailable("the image model has not been downloaded") from exc


# ---------------------------------------------------------------------------
# CLIP tokenizer (byte-level BPE, as in openai/CLIP simple_tokenizer)
# ---------------------------------------------------------------------------

@lru_cache
def _bytes_to_unicode() -> dict[int, str]:
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + \
        list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, map(chr, cs)))


_PATTERN = re.compile(
    r"""<\|startoftext\|>|<\|endoftext\|>|'s|'t|'re|'ve|'m|'ll|'d|[\w&&[^\d]]+|\d|[^\s\w]+""".replace(
        r"[\w&&[^\d]]+", r"[^\W\d_]+"), re.IGNORECASE)


class ClipTokenizer:
    BOS, EOS, LENGTH = 49406, 49407, 77

    def __init__(self, vocab_path: Path, merges_path: Path):
        self.encoder = json.loads(vocab_path.read_text(encoding="utf-8"))
        lines = merges_path.read_text(encoding="utf-8").split("\n")[1:]
        merges = [tuple(line.split()) for line in lines if len(line.split()) == 2]
        self.ranks = {pair: i for i, pair in enumerate(merges)}
        self.byte_encoder = _bytes_to_unicode()
        self.cache: dict[str, str] = {}

    def _bpe(self, token: str) -> str:
        if token in self.cache:
            return self.cache[token]
        word = list(token[:-1]) + [token[-1] + "</w>"]
        while len(word) > 1:
            pairs = {(word[i], word[i + 1]) for i in range(len(word) - 1)}
            best = min(pairs, key=lambda p: self.ranks.get(p, float("inf")))
            if best not in self.ranks:
                break
            first, second = best
            merged, i = [], 0
            while i < len(word):
                if i < len(word) - 1 and word[i] == first and word[i + 1] == second:
                    merged.append(first + second)
                    i += 2
                else:
                    merged.append(word[i])
                    i += 1
            word = merged
        out = " ".join(word)
        self.cache[token] = out
        return out

    def encode(self, text: str) -> np.ndarray:
        text = re.sub(r"\s+", " ", html.unescape(html.unescape(text))).strip().lower()
        ids = [self.BOS]
        for token in _PATTERN.findall(text):
            token = "".join(self.byte_encoder[b] for b in token.encode("utf-8"))
            ids.extend(self.encoder[t] for t in self._bpe(token).split(" ") if t in self.encoder)
        ids = ids[: self.LENGTH - 1] + [self.EOS]
        ids += [self.EOS] * (self.LENGTH - len(ids))
        return np.array([ids], dtype=np.int32)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_sessions: dict | None = None
_failure: str | None = None


def _load() -> dict:
    global _sessions, _failure
    with _lock:
        if _sessions is not None:
            return _sessions
        if _failure is not None:
            raise ImageModelUnavailable(_failure)
        try:
            import onnxruntime as ort

            directory = model_dir()
            verify_model_dir(directory)
            options = ort.SessionOptions()
            options.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
            if os.environ.get("IMAGE_ORT_LOW_MEMORY", "1") == "1":
                # ADR 0026 measurement: the default arena and pre-planned
                # memory patterns hold a second copy of large activations.
                options.enable_cpu_mem_arena = False
                options.enable_mem_pattern = False
            providers = ["CPUExecutionProvider"]
            _sessions = {
                "tokenizer": ClipTokenizer(directory / "tokenizer/vocab.json",
                                           directory / "tokenizer/merges.txt"),
                "text": ort.InferenceSession(str(directory / "text_encoder/model.onnx"), options,
                                             providers=providers),
                "unet": ort.InferenceSession(str(directory / "unet/model.onnx"), options,
                                             providers=providers),
                "vae": ort.InferenceSession(str(directory / "vae_decoder/model.onnx"), options,
                                            providers=providers),
            }
        except ImageModelUnavailable as exc:
            _failure = str(exc)
            raise
        except Exception as exc:
            _failure = f"the image model failed to load ({type(exc).__name__})"
            raise ImageModelUnavailable(_failure) from exc
        return _sessions


def reset() -> None:
    global _sessions, _failure
    with _lock:
        _sessions, _failure = None, None


def _alphas_cumprod() -> np.ndarray:
    betas = np.linspace(0.00085 ** 0.5, 0.012 ** 0.5, 1000, dtype=np.float64) ** 2
    return np.cumprod(1.0 - betas)


def lcm_timesteps(steps: int = STEPS, original: int = 50) -> list[int]:
    origin = np.arange(1, original + 1) * (1000 // original) - 1
    return [int(t) for t in origin[::-(original // steps)][:steps]]


def _guidance_embedding(w: float, dim: int = 256) -> np.ndarray:
    w = np.array([w * 1000.0])
    half = dim // 2
    freqs = np.exp(np.arange(half) * -(np.log(10000.0) / (half - 1)))
    emb = w[:, None] * freqs[None, :]
    return np.concatenate([np.sin(emb), np.cos(emb)], axis=1).astype(np.float32)


def _boundary(t: int) -> tuple[float, float]:
    sigma_data, scaled = 0.5, t * 10.0
    c_skip = sigma_data ** 2 / (scaled ** 2 + sigma_data ** 2)
    c_out = scaled / (scaled ** 2 + sigma_data ** 2) ** 0.5
    return c_skip, c_out


def _input(session, *names):
    have = {i.name for i in session.get_inputs()}
    for name in names:
        if name in have:
            return name
    raise ImageModelUnavailable(f"unexpected model inputs {sorted(have)}")


def generate(instruction: str, *, seed: int, cancel=None) -> tuple[bytes, dict]:
    """PNG bytes for `instruction`, plus provenance. `cancel()` -> True aborts."""
    sessions = _load()
    started = time.monotonic()
    prompt = re.sub(r"\s+", " ", instruction).strip()[:MAX_INSTRUCTION]
    ids = sessions["tokenizer"].encode(prompt)
    text = sessions["text"]
    hidden = text.run(None, {_input(text, "input_ids"): ids})[0].astype(np.float32)

    unet = sessions["unet"]
    names = {i.name: i for i in unet.get_inputs()}
    t_name = _input(unet, "timestep")
    t_dtype = np.int64 if "int64" in names[t_name].type else (
        np.float32 if "float" in names[t_name].type else np.int32)
    rng = np.random.default_rng(seed)
    latents = rng.standard_normal((1, 4, SIZE // 8, SIZE // 8)).astype(np.float32)
    acp = _alphas_cumprod()
    timesteps = lcm_timesteps()
    cond = _guidance_embedding(GUIDANCE - 1)
    denoised = latents
    for i, t in enumerate(timesteps):
        if cancel is not None and cancel():
            raise InterruptedError("generation cancelled")
        feed = {_input(unet, "sample"): latents,
                t_name: np.array([t], dtype=t_dtype),
                _input(unet, "encoder_hidden_states"): hidden}
        if "timestep_cond" in names:
            feed["timestep_cond"] = cond
        eps = unet.run(None, feed)[0].astype(np.float64)
        a_t = acp[t]
        pred_x0 = (latents - np.sqrt(1 - a_t) * eps) / np.sqrt(a_t)
        c_skip, c_out = _boundary(t)
        denoised = c_out * pred_x0 + c_skip * latents
        if i + 1 < len(timesteps):
            a_prev = acp[timesteps[i + 1]]
            noise = rng.standard_normal(latents.shape)
            latents = (np.sqrt(a_prev) * denoised + np.sqrt(1 - a_prev) * noise).astype(np.float32)
    vae = sessions["vae"]
    image = vae.run(None, {_input(vae, "latent_sample"): (denoised / 0.18215).astype(np.float32)})[0]
    pixels = np.clip((image[0].transpose(1, 2, 0) + 1) * 127.5, 0, 255).astype(np.uint8)

    import cv2

    ok, png = cv2.imencode(".png", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))
    if not ok:  # pragma: no cover
        raise RuntimeError("PNG encode failed")
    seconds = round(time.monotonic() - started, 1)
    logger.info("Generated a %dx%d image in %.1fs (%d steps)", SIZE, SIZE, seconds, len(timesteps))
    return png.tobytes(), {"model_id": MODEL_ID, "seed": seed, "steps": len(timesteps),
                           "guidance": GUIDANCE, "size": SIZE, "seconds": seconds}


__all__ = ("ClipTokenizer", "ImageModelUnavailable", "MODEL_ID", "fetch_model", "generate",
           "lcm_timesteps", "model_dir", "reset", "verify_model_dir")


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Local replacement-image model (ADR 0026).")
    parser.add_argument("--fetch", action="store_true", help="download and verify the pinned model")
    parser.add_argument("--prompt", help="generate one image to --out")
    parser.add_argument("--out", default="generated.png")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.fetch:
        print("verified:", fetch_model())
    if args.prompt:
        data, info = generate(args.prompt, seed=args.seed)
        Path(args.out).write_bytes(data)
        print(json.dumps(info))
    sys.exit(0)

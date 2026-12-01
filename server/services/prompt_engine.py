"""LatentCraft Live Prompt Engine powered by Qwen2.5-0.5B-Instruct."""

import re
import threading
from typing import Any, Dict, Generator, Optional

SYSTEM_PROMPT = """You are an English architectural photography prompt writer for Stable Diffusion. Always respond strictly in natural English only (never output Chinese or any non-English text).
Given a user's scene description, rewrite and elevate it into two lines:
POSITIVE: A vivid, photorealistic comma-separated architectural image prompt with exact materials (oak, walnut, travertine, linen, boucle, brushed brass), room furniture, warm/natural lighting, and editorial camera framing. Never repeat the input verbatim. Never include measurements or numbers. Never include "no ..." negation words or markdown stars.
NEGATIVE: Comma-separated defects to avoid (blurry, cartoon, CGI sheen, warped furniture, crooked walls, floating objects, overexposed glare). Move any "no ..." constraint from the input into NEGATIVE.

EXAMPLE 1:
Input: luxury bedroom with skyline view
POSITIVE: Architectural Digest luxury penthouse master bedroom, tufted boucle king bed, fluted smoked walnut headboard wall, chevron white oak flooring, floor-to-ceiling black steel windows framing twilight city skyline, warm cove lighting, full-frame interior photography, crisp natural shadows
NEGATIVE: cartoon, painting, illustration, crooked perspective, warped bed frame, plastic texture, blown out highlights, oversaturated, blurry, low resolution

EXAMPLE 2:
Input: minimalist scandinavian bedroom, oak ceiling, linen drapes, clear photo, front view, no figure deformities, warm colors, table lamps, bookshelf, indoor plants
POSITIVE: Symmetrical front-view editorial photograph of a serene Nordic bedroom suite, white oak platform bed dressed in rumpled cream Belgian linen, matching ceramic bedside table lamps glowing softly, slatted warm oak timber ceiling with recessed cove lighting, built-in birch bookshelf, potted indoor olive tree and monstera, sheer linen drapes diffusing morning daylight, rich natural wood textures
NEGATIVE: figure deformities, anatomical artifacts, warped bed, crooked walls, floating shelves, synthetic wood, CGI sheen, clutter, harsh flash, blurry, low quality

EXAMPLE 3:
Input: cozy dark cabin bedroom with forest window
POSITIVE: Atmospheric modern timber cabin bedroom overlooking misty pine woods at dusk, oiled dark walnut bed frame with charcoal wool blanket, patinated brass bedside sconces casting warm amber glow, cedar beam ceiling, frameless corner glass window, tactile wood grain, medium-format interior photography
NEGATIVE: flat lighting, plastic wood, tilted horizon, duplicate pillows, muddy shadows, oversaturated, cartoon, artifacts, blurry"""


class PromptEngine:
    """Thread-safe lazy singleton wrapper around Qwen2.5-0.5B-Instruct."""

    def __init__(self, model_name: str = "Qwen/Qwen2.5-0.5B-Instruct"):
        self.model_name = model_name
        self.tokenizer: Any = None
        self.model: Any = None
        self.device: Optional[str] = None
        self._lock = threading.Lock()

    def _ensure_loaded(self) -> None:
        with self._lock:
            if self.model is not None and self.tokenizer is not None:
                return
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise RuntimeError(
                    "Prompt Engine requires 'torch' and 'transformers' packages in the active Python environment."
                ) from exc

            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"[PromptEngine] Loading {self.model_name} on {self.device}...")
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            dtype = torch.float16 if self.device == "cuda" else torch.float32
            self.model = AutoModelForCausalLM.from_pretrained(
                self.model_name,
                torch_dtype=dtype,
                device_map="auto" if self.device == "cuda" else None,
            )
            if self.device == "cpu":
                self.model.to("cpu")
            self.model.eval()
            print("[PromptEngine] Loaded successfully.")

    def _build_base_prompt(self, user_prompt: str) -> str:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Input: {user_prompt.strip()}",
            },
        ]
        return self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )

    def _run_stage_stream(
        self, prompt_text: str, max_new_tokens: int, temperature: float
    ) -> Generator[str, None, None]:
        from transformers import TextIteratorStreamer

        inputs = self.tokenizer(prompt_text, return_tensors="pt").to(self.device)
        streamer = TextIteratorStreamer(
            self.tokenizer, skip_prompt=True, skip_special_tokens=True
        )
        generation_kwargs = dict(
            **inputs,
            streamer=streamer,
            max_new_tokens=max_new_tokens,
            temperature=temperature,
            top_p=0.9,
            repetition_penalty=1.16,
            no_repeat_ngram_size=3,
            do_sample=True,
            pad_token_id=self.tokenizer.eos_token_id,
        )

        thread = threading.Thread(target=self.model.generate, kwargs=generation_kwargs)
        thread.start()
        try:
            for chunk in streamer:
                if chunk:
                    yield chunk
        finally:
            thread.join()

    def enhance_stream(self, user_prompt: str) -> Generator[str, None, None]:
        """Two-stage prefix-forced streaming guaranteeing strict POSITIVE and NEGATIVE blocks."""
        self._ensure_loaded()
        base = self._build_base_prompt(user_prompt)

        # Stage 1: Stream POSITIVE prompt anchored as a real photographic scene
        pos_seed = "Photorealistic Architectural Digest interior photograph of a "
        yield "POSITIVE: " + pos_seed
        pos_buffer = pos_seed
        stop_re = re.compile(r"\n|\bNEG[A-Z]*\s*:", re.IGNORECASE)
        hit_stop = False
        for chunk in self._run_stage_stream(base + "POSITIVE: " + pos_seed, max_new_tokens=62, temperature=0.45):
            # Strip any accidental non-ASCII characters from bilingual token probabilities
            chunk = re.sub(r"[^\x00-\x7F]+", "", chunk)
            if not chunk:
                continue
            candidate = pos_buffer + chunk
            match = stop_re.search(candidate)
            if match:
                tail = candidate[len(pos_buffer) : match.start()]
                if tail:
                    yield tail
                pos_buffer = candidate[: match.start()]
                hit_stop = True
                break
            pos_buffer = candidate
            yield chunk

        clean_pos = re.sub(r"\*+", "", pos_buffer).strip(" ,.\n")
        if not hit_stop and "," in clean_pos and not clean_pos.endswith("."):
            clean_pos = clean_pos.rsplit(",", 1)[0].strip()

        # Stage 2: Force "\nNEGATIVE: blurry, cartoon, warped perspective, " prefix and stream negative tags
        neg_seed = "blurry, cartoon, warped perspective, "
        yield "\nNEGATIVE: " + neg_seed
        neg_prefix = f"{base}POSITIVE: {clean_pos}\nNEGATIVE: {neg_seed}"
        neg_buffer = neg_seed
        for chunk in self._run_stage_stream(neg_prefix, max_new_tokens=36, temperature=0.35):
            chunk = re.sub(r"[^\x00-\x7F]+", "", chunk)
            if not chunk:
                continue
            candidate = neg_buffer + chunk
            if "\n" in candidate:
                tail = candidate[len(neg_buffer) : candidate.index("\n")]
                if tail:
                    yield tail
                break
            neg_buffer = candidate
            yield chunk

    def enhance_sync(self, user_prompt: str) -> Dict[str, str]:
        """Generate enhanced positive and negative prompts synchronously."""
        full_text = "".join(list(self.enhance_stream(user_prompt)))
        return self.parse_output(full_text)

    @staticmethod
    def parse_output(raw_text: str) -> Dict[str, str]:
        """Parse POSITIVE and NEGATIVE blocks anywhere in model output (tolerating minor header typos)."""
        cleaned = re.sub(r"\*+", "", raw_text)
        cleaned = re.sub(r"^\s*#+\s*", "", cleaned, flags=re.MULTILINE)

        neg_split = re.split(
            r"(?:(?:contextual\s+)?neg[a-z]*ives?(?:\s+(?:prompt|tags))?)\s*:\s*",
            cleaned,
            maxsplit=1,
            flags=re.IGNORECASE,
        )
        pos_part = neg_split[0]
        neg_part = neg_split[1] if len(neg_split) > 1 else ""

        pos_part = re.sub(
            r"^\s*(?:positives?(?:\s+prompt)?|enhanced\s+prompt|prompt)\s*:\s*",
            "",
            pos_part.strip(),
            flags=re.IGNORECASE,
        )

        clean_pos = " ".join(pos_part.split()).strip().strip('"').strip("'").rstrip(",")
        clean_neg = " ".join(neg_part.split()).strip().strip('"').strip("'").rstrip(",")
        # Trim any incomplete final comma fragment if generation hit token limit mid-phrase
        if "," in clean_pos and not clean_pos.endswith(".") and len(clean_pos) > 180:
            clean_pos = clean_pos.rsplit(",", 1)[0].strip()
        if "," in clean_neg and not clean_neg.endswith(".") and len(clean_neg) > 100:
            clean_neg = clean_neg.rsplit(",", 1)[0].strip()

        return {
            "prompt": clean_pos or raw_text.strip(),
            "negative_prompt": clean_neg or "ugly, blurry, distorted, low quality",
        }


_ENGINE: Optional[PromptEngine] = None


def get_prompt_engine() -> PromptEngine:
    """Return the process-wide lazy PromptEngine singleton."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = PromptEngine()
    return _ENGINE

# LatentCraft (Spatia) — AI Spatial Diffusion & Empirical Benchmarking Studio

**Live Frontend (Vercel):** `https://spatia-plum.vercel.app`  
**Repository:** `https://github.com/deveshsingh0704/Spatia`

LatentCraft is a full-stack generative architectural visualization studio and empirical diffusion benchmarking platform built with **Next.js 16**, **Framer Motion**, **FastAPI**, **PostgreSQL (Neon)**, **AWS S3**, **PyTorch / Diffusers**, and **Qwen2.5-0.5B-Instruct**.

---

## 1. Where Models Are Deployed & How FastAPI Connects to Them

LatentCraft runs **two active AI models** in production (`Stable Diffusion v1.5 + Bedroom LoRA` and `Qwen/Qwen2.5-0.5B-Instruct`) and supports **two runtime connection modes** controlled by `GPU_WORKER_URL` in `server/.env`:

```text
Next.js 16 (Vercel / localhost:3000)
   │  REST + JWT Bearer + SSE Streams (apiUrl / fetchWithAuth)
   ▼
FastAPI Backend (server/main.py — Port 8001)
   ├──► [Prompt Engine: Qwen/Qwen2.5-0.5B-Instruct] (server/services/prompt_engine.py)
   │       • Lazy singleton loaded on 1st /api/prompt/enhance* request (0 MB at boot)
   │       • Two-stage prefix-forced generation on local/VM CUDA (FP16 ~1 GB VRAM) or CPU
   │       • Background thread (TextIteratorStreamer) -> asyncio.Queue -> SSE tokens
   │
   └──► [Diffusion Engine: SD v1.5 + LSUN Bedroom LoRA]
           ├── Mode A: GPU_WORKER_URL is SET (Render CPU API -> Modal Serverless GPU)
           │      • Base SD 1.5 cached in Modal image (workers/modal_gpu.py)
           │      • LoRA downloaded from AWS S3 (models/bedroom_lora.safetensors)
           │      • FastAPI sends HTTPS POST + Bearer GPU_WORKER_SECRET -> Modal
           │      • Modal renders PNG -> embeds PngInfo -> uploads to AWS S3 -> returns key/URL
           │
           └── Mode B: GPU_WORKER_URL is EMPTY (Local RTX 4050 / Vultr Cloud GPU VM)
                  • FastAPI calls get_generator().generate(...) via asyncio.to_thread(...)
                  • ModelManager loads SD 1.5 + final_bedroom_lora.safetensors on local CUDA
                  • on_step_callback updates ACTIVE_GENERATION_JOBS -> SSE /api/generate/stream/{id}
                  • storage.py embeds PngInfo & uploads PNG to AWS S3 (or local outputs/)
```

### Summary Table: Model Placement & Connection

| Model | Storage / Hosting | Loaded By | How FastAPI Connects |
| :--- | :--- | :--- | :--- |
| **`runwayml/stable-diffusion-v1-5`** | Local HF cache / Modal image (`_download_base_model`) | `ModelManager` (local/VM) or `DiffusionWorker` (Modal) | **If `GPU_WORKER_URL` set:** HTTPS POST with `GPU_WORKER_SECRET` to Modal.<br>**If empty:** In-process `asyncio.to_thread(generator.generate)` + SSE step callbacks. |
| **Bedroom LoRA (`final_bedroom_lora.safetensors`, ~12.8 MB)** | `server/outputs/sd15_bedroom_lora/` & AWS S3 `models/bedroom_lora.safetensors` (`scripts/sync_lora_to_s3.py`) | `ModelManager` / `DiffusionWorker.load_pipelines` (`peft` adapter weight `0.8`) | Toggled dynamically per request based on `model_name` without reloading base SD 1.5 weights. |
| **`Qwen/Qwen2.5-0.5B-Instruct`** (~500M params, ~1 GB FP16) | Hugging Face cache on the FastAPI GPU host (local `.venv_gpu` or Vultr GPU VM) | `PromptEngine._ensure_loaded()` lazy singleton (`server/services/prompt_engine.py`) | In-process worker thread + `TextIteratorStreamer` $\rightarrow$ `asyncio.Queue` $\rightarrow$ SSE `/api/prompt/enhance/stream` (deferred imports return `503` on CPU-only `Dockerfile.api`). |

---

## 2. Core Features Implemented

1. **Graphite Landing Page (`/`):** Apple HIG-inspired landing page (`LandingPageClient.tsx`) with top `framer-motion` scroll progress bar (`% left`), Liquid Glass floating navbar, interactive Hero preview tabs (`Studio Chat`, `Prompt Engine`, `Sampler Matrix`, `Benchmark Lab`), real render showcase, live Theme/Font sandbox, 4-step workflow guide, and GitHub footer.
2. **Conversational Studio (`/studio`):** Multi-turn spatial diffusion chat with `SD v1.5 (Fine-Tuned)` & `Base SD v1.5`, `DDIM` / `DDPM` samplers, steps, CFG scale, dice RNG seed, resolution presets, interactive negative tag chips, live SSE progress streaming, and embedded PNG `PngInfo` metadata.
3. **Live AI Prompt Engine (`Qwen2.5-0.5B-Instruct`):** One-click **Enhance** button in the Studio composer streams structured `POSITIVE` architectural prompts and contextual `NEGATIVE` tags via SSE (`usePromptEngine.ts`), with `AbortController` cancellation and **Apply Both** / **Apply Prompt Only**.
4. **Persistent Chat Projects & Public Sharing (`/chats`, `/share/[token]`):** UUID-backed `chat_sessions` storing full parameter snapshots and preview thumbnails, search/filter (`All / Saved / Shared`), rename, bookmark, delete, and public read-only `/share/[token]` links.
5. **Interactive Sampler Matrix Sweep (`/studio`):** Compare `DDIM` vs `DDPM` across `10, 20, 30, 50, 75, 100`, or custom steps up to `1000`, with custom **Sweep Prompt**, **Guidance Scale**, **RNG Seed**, live Recharts latency/FID curves, an **All Generated Images** full-size viewer modal, and deep-linkable `/studio?bench=<batch_id>` URLs.
6. **Empirical Benchmark Lab (`/benchmark`):** 100% real PostgreSQL-backed telemetry (`benchmark_runs`), live GPU/VRAM & host RAM readout, grouped **Benchmark Runs Archive** indexed by unique `batch_id`, color-coded `DDIM` (blue) vs `DDPM` (amber) rows, **View Image** modal, **View Run** (`/studio?bench=...`), and CSV export (per-config, per-run, or entire archive).
7. **Architectural Gallery & Collections (`/gallery`):** Searchable, filterable, paginated gallery with custom Libraries/Collections, favorites, rename, delete, metadata inspect modal, and **Load in Studio** (`?gen=<id>`).
8. **Live Appearance Personalization (`LeftSidebar` & `lib/appearance.ts`):** `7` color palettes (**Apple Graphite**, Teal & Tangerine, Prussian & Mustard, Periwinkle & Lime, Crimson Pink & Gold, Sky & Sage, Coral & Mint), Dark/Light mode, `4` font pairings (`Plus Jakarta Sans + Inter`, `Playfair Display + Source Sans 3`, `Syne + Manrope`, `Poppins`), and `3` Dynamic Type scales (`16px`, `18px`, `19.5px`).
9. **Per-User Data Isolation & Security:** JWT access tokens + HttpOnly refresh cookies (`fetchWithAuth`), strict `user_id == current_user.id` filtering across `chats.py`, `gallery.py`, `benchmark_routes.py`, and `main.py`, user-scoped `localStorage`, and public `/share/[token]` isolation.
10. **Interactive REST API Docs (`/api`) & Deck:** Complete endpoint documentation (`DeveloperApiSection.tsx`) and project deck ([`LatentCraft_Presentation.pptx`](file:///d:/LatentCraft/LatentCraft_Presentation.pptx)).

---

## 3. Additional Documentation Index

| Document | Coverage |
| :--- | :--- |
| [`finetune.md`](file:///d:/LatentCraft/finetune.md) | RTX 4050 6GB audit, LSUN 2k curation, Real-ESRGAN x2, Salesforce BLIP, LoRA training logs |
| [`ML_PIPELINE_EXPLANATION.md`](file:///d:/LatentCraft/ML_PIPELINE_EXPLANATION.md) | Plain-English diffusion walkthrough, DDIM vs DDPM math, real RTX 4050 latency & FID table |
| [`PROMPT_ENGINE.md`](file:///d:/LatentCraft/PROMPT_ENGINE.md) | `Qwen2.5-0.5B-Instruct` lazy singleton, two-stage prefix forcing, SSE hook & API schemas |
| [`benchmark.md`](file:///d:/LatentCraft/benchmark.md) | Empirical KPI formulas, FID definition, PostgreSQL `benchmark_runs` schema |
| [`gallery.md`](file:///d:/LatentCraft/gallery.md) | Design Gallery, custom Libraries/Collections, and S3 media schema |
| [`DEPLOYMENT_STRATEGY.md`](file:///d:/LatentCraft/DEPLOYMENT_STRATEGY.md) | Production deployment options (Vercel + Neon + AWS S3 + Vultr GPU / Render + Modal) |
| [`DEMO_VIDEO_SCRIPT.md`](file:///d:/LatentCraft/DEMO_VIDEO_SCRIPT.md) | Timed project demo video storyboard, narration script, and recording checklist |

---

## 4. Quick Local Run

```powershell
# Backend (GPU Environment)
cd d:\LatentCraft\server
.\.venv_gpu\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8001 --reload

# Frontend (Next.js)
cd d:\LatentCraft\client
npm install
npm run dev
```


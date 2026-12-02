# SignalLens — Multimodal AI System for Digital Content Authenticity (DSA Project)

SignalLens is a modular, full-stack multimodal authenticity verification platform built explicitly around four classical **Data Structures & Algorithms (DSA)** components, backed by **FastAPI**, **SQLite**, **Pillow**, **OpenCV (`opencv-python-headless`)**, **NumPy**, and an accessible zero-build web UI.

It runs completely offline on low-RAM servers (including AWS EC2 `t2.micro` / `t3.small`) using deterministic forensic & TF-IDF/NumPy fallbacks, while optionally supporting `sentence-transformers` + `faiss-cpu` when enabled.

---

## Architecture & Explicit DSA Core

| DSA Structure | Module | Role in Pipeline | Time Complexity |
| :--- | :--- | :--- | :--- |
| **Hash Map / Cache** (Separate Chaining + LRU) | `app/dsa/hash_cache.py` | SHA-256 content + normalized-claim deduplication | $O(1)$ avg lookup / insert |
| **Queue** (`collections.deque`) | `app/dsa/pipeline_queue.py` | FIFO staged execution: `metadata -> vision -> text` | $O(1)$ enqueue / dequeue |
| **Graph / Adjacency List** + BFS | `app/dsa/signal_graph.py` | Cross-modality `supports` / `conflicts_with` detection & uncertainty scoring | $O(V + E)$ traversal |
| **Max-Heap / Priority Queue** (`heapq`) | `app/dsa/priority_heap.py` | Ranks top-$K$ contributing forensic signals using negated keys | $O(N + K \log N)$ |

### Database (`data/signallens.db`)
- `submissions`: analyzed content records, SHA-256 digests, verdicts (`Authentic`, `Manipulated`, `Synthetic`, `Unverifiable`), calibrated `confidence`, `uncertainty`, stage traces, and graph summaries.
- `signals`: ranked multimodal forensic signals linked to `submissions`.
- `reference_claims`: seeded curated claims (`verified_true`, `debunked_false`, `manipulated_context`, `synthetic_media`).

---

## Quick Start (Local Development)

### Linux / macOS
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -v
.venv/bin/python evaluate.py
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe -m pytest -v
.venv\Scripts\python.exe evaluate.py
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser (or OpenAPI docs at **http://127.0.0.1:8000/docs**).

---

## Optional Heavy ML Mode (`sentence-transformers` + `faiss-cpu`)

By default, SignalLens uses its deterministic NumPy TF-IDF + Jaccard semantic retriever (`SIGNALLENS_ENABLE_ML=false`). On machines with >= 2 GB RAM, you can opt in to neural embeddings:
```bash
.venv/bin/pip install -r requirements-ml.txt
SIGNALLENS_ENABLE_ML=true .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```
If either package or model weights are unavailable offline, `SemanticClaimIndex` automatically falls back to `numpy-tfidf` without crashing.

---

## Evaluation Benchmark (`evaluate.py`)

Runs the pipeline on 24 labelled multimodal samples (`6 Authentic`, `6 Manipulated`, `6 Synthetic`, `6 Unverifiable`) and outputs Accuracy, Precision, Recall, F1, and the 4x4 Confusion Matrix:
```bash
python evaluate.py
python evaluate.py --json
python evaluate.py --save-samples --min-accuracy 0.85
```

---

## AWS EC2 Linux Deployment

1. Copy the repository to `/home/ubuntu/SignalLens` on your EC2 Ubuntu/Amazon Linux instance.
2. Open inbound TCP port `8000` (or reverse-proxy port `80`/`443` via Nginx) in your EC2 Security Group.
3. Run the bootstrap script:
   ```bash
   chmod +x scripts/ec2_setup.sh scripts/run_local.sh
   ./scripts/ec2_setup.sh
   ```
4. For persistent background operation via `systemd`:
   ```bash
   sudo cp scripts/signallens.service /etc/systemd/system/signallens.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now signallens
   sudo systemctl status signallens
   ```

---

## API Endpoints

- `GET /` — Web UI (with OpenCV metrics, ELA/Edge/FFT/Anomaly visual overlay inspector, DSA Graph Visualizer modal, PDF export, and SQLite history reload)
- `GET /health` — Service health, OpenCV availability/version, text backend, DB counts, HashCache telemetry
- `POST /analyze` — Multipart form (`file`, `claim_text`, `bypass_cache`) returning verdict, confidence, uncertainty, top signals, OpenCV forensics & overlays, queue trace, and graph summary + adjacency list
- `GET /history` — Recent submissions (`?limit=25&verdict=...&q=...`)
- `GET /history/{submission_uid}` — Detailed record for a single submission including stored forensic overlays
- `GET /submissions/{submission_uid}/pdf` — Download official Forensic Verification Certificate PDF for a stored submission
- `POST /reports/pdf` — Generate a Forensic Verification Certificate PDF from a JSON report payload
- `GET /claims` — Seeded SQLite `reference_claims`
- `GET /stats` — Database, OpenCV, and `SHA256HashCache` statistics
- `GET /samples` — Quick demo samples for UI testing

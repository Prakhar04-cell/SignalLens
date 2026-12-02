if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe evaluate.py
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

<div align="center">
  <h1>Flex AI</h1>
  <p><strong>Your local-first Windows PC co-pilot</strong></p>
  <p>Hindi, Hinglish, and English voice assistance with a holographic 3D avatar.</p>
  <img src="demo.gif" alt="Flex AI Live Demo" width="100%" />
</div>

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Windows](https://img.shields.io/badge/Platform-Windows-0078D4.svg?logo=windows&logoColor=white)](https://www.microsoft.com/windows)

</div>

Flex AI is an open-source personal voice assistant created by **Harender Sharma**. It combines Groq-powered conversation with local PC tools, live search, speech, and a Three.js avatar. The backend runs locally; Groq and other configured services receive only the requests needed for their features.

## Features

- **Live Google News RSS + `ddgs` search** for current headlines and web results.
- **Interactive 3D avatar** rendered with Three.js and the included model.
- **System Health Monitor** for CPU, memory, storage, battery, and top memory-using processes.
- **Permission-Based Junk Cleaner** that scans first and deletes only after explicit confirmation.
- **Security & Network Scanner** for TCP connections, listening ports, Defender, and Firewall status.
- **Screen Vision** using an optional Groq vision model.
- **File & Code Helper** for scoped, read-only local file search and concise code summaries.
- Hindi, Hinglish, and English conversations with `edge-tts` speech output.

## Quick Start (Windows)

1. **Set up the environment:** double-click `setup.bat`. It creates the root `.venv`, installs `backend/requirements.txt`, and creates `backend/.env` from the example only if `.env` does not already exist.
2. **Add your API key:** open `backend/.env` and set `GROQ_API_KEY` to your own Groq key. The optional `GROQ_VISION_MODEL` enables screen vision when the configured model supports image input.
3. **Run Flex AI:** double-click `run.bat`. It starts the backend in a minimized window, starts the frontend in a second window, and opens [http://localhost:5500](http://localhost:5500).

Keep both terminal windows open while using the app. To stop Flex AI, close those windows.

### Manual setup

From this directory, create the environment and install dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Edit `backend\.env`, then start the services in separate terminals:

```powershell
# Terminal 1
.\.venv\Scripts\Activate.ps1
Set-Location backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2, from the project root
.\.venv\Scripts\Activate.ps1
Set-Location frontend
python -m http.server 5500 --bind 127.0.0.1
```

Visit [http://localhost:5500](http://localhost:5500).

## Configuration

`backend/.env.example` is a safe template. Copy it to `backend/.env` and provide your own credentials:

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Required for Groq chat and file summaries. Never commit a real key. |
| `GROQ_MODEL` | Groq chat model; the example uses `openai/gpt-oss-120b`. |
| `GROQ_VISION_MODEL` | Optional image-capable Groq model for screen vision. |
| `TTS_VOICE` | Edge TTS voice; the example uses `hi-IN-MadhurNeural`. |
| `LLM_PROVIDER` | Provider selection; defaults to `groq`. |

The backend also supports Gemini and local Ollama configuration; see `backend/main.py` for the corresponding environment variable names. Model availability and vision support depend on your provider account.

## Project structure

```text
ai_assistant/
├── backend/
│   ├── main.py                 # FastAPI routes and assistant orchestration
│   ├── commands.py             # Allow-listed local commands
│   ├── file_helper.py          # Scoped, read-only file tools
│   ├── memory.py               # SQLite conversation history
│   ├── search_tool.py          # Google News RSS and ddgs search
│   ├── security_tools.py       # Local security and network checks
│   ├── system_tools.py         # Health monitor and confirmed cleanup
│   ├── tts.py                  # Speech text sanitization
│   ├── vision_tools.py         # Optional Groq screen vision
│   ├── tests/
│   ├── .env.example            # Safe configuration template
│   └── requirements.txt
├── frontend/
│   ├── app.js                  # Three.js scene and chat interface
│   ├── index.html
│   ├── model.glb               # Included 3D avatar model
│   └── styles.css
├── .gitignore
├── LICENSE
├── README.md
├── run.bat
└── setup.bat
```

Local secrets, virtual environments, generated audio, SQLite databases, Python caches, and temporary screenshots are excluded by `.gitignore`.

## Safety and privacy

- Junk-file scans are read-only. Flex AI asks before deleting eligible temporary files; a scan alone never deletes anything.
- File search and summaries are restricted to the workspace, Desktop, and Documents. File contents are read-only and capped before summarization.
- Screen images are sent to the configured vision provider only when you ask for screen analysis, then the temporary image is removed.
- The backend binds to localhost by default. Keep `backend/.env` private and do not share logs containing secrets.

## Contributing

Issues and pull requests are welcome! Please describe the change, include focused tests when appropriate, and keep credentials and local data out of commits.

Contributions are especially welcome for **lip-sync and viseme support**, more expressive avatar **animations**, accessibility, and Windows workflow improvements. For larger changes, open an issue first so we can coordinate the approach.

## License

Flex AI is released under the [MIT License](LICENSE).

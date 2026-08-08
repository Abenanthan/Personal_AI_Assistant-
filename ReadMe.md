# Personal AI Assistant - Phase A

A text-based desktop Personal AI Assistant powered by a modern UI (`customtkinter`) and a local Ollama LLM backend (`Brain`).

## Features
- **Sleek Desktop UI**: Built with a sleek dark theme and responsive chat bubbles.
- **Local AI Backend**: Integrates securely with local instances of Ollama (`llama3.1`, `qwen2`).
- **Real-time Streaming**: Model responses stream token-by-token directly into the UI.
- **System Commands**: Built-in task manager for simple utilities (e.g., `/time`, `/sysinfo`).

## Setup Instructions

1. **Prerequisites**: Ensure you have [Ollama](https://ollama.com/) installed and running locally. Pull your desired models:
   ```bash
   ollama pull llama3.1
   ollama pull qwen2:0.5b
   ```

2. **Virtual Environment**: Create and activate a python virtual environment:
   ```bash
   python -m venv venv
   # On Windows
   .\venv\Scripts\activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install -r Requirements.txt
   ```

4. **Start the Assistant**:
   ```bash
   python Main.py
   ```

## Troubleshooting
- **🔴 Offline Status**: Make sure Ollama is running. You can start it manually with `ollama serve` in a separate terminal.
- **Missing Models**: If a selected model doesn't work, ensure you've pulled it with `ollama pull <model_name>`.

---
*Developed for Phase A - Text Only (No Voice)*

# Aria — AI-Powered Desktop Virtual Assistant

An intelligent Windows desktop assistant that processes natural language commands (including multi-task command chaining and saved productivity routines) to streamline daily workflows.

## Features

- **Real-Time Information**:
  - **Weather**: Live weather & high/low forecasts via Open-Meteo (no API key required).
  - **Wikipedia Summaries**: Instant encyclopedic summaries with automatic search fallback.
  - **News Headlines**: Live RSS headlines with topic filtering (`tech`, `world`, `science`, `business`, `sports`, `health`, or custom search topics).
- **Desktop Productivity & System Control**:
  - **Reminders & Alarms**: Natural language time parsing (`in 15 minutes`, `at 7:30 PM`, `tomorrow at 9am`, `half an hour`), persistent JSON storage, background scheduler, Windows balloon notifications, and audible chimes.
  - **System Volume**: Native Windows Core Audio control (`set volume to 45%`, `turn volume up 15`, `mute`, `unmute`, plus live GUI slider).
  - **File Lookups**: Recursive search across Desktop, Documents, Downloads, and workspace folders (`find resume pdf`, `search for *.py in Documents`), plus `open file 1` / `reveal file 1 in explorer`.
- **Intelligent Multi-Task Automation & Conversational AI**:
  - **Command Chaining**: Combine tasks naturally (e.g., `"Weather in Tokyo, set volume to 35%, and remind me in 10 minutes to join standup"`).
  - **Productivity Routines**: Built-in `Morning Briefing`, `Focus Mode`, `Evening Wrap-Up`, plus custom user routines (`"create routine 'study' to set volume to 20% and remind me in 45 minutes to stretch"`).
  - **Hybrid NLU**: Works 100% locally out-of-the-box, with optional Gemini or OpenAI API key support in **Settings** for complex natural-language planning.

## Setup & Usage

```powershell
# Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# Launch the Desktop GUI
python main.py

# Or run in interactive CLI mode
python main.py --cli

# Or execute a single command
python main.py --command "Weather in London and tech news headlines"
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

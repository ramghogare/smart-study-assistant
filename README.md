# smart-study-assistant
AI-Powered Smart Study Assistant built with FastAPI, Tailwind CSS, and Gemini AI — transforms PDFs, DOCX, PPTX, and study notes into structured notes, interactive flashcards, MCQ quizzes, an AI tutor, and dynamic Mermaid.js architecture diagrams.
# SmartStudy AI — AI-Powered Smart Study Assistant

An interactive AI study platform that transforms educational documents and notes into structured learning resources.

## Key Features
- **Document & Text Parsing**: Upload PDF, DOCX, PPTX, or TXT/MD files, or paste study notes directly.
- **Structured AI Notes**: Generates a concise summary, topic importance, step-by-step key points, and deduplicated key concepts (with Markdown export).
- **Interactive Flashcards**: 3D-flipping flashcards with difficulty badges and a live mastery progress bar.
- **MCQ Quiz Generator**: Multiple-choice questions with instant scoring and explanations.
- **AI Study Tutor**: Grounded Q&A chat with quick-prompt chips.
- **Dynamic Architecture & Diagrams**: Live Mermaid.js diagrams (System Architecture, DFD, Use Case, Workflow, and proposed SQLite ER Schema).
- **Dashboard & Focus Timer**: Learning progress ring, recent materials history, and a built-in 25-minute Pomodoro timer.

## Tech Stack
- **Backend**: Python, FastAPI, Uvicorn, `pypdf`, `python-docx`, `python-pptx`, `google-genai`
- **Frontend**: HTML, Tailwind CSS, Vanilla JavaScript, Mermaid.js

## Run Locally
```bash
python -m uvicorn main:app --reload --port 8000
```
Then open `http://127.0.0.1:8000` in your browser.

<img width="2104" height="345" alt="image" src="https://github.com/user-attachments/assets/1bac602d-9340-4072-bdb8-f3813dc1dcd5" />

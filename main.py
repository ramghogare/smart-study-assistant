import io
import json
import os
import re
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="AI-Powered Smart Study Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(STATIC_DIR, exist_ok=True)


class GenerateRequest(BaseModel):
    content: str
    title: Optional[str] = "Study Material"
    api_key: Optional[str] = None


class ChatMessage(BaseModel):
    role: str
    text: str


class ChatRequest(BaseModel):
    content: str
    message: str
    history: List[ChatMessage] = []
    api_key: Optional[str] = None


def extract_youtube_id(url: str) -> Optional[str]:
    from urllib.parse import parse_qs, urlparse

    url = url.strip()
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", url):
        return url

    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        return qs["v"][0][:11]

    if "youtu.be" in (parsed.netloc or "").lower():
        seg = parsed.path.strip("/").split("/")[0]
        if re.fullmatch(r"[0-9A-Za-z_-]{11}", seg):
            return seg

    match = re.search(r"(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/|\/live\/)([0-9A-Za-z_-]{11})", url)
    if match:
        return match.group(1)
    return None


def extract_text_from_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n\n".join(p.strip() for p in pages if p.strip())


def extract_text_from_docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                parts.append(row_text)
    return "\n\n".join(parts)


def extract_text_from_pptx(data: bytes) -> str:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    slides_text = []
    for idx, slide in enumerate(prs.slides, start=1):
        texts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                texts.append(shape.text.strip())
        if texts:
            slides_text.append(f"Slide {idx}:\n" + "\n".join(texts))
    return "\n\n".join(slides_text)


@app.post("/api/extract")
async def extract_content(
    youtube_url: Optional[str] = Form(None),
    text: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
):
    if youtube_url and youtube_url.strip():
        video_id = extract_youtube_id(youtube_url.strip())
        if not video_id:
            raise HTTPException(status_code=400, detail="Invalid YouTube URL.")
        try:
            from youtube_transcript_api import YouTubeTranscriptApi

            ytt_api = YouTubeTranscriptApi()
            try:
                transcript = ytt_api.fetch(video_id)
            except Exception:
                transcript_list = ytt_api.list(video_id)
                first_transcript = next(iter(transcript_list))
                transcript = first_transcript.fetch()
            content = " ".join(snippet.text for snippet in transcript)
            return {
                "title": f"YouTube Video ({video_id})",
                "source_type": "youtube",
                "content": content,
                "char_count": len(content),
            }
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Could not fetch YouTube transcript: {exc}. Try a video with captions enabled or paste the transcript.",
            )

    if file is not None:
        filename = file.filename or "document"
        ext = os.path.splitext(filename)[1].lower()
        data = await file.read()
        try:
            if ext == ".pdf":
                content = extract_text_from_pdf(data)
            elif ext in (".docx", ".doc"):
                content = extract_text_from_docx(data)
            elif ext in (".pptx", ".ppt"):
                content = extract_text_from_pptx(data)
            elif ext in (".txt", ".md", ".csv"):
                content = data.decode("utf-8", errors="replace")
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file type '{ext}'. Supported: PDF, DOCX, PPTX, TXT, MD.",
                )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse {filename}: {exc}")

        if not content.strip():
            raise HTTPException(status_code=400, detail="No readable text found in the uploaded document.")

        return {
            "title": filename,
            "source_type": ext.lstrip("."),
            "content": content,
            "char_count": len(content),
        }

    if text and text.strip():
        cleaned = text.strip()
        return {
            "title": "Pasted Study Notes",
            "source_type": "text",
            "content": cleaned,
            "char_count": len(cleaned),
        }

    raise HTTPException(status_code=400, detail="Please provide a YouTube URL, upload a document, or paste study text.")


def get_gemini_client(api_key: Optional[str]):
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return None
    from google import genai

    return genai.Client(api_key=key)


def _short(text: str, max_len: int = 150) -> str:
    text = " ".join(text.split())
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rsplit(" ", 1)[0] + "..."


def fallback_generate_study_kit(content: str, title: str) -> dict:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", content) if len(s.strip()) > 25]
    if not sentences:
        sentences = [line.strip() for line in content.splitlines() if line.strip()]

    summary = _short(" ".join(sentences[:2]) if sentences else content, 220)

    # Extract candidate key terms (capitalized phrases or frequent meaningful words)
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", content)
    stopwords = {
        "that", "this", "with", "from", "they", "have", "were", "been", "their",
        "which", "when", "where", "what", "will", "would", "could", "should",
        "about", "into", "more", "some", "such", "than", "then", "them", "these",
        "those", "there", "also", "because", "between", "through", "during",
    }
    freq = {}
    for w in words:
        lw = w.lower()
        if lw not in stopwords:
            freq[lw] = freq.get(lw, 0) + 1
    top_terms = [(t.capitalize(), c) for t, c in sorted(freq.items(), key=lambda x: x[1], reverse=True)[:6]]

    key_concepts = []
    for term, _ in top_terms:
        matching = next((s for s in sentences if term.lower() in s.lower()), summary)
        key_concepts.append({"term": term, "explanation": _short(matching, 130)})

    chunk_size = max(1, len(sentences) // 3)
    sections = []
    section_titles = ["Core Foundations", "Key Mechanisms & Details", "Applications & Takeaways"]
    for i, sec_title in enumerate(section_titles):
        chunk = sentences[i * chunk_size : (i + 1) * chunk_size]
        if chunk:
            sections.append({"heading": sec_title, "points": [_short(p, 130) for p in chunk[:3]]})

    flashcards = []
    for idx, kc in enumerate(key_concepts[:6]):
        diff = ["Easy", "Medium", "Hard"][idx % 3]
        flashcards.append(
            {
                "front": f"What is '{kc['term']}'?",
                "back": _short(kc["explanation"], 120),
                "difficulty": diff,
            }
        )
    if not flashcards:
        flashcards.append(
            {
                "front": f"Summarize the main idea of {title}.",
                "back": summary,
                "difficulty": "Easy",
            }
        )

    quiz = []
    for idx, kc in enumerate(key_concepts[:4]):
        term = kc["term"]
        distractors = [t for t, _ in top_terms if t != term][:3]
        while len(distractors) < 3:
            distractors.append(f"Concept {len(distractors) + 1}")
        options = [term] + distractors
        # Deterministic rotation so correct answer isn't always index 0
        shift = idx % 4
        options = options[-shift:] + options[:-shift]
        correct_index = options.index(term)
        blanked = _short(re.sub(re.escape(term), "_____", kc["explanation"], flags=re.IGNORECASE), 110)
        quiz.append(
            {
                "question": f"Which term fits: \"{blanked}\"?",
                "options": options,
                "correct_index": correct_index,
                "explanation": _short(f"'{term}': {kc['explanation']}", 140),
            }
        )

    step_by_step = [f"Step {i + 1}: {_short(s, 130)}" for i, s in enumerate(sentences[:5])]
    if not step_by_step:
        step_by_step = [f"Step 1: {_short(summary, 130)}"]

    return {
        "mode": "demo",
        "notes": {
            "summary": summary,
            "importance": f"Understanding {title} helps build core concepts and prepares you for exams and practical applications.",
            "step_by_step": step_by_step,
            "key_concepts": key_concepts,
            "sections": sections,
        },
        "flashcards": flashcards,
        "quiz": quiz,
    }


@app.post("/api/generate")
async def generate_study_kit(req: GenerateRequest):
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="Study content cannot be empty.")

    trimmed = req.content[:12000]
    client = get_gemini_client(req.api_key)
    if client is None:
        return fallback_generate_study_kit(trimmed[:8000], req.title or "Study Material")

    prompt = f"""You are an expert AI Smart Study Assistant.
Analyze the following educational content titled "{req.title}" and return ONLY valid JSON (no markdown fences) with this exact structure.
IMPORTANT RULES:
- Write EVERYTHING in clear, simple English (translate if the source is in another language).
- Keep notes SHORT and concise (2-sentence summary, 1-sentence concept explanations, short bullet points).
- Keep flashcards SHORT (1-line question on front, 1-2 line answer on back).
- Keep MCQ quiz questions SHORT (1 to 2 lines maximum per question) with concise options and a 1-line explanation.

{{
  "notes": {{
    "summary": "A short 2-sentence overview in simple English.",
    "importance": "1-2 sentences explaining why this topic is important to learn.",
    "step_by_step": [
      "Step 1: First important point from the document/video",
      "Step 2: Second important point in sequence"
    ],
    "key_concepts": [
      {{"term": "Concept name", "explanation": "Short 1-sentence explanation in English"}}
    ],
    "sections": [
      {{"heading": "Section Title", "points": ["Short bullet point 1", "Short bullet point 2"]}}
    ]
  }},
  "flashcards": [
    {{"front": "Short 1-line question or term", "back": "Short 1-2 line answer", "difficulty": "Easy|Medium|Hard"}}
  ],
  "quiz": [
    {{
      "question": "Short 1-2 line multiple choice question",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "explanation": "Short 1-line explanation"
    }}
  ]
}}

Generate 5-6 key_concepts, 3-4 sections, 6-8 flashcards, and 5 MCQ quiz questions.

Content:
{trimmed}
"""
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        raw = response.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        data["mode"] = "gemini"
        return data
    except Exception as exc:
        fallback = fallback_generate_study_kit(trimmed, req.title or "Study Material")
        fallback["warning"] = f"Gemini API error ({exc}); showing local demo output."
        return fallback


@app.post("/api/chat")
async def chat_with_material(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    client = get_gemini_client(req.api_key)
    if client is None:
        # Simple keyword-grounded fallback
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", req.content) if len(s.strip()) > 15]
        q_words = {w.lower() for w in re.findall(r"\b[A-Za-z]{3,}\b", req.message)}
        scored = sorted(
            sentences,
            key=lambda s: sum(1 for w in q_words if w in s.lower()),
            reverse=True,
        )
        best = " ".join(scored[:2]) if scored else req.content[:300]
        return {
            "mode": "demo",
            "reply": f"Based on your study material: {best}\n\n(Tip: Add a Gemini API key in the top bar for full conversational AI tutoring.)",
        }

    history_text = "\n".join(f"{m.role.upper()}: {m.text}" for m in req.history[-6:])
    prompt = f"""You are a helpful AI Study Tutor. Answer the student's question using ONLY the provided study material. Explain clearly in simple language.

Study Material:
{req.content[:20000]}

Recent Conversation:
{history_text}

Student Question: {req.message}
"""
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return {"mode": "gemini", "reply": response.text.strip()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Chat failed: {exc}")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def serve_index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))

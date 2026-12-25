"""AI Question Generator supporting Google Gemini and OpenAI-compatible APIs.

API keys are read ONLY from backend environment variables and are never returned to clients.
Includes:
- Exact difficulty distribution calculation (e.g., 10 -> 4 Easy, 3 Medium, 3 Hard).
- Strict JSON parsing & validation (4 unique options A-D, 1 correct answer, non-duplicate stems).
- Single-question regeneration support.
- Optional clearly-labeled offline template fallback ONLY when no API key is configured
  and AI_ALLOW_DEMO_FALLBACK=true.
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import get_settings


class AIGenerationError(Exception):
    """Raised when AI question generation fails or returns invalid data."""


def compute_difficulty_distribution(
    num_questions: int,
    difficulty: str = "Mixed",
    easy_count: Optional[int] = None,
    medium_count: Optional[int] = None,
    hard_count: Optional[int] = None,
) -> Dict[str, int]:
    """Compute exact integer counts for Easy, Medium, and Hard totaling num_questions."""
    if any(x is not None for x in (easy_count, medium_count, hard_count)):
        e, m, h = easy_count or 0, medium_count or 0, hard_count or 0
        if e + m + h != num_questions:
            raise AIGenerationError(
                f"Custom difficulty counts ({e}+{m}+{h}) must equal total ({num_questions})."
            )
        return {"Easy": e, "Medium": m, "Hard": h}

    if difficulty == "Easy":
        return {"Easy": num_questions, "Medium": 0, "Hard": 0}
    if difficulty == "Medium":
        return {"Easy": 0, "Medium": num_questions, "Hard": 0}
    if difficulty == "Hard":
        return {"Easy": 0, "Medium": 0, "Hard": num_questions}

    # Mixed default: 40% Easy, 30% Medium, 30% Hard (10 -> 4, 3, 3)
    easy = round(num_questions * 0.4)
    medium = round(num_questions * 0.3)
    hard = num_questions - easy - medium
    if hard < 0:
        medium += hard
        hard = 0
    return {"Easy": easy, "Medium": medium, "Hard": hard}


def _normalize_stem(text: str) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def _extract_json_array(raw_text: str) -> List[Dict[str, Any]]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise AIGenerationError("LLM response did not contain a valid JSON array.")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AIGenerationError(f"Failed to parse JSON from LLM: {exc}") from exc
    if not isinstance(parsed, list):
        raise AIGenerationError("LLM output must be a JSON list of questions.")
    return parsed


def _validate_and_normalize_questions(
    raw_items: List[Dict[str, Any]],
    existing_stems: Optional[set] = None,
) -> List[Dict[str, Any]]:
    seen = set(existing_stems or set())
    valid: List[Dict[str, Any]] = []
    valid_labels = ["A", "B", "C", "D"]

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        q_text = str(item.get("question") or item.get("question_text") or "").strip()
        if len(q_text) < 8:
            continue
        norm = _normalize_stem(q_text)
        if norm in seen:
            continue

        options_raw = item.get("options")
        normalized_opts: List[Dict[str, str]] = []
        if isinstance(options_raw, dict):
            for lbl in valid_labels:
                txt = str(options_raw.get(lbl) or options_raw.get(lbl.lower()) or "").strip()
                if txt:
                    normalized_opts.append({"label": lbl, "text": txt})
        elif isinstance(options_raw, list) and len(options_raw) == 4:
            for idx, opt in enumerate(options_raw):
                lbl = valid_labels[idx]
                if isinstance(opt, dict):
                    txt = str(opt.get("text") or opt.get("option_text") or "").strip()
                    opt_lbl = str(opt.get("label") or opt.get("option_label") or lbl).upper().strip()
                    lbl = opt_lbl if opt_lbl in valid_labels else lbl
                else:
                    txt = str(opt).strip()
                    txt = re.sub(r"^[A-D][\)\.\:]\s*", "", txt)
                if txt:
                    normalized_opts.append({"label": lbl, "text": txt})

        if len(normalized_opts) != 4:
            continue
        if len({o["label"] for o in normalized_opts}) != 4:
            # Re-label A..D if labels collided
            normalized_opts = [{"label": valid_labels[i], "text": o["text"]} for i, o in enumerate(normalized_opts)]

        correct = str(item.get("correct_answer") or item.get("correct_label") or item.get("answer") or "").strip().upper()
        if len(correct) > 1:
            # Try matching exact option text or prefix letter
            if correct[0] in valid_labels and (correct[1:2] in (".", ")", ":", " ")):
                correct = correct[0]
            else:
                match_lbl = next((o["label"] for o in normalized_opts if o["text"].upper() == correct), "")
                correct = match_lbl
        if correct not in valid_labels:
            continue

        difficulty = str(item.get("difficulty") or "Medium").strip().capitalize()
        if difficulty not in ("Easy", "Medium", "Hard"):
            difficulty = "Medium"

        explanation = str(item.get("explanation") or "").strip()
        seen.add(norm)
        valid.append(
            {
                "question_text": q_text,
                "options": normalized_opts,
                "correct_label": correct,
                "difficulty": difficulty,
                "explanation": explanation or "Review the topic concepts to confirm this answer.",
            }
        )
    return valid


def _build_prompt(
    subject_name: str,
    unit_name: str,
    topic: str,
    subtopic: Optional[str],
    distribution: Dict[str, int],
    language: str,
    avoid_questions: List[str],
) -> str:
    total = sum(distribution.values())
    sub_clause = f"\nSubtopic: {subtopic}" if subtopic else ""
    avoid_clause = ""
    if avoid_questions:
        bullets = "\n".join(f"- {q[:120]}" for q in avoid_questions[:20])
        avoid_clause = f"\nDo NOT repeat or closely paraphrase these existing questions:\n{bullets}\n"

    return f"""You are an expert university quiz author.
Generate EXACTLY {total} unique, syllabus-aligned Multiple Choice Questions (MCQs) in {language}.

Subject: {subject_name}
Unit: {unit_name}
Topic: {topic}{sub_clause}

Exact difficulty distribution required:
- Easy: {distribution['Easy']} questions
- Medium: {distribution['Medium']} questions
- Hard: {distribution['Hard']} questions
{avoid_clause}
Strict rules:
1. Return ONLY a valid JSON array (no markdown fences, no commentary).
2. Every question must have EXACTLY 4 distinct options labeled A, B, C, and D.
3. Exactly ONE option must be unambiguously correct.
4. Provide a concise, accurate explanation (1-2 sentences).
5. Ensure no duplicate or repetitive questions.

JSON object schema for each element:
{{
  "question": "Clear question text",
  "options": {{
    "A": "Option A text",
    "B": "Option B text",
    "C": "Option C text",
    "D": "Option D text"
  }},
  "correct_answer": "A",
  "difficulty": "Easy",
  "explanation": "Short explanation of why the correct option is right."
}}"""


async def _call_gemini(prompt: str, api_key: str, model: str, timeout: int) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.65, "responseMimeType": "application/json"},
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, params={"key": api_key}, json=payload)
        if resp.status_code != 200:
            raise AIGenerationError(f"Gemini API error ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise AIGenerationError("Unexpected Gemini API response structure.") from exc


async def _call_openai_compatible(prompt: str, api_key: str, base_url: str, model: str, timeout: int) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0.65,
        "messages": [
            {"role": "system", "content": "You output only valid JSON arrays of quiz MCQs."},
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code != 200:
            raise AIGenerationError(f"LLM API error ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise AIGenerationError("Unexpected OpenAI-compatible response structure.") from exc


def _generate_demo_fallback(
    subject_name: str,
    unit_name: str,
    topic: str,
    subtopic: Optional[str],
    distribution: Dict[str, int],
    language: str,
    seed_offset: int = 0,
) -> List[Dict[str, Any]]:
    """Clearly labeled offline template generator used ONLY when no LLM API key is set."""
    focus = f"{topic} ({subtopic})" if subtopic else topic
    templates = {
        "Easy": [
            (
                f"Which of the following best defines the core purpose of {focus} in {subject_name}?",
                f"It provides foundational structure and controlled behavior for {topic} within {unit_name}.",
                f"It permanently disables all monitoring across {unit_name}.",
                f"It replaces the need for any underlying principles in {subject_name}.",
                f"It applies exclusively to unrelated hardware cabling tasks.",
                "A",
                f"{focus} is primarily introduced in {unit_name} to provide structured, manageable functionality.",
            ),
            (
                f"In {unit_name}, which component is most directly associated with {focus}?",
                f"Manual paper ledger archiving.",
                f"The core abstraction and execution layer supporting {topic}.",
                f"Unrelated audio signal amplification.",
                f"External physical building security badges.",
                "B",
                f"{topic} operates at the core abstraction/execution layer inside {unit_name}.",
            ),
            (
                f"A primary beginner benefit of studying {focus} in {subject_name} is:",
                "Complete elimination of all design trade-offs.",
                "Ignoring error handling and testing requirements.",
                f"Better efficiency, modularity, and clarity when applying {topic}.",
                "Preventing any system updates forever.",
                "C",
                f"Understanding {focus} improves efficiency and modularity when building {subject_name} solutions.",
            ),
            (
                f"Which statement is TRUE regarding {focus}?",
                "It requires disabling all configuration controls.",
                "It can only be used once per system lifetime.",
                "It has zero connection to modern computing workflows.",
                f"It is a key concept covered under {unit_name} in {subject_name}.",
                "D",
                f"{focus} is a foundational concept taught in the {unit_name} unit of {subject_name}.",
            ),
        ],
        "Medium": [
            (
                f"When implementing {focus} in a {unit_name} scenario, which trade-off should be evaluated first?",
                "Balancing resource overhead against scalability and maintainability.",
                "Removing all logs to maximize confusion during failures.",
                "Choosing the slowest configuration regardless of workload.",
                "Hardcoding secrets inside client-facing scripts.",
                "A",
                f"Practical deployments of {focus} require balancing performance overhead with scalability and maintainability.",
            ),
            (
                f"How does {focus} improve operational reliability compared to ad-hoc manual approaches?",
                "By preventing automated verification.",
                "By standardizing workflows, isolation, and repeatability.",
                "By removing every form of access control.",
                "By limiting execution to a single untested node.",
                "B",
                f"Standardization and isolation are central reasons {topic} improves reliability.",
            ),
            (
                f"Which metric is most useful to verify that {focus} is performing effectively under load?",
                "Font color used in slide decks.",
                "Number of commented-out lines in source code.",
                "Latency, throughput, error rate, and resource utilization.",
                "File creation date of the textbook PDF.",
                "C",
                f"Operational health of {focus} is measured using latency, throughput, error rate, and resource utilization.",
            ),
        ],
        "Hard": [
            (
                f"In a high-concurrency environment relying on {focus}, which failure mode poses the highest risk if bottlenecks are ignored?",
                "Improved cache hit ratios across all nodes.",
                "Automatic zero-cost horizontal scaling.",
                "Guaranteed elimination of network latency.",
                "Cascading timeouts and resource contention under peak traffic.",
                "D",
                f"Under heavy concurrent load, unmitigated bottlenecks in {focus} trigger contention and cascading timeouts.",
            ),
            (
                f"Which architectural decision best mitigates single points of failure when designing around {focus}?",
                "Redundancy, health checks, and graceful failover strategies.",
                "Running all workloads on a single unmonitored instance.",
                "Disabling backup verification and retry backoff.",
                "Storing all mutable state inside ephemeral client cookies.",
                "A",
                f"Combining redundancy with health checks and graceful failover removes single points of failure in {topic}.",
            ),
            (
                f"To diagnose subtle degradation in {focus} inside {unit_name}, what is the most systematic approach?",
                "Restart the service repeatedly without inspecting telemetry.",
                "Correlate structured metrics, traces, and logs across the affected path.",
                "Delete historical performance baselines immediately.",
                "Increase client retry rates infinitely without backoff.",
                "B",
                f"Systematic root-cause analysis correlates metrics, distributed traces, and logs across {topic}.",
            ),
        ],
    }

    results: List[Dict[str, Any]] = []
    for level in ("Easy", "Medium", "Hard"):
        needed = distribution.get(level, 0)
        pool = templates[level]
        for i in range(needed):
            idx = (i + seed_offset) % len(pool)
            variant_suffix = f" [Scenario {(i // len(pool)) + 1 + seed_offset}]" if (i >= len(pool) or seed_offset > 0) else ""
            q, a, b, c, d, correct, exp = pool[idx]
            results.append(
                {
                    "question_text": f"[DEMO] {q}{variant_suffix}" + (f" ({language})" if language.lower() != "english" else ""),
                    "options": [
                        {"label": "A", "text": a},
                        {"label": "B", "text": b},
                        {"label": "C", "text": c},
                        {"label": "D", "text": d},
                    ],
                    "correct_label": correct,
                    "difficulty": level,
                    "explanation": f"{exp} (Configure GEMINI_API_KEY or OPENAI_API_KEY in backend/.env for live LLM generation.)",
                }
            )
    return results


async def generate_questions_with_ai(
    subject_name: str,
    unit_name: str,
    topic: str,
    subtopic: Optional[str],
    num_questions: int,
    difficulty: str = "Mixed",
    language: str = "English",
    easy_count: Optional[int] = None,
    medium_count: Optional[int] = None,
    hard_count: Optional[int] = None,
    avoid_questions: Optional[List[str]] = None,
    seed_offset: int = 0,
) -> Tuple[List[Dict[str, Any]], str, Dict[str, int]]:
    """Generate validated MCQs and return (questions, provider_name, distribution)."""
    settings = get_settings()
    distribution = compute_difficulty_distribution(
        num_questions, difficulty, easy_count, medium_count, hard_count
    )
    prompt = _build_prompt(
        subject_name=subject_name,
        unit_name=unit_name,
        topic=topic,
        subtopic=subtopic,
        distribution=distribution,
        language=language,
        avoid_questions=avoid_questions or [],
    )

    provider = settings.AI_PROVIDER.lower().strip()
    use_gemini = bool(settings.GEMINI_API_KEY) and provider in ("auto", "gemini")
    use_openai = bool(settings.OPENAI_API_KEY) and provider in ("auto", "openai")

    raw_response = ""
    provider_label = ""

    if use_gemini:
        raw_response = await _call_gemini(
            prompt, settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_REQUEST_TIMEOUT_SECONDS
        )
        provider_label = f"gemini:{settings.GEMINI_MODEL}"
    elif use_openai:
        raw_response = await _call_openai_compatible(
            prompt,
            settings.OPENAI_API_KEY,
            settings.LLM_BASE_URL,
            settings.LLM_MODEL,
            settings.AI_REQUEST_TIMEOUT_SECONDS,
        )
        provider_label = f"openai:{settings.LLM_MODEL}"
    elif settings.AI_ALLOW_DEMO_FALLBACK:
        demo_items = _generate_demo_fallback(
            subject_name, unit_name, topic, subtopic, distribution, language, seed_offset=seed_offset
        )
        return demo_items, "demo-template-fallback", distribution
    else:
        raise AIGenerationError(
            "No AI API key configured. Set GEMINI_API_KEY or OPENAI_API_KEY in backend/.env."
        )

    existing_stems = {_normalize_stem(q) for q in (avoid_questions or [])}
    parsed = _extract_json_array(raw_response)
    questions = _validate_and_normalize_questions(parsed, existing_stems=existing_stems)

    if len(questions) < num_questions:
        # One targeted retry to fill the missing count
        missing = num_questions - len(questions)
        extra_dist = {"Easy": 0, "Medium": 0, "Hard": 0}
        for lvl in ("Easy", "Medium", "Hard"):
            have = sum(1 for q in questions if q["difficulty"] == lvl)
            extra_dist[lvl] = max(0, distribution[lvl] - have)
        if sum(extra_dist.values()) == 0:
            extra_dist["Medium"] = missing
        retry_prompt = _build_prompt(
            subject_name,
            unit_name,
            topic,
            subtopic,
            extra_dist,
            language,
            avoid_questions=(avoid_questions or []) + [q["question_text"] for q in questions],
        )
        try:
            retry_raw = (
                await _call_gemini(retry_prompt, settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.AI_REQUEST_TIMEOUT_SECONDS)
                if use_gemini
                else await _call_openai_compatible(retry_prompt, settings.OPENAI_API_KEY, settings.LLM_BASE_URL, settings.LLM_MODEL, settings.AI_REQUEST_TIMEOUT_SECONDS)
            )
            extra = _validate_and_normalize_questions(
                _extract_json_array(retry_raw),
                existing_stems=existing_stems | {_normalize_stem(q["question_text"]) for q in questions},
            )
            questions.extend(extra[:missing])
        except AIGenerationError:
            pass

    if not questions:
        raise AIGenerationError("AI returned no valid MCQ questions. Please try again.")

    return questions[:num_questions], provider_label, distribution

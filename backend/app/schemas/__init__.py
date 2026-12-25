"""Pydantic v2 request and response schemas."""
from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
class UnifiedLoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = False


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=1, max_length=128)


class StudentLoginRequest(BaseModel):
    student_id: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Literal["admin", "student"]
    user: dict


# ---------------------------------------------------------------------------
# Students (Admin-only CRUD)
# ---------------------------------------------------------------------------
class StudentCreate(BaseModel):
    student_id: Optional[str] = Field(default=None, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=150)
    register_number: str = Field(..., min_length=2, max_length=80)
    email: Optional[str] = Field(default=None, max_length=160)
    department: str = Field(..., min_length=1, max_length=100)
    year: str = Field(..., min_length=1, max_length=20)
    section: str = Field(..., min_length=1, max_length=20)
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)
    is_active: bool = True

    @field_validator("student_id", "full_name", "register_number", "department", "year", "section")
    @classmethod
    def strip_text(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v


class StudentUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    register_number: Optional[str] = Field(default=None, min_length=2, max_length=80)
    email: Optional[str] = Field(default=None, max_length=160)
    department: Optional[str] = Field(default=None, min_length=1, max_length=100)
    year: Optional[str] = Field(default=None, min_length=1, max_length=20)
    section: Optional[str] = Field(default=None, min_length=1, max_length=20)
    is_active: Optional[bool] = None


class StudentResetPasswordRequest(BaseModel):
    new_password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_id: str
    full_name: str
    register_number: str
    email: Optional[str] = None
    department: str
    year: str
    section: str
    is_active: bool
    last_login_at: Optional[datetime] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Subjects & Topics
# ---------------------------------------------------------------------------
class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    code: Optional[str] = Field(default=None, max_length=40)
    description: Optional[str] = None


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    code: Optional[str] = None
    description: Optional[str] = None


class TopicCreate(BaseModel):
    subject_id: int
    unit_name: str = Field(..., min_length=1, max_length=150)
    name: str = Field(..., min_length=1, max_length=200)
    subtopic: Optional[str] = Field(default=None, max_length=200)


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    subject_id: int
    unit_name: str
    name: str
    subtopic: Optional[str] = None


# ---------------------------------------------------------------------------
# Questions & Options
# ---------------------------------------------------------------------------
class OptionInput(BaseModel):
    option_label: Literal["A", "B", "C", "D"]
    option_text: str = Field(..., min_length=1)
    is_correct: bool = False


class OptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    option_label: str
    option_text: str
    is_correct: bool


class QuestionCreate(BaseModel):
    subject_id: Optional[int] = None
    subject_name: Optional[str] = None
    topic_id: Optional[int] = None
    unit_name: Optional[str] = None
    topic_name: Optional[str] = None
    question_text: str = Field(..., min_length=5)
    question_type: str = "MCQ"
    difficulty: Literal["Easy", "Medium", "Hard"]
    explanation: Optional[str] = None
    language: str = "English"
    options: List[OptionInput] = Field(..., min_length=4, max_length=4)

    @model_validator(mode="after")
    def validate_options_and_subject(self):
        if not self.subject_id and not (self.subject_name and self.subject_name.strip()):
            raise ValueError("Either subject_id or subject_name must be provided.")
        labels = [o.option_label for o in self.options]
        if set(labels) != {"A", "B", "C", "D"}:
            raise ValueError("Options must include exactly one each of A, B, C, and D.")
        correct_count = sum(1 for o in self.options if o.is_correct)
        if correct_count != 1:
            raise ValueError("Exactly one option must be marked as correct.")
        return self


class QuestionUpdate(BaseModel):
    subject_id: Optional[int] = None
    topic_id: Optional[int] = None
    unit_name: Optional[str] = None
    question_text: Optional[str] = Field(default=None, min_length=5)
    difficulty: Optional[Literal["Easy", "Medium", "Hard"]] = None
    explanation: Optional[str] = None
    language: Optional[str] = None
    is_active: Optional[bool] = None
    options: Optional[List[OptionInput]] = None

    @model_validator(mode="after")
    def validate_options(self):
        if self.options is not None:
            if len(self.options) != 4:
                raise ValueError("MCQ questions must have exactly 4 options.")
            labels = [o.option_label for o in self.options]
            if set(labels) != {"A", "B", "C", "D"}:
                raise ValueError("Options must include exactly A, B, C, and D.")
            if sum(1 for o in self.options if o.is_correct) != 1:
                raise ValueError("Exactly one option must be marked as correct.")
        return self


# ---------------------------------------------------------------------------
# AI Question Generator
# ---------------------------------------------------------------------------
class AIGenerateRequest(BaseModel):
    subject_name: str = Field(..., min_length=2, max_length=150)
    unit_name: str = Field(..., min_length=1, max_length=150)
    topic: str = Field(..., min_length=2, max_length=200)
    subtopic: Optional[str] = Field(default=None, max_length=200)
    num_questions: int = Field(..., ge=1, le=50)
    question_type: str = "Multiple Choice Questions"
    difficulty: Literal["Mixed", "Easy", "Medium", "Hard"] = "Mixed"
    language: str = "English"
    easy_count: Optional[int] = Field(default=None, ge=0, le=50)
    medium_count: Optional[int] = Field(default=None, ge=0, le=50)
    hard_count: Optional[int] = Field(default=None, ge=0, le=50)

    @model_validator(mode="after")
    def validate_distribution(self):
        custom = [self.easy_count, self.medium_count, self.hard_count]
        if any(c is not None for c in custom):
            e = self.easy_count or 0
            m = self.medium_count or 0
            h = self.hard_count or 0
            if e + m + h != self.num_questions:
                raise ValueError(
                    f"Custom difficulty distribution ({e}+{m}+{h}={e+m+h}) must equal num_questions ({self.num_questions})."
                )
        return self


class AIDraftUpdate(BaseModel):
    question_text: Optional[str] = Field(default=None, min_length=5)
    difficulty: Optional[Literal["Easy", "Medium", "Hard"]] = None
    explanation: Optional[str] = None
    options: Optional[List[Dict[str, str]]] = None  # [{"label":"A","text":"..."}, ...]
    correct_label: Optional[Literal["A", "B", "C", "D"]] = None


class AIApproveRequest(BaseModel):
    draft_ids: List[int] = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Quizzes
# ---------------------------------------------------------------------------
class QuizAssignmentInput(BaseModel):
    student_id: Optional[int] = None
    department: Optional[str] = None
    year: Optional[str] = None
    section: Optional[str] = None


class QuizCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = None
    instructions: Optional[str] = None
    subject_id: int
    topic_id: Optional[int] = None
    question_ids: List[int] = Field(..., min_length=1)
    total_questions: int = Field(..., ge=1)
    duration_minutes: int = Field(..., ge=1, le=300)
    max_marks: float = Field(..., gt=0)
    negative_marks: float = Field(default=0.0, ge=0.0)
    pass_percentage: float = Field(default=40.0, ge=0.0, le=100.0)
    available_from: Optional[datetime] = None
    available_until: Optional[datetime] = None
    is_published: bool = False
    is_active: bool = True
    randomize_questions: bool = True
    randomize_options: bool = True
    allow_review: bool = True
    allow_retakes: bool = False
    assign_to_all: bool = True
    assignments: List[QuizAssignmentInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_window_and_pool(self):
        unique_q = list(dict.fromkeys(self.question_ids))
        if self.total_questions > len(unique_q):
            raise ValueError(
                f"total_questions ({self.total_questions}) cannot exceed selected unique questions ({len(unique_q)})."
            )
        if self.available_from and self.available_until and self.available_until <= self.available_from:
            raise ValueError("available_until must be later than available_from.")
        return self


class QuizUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    description: Optional[str] = None
    instructions: Optional[str] = None
    subject_id: Optional[int] = None
    topic_id: Optional[int] = None
    question_ids: Optional[List[int]] = None
    total_questions: Optional[int] = Field(default=None, ge=1)
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=300)
    max_marks: Optional[float] = Field(default=None, gt=0)
    negative_marks: Optional[float] = Field(default=None, ge=0.0)
    pass_percentage: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    available_from: Optional[datetime] = None
    available_until: Optional[datetime] = None
    is_published: Optional[bool] = None
    is_active: Optional[bool] = None
    randomize_questions: Optional[bool] = None
    randomize_options: Optional[bool] = None
    allow_review: Optional[bool] = None
    allow_retakes: Optional[bool] = None
    assign_to_all: Optional[bool] = None
    assignments: Optional[List[QuizAssignmentInput]] = None


# ---------------------------------------------------------------------------
# Student Quiz Attempt & Answer Saving
# ---------------------------------------------------------------------------
class SaveAnswerRequest(BaseModel):
    question_id: int
    selected_option_id: Optional[int] = None


class BulkSaveAnswersRequest(BaseModel):
    answers: List[SaveAnswerRequest] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsUpdate(BaseModel):
    institution_name: Optional[str] = None
    default_quiz_instructions: Optional[str] = None
    default_pass_percentage: Optional[str] = None
    default_allow_review: Optional[str] = None
    ai_default_language: Optional[str] = None
    change_admin_password_current: Optional[str] = None
    change_admin_password_new: Optional[str] = None

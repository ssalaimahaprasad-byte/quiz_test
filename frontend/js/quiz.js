/* ==========================================================================
   Live Quiz Engine — Distraction-Free UI
   Individual timer, question randomization, auto-save & offline sync preserved.
   ========================================================================== */
if (!Auth.requireRole("student")) throw new Error("Not authenticated");

const params = new URLSearchParams(window.location.search);
const attemptId = params.get("attempt");
if (!attemptId) {
  window.location.replace("student-dashboard.html");
}

let attemptData = null;
let currentIdx = 0;
let viewMode = "single"; // single | all
let remainingSeconds = 0;
let timerInterval = null;
let isSubmitting = false;
let pendingSaves = {}; // question_id -> selected_option_id

const saveStatusEl = document.getElementById("save-status-hdr");
const timerDisplay = document.getElementById("timer-display");
const timerPill = document.getElementById("timer-pill");
document.getElementById("timer-ico").innerHTML = icon("clock", 16);
document.getElementById("mode-single-btn").innerHTML = `${icon("list", 14)} One per page`;
document.getElementById("mode-all-btn").innerHTML = `${icon("grid", 14)} Show all`;

function setSaveStatus(text, isError = false) {
  const dotColor = isError ? "#f87171" : "#16a34a";
  saveStatusEl.innerHTML = `<span class="status-dot ${isError ? "" : "pulse"}" style="color:${dotColor};"></span> ${escapeHtml(text)}`;
  saveStatusEl.style.color = isError ? "#fecaca" : "#d0d5dd";
}

async function initQuiz() {
  try {
    const data = await apiRequest(`/api/student/attempts/${attemptId}`, { role: "student" });
    if (data.already_submitted) {
      showToast(data.message || "Quiz already submitted.", "info");
      window.location.replace(`results.html?id=${data.result_id}`);
      return;
    }
    attemptData = data;
    remainingSeconds = data.remaining_seconds;
    document.getElementById("quiz-title-hdr").textContent = data.quiz_title;
    if (data.negative_marks > 0) {
      const note = document.getElementById("neg-mark-note");
      note.style.display = "flex";
      note.innerHTML = `${icon("alertTriangle", 14)}<span>Negative marking: <strong>-${data.negative_marks}</strong> per wrong answer</span>`;
    }
    setSaveStatus("All answers auto-save to server");
    renderPalette();
    renderQuestions();
    startTimer();
  } catch (err) {
    document.getElementById("questions-container").innerHTML = `
      <div class="question-card" style="text-align:center;padding:40px 24px;">
        <h3 style="color:var(--danger);margin-bottom:8px;">Unable to load quiz</h3>
        <p style="color:var(--text-muted);margin-bottom:18px;">${escapeHtml(err.message)}</p>
        <a href="student-dashboard.html" class="btn btn-outline">Back to Dashboard</a>
      </div>`;
  }
}

function startTimer() {
  updateTimerUI();
  if (timerInterval) clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    remainingSeconds = Math.max(0, remainingSeconds - 1);
    updateTimerUI();
    if (remainingSeconds <= 0) {
      clearInterval(timerInterval);
      handleSubmit(true);
    }
  }, 1000);

  // Sync with server every 30s to prevent drift & flush offline queue
  setInterval(async () => {
    if (isSubmitting || !attemptData) return;
    await flushPendingSaves();
    try {
      const sync = await apiRequest(`/api/student/attempts/${attemptId}`, { role: "student" });
      if (sync.already_submitted) {
        window.location.replace(`results.html?id=${sync.result_id}`);
        return;
      }
      remainingSeconds = sync.remaining_seconds;
      updateTimerUI();
    } catch {
      // Keep running locally until connection returns
    }
  }, 30000);
}

function updateTimerUI() {
  timerDisplay.textContent = formatDuration(remainingSeconds);
  timerPill.className = "timer-pill";
  if (remainingSeconds <= 60) timerPill.classList.add("danger");
  else if (remainingSeconds <= 300) timerPill.classList.add("warning");
}

function renderPalette() {
  const grid = document.getElementById("palette-grid");
  let answered = 0;
  const total = attemptData.questions.length;
  grid.innerHTML = attemptData.questions.map((q, idx) => {
    if (q.selected_option_id) answered++;
    const cls = ["palette-btn"];
    if (q.selected_option_id) cls.push("answered");
    if (viewMode === "single" && idx === currentIdx) cls.push("current");
    return `<button type="button" class="${cls.join(" ")}" data-jump="${idx}">${idx + 1}</button>`;
  }).join("");

  const pct = total > 0 ? Math.round((answered / total) * 100) : 0;
  document.getElementById("count-answered").textContent = answered;
  document.getElementById("count-unanswered").textContent = total - answered;
  document.getElementById("nav-pct-badge").textContent = `${pct}%`;
  document.getElementById("top-progress-fill").style.width = `${pct}%`;
  document.getElementById("main-progress-fill").style.width = `${pct}%`;
  document.getElementById("progress-label").textContent =
    viewMode === "single"
      ? `Question ${currentIdx + 1} of ${total}  •  ${answered} answered`
      : `Showing all ${total} questions  •  ${answered} answered`;

  grid.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.getAttribute("data-jump"));
      currentIdx = idx;
      if (viewMode === "single") {
        renderQuestions();
        renderPalette();
      } else {
        const el = document.getElementById(`q-card-${idx}`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    });
  });
}

function questionCardHtml(q, idx) {
  const diffBadge =
    q.difficulty === "Easy" ? "badge-success" : q.difficulty === "Hard" ? "badge-danger" : "badge-warning";
  return `
    <div class="question-card" id="q-card-${idx}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="badge badge-primary">Question ${idx + 1} of ${attemptData.questions.length}</span>
        <span class="badge ${diffBadge}">${escapeHtml(q.difficulty)}</span>
      </div>
      <div class="question-stem">${escapeHtml(q.question_text)}</div>
      <div>
        ${q.options.map((opt) => `
          <div class="option-item ${q.selected_option_id === opt.id ? "selected" : ""}"
               data-qid="${q.question_id}" data-oid="${opt.id}" role="button" tabindex="0">
            <span class="option-label-chip">${escapeHtml(opt.display_label)}</span>
            <span class="option-text">${escapeHtml(opt.option_text)}</span>
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function renderQuestions() {
  const container = document.getElementById("questions-container");
  const navControls = document.getElementById("nav-controls");

  if (viewMode === "single") {
    container.innerHTML = questionCardHtml(attemptData.questions[currentIdx], currentIdx);
    navControls.style.display = "flex";
    document.getElementById("prev-btn").disabled = currentIdx === 0;
    document.getElementById("next-btn").disabled = currentIdx >= attemptData.questions.length - 1;
  } else {
    container.innerHTML = attemptData.questions.map((q, idx) => questionCardHtml(q, idx)).join("");
    navControls.style.display = "none";
  }

  container.querySelectorAll(".option-item").forEach((el) => {
    const pick = () => {
      const qid = Number(el.getAttribute("data-qid"));
      const oid = Number(el.getAttribute("data-oid"));
      selectAnswer(qid, oid);
    };
    el.addEventListener("click", pick);
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); }
    });
  });
}

async function selectAnswer(questionId, optionId) {
  const q = attemptData.questions.find((x) => x.question_id === questionId);
  if (!q) return;
  q.selected_option_id = optionId;
  renderQuestions();
  renderPalette();

  pendingSaves[questionId] = optionId;
  setSaveStatus("Saving...");
  try {
    const res = await apiRequest(`/api/student/attempts/${attemptId}/answer`, {
      method: "POST",
      role: "student",
      body: { question_id: questionId, selected_option_id: optionId },
    });
    if (res.expired) {
      window.location.replace(`results.html?id=${res.result_id}`);
      return;
    }
    delete pendingSaves[questionId];
    if (typeof res.remaining_seconds === "number") {
      remainingSeconds = res.remaining_seconds;
      updateTimerUI();
    }
    setSaveStatus("Saved just now");
  } catch {
    setSaveStatus("Offline — queued to sync", true);
  }
}

async function flushPendingSaves() {
  const entries = Object.entries(pendingSaves);
  if (!entries.length) return;
  try {
    const answers = entries.map(([qid, oid]) => ({
      question_id: Number(qid),
      selected_option_id: oid === null ? null : Number(oid),
    }));
    const res = await apiRequest(`/api/student/attempts/${attemptId}/answers/bulk`, {
      method: "POST",
      role: "student",
      body: { answers },
    });
    if (res.expired && res.result_id) {
      window.location.replace(`results.html?id=${res.result_id}`);
      return;
    }
    pendingSaves = {};
    setSaveStatus("All answers synced");
  } catch {
    // Retry on next tick
  }
}

document.getElementById("prev-btn").addEventListener("click", () => {
  if (currentIdx > 0) {
    currentIdx--;
    renderQuestions();
    renderPalette();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
});

document.getElementById("next-btn").addEventListener("click", () => {
  if (currentIdx < attemptData.questions.length - 1) {
    currentIdx++;
    renderQuestions();
    renderPalette();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
});

document.getElementById("clear-btn").addEventListener("click", () => {
  const q = attemptData.questions[currentIdx];
  if (q && q.selected_option_id !== null) selectAnswer(q.question_id, null);
});

document.getElementById("mode-single-btn").addEventListener("click", () => {
  viewMode = "single";
  document.getElementById("mode-single-btn").className = "btn btn-primary btn-sm";
  document.getElementById("mode-all-btn").className = "btn btn-ghost btn-sm";
  renderQuestions();
  renderPalette();
});

document.getElementById("mode-all-btn").addEventListener("click", () => {
  viewMode = "all";
  document.getElementById("mode-all-btn").className = "btn btn-primary btn-sm";
  document.getElementById("mode-single-btn").className = "btn btn-ghost btn-sm";
  renderQuestions();
  renderPalette();
});

async function handleSubmit(isAuto = false) {
  if (isSubmitting) return;
  if (!isAuto) {
    const answered = attemptData.questions.filter((q) => q.selected_option_id).length;
    const unanswered = attemptData.questions.length - answered;
    const ok = await confirmAction({
      title: "Submit Quiz",
      message: unanswered > 0
        ? `You answered ${answered} of ${attemptData.questions.length} questions (${unanswered} unanswered). Are you sure you want to submit now?`
        : `All ${attemptData.questions.length} questions are answered. Ready to submit your quiz?`,
      confirmText: "Submit Quiz",
    });
    if (!ok) return;
  }

  isSubmitting = true;
  if (timerInterval) clearInterval(timerInterval);
  setSaveStatus(isAuto ? "Time expired — submitting..." : "Submitting quiz...");
  document.getElementById("top-submit-btn").disabled = true;
  document.getElementById("aside-submit-btn").disabled = true;

  await flushPendingSaves();
  try {
    const res = await apiRequest(`/api/student/attempts/${attemptId}/submit`, {
      method: "POST",
      role: "student",
    });
    window.location.replace(`results.html?id=${res.result_id}`);
  } catch (err) {
    isSubmitting = false;
    document.getElementById("top-submit-btn").disabled = false;
    document.getElementById("aside-submit-btn").disabled = false;
    showToast(`Submission failed: ${err.message}. Please retry.`, "error", 5000);
  }
}

document.getElementById("top-submit-btn").addEventListener("click", () => handleSubmit(false));
document.getElementById("aside-submit-btn").addEventListener("click", () => handleSubmit(false));

window.addEventListener("online", () => {
  showToast("Back online — syncing queued answers.", "success");
  flushPendingSaves();
});

initQuiz();

/* ==========================================================================
   Student Dashboard Controller — Modern Academic Portal
   100% wired to existing /api/student/* endpoints.
   ========================================================================== */
if (!Auth.requireRole("student")) throw new Error("Not authenticated");

let selectedQuizToStart = null;

// Hydrate icons & dropdown behavior
document.querySelectorAll("[data-ico]").forEach((el) => { el.innerHTML = icon(el.dataset.ico, 17); });
document.getElementById("top-profile-caret").innerHTML = icon("chevronDown", 14);
document.getElementById("refresh-dash-btn").innerHTML = `${icon("refresh", 14)} Refresh`;
Components.bindDropdownClosers();

document.getElementById("stu-profile-toggle").addEventListener("click", (e) => {
  e.stopPropagation();
  document.getElementById("stu-profile-menu").classList.toggle("open");
});

document.getElementById("student-logout-btn").addEventListener("click", () => {
  Auth.logout();
});

document.getElementById("refresh-dash-btn").addEventListener("click", () => loadDashboard());

function initStudentHeader() {
  const u = Auth.getUser("student");
  if (u) {
    const ini = Components.initials(u.full_name);
    document.getElementById("top-student-label").textContent = u.full_name;
    document.getElementById("top-student-avatar").textContent = ini;
    document.getElementById("hero-avatar").textContent = ini;
    document.getElementById("dd-stu-name").textContent = u.full_name;
    document.getElementById("dd-stu-id").textContent = u.student_id;
  }
}

async function loadDashboard() {
  setAlert("dash-alert", "");
  document.getElementById("available-quizzes").innerHTML = Components.skeletonCards(3);
  document.getElementById("results-tbody").innerHTML = Components.skeletonRows(7, 3);

  try {
    const data = await apiRequest("/api/student/dashboard", { role: "student" });
    const s = data.student;
    const ini = Components.initials(s.full_name);
    document.getElementById("welcome-title").textContent = `Welcome back, ${s.full_name}!`;
    document.getElementById("welcome-meta").innerHTML = `
      <span class="welcome-chip">ID: ${escapeHtml(s.student_id)}</span>
      <span class="welcome-chip">Reg: ${escapeHtml(s.register_number)}</span>
      <span class="welcome-chip">${escapeHtml(s.department)} &bull; Year ${escapeHtml(s.year)} &bull; Sec ${escapeHtml(s.section)}</span>
    `;
    document.getElementById("top-student-label").textContent = s.full_name;
    document.getElementById("top-student-avatar").textContent = ini;
    document.getElementById("hero-avatar").textContent = ini;
    document.getElementById("dd-stu-name").textContent = s.full_name;
    document.getElementById("dd-stu-id").textContent = s.student_id;

    const avail = data.available_quizzes || [];
    const upcoming = data.upcoming_quizzes || [];
    const history = data.results_history || [];

    // Performance Overview KPI Strip
    const avgPct = history.length
      ? (history.reduce((sum, r) => sum + Number(r.percentage || 0), 0) / history.length).toFixed(1)
      : "0.0";
    const bestPct = history.length
      ? Math.max(...history.map((r) => Number(r.percentage || 0))).toFixed(1)
      : "0.0";
    document.getElementById("student-kpis").innerHTML = [
      Components.kpiCard({ label: "Available Quizzes", value: avail.length, sub: `${upcoming.length} upcoming soon`, ico: "clipboard", tone: "gold" }),
      Components.kpiCard({ label: "Completed Quizzes", value: history.length, sub: "Submitted attempts", ico: "checkCircle", tone: "green" }),
      Components.kpiCard({ label: "Average Score", value: `${avgPct}%`, sub: "Across completed quizzes", ico: "chart", tone: "blue" }),
      Components.kpiCard({ label: "Best Score", value: `${bestPct}%`, sub: "Personal highest", ico: "award", tone: "amber" }),
    ].join("");

    renderAvailable(avail);
    renderUpcoming(upcoming);
    renderResults(history);
    renderRecentActivity(avail, history);
  } catch (err) {
    setAlert("dash-alert", err.message, "danger");
  }
}

function renderAvailable(quizzes) {
  const box = document.getElementById("available-quizzes");
  document.getElementById("avail-count").textContent = quizzes.length;
  if (!quizzes.length) {
    box.innerHTML = `<div class="card" style="grid-column:1/-1;">${Components.emptyState({ ico: "clipboard", title: "No quizzes available right now", subtitle: "Check back later or watch the Upcoming Quizzes section below." })}</div>`;
    return;
  }
  box.innerHTML = quizzes.map((q) => `
    <div class="quiz-card">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;">
        <span class="badge badge-primary">${escapeHtml(q.subject_name)}</span>
        ${q.is_resume
          ? `<span class="badge badge-warning"><span class="status-dot pulse"></span>In Progress (${formatDuration(q.active_remaining_seconds)})</span>`
          : q.is_retake
          ? `<span class="badge badge-info">Retake Open</span>`
          : `<span class="badge badge-success"><span class="status-dot"></span>Available</span>`}
      </div>
      <h3>${escapeHtml(q.title)}</h3>
      ${q.description ? `<p style="font-size:0.85rem;color:var(--text-muted);line-height:1.5;">${escapeHtml(q.description)}</p>` : ""}
      <div class="quiz-meta-grid">
        <div class="quiz-meta-cell"><strong>${q.total_questions}</strong><span>Questions</span></div>
        <div class="quiz-meta-cell"><strong>${q.duration_minutes}m</strong><span>Duration</span></div>
        <div class="quiz-meta-cell"><strong>${q.max_marks}</strong><span>Marks</span></div>
      </div>
      ${q.negative_marks > 0 ? `<div style="font-size:0.78rem;color:var(--warning-dark);font-weight:600;">Negative marking: -${q.negative_marks} per wrong answer</div>` : ""}
      ${q.available_until ? `<div style="font-size:0.78rem;color:var(--text-light);">Closes: ${formatDate(q.available_until)}</div>` : ""}
      <div style="margin-top:auto;padding-top:6px;">
        ${q.is_resume
          ? `<a href="quiz.html?attempt=${q.active_attempt_id}" class="btn btn-primary" style="width:100%;">Resume Quiz ${icon("arrowRight", 15)}</a>`
          : `<button type="button" class="btn btn-student" style="width:100%;" data-start-quiz="${q.id}">${q.is_retake ? "Retake Quiz" : "Start Quiz"} ${icon("arrowRight", 15)}</button>`}
      </div>
    </div>
  `).join("");

  box.querySelectorAll("[data-start-quiz]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const qid = Number(btn.getAttribute("data-start-quiz"));
      const quiz = quizzes.find((x) => x.id === qid);
      if (!quiz) return;
      selectedQuizToStart = quiz;
      document.getElementById("modal-quiz-title").textContent = quiz.title;
      document.getElementById("modal-quiz-body").innerHTML = `
        <div class="quiz-meta-grid">
          <div class="quiz-meta-cell"><strong>${quiz.total_questions}</strong><span>Questions</span></div>
          <div class="quiz-meta-cell"><strong>${quiz.duration_minutes} min</strong><span>Timer</span></div>
          <div class="quiz-meta-cell"><strong>${quiz.max_marks}</strong><span>Max Marks</span></div>
        </div>
        <div><strong>Subject:</strong> ${escapeHtml(quiz.subject_name)}</div>
        ${quiz.negative_marks > 0 ? `<div class="alert alert-warning show" style="margin:0;">${icon("alertTriangle", 16)}<span>Negative marking applies: <strong>-${quiz.negative_marks}</strong> mark(s) per incorrect answer.</span></div>` : ""}
        <div style="background:var(--surface-alt);border:1px solid var(--border);border-radius:var(--radius-sm);padding:12px 14px;line-height:1.55;">
          <strong>Instructions:</strong><br/>${escapeHtml(quiz.instructions || "Your timer begins immediately when you start and automatically submits when time runs out.")}
        </div>
        <div style="font-size:0.82rem;color:var(--danger-dark);display:flex;gap:7px;align-items:flex-start;">
          ${icon("clock", 15)}
          <span>Once you click <strong>Start Quiz Now</strong>, your individual countdown timer begins and cannot be paused or reset.</span>
        </div>
      `;
      openModal("start-quiz-modal");
    });
  });
}

document.getElementById("confirm-start-btn").addEventListener("click", async () => {
  if (!selectedQuizToStart) return;
  const btn = document.getElementById("confirm-start-btn");
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span> Starting quiz...';
  try {
    const attempt = await apiRequest(`/api/student/quizzes/${selectedQuizToStart.id}/start`, {
      method: "POST",
      role: "student",
    });
    if (attempt.already_submitted && attempt.result_id) {
      window.location.href = `results.html?id=${attempt.result_id}`;
      return;
    }
    window.location.href = `quiz.html?attempt=${attempt.attempt_id}`;
  } catch (err) {
    closeModal("start-quiz-modal");
    showToast(err.message, "error");
    btn.disabled = false;
    btn.textContent = "Start Quiz Now";
  }
});

function renderUpcoming(quizzes) {
  const sec = document.getElementById("upcoming-section");
  const box = document.getElementById("upcoming-quizzes");
  document.getElementById("upcoming-count").textContent = quizzes.length;
  if (!quizzes.length) {
    sec.style.display = "none";
    return;
  }
  sec.style.display = "block";
  box.innerHTML = quizzes.map((q) => `
    <div class="quiz-card" style="opacity:0.94;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="badge badge-info">Upcoming</span>
        <span style="font-size:0.78rem;color:var(--text-light);font-weight:600;">${escapeHtml(q.subject_name)}</span>
      </div>
      <h3>${escapeHtml(q.title)}</h3>
      <div class="quiz-meta-grid">
        <div class="quiz-meta-cell"><strong>${q.total_questions}</strong><span>Questions</span></div>
        <div class="quiz-meta-cell"><strong>${q.duration_minutes}m</strong><span>Duration</span></div>
        <div class="quiz-meta-cell"><strong>${q.max_marks}</strong><span>Marks</span></div>
      </div>
      <div style="font-size:0.82rem;color:var(--royal);font-weight:600;display:flex;align-items:center;gap:6px;">
        ${icon("calendar", 14)} Opens ${formatDate(q.available_from)}
      </div>
    </div>
  `).join("");
}

function renderResults(results) {
  const tbody = document.getElementById("results-tbody");
  document.getElementById("results-count").textContent = results.length;
  if (!results.length) {
    tbody.innerHTML = `<tr><td colspan="7">${Components.emptyState({ ico: "award", title: "No completed quizzes yet", subtitle: "Your scores and review PDFs will appear here right after you submit a quiz." })}</td></tr>`;
    return;
  }
  tbody.innerHTML = results.map((r) => `
    <tr>
      <td><strong>${escapeHtml(r.quiz_title)}</strong></td>
      <td><strong>${r.obtained_marks}</strong> / ${r.total_marks}</td>
      <td>${r.correct_answers} / ${r.total_questions}</td>
      <td><strong>${r.percentage}%</strong></td>
      <td>${r.passed ? `<span class="badge badge-success">Pass</span>` : `<span class="badge badge-danger">Fail</span>`}</td>
      <td style="font-size:0.8rem;color:var(--text-light);">${formatDate(r.completed_at)}</td>
      <td class="actions-cell">
        <a href="results.html?id=${r.result_id}" class="btn btn-outline btn-sm">View Result</a>
        <button type="button" class="btn btn-primary btn-sm" data-pdf="${r.result_id}">${icon("download", 13)} PDF</button>
      </td>
    </tr>
  `).join("");

  tbody.querySelectorAll("[data-pdf]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const rid = btn.getAttribute("data-pdf");
      try {
        await downloadFile(`/api/student/results/${rid}/pdf`, `quiz_result_${rid}.pdf`, "student");
        showToast("PDF downloaded.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderRecentActivity(avail, history) {
  const el = document.getElementById("student-recent-activity");
  const events = [];
  avail.filter((q) => q.is_resume).forEach((q) => {
    events.push({
      title: `In progress: ${q.title}`,
      sub: `${formatDuration(q.active_remaining_seconds)} remaining`,
      badge: '<span class="badge badge-warning">Resume</span>',
    });
  });
  history.slice(0, 4).forEach((r) => {
    events.push({
      title: `Completed: ${r.quiz_title}`,
      sub: `Scored ${r.obtained_marks}/${r.total_marks} (${r.percentage}%) • ${formatDate(r.completed_at)}`,
      badge: r.passed ? '<span class="badge badge-success">Pass</span>' : '<span class="badge badge-danger">Fail</span>',
    });
  });
  if (!events.length) {
    el.innerHTML = Components.emptyState({ ico: "activity", title: "No recent activity", subtitle: "Start an available quiz to see your activity timeline here." });
    return;
  }
  el.innerHTML = events.map((e) => `
    <div class="schedule-item">
      <div style="min-width:0;">
        <strong>${escapeHtml(e.title)}</strong>
        <span>${escapeHtml(e.sub)}</span>
      </div>
      ${e.badge}
    </div>
  `).join("");
}

initStudentHeader();
loadDashboard();

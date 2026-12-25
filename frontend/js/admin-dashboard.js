/* ==========================================================================
   Admin Console Controller — Premium SaaS UI using Reusable Components
   100% wired to existing FastAPI endpoints; zero dummy data.
   ========================================================================== */
if (!Auth.requireRole("admin")) throw new Error("Not authenticated");

let cachedSubjects = [];
let cachedQuizzes = [];
let cachedQuestions = [];
let cachedDrafts = [];
let cachedStudents = [];
let cachedResults = [];
let monitoringInterval = null;
let lastCredsText = "";

// Pagination state
const PAGE_SIZE = 12;
let studentsPage = 1;
let questionsPage = 1;
let resultsPage = 1;

const SECTION_META = {
  dashboard: { title: "Dashboard", crumb: "Smart AI Quiz / Overview" },
  students: { title: "Student Management", crumb: "Overview / Students" },
  "ai-generator": { title: "AI Question Generator", crumb: "Assessment Studio / AI Generator" },
  "question-bank": { title: "Question Bank", crumb: "Assessment Studio / Question Bank" },
  quizzes: { title: "Quiz Management", crumb: "Assessment Studio / Quizzes" },
  monitoring: { title: "Live Monitoring", crumb: "Assessment Studio / Live Monitor" },
  results: { title: "Results & Analytics", crumb: "Insights / Results & Analytics" },
  reports: { title: "Reports", crumb: "Insights / PDF & Excel Exports" },
  settings: { title: "Settings", crumb: "System / Configuration" },
};

// ---------------- Hydrate Static Icons ----------------
function hydrateIcons() {
  document.querySelectorAll("[data-ico]").forEach((el) => {
    el.innerHTML = icon(el.dataset.ico, 17);
  });
  document.getElementById("sidebar-collapse-btn").innerHTML = icon("collapse", 16);
  document.getElementById("mobile-menu-btn").innerHTML = icon("menu", 19);
  document.getElementById("topbar-search-ico").innerHTML = icon("search", 15);
  document.getElementById("notif-ico").innerHTML = icon("bell", 18);
  document.getElementById("profile-caret").innerHTML = icon("chevronDown", 14);
  document.getElementById("dash-cta-ai").innerHTML = `${icon("sparkles", 15)} AI Generator`;
  document.getElementById("dash-cta-quiz").innerHTML = `${icon("plus", 15)} Manage Quizzes`;
  document.getElementById("btn-imp-stu").innerHTML = `${icon("upload", 14)} Import CSV / Excel`;
  document.getElementById("export-students-btn").innerHTML = `${icon("download", 14)} Export Excel`;
  document.getElementById("open-add-student-btn").innerHTML = `${icon("plus", 14)} Add Student`;
  document.getElementById("btn-imp-q").innerHTML = `${icon("upload", 14)} Import CSV / Excel`;
  document.getElementById("export-questions-btn").innerHTML = `${icon("download", 14)} Export Excel`;
  document.getElementById("open-add-question-btn").innerHTML = `${icon("plus", 14)} Add Question`;
  document.getElementById("open-create-quiz-btn").innerHTML = `${icon("plus", 14)} Create New Quiz`;
  document.getElementById("ai-gen-btn").innerHTML = `${icon("sparkles", 17)} Generate Questions for Review`;
  document.getElementById("approve-selected-drafts-btn").innerHTML = `${icon("checkCircle", 15)} Approve &amp; Save to Bank`;
  document.getElementById("res-export-excel-btn").innerHTML = `${icon("download", 14)} Export Excel`;
  document.getElementById("res-export-pdf-btn").innerHTML = `${icon("file", 14)} Download PDF`;
  document.getElementById("copy-cred-btn").innerHTML = `${icon("copy", 14)} Copy Credentials`;
  document.getElementById("refresh-mon-btn").innerHTML = `${icon("refresh", 14)} Refresh`;
}

// ---------------- Navigation & Sidebar Collapse ----------------
const appShell = document.getElementById("app-shell");
if (localStorage.getItem("quiz_sidebar_collapsed") === "true") {
  appShell.classList.add("sidebar-collapsed");
}
document.getElementById("sidebar-collapse-btn").addEventListener("click", () => {
  const collapsed = appShell.classList.toggle("sidebar-collapsed");
  localStorage.setItem("quiz_sidebar_collapsed", String(collapsed));
});

function switchSection(name) {
  const meta = SECTION_META[name];
  if (!meta) return;
  document.querySelectorAll(".nav-item[data-section]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.section === name);
  });
  document.querySelectorAll(".section-view").forEach((el) => {
    el.classList.toggle("active", el.id === `sec-${name}`);
  });
  document.getElementById("page-title").textContent = meta.title;
  document.getElementById("page-breadcrumb").textContent = meta.crumb;
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-overlay").classList.remove("open");

  if (monitoringInterval) {
    clearInterval(monitoringInterval);
    monitoringInterval = null;
  }

  if (name === "dashboard") loadDashboard();
  else if (name === "students") loadStudents();
  else if (name === "ai-generator") { loadAIStatus(); updateDistPreview(); loadAIDrafts(); }
  else if (name === "question-bank") loadQuestionBank();
  else if (name === "quizzes") loadQuizzes();
  else if (name === "monitoring") { loadMonitoring(); monitoringInterval = setInterval(loadMonitoring, 15000); }
  else if (name === "results") loadResultsAnalytics();
  else if (name === "settings") loadSettings();
}

document.querySelectorAll(".nav-item[data-section]").forEach((btn) => {
  btn.addEventListener("click", () => switchSection(btn.dataset.section));
});

document.getElementById("mobile-menu-btn").addEventListener("click", () => {
  document.getElementById("sidebar").classList.toggle("open");
  document.getElementById("sidebar-overlay").classList.toggle("open");
});
document.getElementById("sidebar-overlay").addEventListener("click", () => {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-overlay").classList.remove("open");
});

// Topbar Dropdowns & Quick Search
Components.bindDropdownClosers();
document.getElementById("notif-toggle-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  document.getElementById("profile-menu").classList.remove("open");
  document.getElementById("notif-menu").classList.toggle("open");
  document.getElementById("notif-dot").classList.remove("show");
});
document.getElementById("profile-toggle-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  document.getElementById("notif-menu").classList.remove("open");
  document.getElementById("profile-menu").classList.toggle("open");
});
document.getElementById("global-search-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    const q = e.target.value.trim();
    if (!q) return;
    document.getElementById("stu-search").value = q;
    switchSection("students");
  }
});

function doLogout() {
  Auth.logout();
}
document.getElementById("admin-logout-btn").addEventListener("click", doLogout);
document.getElementById("dd-logout-btn").addEventListener("click", doLogout);

// Admin identity header
const adminUser = Auth.getUser("admin");
if (adminUser) {
  const display = adminUser.full_name || adminUser.username;
  document.getElementById("admin-badge").textContent = display;
  document.getElementById("admin-avatar").textContent = Components.initials(display);
  document.getElementById("dd-admin-name").textContent = display;
  document.getElementById("dd-admin-role").textContent = `@${adminUser.username} • Administrator`;
  document.getElementById("sidebar-admin-info").textContent = `Signed in: ${adminUser.username}`;
}

function showCredentialsModal(title, lines) {
  document.getElementById("cred-modal-title").textContent = title;
  lastCredsText = lines.join("\n");
  document.getElementById("cred-modal-body").innerHTML = lines.map((l) => `<div>${escapeHtml(l)}</div>`).join("");
  openModal("cred-modal");
}

document.getElementById("copy-cred-btn").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(lastCredsText);
    showToast("Credentials copied to clipboard.", "success");
  } catch {
    showToast("Please select and copy the text manually.", "warning");
  }
});

function fillSelectOptions(selectId, values, defaultLabel) {
  const el = document.getElementById(selectId);
  if (!el) return;
  const current = el.value;
  el.innerHTML = `<option value="">${escapeHtml(defaultLabel)}</option>` +
    values.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
  el.value = current;
}

// =========================================================================
// 1. DASHBOARD
// =========================================================================
async function loadDashboard() {
  document.getElementById("dash-recent-results").innerHTML = Components.skeletonRows(4, 3);
  document.getElementById("dash-recent-activity").innerHTML = Components.skeletonRows(4, 3);

  try {
    const [data, quizzes] = await Promise.all([
      apiRequest("/api/admin/dashboard", { role: "admin" }),
      apiRequest("/api/admin/quizzes", { role: "admin" }).catch(() => []),
    ]);
    cachedQuizzes = quizzes;
    const m = data.metrics;

    // 6 Premium Analytics KPI Cards
    document.getElementById("dash-kpis").innerHTML = [
      Components.kpiCard({ label: "Total Students", value: m.total_students, sub: "Admin-provisioned accounts", ico: "students", tone: "blue" }),
      Components.kpiCard({ label: "Active Students", value: m.active_students, sub: "Authorized to sign in", ico: "userCheck", tone: "gold" }),
      Components.kpiCard({ label: "Total Quizzes", value: m.total_quizzes, sub: `${m.active_quizzes} published & active`, ico: "clipboard", tone: "sky" }),
      Components.kpiCard({ label: "Completed Attempts", value: m.completed_attempts, sub: `${m.live_attempts} live right now`, ico: "checkCircle", tone: "green" }),
      Components.kpiCard({ label: "Average Score", value: `${m.average_score}%`, sub: `Highest score: ${m.highest_score}%`, ico: "award", tone: "amber" }),
      Components.kpiCard({ label: "Upcoming Quizzes", value: m.scheduled_quizzes, sub: `${m.total_questions} approved bank items`, ico: "calendar", tone: "blue" }),
    ].join("");

    // Donut Chart for Question Bank Difficulty
    const dc = data.difficulty_counts || {};
    Components.donutChart("dash-diff-chart", [
      { label: "Easy", value: dc.Easy || 0, color: "#16a34a" },
      { label: "Medium", value: dc.Medium || 0, color: "#d97706" },
      { label: "Hard", value: dc.Hard || 0, color: "#dc2626" },
    ], "Questions");

    // Upcoming / Active Quiz Schedule
    const schedEl = document.getElementById("dash-schedule-list");
    const relevantQuizzes = (quizzes || []).filter((q) => q.availability_status === "upcoming" || q.availability_status === "available").slice(0, 5);
    if (!relevantQuizzes.length) {
      schedEl.innerHTML = Components.emptyState({ ico: "calendar", title: "No scheduled quizzes", subtitle: "Publish a quiz to see it listed here." });
    } else {
      schedEl.innerHTML = relevantQuizzes.map((q) => `
        <div class="schedule-item">
          <div style="min-width:0;">
            <strong>${escapeHtml(q.title)}</strong>
            <span>${escapeHtml(q.subject_name)} &bull; ${q.total_questions} Qs &bull; ${q.duration_minutes} mins</span>
          </div>
          <span class="badge ${q.availability_status === "available" ? "badge-success" : "badge-info"}">${escapeHtml(q.availability_status)}</span>
        </div>
      `).join("");
    }

    // Recent Quiz Results
    const rr = document.getElementById("dash-recent-results");
    rr.innerHTML = (data.recent_results || []).length
      ? data.recent_results.map((r) => `
          <tr>
            <td><strong>${escapeHtml(r.student_name)}</strong><br/><span style="font-size:0.75rem;color:var(--text-light);">${escapeHtml(r.student_id)}</span></td>
            <td>${escapeHtml(r.quiz_title)}</td>
            <td><strong>${r.obtained_marks}/${r.total_marks}</strong></td>
            <td><span class="badge ${r.passed ? "badge-success" : "badge-danger"}">${r.percentage}%</span></td>
          </tr>`).join("")
      : `<tr><td colspan="4">${Components.emptyState({ ico: "award", title: "No quiz results yet" })}</td></tr>`;

    // Recent Activity Table & Notifications Panel
    const logs = data.recent_activity || [];
    const ra = document.getElementById("dash-recent-activity");
    ra.innerHTML = logs.length
      ? logs.slice(0, 8).map((l) => `
          <tr>
            <td><span class="badge ${l.actor_role === "admin" ? "badge-primary" : "badge-gold"}">${escapeHtml(l.actor_label)}</span></td>
            <td><code>${escapeHtml(l.action)}</code></td>
            <td style="font-size:0.81rem;color:var(--text-muted);max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(l.details || "")}">${escapeHtml(l.details || "—")}</td>
            <td style="white-space:nowrap;font-size:0.78rem;color:var(--text-light);">${formatDate(l.created_at)}</td>
          </tr>`).join("")
      : `<tr><td colspan="4">${Components.emptyState({ ico: "activity", title: "No activity recorded yet" })}</td></tr>`;

    document.getElementById("notif-count").textContent = logs.length;
    if (logs.length) document.getElementById("notif-dot").classList.add("show");
    document.getElementById("notif-list").innerHTML = logs.length
      ? logs.map((l) => `
          <div class="notif-item">
            <strong>${escapeHtml(l.actor_label)} &bull; ${escapeHtml(l.action)}</strong>
            <span>${escapeHtml(l.details || "Action logged")}</span>
            <span style="font-size:0.72rem;color:var(--text-subtle);">${formatDate(l.created_at)}</span>
          </div>`).join("")
      : `<div class="notif-item"><span>No recent notifications.</span></div>`;
  } catch (err) {
    showToast(err.message, "error");
  }
}

// =========================================================================
// 2. STUDENT MANAGEMENT (with Pagination & Reset Password Modal)
// =========================================================================
function renderStudentsPage() {
  const tbody = document.getElementById("students-tbody");
  if (!cachedStudents.length) {
    tbody.innerHTML = `<tr><td colspan="7">${Components.emptyState({ ico: "students", title: "No students found", subtitle: "Click \"+ Add Student\" or import via CSV/Excel." })}</td></tr>`;
    document.getElementById("students-pagination").innerHTML = "";
    return;
  }
  const start = (studentsPage - 1) * PAGE_SIZE;
  const slice = cachedStudents.slice(start, start + PAGE_SIZE);
  tbody.innerHTML = slice.map((s) => `
    <tr>
      <td><code>${escapeHtml(s.student_id)}</code></td>
      <td><strong>${escapeHtml(s.full_name)}</strong>${s.email ? `<br/><span style="font-size:0.76rem;color:var(--text-light);">${escapeHtml(s.email)}</span>` : ""}</td>
      <td>${escapeHtml(s.register_number)}</td>
      <td>${escapeHtml(s.department)} &bull; Yr ${escapeHtml(s.year)} &bull; ${escapeHtml(s.section)}</td>
      <td>${s.is_active ? `<span class="badge badge-success"><span class="status-dot"></span>Active</span>` : `<span class="badge badge-danger">Inactive</span>`}</td>
      <td style="font-size:0.8rem;color:var(--text-light);">${s.last_login_at ? formatDate(s.last_login_at) : "Never"}</td>
      <td class="actions-cell">
        <button class="btn btn-outline btn-sm" title="Edit student" onclick="editStudent(${s.id})">${icon("edit", 13)} Edit</button>
        <button class="btn btn-outline btn-sm" title="Reset password" onclick="openResetPwModal(${s.id}, '${escapeHtml(s.student_id)}')">${icon("key", 13)}</button>
        <button class="btn btn-outline btn-sm" onclick="toggleStudent(${s.id})">${s.is_active ? "Disable" : "Enable"}</button>
        <button class="btn btn-danger-soft btn-sm" title="Delete student" onclick="deleteStudent(${s.id}, '${escapeHtml(s.student_id)}')">${icon("trash", 13)}</button>
      </td>
    </tr>
  `).join("");

  Components.pagination("students-pagination", {
    page: studentsPage,
    pageSize: PAGE_SIZE,
    total: cachedStudents.length,
    onPageChange: (p) => { studentsPage = p; renderStudentsPage(); },
  });
}

async function loadStudents() {
  document.getElementById("students-tbody").innerHTML = Components.skeletonRows(7, 5);
  try {
    const q = new URLSearchParams();
    const search = document.getElementById("stu-search").value.trim();
    const dept = document.getElementById("stu-dept-filter").value;
    const year = document.getElementById("stu-year-filter").value;
    const sec = document.getElementById("stu-sec-filter").value;
    if (search) q.set("search", search);
    if (dept) q.set("department", dept);
    if (year) q.set("year", year);
    if (sec) q.set("section", sec);
    q.set("page_size", "500");

    const data = await apiRequest(`/api/admin/students?${q.toString()}`, { role: "admin" });
    cachedStudents = data.items || [];
    studentsPage = 1;
    fillSelectOptions("stu-dept-filter", data.filters.departments || [], "All Departments");
    fillSelectOptions("stu-year-filter", data.filters.years || [], "All Years");
    fillSelectOptions("stu-sec-filter", data.filters.sections || [], "All Sections");
    fillSelectOptions("res-dept-filter", data.filters.departments || [], "All Departments");
    fillSelectOptions("res-year-filter", data.filters.years || [], "All Years");
    fillSelectOptions("res-sec-filter", data.filters.sections || [], "All Sections");
    renderStudentsPage();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("stu-filter-btn").addEventListener("click", loadStudents);
document.getElementById("stu-search").addEventListener("keydown", (e) => { if (e.key === "Enter") loadStudents(); });

document.getElementById("open-add-student-btn").addEventListener("click", () => {
  document.getElementById("student-modal-title").textContent = "Create Student Account";
  document.getElementById("student-form").reset();
  document.getElementById("stu-edit-id").value = "";
  document.getElementById("stu-cred-fields").style.display = "block";
  openModal("student-modal");
});

document.getElementById("gen-creds-btn").addEventListener("click", async () => {
  const dept = document.getElementById("stu-dept").value.trim() || "STU";
  const year = document.getElementById("stu-year").value.trim();
  try {
    const res = await apiRequest(`/api/admin/students/generate-credentials?department=${encodeURIComponent(dept)}&year=${encodeURIComponent(year)}`, { role: "admin" });
    document.getElementById("stu-sid").value = res.student_id;
    document.getElementById("stu-pw").value = res.password;
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.editStudent = function (id) {
  const s = cachedStudents.find((x) => x.id === id);
  if (!s) return;
  document.getElementById("student-modal-title").textContent = `Edit Student: ${s.student_id}`;
  document.getElementById("stu-edit-id").value = s.id;
  document.getElementById("stu-name").value = s.full_name;
  document.getElementById("stu-reg").value = s.register_number;
  document.getElementById("stu-dept").value = s.department;
  document.getElementById("stu-year").value = s.year;
  document.getElementById("stu-sec").value = s.section;
  document.getElementById("stu-email").value = s.email || "";
  document.getElementById("stu-cred-fields").style.display = "none";
  openModal("student-modal");
};

document.getElementById("student-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const editId = document.getElementById("stu-edit-id").value;
  const payload = {
    full_name: document.getElementById("stu-name").value.trim(),
    register_number: document.getElementById("stu-reg").value.trim(),
    department: document.getElementById("stu-dept").value.trim(),
    year: document.getElementById("stu-year").value.trim(),
    section: document.getElementById("stu-sec").value.trim(),
    email: document.getElementById("stu-email").value.trim() || null,
  };
  try {
    if (editId) {
      await apiRequest(`/api/admin/students/${editId}`, { method: "PUT", role: "admin", body: payload });
      showToast("Student details updated.", "success");
    } else {
      const sid = document.getElementById("stu-sid").value.trim();
      const pw = document.getElementById("stu-pw").value;
      if (sid) payload.student_id = sid;
      if (pw) payload.password = pw;
      const res = await apiRequest("/api/admin/students", { method: "POST", role: "admin", body: payload });
      showCredentialsModal("Student Account Created", [
        `Name: ${res.student.full_name}`,
        `Student ID: ${res.credentials.student_id}`,
        `Initial Password: ${res.credentials.initial_password}`,
      ]);
      showToast("Student account created.", "success");
    }
    closeModal("student-modal");
    loadStudents();
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.openResetPwModal = function (id, code) {
  document.getElementById("reset-pw-stu-id").value = id;
  document.getElementById("reset-pw-stu-code").textContent = code;
  document.getElementById("reset-pw-input").value = "";
  openModal("reset-pw-modal");
};

document.getElementById("reset-pw-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("reset-pw-stu-id").value;
  const custom = document.getElementById("reset-pw-input").value.trim();
  try {
    const res = await apiRequest(`/api/admin/students/${id}/reset-password`, {
      method: "POST",
      role: "admin",
      body: custom ? { new_password: custom } : {},
    });
    closeModal("reset-pw-modal");
    showCredentialsModal("Password Reset Successful", [
      `Student ID: ${res.credentials.student_id}`,
      `New Password: ${res.credentials.new_password}`,
    ]);
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.toggleStudent = async function (id) {
  try {
    const res = await apiRequest(`/api/admin/students/${id}/toggle-active`, { method: "PATCH", role: "admin" });
    showToast(`Student ${res.student_id} is now ${res.is_active ? "Active" : "Inactive"}.`, "success");
    loadStudents();
  } catch (err) {
    showToast(err.message, "error");
  }
};

window.deleteStudent = async function (id, code) {
  const ok = await confirmAction({
    title: "Delete Student Account",
    message: `Permanently delete ${code} and all associated quiz attempts and results?`,
    confirmText: "Delete Account",
    danger: true,
  });
  if (!ok) return;
  try {
    await apiRequest(`/api/admin/students/${id}`, { method: "DELETE", role: "admin" });
    showToast("Student deleted.", "success");
    loadStudents();
  } catch (err) {
    showToast(err.message, "error");
  }
};

document.getElementById("import-students-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = document.getElementById("import-students-file").files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const res = await apiRequest("/api/admin/students/import", { method: "POST", role: "admin", body: fd, isFormData: true });
    document.getElementById("import-students-result").innerHTML = `
      <div class="alert alert-success show">Imported <strong>${res.imported_count}</strong> student(s), skipped ${res.skipped_count}.</div>
      ${res.created_credentials.length ? `<div class="cred-box" style="max-height:180px;overflow-y:auto;font-size:0.8rem;">${res.created_credentials.map((c) => `${escapeHtml(c.student_id)} | ${escapeHtml(c.full_name)} | PW: ${escapeHtml(c.initial_password)}`).join("<br/>")}</div>` : ""}
    `;
    loadStudents();
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("export-students-btn").addEventListener("click", () =>
  downloadFile("/api/admin/students/export", "students_export.xlsx", "admin").catch((e) => showToast(e.message, "error"))
);

// =========================================================================
// 3. AI QUESTION GENERATOR STUDIO
// =========================================================================
async function loadAIStatus() {
  try {
    const st = await apiRequest("/api/admin/ai/status", { role: "admin" });
    const badge = document.getElementById("ai-mode-badge");
    badge.innerHTML = `${icon(st.live_llm_configured ? "checkCircle" : "alertTriangle", 13)} ${escapeHtml(st.mode)}`;
    badge.className = `badge ${st.live_llm_configured ? "badge-success" : "badge-warning"}`;
  } catch {}
}

function updateDistPreview() {
  const n = Math.max(1, parseInt(document.getElementById("ai-count").value || "10", 10));
  const mode = document.getElementById("ai-difficulty").value;
  const custom = document.getElementById("ai-custom-dist-toggle").checked;
  const el = document.getElementById("ai-dist-preview");
  const visual = document.getElementById("ai-dist-visual");
  let easy = 0, med = 0, hard = 0;

  if (custom) {
    easy = Math.max(0, parseInt(document.getElementById("ai-easy-cnt").value || "0", 10));
    med = Math.max(0, parseInt(document.getElementById("ai-med-cnt").value || "0", 10));
    hard = Math.max(0, parseInt(document.getElementById("ai-hard-cnt").value || "0", 10));
    const sum = easy + med + hard;
    el.textContent = sum === n
      ? `Custom distribution matches target: ${sum} / ${n} questions.`
      : `Custom sum (${sum}) must equal target total (${n}).`;
    el.style.color = sum === n ? "var(--success-dark)" : "var(--danger)";
  } else if (mode === "Mixed") {
    easy = Math.round(n * 0.4);
    med = Math.round(n * 0.3);
    hard = Math.max(0, n - easy - med);
    el.textContent = `Auto Mixed split for ${n} questions: ${easy} Easy, ${med} Medium, ${hard} Hard.`;
    el.style.color = "var(--text-light)";
  } else {
    if (mode === "Easy") easy = n;
    else if (mode === "Medium") med = n;
    else hard = n;
    el.textContent = `All ${n} questions will be generated at ${mode} difficulty.`;
    el.style.color = "var(--text-light)";
  }
  visual.innerHTML = Components.difficultyStrip(easy, med, hard);
}

document.getElementById("ai-custom-dist-toggle").addEventListener("change", (e) => {
  document.getElementById("ai-custom-dist-fields").style.display = e.target.checked ? "grid" : "none";
  updateDistPreview();
});
["ai-count", "ai-difficulty", "ai-easy-cnt", "ai-med-cnt", "ai-hard-cnt"].forEach((id) => {
  document.getElementById(id).addEventListener("input", updateDistPreview);
});

document.getElementById("ai-gen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("ai-gen-btn");
  const n = parseInt(document.getElementById("ai-count").value, 10);
  const body = {
    subject_name: document.getElementById("ai-subject").value.trim(),
    unit_name: document.getElementById("ai-unit").value.trim(),
    topic: document.getElementById("ai-topic").value.trim(),
    subtopic: document.getElementById("ai-subtopic").value.trim() || null,
    num_questions: n,
    difficulty: document.getElementById("ai-difficulty").value,
    language: document.getElementById("ai-language").value.trim() || "English",
  };
  if (document.getElementById("ai-custom-dist-toggle").checked) {
    body.easy_count = parseInt(document.getElementById("ai-easy-cnt").value || "0", 10);
    body.medium_count = parseInt(document.getElementById("ai-med-cnt").value || "0", 10);
    body.hard_count = parseInt(document.getElementById("ai-hard-cnt").value || "0", 10);
  }
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span> Generating questions...';
  try {
    const res = await apiRequest("/api/admin/ai/generate", { method: "POST", role: "admin", body });
    showToast(`Generated ${res.generated_count} draft(s) via ${res.provider}. Review below!`, "success", 5000);
    await loadAIDrafts();
  } catch (err) {
    showToast(err.message, "error", 5500);
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${icon("sparkles", 17)} Generate Questions for Review`;
  }
});

async function loadAIDrafts() {
  try {
    cachedDrafts = await apiRequest("/api/admin/ai/drafts?status=pending", { role: "admin" });
    const container = document.getElementById("ai-drafts-container");
    if (!cachedDrafts.length) {
      container.innerHTML = Components.emptyState({ ico: "sparkles", title: "No pending AI drafts", subtitle: "Use the generator studio above to create syllabus-aligned question drafts." });
      return;
    }
    container.innerHTML = cachedDrafts.map((d) => `
      <div class="draft-card ${escapeHtml(d.difficulty)}">
        <div class="draft-header">
          <label class="checkbox-label" style="align-items:flex-start;flex:1;min-width:240px;">
            <input type="checkbox" class="draft-check" value="${d.id}" checked style="margin-top:3px;" />
            <div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px;">
                <span class="badge ${d.difficulty === "Easy" ? "badge-success" : d.difficulty === "Hard" ? "badge-danger" : "badge-warning"}">${escapeHtml(d.difficulty)}</span>
                <span class="badge badge-primary">${escapeHtml(d.subject_name)}</span>
                <span class="badge badge-neutral">${escapeHtml(d.topic_name)}</span>
              </div>
              <div style="font-weight:700;color:var(--midnight);line-height:1.45;">${escapeHtml(d.question_text)}</div>
            </div>
          </label>
          <div class="actions-cell">
            <button type="button" class="btn btn-outline btn-sm" onclick="openEditDraft(${d.id})">${icon("edit", 13)} Edit</button>
            <button type="button" class="btn btn-outline btn-sm" onclick="regenDraft(${d.id})" title="Regenerate question">${icon("refresh", 13)}</button>
            <button type="button" class="btn btn-danger-soft btn-sm" onclick="deleteDraft(${d.id})" title="Delete draft">${icon("trash", 13)}</button>
          </div>
        </div>
        <div class="draft-options">
          ${d.options.map((o) => `<div class="draft-opt ${o.label === d.correct_label ? "correct" : ""}"><strong>${escapeHtml(o.label)}.</strong> ${escapeHtml(o.text)}</div>`).join("")}
        </div>
        <div class="draft-explanation"><strong>Explanation:</strong> ${escapeHtml(d.explanation)}</div>
      </div>
    `).join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("select-all-drafts-btn").addEventListener("click", () => {
  const checks = [...document.querySelectorAll(".draft-check")];
  const allChecked = checks.every((c) => c.checked);
  checks.forEach((c) => (c.checked = !allChecked));
});

document.getElementById("approve-selected-drafts-btn").addEventListener("click", async () => {
  const ids = [...document.querySelectorAll(".draft-check:checked")].map((c) => Number(c.value));
  if (!ids.length) return showToast("Select at least one draft to approve.", "warning");
  try {
    const res = await apiRequest("/api/admin/ai/approve", { method: "POST", role: "admin", body: { draft_ids: ids } });
    showToast(res.message, "success");
    await loadAIDrafts();
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.openEditDraft = function (id) {
  const d = cachedDrafts.find((x) => x.id === id);
  if (!d) return;
  document.getElementById("dr-id").value = d.id;
  document.getElementById("dr-text").value = d.question_text;
  const map = Object.fromEntries(d.options.map((o) => [o.label, o.text]));
  document.getElementById("dr-a").value = map.A || "";
  document.getElementById("dr-b").value = map.B || "";
  document.getElementById("dr-c").value = map.C || "";
  document.getElementById("dr-d").value = map.D || "";
  document.getElementById("dr-correct").value = d.correct_label;
  document.getElementById("dr-diff").value = d.difficulty;
  document.getElementById("dr-exp").value = d.explanation || "";
  openModal("draft-edit-modal");
};

document.getElementById("draft-edit-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("dr-id").value;
  try {
    await apiRequest(`/api/admin/ai/drafts/${id}`, {
      method: "PUT",
      role: "admin",
      body: {
        question_text: document.getElementById("dr-text").value.trim(),
        difficulty: document.getElementById("dr-diff").value,
        correct_label: document.getElementById("dr-correct").value,
        explanation: document.getElementById("dr-exp").value.trim(),
        options: [
          { label: "A", text: document.getElementById("dr-a").value.trim() },
          { label: "B", text: document.getElementById("dr-b").value.trim() },
          { label: "C", text: document.getElementById("dr-c").value.trim() },
          { label: "D", text: document.getElementById("dr-d").value.trim() },
        ],
      },
    });
    closeModal("draft-edit-modal");
    showToast("Draft updated.", "success");
    loadAIDrafts();
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.regenDraft = async function (id) {
  showToast("Regenerating question...", "info");
  try {
    await apiRequest(`/api/admin/ai/drafts/${id}/regenerate`, { method: "POST", role: "admin" });
    showToast("Question regenerated.", "success");
    loadAIDrafts();
  } catch (err) {
    showToast(err.message, "error");
  }
};

window.deleteDraft = async function (id) {
  try {
    await apiRequest(`/api/admin/ai/drafts/${id}`, { method: "DELETE", role: "admin" });
    showToast("Draft removed.", "success");
    loadAIDrafts();
  } catch (err) {
    showToast(err.message, "error");
  }
};

// =========================================================================
// 4. QUESTION BANK (with Pagination)
// =========================================================================
async function loadSubjects() {
  cachedSubjects = await apiRequest("/api/admin/subjects", { role: "admin" });
  const qbSel = document.getElementById("qb-subject-filter");
  const prev = qbSel.value;
  qbSel.innerHTML = `<option value="">All Subjects</option>` +
    cachedSubjects.map((s) => `<option value="${s.id}">${escapeHtml(s.name)}</option>`).join("");
  qbSel.value = prev;
  return cachedSubjects;
}

function renderQuestionsPage() {
  const tbody = document.getElementById("questions-tbody");
  if (!cachedQuestions.length) {
    tbody.innerHTML = `<tr><td colspan="6">${Components.emptyState({ ico: "book", title: "No approved questions found", subtitle: "Add questions manually or approve AI drafts." })}</td></tr>`;
    document.getElementById("questions-pagination").innerHTML = "";
    return;
  }
  const start = (questionsPage - 1) * PAGE_SIZE;
  const slice = cachedQuestions.slice(start, start + PAGE_SIZE);
  tbody.innerHTML = slice.map((q) => `
    <tr>
      <td><strong>${escapeHtml(q.subject_name)}</strong><br/><span style="font-size:0.76rem;color:var(--text-light);">${escapeHtml(q.unit_name)} ${q.topic_name ? "› " + escapeHtml(q.topic_name) : ""}</span></td>
      <td style="max-width:440px;">${escapeHtml(q.question_text)}</td>
      <td><span class="badge ${q.difficulty === "Easy" ? "badge-success" : q.difficulty === "Hard" ? "badge-danger" : "badge-warning"}">${escapeHtml(q.difficulty)}</span></td>
      <td><strong style="color:var(--midnight);">${escapeHtml(q.correct_label)}</strong></td>
      <td><span class="badge badge-neutral">${escapeHtml(q.source)}</span></td>
      <td class="actions-cell">
        <button class="btn btn-outline btn-sm" onclick="editQuestion(${q.id})">${icon("edit", 13)} Edit</button>
        <button class="btn btn-danger-soft btn-sm" onclick="deleteQuestion(${q.id})">${icon("trash", 13)}</button>
      </td>
    </tr>
  `).join("");

  Components.pagination("questions-pagination", {
    page: questionsPage,
    pageSize: PAGE_SIZE,
    total: cachedQuestions.length,
    onPageChange: (p) => { questionsPage = p; renderQuestionsPage(); },
  });
}

async function loadQuestionBank() {
  document.getElementById("questions-tbody").innerHTML = Components.skeletonRows(6, 5);
  try {
    await loadSubjects();
    const p = new URLSearchParams();
    const search = document.getElementById("qb-search").value.trim();
    const subj = document.getElementById("qb-subject-filter").value;
    const diff = document.getElementById("qb-diff-filter").value;
    const src = document.getElementById("qb-source-filter").value;
    if (search) p.set("search", search);
    if (subj) p.set("subject_id", subj);
    if (diff) p.set("difficulty", diff);
    if (src) p.set("source", src);
    p.set("page_size", "500");

    const data = await apiRequest(`/api/admin/questions?${p.toString()}`, { role: "admin" });
    cachedQuestions = data.items || [];
    questionsPage = 1;
    renderQuestionsPage();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("qb-filter-btn").addEventListener("click", loadQuestionBank);
document.getElementById("open-add-question-btn").addEventListener("click", () => {
  document.getElementById("question-modal-title").textContent = "Add Question to Bank";
  document.getElementById("question-form").reset();
  document.getElementById("q-edit-id").value = "";
  openModal("question-modal");
});

window.editQuestion = function (id) {
  const q = cachedQuestions.find((x) => x.id === id);
  if (!q) return;
  document.getElementById("question-modal-title").textContent = "Edit Question";
  document.getElementById("q-edit-id").value = q.id;
  document.getElementById("q-subject").value = q.subject_name;
  document.getElementById("q-unit").value = q.unit_name || "";
  document.getElementById("q-topic").value = q.topic_name || "";
  document.getElementById("q-text").value = q.question_text;
  const map = Object.fromEntries(q.options.map((o) => [o.option_label, o.option_text]));
  document.getElementById("q-opt-a").value = map.A || "";
  document.getElementById("q-opt-b").value = map.B || "";
  document.getElementById("q-opt-c").value = map.C || "";
  document.getElementById("q-opt-d").value = map.D || "";
  document.getElementById("q-correct").value = q.correct_label;
  document.getElementById("q-difficulty").value = q.difficulty;
  document.getElementById("q-explanation").value = q.explanation || "";
  openModal("question-modal");
};

document.getElementById("question-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const editId = document.getElementById("q-edit-id").value;
  const correct = document.getElementById("q-correct").value;
  const options = ["A", "B", "C", "D"].map((lbl) => ({
    option_label: lbl,
    option_text: document.getElementById(`q-opt-${lbl.toLowerCase()}`).value.trim(),
    is_correct: lbl === correct,
  }));
  const payload = {
    question_text: document.getElementById("q-text").value.trim(),
    unit_name: document.getElementById("q-unit").value.trim() || "General",
    difficulty: document.getElementById("q-difficulty").value,
    explanation: document.getElementById("q-explanation").value.trim(),
    options,
  };
  try {
    if (editId) {
      await apiRequest(`/api/admin/questions/${editId}`, { method: "PUT", role: "admin", body: payload });
      showToast("Question updated.", "success");
    } else {
      payload.subject_name = document.getElementById("q-subject").value.trim();
      payload.topic_name = document.getElementById("q-topic").value.trim() || "General";
      await apiRequest("/api/admin/questions", { method: "POST", role: "admin", body: payload });
      showToast("Question added to bank.", "success");
    }
    closeModal("question-modal");
    loadQuestionBank();
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.deleteQuestion = async function (id) {
  const ok = await confirmAction({ title: "Delete Question", message: "Remove this question from the Question Bank?", confirmText: "Delete", danger: true });
  if (!ok) return;
  try {
    await apiRequest(`/api/admin/questions/${id}`, { method: "DELETE", role: "admin" });
    showToast("Question deleted.", "success");
    loadQuestionBank();
  } catch (err) {
    showToast(err.message, "error");
  }
};

document.getElementById("import-questions-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = document.getElementById("import-questions-file").files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const res = await apiRequest("/api/admin/questions/import", { method: "POST", role: "admin", body: fd, isFormData: true });
    showToast(`Imported ${res.imported_count} question(s), skipped ${res.skipped_count}.`, "success");
    closeModal("import-questions-modal");
    loadQuestionBank();
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("export-questions-btn").addEventListener("click", () =>
  downloadFile("/api/admin/questions/export", "question_bank_export.xlsx", "admin").catch((e) => showToast(e.message, "error"))
);

// =========================================================================
// 5. QUIZ MANAGEMENT
// =========================================================================
async function loadQuizzes() {
  document.getElementById("quizzes-tbody").innerHTML = Components.skeletonRows(8, 3);
  try {
    cachedQuizzes = await apiRequest("/api/admin/quizzes", { role: "admin" });
    const tbody = document.getElementById("quizzes-tbody");
    if (!cachedQuizzes.length) {
      tbody.innerHTML = `<tr><td colspan="8">${Components.emptyState({ ico: "clipboard", title: "No quizzes created yet", subtitle: "Click \"+ Create New Quiz\" to build and schedule your first assessment." })}</td></tr>`;
      return;
    }
    tbody.innerHTML = cachedQuizzes.map((q) => {
      const stCls = q.availability_status === "available" ? "badge-success" : q.availability_status === "upcoming" ? "badge-info" : q.availability_status === "expired" ? "badge-danger" : "badge-neutral";
      return `
        <tr>
          <td>
            <strong>${escapeHtml(q.title)}</strong>
            ${!q.randomization_sufficient_for_200 ? `<br/><span style="font-size:0.74rem;color:var(--warning-dark);" title="${escapeHtml(q.randomization_note)}">${icon("alertTriangle", 12)} Pool ${q.pool_size}/${q.total_questions}</span>` : ""}
          </td>
          <td>${escapeHtml(q.subject_name)}</td>
          <td>${q.pool_size} / <strong>${q.total_questions}</strong></td>
          <td>${q.duration_minutes} min</td>
          <td>${q.max_marks}</td>
          <td>${q.completed_count} done <span style="color:var(--text-light);">(${q.average_percentage}%)</span></td>
          <td><span class="badge ${stCls}">${escapeHtml(q.availability_status)}</span></td>
          <td class="actions-cell">
            <button class="btn btn-outline btn-sm" onclick="toggleQuizPublish(${q.id})">${q.is_published ? "Unpublish" : "Publish"}</button>
            <button class="btn btn-danger-soft btn-sm" onclick="deleteQuiz(${q.id}, '${escapeHtml(q.title)}')">${icon("trash", 13)}</button>
          </td>
        </tr>
      `;
    }).join("");

    ["mon-quiz-filter", "res-quiz-filter"].forEach((selId) => {
      const sel = document.getElementById(selId);
      if (!sel) return;
      const cur = sel.value;
      sel.innerHTML = `<option value="">All Quizzes</option>` + cachedQuizzes.map((q) => `<option value="${q.id}">${escapeHtml(q.title)}</option>`).join("");
      sel.value = cur;
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

window.updateSelectedPoolCount = function () {
  document.getElementById("qz-selected-count").textContent = document.querySelectorAll(".qz-q-check:checked").length;
};

async function renderQuizPoolForSubject(subjectId) {
  const box = document.getElementById("qz-question-pool");
  box.innerHTML = `<div style="padding:14px;color:var(--text-muted);"><span class="spinner dark"></span> Loading approved questions...</div>`;
  try {
    const q = subjectId ? `?subject_id=${subjectId}&page_size=500` : `?page_size=500`;
    const data = await apiRequest(`/api/admin/questions${q}`, { role: "admin" });
    const list = data.items || [];
    if (!list.length) {
      box.innerHTML = Components.emptyState({ ico: "book", title: "No approved questions", subtitle: "Approve questions for this subject first." });
      window.updateSelectedPoolCount();
      return;
    }
    box.innerHTML = list.map((item) => `
      <label class="pool-q-row">
        <input type="checkbox" class="qz-q-check" value="${item.id}" checked onchange="updateSelectedPoolCount()" style="margin-top:3px;" />
        <span>
          <span class="badge ${item.difficulty === "Easy" ? "badge-success" : item.difficulty === "Hard" ? "badge-danger" : "badge-warning"}">${escapeHtml(item.difficulty)}</span>
          ${escapeHtml(item.question_text)}
        </span>
      </label>
    `).join("");
    window.updateSelectedPoolCount();
  } catch (err) {
    box.innerHTML = `<div style="color:var(--danger);padding:12px;">${escapeHtml(err.message)}</div>`;
  }
}

document.getElementById("open-create-quiz-btn").addEventListener("click", async () => {
  await loadSubjects();
  document.getElementById("quiz-form").reset();
  document.getElementById("qz-edit-id").value = "";
  const subjSel = document.getElementById("qz-subject");
  if (!cachedSubjects.length) {
    showToast("Add at least one subject with approved questions first.", "warning");
    return;
  }
  subjSel.innerHTML = cachedSubjects.map((s) => `<option value="${s.id}">${escapeHtml(s.name)}</option>`).join("");
  await renderQuizPoolForSubject(subjSel.value);
  openModal("quiz-modal");
});

document.getElementById("qz-subject").addEventListener("change", (e) => renderQuizPoolForSubject(e.target.value));
document.getElementById("qz-select-all-btn").addEventListener("click", () => {
  const checks = [...document.querySelectorAll(".qz-q-check")];
  const all = checks.every((c) => c.checked);
  checks.forEach((c) => (c.checked = !all));
  window.updateSelectedPoolCount();
});

document.getElementById("quiz-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const qIds = [...document.querySelectorAll(".qz-q-check:checked")].map((c) => Number(c.value));
  const totalQ = parseInt(document.getElementById("qz-total-q").value, 10);
  if (qIds.length < totalQ) return showToast(`Select at least ${totalQ} question(s) from the pool.`, "warning");
  const fromVal = document.getElementById("qz-from").value;
  const untilVal = document.getElementById("qz-until").value;
  const body = {
    title: document.getElementById("qz-title").value.trim(),
    subject_id: Number(document.getElementById("qz-subject").value),
    description: document.getElementById("qz-desc").value.trim(),
    question_ids: qIds,
    total_questions: totalQ,
    duration_minutes: parseInt(document.getElementById("qz-duration").value, 10),
    max_marks: parseFloat(document.getElementById("qz-marks").value),
    negative_marks: parseFloat(document.getElementById("qz-neg").value || "0"),
    pass_percentage: parseFloat(document.getElementById("qz-pass").value || "40"),
    available_from: fromVal ? new Date(fromVal).toISOString() : null,
    available_until: untilVal ? new Date(untilVal).toISOString() : null,
    is_published: document.getElementById("qz-published").checked,
    randomize_questions: document.getElementById("qz-rand-q").checked,
    randomize_options: document.getElementById("qz-rand-o").checked,
    allow_review: document.getElementById("qz-review").checked,
    allow_retakes: document.getElementById("qz-retake").checked,
    assign_to_all: true,
  };
  try {
    const res = await apiRequest("/api/admin/quizzes", { method: "POST", role: "admin", body });
    closeModal("quiz-modal");
    showToast(`Quiz "${res.title}" created! ${res.randomization_note}`, "success", 5500);
    loadQuizzes();
  } catch (err) {
    showToast(err.message, "error");
  }
});

window.toggleQuizPublish = async function (id) {
  try {
    const res = await apiRequest(`/api/admin/quizzes/${id}/toggle-publish`, { method: "PATCH", role: "admin" });
    showToast(`Quiz ${res.is_published ? "published" : "unpublished"}.`, "success");
    loadQuizzes();
  } catch (err) {
    showToast(err.message, "error");
  }
};

window.deleteQuiz = async function (id, title) {
  const ok = await confirmAction({ title: "Delete Quiz", message: `Delete "${title}" and all its attempts and results?`, confirmText: "Delete Quiz", danger: true });
  if (!ok) return;
  try {
    await apiRequest(`/api/admin/quizzes/${id}`, { method: "DELETE", role: "admin" });
    showToast("Quiz deleted.", "success");
    loadQuizzes();
  } catch (err) {
    showToast(err.message, "error");
  }
};

// =========================================================================
// 6. LIVE QUIZ MONITORING
// =========================================================================
async function loadMonitoring() {
  try {
    const qid = document.getElementById("mon-quiz-filter").value;
    const url = qid ? `/api/admin/monitoring/live?quiz_id=${qid}` : "/api/admin/monitoring/live";
    const data = await apiRequest(url, { role: "admin" });
    const s = data.summary;
    document.getElementById("mon-kpis").innerHTML = [
      Components.kpiCard({ label: "Active Now", value: s.in_progress, sub: "In-progress attempts", ico: "activity", tone: "green", valueColor: "var(--success-dark)" }),
      Components.kpiCard({ label: "Submitted (24h)", value: s.submitted_24h, sub: "Completed sessions", ico: "checkCircle", tone: "blue" }),
      Components.kpiCard({ label: "Pending Auto-Submit", value: s.expired_pending, sub: "Expired timer awaiting sync", ico: "clock", tone: "amber" }),
      Components.kpiCard({ label: "Polling Interval", value: "15s", sub: "Real-time refresh active", ico: "refresh", tone: "sky" }),
    ].join("");

    const tbody = document.getElementById("mon-tbody");
    if (!data.attempts.length) {
      tbody.innerHTML = `<tr><td colspan="7">${Components.emptyState({ ico: "activity", title: "No live or recent attempts", subtitle: "Student quiz sessions appear here automatically once started." })}</td></tr>`;
      return;
    }
    tbody.innerHTML = data.attempts.map((a) => `
      <tr>
        <td><strong>${escapeHtml(a.student_name)}</strong><br/><code>${escapeHtml(a.student_code)}</code></td>
        <td>${escapeHtml(a.department)} &bull; ${escapeHtml(a.section)}</td>
        <td>${escapeHtml(a.quiz_title)}</td>
        <td><strong>${a.answered_count}</strong> / ${a.total_questions}</td>
        <td style="font-variant-numeric:tabular-nums;">${a.status === "in_progress" ? `<strong>${formatDuration(a.remaining_seconds)}</strong>` : "—"}</td>
        <td><span class="badge ${a.status === "in_progress" ? "badge-warning" : "badge-success"}">${a.status === "in_progress" ? '<span class="status-dot pulse"></span>' : ""}${escapeHtml(a.status)}</span></td>
        <td style="font-size:0.8rem;color:var(--text-light);">${a.last_saved_at ? formatDate(a.last_saved_at) : "—"}</td>
      </tr>
    `).join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("refresh-mon-btn").addEventListener("click", loadMonitoring);
document.getElementById("mon-quiz-filter").addEventListener("change", loadMonitoring);

// =========================================================================
// 7. RESULTS & ANALYTICS (with Pagination)
// =========================================================================
function buildResultFilterQuery() {
  const p = new URLSearchParams();
  const s = document.getElementById("res-search").value.trim();
  const qid = document.getElementById("res-quiz-filter").value;
  const dept = document.getElementById("res-dept-filter").value;
  const yr = document.getElementById("res-year-filter").value;
  const sec = document.getElementById("res-sec-filter").value;
  if (s) p.set("search", s);
  if (qid) p.set("quiz_id", qid);
  if (dept) p.set("department", dept);
  if (yr) p.set("year", yr);
  if (sec) p.set("section", sec);
  return p.toString();
}

function renderResultsPage() {
  const tbody = document.getElementById("admin-results-tbody");
  if (!cachedResults.length) {
    tbody.innerHTML = `<tr><td colspan="8">${Components.emptyState({ ico: "chart", title: "No matching results", subtitle: "Try clearing filters or waiting for student submissions." })}</td></tr>`;
    document.getElementById("results-pagination").innerHTML = "";
    return;
  }
  const start = (resultsPage - 1) * PAGE_SIZE;
  const slice = cachedResults.slice(start, start + PAGE_SIZE);
  tbody.innerHTML = slice.map((r) => `
    <tr>
      <td><strong>${escapeHtml(r.student_name)}</strong><br/><code>${escapeHtml(r.student_code)}</code></td>
      <td>${escapeHtml(r.department)} / ${escapeHtml(r.year)} / ${escapeHtml(r.section)}</td>
      <td>${escapeHtml(r.quiz_title)}</td>
      <td><strong>${r.obtained_marks}</strong> / ${r.total_marks}</td>
      <td><strong>${r.percentage}%</strong></td>
      <td>${r.passed ? `<span class="badge badge-success">Pass</span>` : `<span class="badge badge-danger">Fail</span>`}</td>
      <td style="font-size:0.79rem;color:var(--text-light);">${formatDate(r.completed_at)}</td>
      <td><button class="btn btn-outline btn-sm" onclick="openAdminReview(${r.result_id})">Review</button></td>
    </tr>
  `).join("");

  Components.pagination("results-pagination", {
    page: resultsPage,
    pageSize: PAGE_SIZE,
    total: cachedResults.length,
    onPageChange: (p) => { resultsPage = p; renderResultsPage(); },
  });
}

async function loadResultsAnalytics() {
  document.getElementById("admin-results-tbody").innerHTML = Components.skeletonRows(8, 4);
  try {
    if (!cachedQuizzes.length) await loadQuizzes();
    const qs = buildResultFilterQuery();
    const data = await apiRequest(`/api/admin/results${qs ? "?" + qs : ""}`, { role: "admin" });
    const st = data.stats;
    document.getElementById("res-kpis").innerHTML = [
      Components.kpiCard({ label: "Total Attempts", value: st.total_attempts, sub: `${st.pass_count} pass • ${st.fail_count} fail`, ico: "clipboard", tone: "blue" }),
      Components.kpiCard({ label: "Average Score", value: `${st.average_percentage}%`, sub: `Pass rate: ${st.pass_rate}%`, ico: "chart", tone: "sky" }),
      Components.kpiCard({ label: "Highest Score", value: `${st.highest_percentage}%`, sub: "Top performance", ico: "award", tone: "green", valueColor: "var(--success-dark)" }),
      Components.kpiCard({ label: "Lowest Score", value: `${st.lowest_percentage}%`, sub: "Needs support", ico: "alertTriangle", tone: "red", valueColor: "var(--danger-dark)" }),
    ].join("");

    const b = data.charts.score_buckets;
    Components.barChart("res-buckets-chart", [
      { label: "0–39%", value: b["0-39"], cls: "hard" },
      { label: "40–59%", value: b["40-59"], cls: "medium" },
      { label: "60–79%", value: b["60-79"], cls: "" },
      { label: "80–100%", value: b["80-100"], cls: "easy" },
    ], (i) => i.cls);

    Components.barChart("res-quiz-chart", (data.charts.quiz_comparison || []).map((x) => ({
      label: x.quiz_title,
      value: x.average,
      display: `${x.average}%`,
    })));

    cachedResults = data.items || [];
    resultsPage = 1;
    renderResultsPage();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("res-filter-btn").addEventListener("click", loadResultsAnalytics);
document.getElementById("res-export-excel-btn").addEventListener("click", () => {
  const qs = buildResultFilterQuery();
  downloadFile(`/api/admin/reports/results/excel${qs ? "?" + qs : ""}`, "quiz_results_report.xlsx", "admin").catch((e) => showToast(e.message, "error"));
});
document.getElementById("res-export-pdf-btn").addEventListener("click", () => {
  const qs = buildResultFilterQuery();
  downloadFile(`/api/admin/reports/results/pdf${qs ? "?" + qs : ""}`, "quiz_results_report.pdf", "admin").catch((e) => showToast(e.message, "error"));
});

window.openAdminReview = async function (resultId) {
  try {
    const data = await apiRequest(`/api/admin/results/${resultId}`, { role: "admin" });
    const s = data.summary;
    document.getElementById("review-modal-body").innerHTML = `
      <div style="background:var(--surface-alt);border:1px solid var(--border);padding:16px;border-radius:var(--radius-sm);margin-bottom:16px;font-size:0.9rem;">
        <strong>${escapeHtml(s.student_name)}</strong> (<code>${escapeHtml(s.student_code)}</code>) &bull; ${escapeHtml(s.quiz_title)}<br/>
        Score: <strong>${s.obtained_marks}/${s.total_marks} (${s.percentage}%)</strong> &bull;
        Correct: ${s.correct_answers} &bull; Incorrect: ${s.incorrect_answers} &bull; Unanswered: ${s.unanswered_questions}
      </div>
      ${data.review.map((item) => `
        <div class="review-item ${item.is_correct ? "correct" : (!item.selected_option_text ? "unanswered" : "incorrect")}">
          <strong>Q${item.number}. ${escapeHtml(item.question_text)}</strong>
          <div style="font-size:0.85rem;margin-top:8px;color:var(--text-secondary);">
            <div><strong>Selected:</strong> ${escapeHtml(item.selected_option_text || "Not answered")}</div>
            <div style="color:var(--success-dark);"><strong>Correct:</strong> ${escapeHtml(item.correct_option_text)}</div>
            ${item.explanation ? `<div class="draft-explanation" style="margin-top:8px;"><strong>Explanation:</strong> ${escapeHtml(item.explanation)}</div>` : ""}
          </div>
        </div>
      `).join("")}
    `;
    document.getElementById("review-modal-pdf-btn").onclick = () =>
      downloadFile(`/api/admin/results/${resultId}/pdf`, `result_review_${resultId}.pdf`, "admin").catch((e) => showToast(e.message, "error"));
    openModal("review-modal");
  } catch (err) {
    showToast(err.message, "error");
  }
};

// =========================================================================
// 8. REPORTS
// =========================================================================
document.getElementById("rep-results-excel").addEventListener("click", () =>
  downloadFile("/api/admin/reports/results/excel", "quiz_results_report.xlsx", "admin").catch((e) => showToast(e.message, "error"))
);
document.getElementById("rep-results-pdf").addEventListener("click", () =>
  downloadFile("/api/admin/reports/results/pdf", "quiz_results_report.pdf", "admin").catch((e) => showToast(e.message, "error"))
);
document.getElementById("rep-students-excel").addEventListener("click", () =>
  downloadFile("/api/admin/students/export", "students_export.xlsx", "admin").catch((e) => showToast(e.message, "error"))
);
document.getElementById("rep-questions-excel").addEventListener("click", () =>
  downloadFile("/api/admin/questions/export", "question_bank_export.xlsx", "admin").catch((e) => showToast(e.message, "error"))
);

// =========================================================================
// 9. SETTINGS
// =========================================================================
async function loadSettings() {
  try {
    const data = await apiRequest("/api/admin/settings", { role: "admin" });
    const s = data.settings;
    document.getElementById("set-institution").value = s.institution_name || "";
    document.getElementById("set-instructions").value = s.default_quiz_instructions || "";
    document.getElementById("set-pass-pct").value = s.default_pass_percentage || "40";
    document.getElementById("set-ai-lang").value = s.ai_default_language || "English";

    const info = data.system_info;
    document.getElementById("sys-info-box").innerHTML = `
      <div class="schedule-item"><div><strong>Database Backend</strong><span>${escapeHtml(info.database_backend)}</span></div><span class="badge badge-success">Connected</span></div>
      <div class="schedule-item"><div><strong>DB Connection Pool</strong><span>Pool Size: ${escapeHtml(info.pool_size)}</span></div><span class="badge badge-neutral">SQLAlchemy</span></div>
      <div class="schedule-item"><div><strong>Redis Cache &amp; Rate Limit</strong><span>${info.redis_enabled ? "Redis cluster active" : "In-process fallback"}</span></div><span class="badge ${info.redis_enabled ? "badge-success" : "badge-info"}">${info.redis_enabled ? "Enabled" : "Fallback"}</span></div>
      <div class="schedule-item"><div><strong>Google Gemini API</strong><span>Backend environment variable</span></div><span class="badge ${info.ai_gemini_configured ? "badge-success" : "badge-neutral"}">${info.ai_gemini_configured ? "Configured" : "Not Set"}</span></div>
      <div class="schedule-item"><div><strong>OpenAI-Compatible API</strong><span>Backend environment variable</span></div><span class="badge ${info.ai_openai_configured ? "badge-success" : "badge-neutral"}">${info.ai_openai_configured ? "Configured" : "Not Set"}</span></div>
    `;
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const body = {
      institution_name: document.getElementById("set-institution").value.trim(),
      default_quiz_instructions: document.getElementById("set-instructions").value.trim(),
      default_pass_percentage: document.getElementById("set-pass-pct").value.trim(),
      ai_default_language: document.getElementById("set-ai-lang").value.trim(),
    };
    const curr = document.getElementById("set-pw-curr").value;
    const nw = document.getElementById("set-pw-new").value;
    if (nw) {
      body.change_admin_password_current = curr;
      body.change_admin_password_new = nw;
    }
    const res = await apiRequest("/api/admin/settings", { method: "PUT", role: "admin", body });
    document.getElementById("set-pw-curr").value = "";
    document.getElementById("set-pw-new").value = "";
    showToast(res.password_changed ? "Settings & admin password updated!" : "Settings saved!", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

// Boot
hydrateIcons();
loadDashboard();

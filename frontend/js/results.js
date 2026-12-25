/* ==========================================================================
   Student Results & Optional Review Page Controller
   100% wired to /api/student/results/{id} and /pdf.
   ========================================================================== */
if (!Auth.requireRole("student")) throw new Error("Not authenticated");

const resultId = new URLSearchParams(window.location.search).get("id");
if (!resultId) {
  window.location.replace("student-dashboard.html");
}

async function loadResult() {
  try {
    const data = await apiRequest(`/api/student/results/${resultId}`, { role: "student" });
    const s = data.summary;

    document.getElementById("summary-card").innerHTML = `
      <div class="result-hero">
        <div style="flex:1;min-width:240px;">
          <span class="badge ${s.passed ? "badge-success" : "badge-danger"}" style="font-size:0.82rem;padding:5px 12px;">
            ${icon(s.passed ? "checkCircle" : "xCircle", 14)}
            ${s.passed ? "PASSED" : "NEEDS IMPROVEMENT"}
          </span>
          <h1 style="font-size:1.65rem;color:var(--midnight);margin-top:10px;">${escapeHtml(s.quiz_title)}</h1>
          <p style="color:var(--text-muted);font-size:0.89rem;margin-top:6px;">
            <strong>${escapeHtml(s.student_name)}</strong> (<code>${escapeHtml(s.student_code)}</code>)
            &bull; Completed ${escapeHtml(s.completed_at)}
            ${s.auto_submitted ? " &bull; <em>Auto-submitted on timer expiry</em>" : ""}
          </p>
          <div style="margin-top:10px;font-size:0.95rem;color:var(--text-secondary);">
            Total Marks Obtained: <strong style="color:var(--midnight);font-size:1.1rem;">${s.obtained_marks} / ${s.total_marks}</strong>
          </div>
        </div>
        ${Components.scoreRing(s.percentage, s.passed)}
      </div>

      <div class="kpi-grid" style="margin-bottom:0;">
        ${Components.kpiCard({ label: "Total Questions", value: s.total_questions, ico: "clipboard", tone: "blue" })}
        ${Components.kpiCard({ label: "Correct Answers", value: s.correct_answers, ico: "checkCircle", tone: "green", valueColor: "var(--success-dark)" })}
        ${Components.kpiCard({ label: "Incorrect Answers", value: s.incorrect_answers, ico: "xCircle", tone: "red", valueColor: "var(--danger-dark)" })}
        ${Components.kpiCard({ label: "Unanswered", value: s.unanswered_questions, ico: "clock", tone: "sky" })}
      </div>
    `;

    const pdfBtn = document.getElementById("download-pdf-btn");
    pdfBtn.style.display = "inline-flex";
    pdfBtn.innerHTML = `${icon("download", 14)} Download PDF`;
    pdfBtn.onclick = async () => {
      try {
        await downloadFile(`/api/student/results/${resultId}/pdf`, `quiz_result_${resultId}.pdf`, "student");
        showToast("PDF report downloaded.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    };

    if (s.allow_review && data.review && data.review.length) {
      document.getElementById("review-section").style.display = "block";
      document.getElementById("review-list").innerHTML = data.review.map((item) => {
        const cls = item.is_correct ? "correct" : (!item.selected_option_text ? "unanswered" : "incorrect");
        const statusText = item.is_correct ? "Correct" : (!item.selected_option_text ? "Unanswered" : "Incorrect");
        const badgeCls = item.is_correct ? "badge-success" : (!item.selected_option_text ? "badge-neutral" : "badge-danger");
        return `
          <div class="review-item ${cls}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
              <div style="display:flex;gap:8px;align-items:center;">
                <span class="badge badge-primary">Q${item.number}</span>
                <span class="badge badge-neutral">${escapeHtml(item.difficulty)}</span>
              </div>
              <span class="badge ${badgeCls}">${statusText}</span>
            </div>
            <p style="font-family:var(--font-display);font-weight:700;font-size:1rem;color:var(--midnight);margin-bottom:12px;line-height:1.45;">${escapeHtml(item.question_text)}</p>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px;margin-bottom:10px;">
              ${(item.options || []).map((o) => {
                const oCls = o.is_correct ? "is-correct" : (o.is_selected && !o.is_correct ? "is-wrong-pick" : "");
                const tag = o.is_correct ? "Correct" : (o.is_selected ? "Your pick" : "");
                return `
                  <div class="review-opt ${oCls}">
                    <span><strong>${escapeHtml(o.label)}.</strong> ${escapeHtml(o.text)}</span>
                    ${tag ? `<span style="font-size:0.72rem;font-weight:700;">${tag}</span>` : ""}
                  </div>
                `;
              }).join("")}
            </div>
            ${!item.selected_option_text ? `<div style="font-size:0.82rem;color:var(--text-light);margin-bottom:8px;">You did not answer this question.</div>` : ""}
            ${item.explanation ? `<div class="draft-explanation"><strong>Explanation:</strong> ${escapeHtml(item.explanation)}</div>` : ""}
          </div>
        `;
      }).join("");
    } else {
      const dis = document.getElementById("review-disabled-card");
      dis.style.display = "block";
      dis.innerHTML = Components.emptyState({
        ico: "lock",
        title: "Answer review is disabled",
        subtitle: "Your administrator has restricted viewing correct answers and explanations for this quiz.",
      });
    }
  } catch (err) {
    setAlert("res-alert", err.message, "danger");
    document.getElementById("summary-card").innerHTML = Components.emptyState({
      ico: "alertTriangle",
      title: "Unable to load result",
      subtitle: err.message,
    });
  }
}

loadResult();

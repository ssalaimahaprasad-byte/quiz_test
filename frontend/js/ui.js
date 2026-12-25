/* ==========================================================================
   Toast Notifications, Modals, Confirmation Dialogs & Alert Helpers
   ========================================================================== */

function showToast(message, type = "info", durationMs = 3600) {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    container.className = "toast-container";
    document.body.appendChild(container);
  }
  const icoName =
    type === "success" ? "checkCircle" :
    type === "error" ? "xCircle" :
    type === "warning" ? "alertTriangle" : "info";
  const icoHtml = typeof icon === "function" ? icon(icoName, 18) : "";

  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.innerHTML = `${icoHtml}<span style="flex:1;">${escapeHtml(message)}</span>`;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(8px)";
    el.style.transition = "all 0.22s ease";
    setTimeout(() => el.remove(), 240);
  }, durationMs);
}

function openModal(id) {
  const m = document.getElementById(id);
  if (m) m.classList.add("open");
}

function closeModal(id) {
  const m = document.getElementById(id);
  if (m) m.classList.remove("open");
}

// Close top-most open modal on Escape key or backdrop click
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    const openModals = document.querySelectorAll(".modal-backdrop.open");
    if (openModals.length) openModals[openModals.length - 1].classList.remove("open");
  }
});
document.addEventListener("click", (e) => {
  if (e.target.classList && e.target.classList.contains("modal-backdrop") && e.target.id !== "confirm-modal-dynamic") {
    e.target.classList.remove("open");
  }
});

function confirmAction({ title = "Confirm Action", message = "Are you sure?", confirmText = "Confirm", danger = false }) {
  return new Promise((resolve) => {
    let backdrop = document.getElementById("confirm-modal-dynamic");
    if (backdrop) backdrop.remove();
    backdrop = document.createElement("div");
    backdrop.id = "confirm-modal-dynamic";
    backdrop.className = "modal-backdrop open";
    const badgeIcon = typeof icon === "function"
      ? `<div style="width:40px;height:40px;border-radius:10px;display:inline-flex;align-items:center;justify-content:center;background:${danger ? "var(--danger-soft)" : "var(--royal-soft)"};color:${danger ? "var(--danger-dark)" : "var(--royal)"};flex-shrink:0;">${icon(danger ? "alertTriangle" : "info", 20)}</div>`
      : "";
    backdrop.innerHTML = `
      <div class="modal" style="max-width:440px;">
        <div style="display:flex;gap:14px;align-items:flex-start;">
          ${badgeIcon}
          <div style="flex:1;">
            <h3 class="card-title" style="margin-bottom:6px;">${escapeHtml(title)}</h3>
            <p style="color:var(--text-muted);font-size:0.9rem;line-height:1.5;">${escapeHtml(message)}</p>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline" id="cfm-cancel">Cancel</button>
          <button type="button" class="btn ${danger ? "btn-danger" : "btn-primary"}" id="cfm-ok">${escapeHtml(confirmText)}</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    const done = (val) => { backdrop.remove(); resolve(val); };
    backdrop.querySelector("#cfm-cancel").onclick = () => done(false);
    backdrop.querySelector("#cfm-ok").onclick = () => done(true);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) done(false); });
  });
}

function setAlert(id, message, type = "danger") {
  const el = document.getElementById(id);
  if (!el) return;
  if (!message) {
    el.className = "alert";
    el.innerHTML = "";
    return;
  }
  const icoName =
    type === "success" ? "checkCircle" :
    type === "warning" ? "alertTriangle" :
    type === "info" ? "info" : "xCircle";
  const icoHtml = typeof icon === "function" ? icon(icoName, 17) : "";
  el.className = `alert alert-${type} show`;
  el.innerHTML = `${icoHtml}<span>${escapeHtml(message)}</span>`;
}

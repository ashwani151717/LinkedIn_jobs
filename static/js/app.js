const state = {
  status: null,
  queue: [],
  editingId: null,
  keywords: [],
};

const titles = {
  collect: ["Collect recruiter emails", "Build a LinkedIn search, paste the results page or emails, then send your resume from Gmail."],
  queue: ["Review queue", "Check each recruiter email and template before Gmail sends your resume."],
  history: ["Application history", "Track every extracted email and whether the resume was sent."],
  settings: ["Settings", "Connect Gmail, upload your resume, and edit the application template."],
};

function $(id) {
  return document.getElementById(id);
}

function showFlash(message, isError = false) {
  const flash = $("flash");
  flash.hidden = !message;
  flash.textContent = message || "";
  flash.classList.toggle("error", Boolean(isError));
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || "Request failed.");
  }
  return data;
}

function setView(view) {
  showFlash("");
  document.querySelectorAll(".view").forEach((section) => {
    const active = section.id === `view-${view}`;
    section.classList.toggle("is-active", active);
    section.hidden = !active;
  });
  document.querySelectorAll(".nav-btn").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.view === view);
  });
  $("viewTitle").textContent = titles[view][0];
  $("viewSubtitle").textContent = titles[view][1];
  if (view === "queue") loadQueue("pending");
  if (view === "history") loadHistory();
  if (view === "settings") updateTemplatePreview();
}

function parseKeywords(value) {
  return (value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function keywordsValue() {
  return state.keywords.join(", ");
}

function renderKeywordChips() {
  const wrap = $("keywordChips");
  if (!state.keywords.length) {
    wrap.innerHTML = `<p class="help">Add at least one job keyword.</p>`;
    return;
  }
  wrap.innerHTML = state.keywords.map((keyword, index) => `
    <span class="chip">
      ${keyword}
      <button type="button" data-index="${index}" aria-label="Remove ${keyword}">×</button>
    </span>
  `).join("");
}

function buildLinkedInUrl() {
  const query = state.keywords.join(" OR ").trim() || "devops hiring";
  const params = new URLSearchParams();
  params.set("keywords", query);
  params.set("origin", "FACETED_SEARCH");
  const timing = $("datePosted").value;
  if (timing && timing !== "any") {
    params.set("datePosted", JSON.stringify([timing]));
  }
  return `https://www.linkedin.com/search/results/content/?${params.toString()}`;
}

function applyGeneratedLink() {
  const url = buildLinkedInUrl();
  $("linkedinUrl").value = url;
  $("openLinkedIn").href = url;
  return url;
}

function currentTemplateValues() {
  return {
    full_name: $("templateFullName").value || $("fullName").value || "",
    phone: $("templatePhone").value || $("phone").value || "",
    job_title: $("templateJobTitle").value || $("profileJobTitle").value || "DevOps Engineer",
    company: "your team",
    recruiter_email: "recruiter@company.com",
  };
}

function renderTemplate(template, values) {
  return (template || "").replace(/\{\{(\w+)\}\}/g, (_, key) => values[key] || "");
}

function updateTemplatePreview() {
  const values = currentTemplateValues();
  $("templatePreviewSubject").textContent = renderTemplate($("subjectTemplate").value, values);
  $("templatePreviewBody").textContent = renderTemplate($("bodyTemplate").value, values);
}

function syncDetailFields(source) {
  const jobTitle = source.job_title || "";
  const fullName = source.full_name || "";
  const phone = source.phone || "";
  $("profileJobTitle").value = jobTitle;
  $("fullName").value = fullName;
  $("phone").value = phone;
  $("templateJobTitle").value = jobTitle;
  $("templateFullName").value = fullName;
  $("templatePhone").value = phone;
}

function fillSettings(settings) {
  state.keywords = parseKeywords(settings.keywords);
  renderKeywordChips();
  $("datePosted").value = settings.date_posted || "past-24h";
  $("linkedinUrl").value = settings.linkedin_url || buildLinkedInUrl();
  $("openLinkedIn").href = $("linkedinUrl").value || "#";
  $("dailyLimit").value = settings.daily_limit || "25";
  $("subjectTemplate").value = settings.subject_template || "";
  $("bodyTemplate").value = settings.body_template || "";
  syncDetailFields(settings);
  updateTemplatePreview();
}

function renderStatus(payload) {
  state.status = payload;
  fillSettings(payload.settings);
  $("statPending").textContent = payload.stats.pending;
  $("statToday").textContent = payload.stats.sent_today;
  $("statSent").textContent = payload.stats.sent;
  $("gmailState").textContent = payload.gmail_connected ? payload.gmail_email || "Connected" : "Not connected";
  $("resumeState").textContent = payload.resume_uploaded ? payload.resume_filename : "Not uploaded";
  $("gmailDetail").textContent = payload.gmail_connected
    ? `Connected as ${payload.gmail_email || "your Gmail account"}.`
    : payload.credentials_configured
      ? "Gmail is not connected."
      : "Add credentials.json, then connect Gmail.";
  $("resumeDetail").textContent = payload.resume_uploaded
    ? `Current resume: ${payload.resume_filename}`
    : "No resume uploaded.";
}

function badge(status) {
  return `<span class="badge ${status}">${status}</span>`;
}

function renderQueue(items) {
  const body = $("queueBody");
  const pending = items.filter((item) => item.status === "pending" || item.status === "failed");
  state.queue = pending;
  if (!pending.length) {
    body.innerHTML = `<tr><td colspan="6">No pending applications. Paste LinkedIn posts or recruiter emails first.</td></tr>`;
    return;
  }
  body.innerHTML = pending.map((item) => `
    <tr>
      <td data-label="Send"><input type="checkbox" class="queue-check" value="${item.id}" aria-label="Select ${item.recruiter_email}"></td>
      <td data-label="Recruiter email">${item.recruiter_email}</td>
      <td data-label="Role">${item.job_title || ""}</td>
      <td data-label="Company">${item.company || "—"}</td>
      <td data-label="Status">${badge(item.status)}</td>
      <td data-label="Actions">
        <button class="btn btn-ghost preview-btn" type="button" data-id="${item.id}">Preview</button>
        <button class="btn btn-ghost delete-btn" type="button" data-id="${item.id}">Remove</button>
      </td>
    </tr>
  `).join("");
}

function renderHistory(items) {
  const body = $("historyBody");
  if (!items.length) {
    body.innerHTML = `<tr><td colspan="5">No applications yet.</td></tr>`;
    return;
  }
  body.innerHTML = items.map((item) => `
    <tr>
      <td data-label="Recruiter email">${item.recruiter_email}</td>
      <td data-label="Role">${item.job_title || ""}</td>
      <td data-label="Status">${badge(item.status)}</td>
      <td data-label="Sent at">${item.sent_at || "—"}</td>
      <td data-label="Details">${item.error || item.snippet || ""}</td>
    </tr>
  `).join("");
}

async function refreshStatus() {
  renderStatus(await api("/api/status"));
}

async function loadQueue() {
  const data = await api("/api/queue");
  renderQueue(data.items);
  $("statPending").textContent = data.stats.pending;
  $("statToday").textContent = data.stats.sent_today;
  $("statSent").textContent = data.stats.sent;
}

async function loadHistory() {
  const data = await api("/api/queue");
  renderHistory(data.items);
}

async function saveSettings(partial) {
  renderStatus(await api("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(partial),
  }));
}

function selectedIds() {
  return [...document.querySelectorAll(".queue-check:checked")].map((input) => Number(input.value));
}

function detailPayload() {
  return {
    job_title: $("templateJobTitle").value || $("profileJobTitle").value,
    full_name: $("templateFullName").value || $("fullName").value,
    phone: $("templatePhone").value || $("phone").value,
  };
}

document.querySelectorAll(".nav-btn").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});

$("addKeyword").addEventListener("click", () => {
  const value = $("keywordInput").value.trim();
  if (!value) return;
  if (!state.keywords.includes(value)) state.keywords.push(value);
  $("keywordInput").value = "";
  renderKeywordChips();
  applyGeneratedLink();
});

$("keywordInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    $("addKeyword").click();
  }
});

$("keywordChips").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-index]");
  if (!button) return;
  state.keywords.splice(Number(button.dataset.index), 1);
  renderKeywordChips();
  applyGeneratedLink();
});

$("datePosted").addEventListener("change", () => {
  applyGeneratedLink();
});

$("generateLink").addEventListener("click", async () => {
  const url = applyGeneratedLink();
  await saveSettings({
    keywords: keywordsValue(),
    date_posted: $("datePosted").value,
    linkedin_url: url,
  });
  showFlash("LinkedIn search link generated.");
});

$("loadSample").addEventListener("click", async () => {
  const data = await api("/api/sample", { method: "POST" });
  $("postText").value = data.text;
  showFlash("Sample LinkedIn paste loaded. Extract emails to see the queue.");
});

$("extractBtn").addEventListener("click", async () => {
  const button = $("extractBtn");
  button.disabled = true;
  try {
    const details = detailPayload();
    await saveSettings({
      ...details,
      keywords: keywordsValue(),
      date_posted: $("datePosted").value,
      linkedin_url: $("linkedinUrl").value,
    });
    const data = await api("/api/posts/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: $("postText").value, ...details }),
    });
    showFlash(`Found ${data.emails_found} emails. Added ${data.created.length}. Skipped ${data.skipped.length} duplicates.`);
    setView("queue");
  } catch (error) {
    showFlash(error.message, true);
  } finally {
    button.disabled = false;
  }
});

$("refreshQueue").addEventListener("click", () => loadQueue());

$("selectAll").addEventListener("change", (event) => {
  document.querySelectorAll(".queue-check").forEach((input) => {
    input.checked = event.target.checked;
  });
});

$("queueBody").addEventListener("click", async (event) => {
  const preview = event.target.closest(".preview-btn");
  const remove = event.target.closest(".delete-btn");
  if (preview) {
    const item = state.queue.find((row) => String(row.id) === preview.dataset.id);
    if (!item) return;
    state.editingId = item.id;
    $("editEmail").value = item.recruiter_email;
    $("editRole").value = item.job_title || "";
    $("editCompany").value = item.company || "";
    $("editSubject").value = item.subject || "";
    $("editBody").value = item.body || "";
    $("editSnippet").textContent = item.snippet || "";
    $("previewDialog").showModal();
  }
  if (remove) {
    await api(`/api/queue/${remove.dataset.id}`, { method: "DELETE" });
    await loadQueue();
    await refreshStatus();
  }
});

$("savePreview").addEventListener("click", async () => {
  if (!state.editingId) return;
  await api(`/api/queue/${state.editingId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      recruiter_email: $("editEmail").value,
      job_title: $("editRole").value,
      company: $("editCompany").value,
      subject: $("editSubject").value,
      body: $("editBody").value,
    }),
  });
  $("previewDialog").close();
  await loadQueue();
});

$("sendSelected").addEventListener("click", async () => {
  const ids = selectedIds();
  if (!ids.length) {
    showFlash("Select at least one application.", true);
    return;
  }
  const button = $("sendSelected");
  button.disabled = true;
  try {
    const data = await api("/api/queue/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
    const sent = data.results.filter((item) => item.status === "sent").length;
    const failed = data.results.filter((item) => item.status === "failed").length;
    showFlash(`Sent ${sent} applications. Failed ${failed}.`, failed > 0);
    await loadQueue();
    await refreshStatus();
  } catch (error) {
    showFlash(error.message, true);
  } finally {
    button.disabled = false;
  }
});

$("saveProfile").addEventListener("click", async () => {
  await saveSettings({
    full_name: $("fullName").value,
    phone: $("phone").value,
    job_title: $("profileJobTitle").value,
    daily_limit: $("dailyLimit").value,
  });
  showFlash("Profile saved.");
});

["templateJobTitle", "templateFullName", "templatePhone", "subjectTemplate", "bodyTemplate"].forEach((id) => {
  $(id).addEventListener("input", updateTemplatePreview);
});

$("saveTemplate").addEventListener("click", async () => {
  await saveSettings({
    ...detailPayload(),
    subject_template: $("subjectTemplate").value,
    body_template: $("bodyTemplate").value,
  });
  showFlash("Template saved.");
});

$("uploadResume").addEventListener("click", async () => {
  const file = $("resumeFile").files[0];
  if (!file) {
    showFlash("Choose a PDF resume first.", true);
    return;
  }
  const form = new FormData();
  form.append("resume", file);
  try {
    renderStatus(await api("/api/resume", { method: "POST", body: form }));
    showFlash("Resume uploaded.");
  } catch (error) {
    showFlash(error.message, true);
  }
});

$("disconnectGmail").addEventListener("click", async () => {
  renderStatus(await api("/api/gmail/disconnect", { method: "POST" }));
  showFlash("Gmail disconnected.");
});

refreshStatus()
  .then(() => {
    if (new URLSearchParams(location.search).get("gmail") === "connected") {
      showFlash("Gmail connected.");
      setView("settings");
    }
  })
  .catch((error) => showFlash(error.message, true));

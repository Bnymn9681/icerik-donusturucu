"use strict";

/**
 * İçerik Dönüştürücü ön yüz istemcisi.
 * Güvenlik notu: Modelden gelen hiçbir metin innerHTML ile işlenmez; yalnızca textContent kullanılır.
 */

const state = {
  config: null,
  lastSourceText: "",
  lastTone: "profesyonel",
  lastAudience: "",
  lastResponse: null,
  activePlatform: null,
  loadingTimer: null,
};

const els = {
  modelBadge: document.getElementById("model-badge"),
  apiKeyBanner: document.getElementById("api-key-banner"),
  sampleBtn: document.getElementById("sample-btn"),
  fileInput: document.getElementById("file-input"),
  fileChip: document.getElementById("file-chip"),
  fileName: document.getElementById("file-name"),
  clearFileBtn: document.getElementById("clear-file-btn"),
  sourceText: document.getElementById("source-text"),
  charCounter: document.getElementById("char-counter"),
  charHint: document.getElementById("char-hint"),
  toneSelect: document.getElementById("tone-select"),
  audienceInput: document.getElementById("audience-input"),
  formError: document.getElementById("form-error"),
  transformBtn: document.getElementById("transform-btn"),
  runMeta: document.getElementById("run-meta"),

  emptyState: document.getElementById("empty-state"),
  loadingState: document.getElementById("loading-state"),
  loadingStep: document.getElementById("loading-step"),
  errorState: document.getElementById("error-state"),
  errorStateTitle: document.getElementById("error-state-title"),
  errorStateMessage: document.getElementById("error-state-message"),
  resultsView: document.getElementById("results-view"),

  toneWarning: document.getElementById("tone-warning"),
  persistentWarning: document.getElementById("persistent-warning"),
  analysisCounts: document.getElementById("analysis-counts"),
  analysisMainMessage: document.getElementById("analysis-main-message"),
  analysisKeyPoints: document.getElementById("analysis-key-points"),
  analysisFacts: document.getElementById("analysis-facts"),

  platformTabs: document.getElementById("platform-tabs"),
  metricBadges: document.getElementById("metric-badges"),
  copyBtn: document.getElementById("copy-btn"),

  emailStructured: document.getElementById("email-structured"),
  emailSubject: document.getElementById("email-subject"),
  emailPreview: document.getElementById("email-preview"),
  emailBody: document.getElementById("email-body"),
  emailCta: document.getElementById("email-cta"),

  socialStructured: document.getElementById("social-structured"),
  socialText: document.getElementById("social-text"),
  socialHashtags: document.getElementById("social-hashtags"),

  auditBox: document.getElementById("audit-box"),
  auditBadge: document.getElementById("audit-badge"),
  auditRevisedTag: document.getElementById("audit-revised-tag"),
  auditNotes: document.getElementById("audit-notes"),
  auditWarning: document.getElementById("audit-warning"),
  auditClaimsWrap: document.getElementById("audit-claims-wrap"),
  auditClaimsList: document.getElementById("audit-claims-list"),

  regenInput: document.getElementById("regen-input"),
  regenBtn: document.getElementById("regen-btn"),
  regenStatus: document.getElementById("regen-status"),
};

function clearChildren(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function getLimits() {
  if (state.config && state.config.input_limits) {
    return state.config.input_limits;
  }
  return { min_chars: 200, max_chars: 15000 };
}

function getSelectedPlatforms() {
  const checked = document.querySelectorAll('input[name="platform"]:checked');
  return Array.from(checked).map((input) => input.value);
}

function showFormError(message) {
  if (!message) {
    els.formError.classList.add("hidden");
    els.formError.textContent = "";
    return;
  }
  els.formError.textContent = message;
  els.formError.classList.remove("hidden");
}

function setOutputView(viewName, errorTitle = "", errorMessage = "") {
  els.emptyState.classList.add("hidden");
  els.loadingState.classList.add("hidden");
  els.errorState.classList.add("hidden");
  els.resultsView.classList.add("hidden");

  if (viewName === "empty") {
    els.emptyState.classList.remove("hidden");
  } else if (viewName === "loading") {
    els.loadingState.classList.remove("hidden");
  } else if (viewName === "error") {
    els.errorStateTitle.textContent = errorTitle || "İşlem tamamlanamadı";
    els.errorStateMessage.textContent = errorMessage || "Beklenmeyen bir hata oluştu.";
    els.errorState.classList.remove("hidden");
  } else if (viewName === "results") {
    els.resultsView.classList.remove("hidden");
  }
}

function updateCharCounter() {
  const len = els.sourceText.value.trim().length;
  const { min_chars: minChars, max_chars: maxChars } = getLimits();
  els.charCounter.textContent = `${len.toLocaleString("tr-TR")} / ${maxChars.toLocaleString("tr-TR")}`;

  els.charCounter.classList.remove("valid", "invalid");
  if (len === 0) {
    els.charHint.textContent = `En az ${minChars}, en fazla ${maxChars.toLocaleString("tr-TR")} karakter`;
  } else if (len < minChars) {
    els.charCounter.classList.add("invalid");
    els.charHint.textContent = `En az ${minChars - len} karakter daha ekleyin`;
  } else if (len > maxChars) {
    els.charCounter.classList.add("invalid");
    els.charHint.textContent = `Üst sınırı ${(len - maxChars).toLocaleString("tr-TR")} karakter aştınız`;
  } else {
    els.charCounter.classList.add("valid");
    els.charHint.textContent = "Metin uzunluğu uygun";
  }
}

function startLoadingTicker() {
  const steps = [
    "1/3 Kaynak metin analiz ediliyor ve olgular çıkarılıyor...",
    "2/3 Seçilen platformlar için içerikler üretiliyor...",
    "3/3 Kaynak sadakati denetleniyor...",
  ];
  let idx = 0;
  els.loadingStep.textContent = steps[0];
  stopLoadingTicker();
  state.loadingTimer = window.setInterval(() => {
    idx = Math.min(idx + 1, steps.length - 1);
    els.loadingStep.textContent = steps[idx];
  }, 2400);
}

function stopLoadingTicker() {
  if (state.loadingTimer !== null) {
    window.clearInterval(state.loadingTimer);
    state.loadingTimer = null;
  }
}

async function loadConfig() {
  try {
    const res = await fetch("/api/config");
    if (!res.ok) throw new Error("Yapılandırma yüklenemedi");
    state.config = await res.json();

    els.modelBadge.textContent = `${state.config.model} · ${state.config.default_prompt_version}`;
    if (!state.config.api_key_configured) {
      els.apiKeyBanner.classList.remove("hidden");
    } else {
      els.apiKeyBanner.classList.add("hidden");
    }
    updateCharCounter();
  } catch (_err) {
    els.modelBadge.textContent = "Bağlantı hatası";
  }
}

async function handleFileUpload(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  showFormError("");

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/parse-file", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      showFormError(data.detail || "Dosya okunamadı.");
      els.fileInput.value = "";
      return;
    }
    els.sourceText.value = data.text || "";
    els.fileName.textContent = data.filename || file.name;
    els.fileChip.classList.remove("hidden");
    updateCharCounter();
  } catch (_err) {
    showFormError("Dosya yüklenirken sunucuya ulaşılamadı.");
  }
}

function clearUploadedFile() {
  els.fileInput.value = "";
  els.fileChip.classList.add("hidden");
  els.fileName.textContent = "";
}

function createBadge(text, variant = "") {
  const span = document.createElement("span");
  span.className = variant ? `badge ${variant}` : "badge";
  span.textContent = text;
  return span;
}

function renderAnalysis(analysis) {
  els.analysisMainMessage.textContent = analysis.main_message || "-";
  const pointCount = (analysis.key_points || []).length;
  const factCount = (analysis.facts || []).length;
  els.analysisCounts.textContent = `${pointCount} nokta · ${factCount} olgu`;

  clearChildren(els.analysisKeyPoints);
  (analysis.key_points || []).forEach((pt) => {
    const li = document.createElement("li");
    li.textContent = pt;
    els.analysisKeyPoints.appendChild(li);
  });

  clearChildren(els.analysisFacts);
  (analysis.facts || []).forEach((fact) => {
    const li = document.createElement("li");
    li.textContent = `[${fact.category}] ${fact.detail}`;
    els.analysisFacts.appendChild(li);
  });

  if (analysis.tone_conflict_warning) {
    els.toneWarning.textContent = `Ton uyarısı: ${analysis.tone_conflict_warning}`;
    els.toneWarning.classList.remove("hidden");
  } else {
    els.toneWarning.classList.add("hidden");
    els.toneWarning.textContent = "";
  }
}

function renderTabs(outputs) {
  clearChildren(els.platformTabs);
  const platformIds = Object.keys(outputs);

  platformIds.forEach((pId) => {
    const item = outputs[pId];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.role = "tab";
    btn.className = pId === state.activePlatform ? "tab-btn active" : "tab-btn";
    btn.setAttribute("aria-selected", pId === state.activePlatform ? "true" : "false");

    const dot = document.createElement("span");
    const isOk = item.audit && item.audit.is_faithful && (!item.audit.unsupported_claims || item.audit.unsupported_claims.length === 0);
    dot.className = isOk ? "tab-dot" : "tab-dot warn";
    btn.appendChild(dot);

    const labelNode = document.createTextNode(item.label || pId);
    btn.appendChild(labelNode);

    btn.addEventListener("click", () => {
      state.activePlatform = pId;
      renderTabs(state.lastResponse.outputs);
      renderActivePlatform();
    });
    els.platformTabs.appendChild(btn);
  });
}

function renderActivePlatform() {
  if (!state.lastResponse || !state.activePlatform) return;
  const item = state.lastResponse.outputs[state.activePlatform];
  if (!item) return;

  const platformRules = state.config && state.config.platforms ? state.config.platforms[item.platform] : null;
  const isShortSource = Boolean(state.lastResponse.analysis && state.lastResponse.analysis.is_short_source);

  // Metrik rozetleri
  clearChildren(els.metricBadges);
  if (item.platform === "email") {
    const subjLen = item.metrics.subject_char_count ?? 0;
    const maxSubj = platformRules ? platformRules.max_subject_chars : 60;
    els.metricBadges.appendChild(
      createBadge(`Konu: ${subjLen}/${maxSubj} kar.`, subjLen <= maxSubj ? "badge-ok" : "badge-warn")
    );

    const words = item.metrics.word_count;
    const minW = platformRules ? platformRules.min_words : 150;
    const maxW = platformRules ? platformRules.max_words : 300;
    const wordOk = words <= maxW && (words >= minW || isShortSource);
    els.metricBadges.appendChild(
      createBadge(`Gövde: ${words} kelime`, wordOk ? "badge-ok" : "badge-warn")
    );
    els.metricBadges.appendChild(createBadge(`Toplam: ${item.metrics.char_count} kar.`));
  } else {
    const chars = item.metrics.char_count;
    const minC = platformRules ? platformRules.min_chars : 0;
    const maxC = platformRules ? platformRules.max_chars : 1500;
    const charOk = chars <= maxC && (chars >= minC || isShortSource);
    els.metricBadges.appendChild(
      createBadge(`${chars} karakter`, charOk ? "badge-ok" : "badge-warn")
    );

    const tags = item.metrics.hashtag_count;
    const minH = platformRules ? platformRules.min_hashtags : 0;
    const maxH = platformRules ? platformRules.max_hashtags : 5;
    const tagOk = tags >= minH && tags <= maxH;
    els.metricBadges.appendChild(
      createBadge(`${tags} hashtag`, tagOk ? "badge-ok" : "badge-warn")
    );
  }

  // İçerik gövdesi (yalnızca textContent)
  if (item.platform === "email") {
    els.socialStructured.classList.add("hidden");
    els.emailStructured.classList.remove("hidden");
    els.emailSubject.textContent = item.content.subject || "";
    els.emailPreview.textContent = item.content.preview_text || "";
    els.emailBody.textContent = item.content.body || "";
    els.emailCta.textContent = item.content.cta || "";
  } else {
    els.emailStructured.classList.add("hidden");
    els.socialStructured.classList.remove("hidden");
    els.socialText.textContent = item.content.text || "";

    clearChildren(els.socialHashtags);
    (item.content.hashtags || []).forEach((tag) => {
      const chip = document.createElement("span");
      chip.className = "hashtag-pill";
      chip.textContent = tag;
      els.socialHashtags.appendChild(chip);
    });
  }

  // Sadakat Denetimi
  const claims = (item.audit && item.audit.unsupported_claims) || [];
  const faithful = Boolean(item.audit && item.audit.is_faithful && claims.length === 0);

  els.auditBox.classList.remove("faithful", "unfaithful");
  els.auditBox.classList.add(faithful ? "faithful" : "unfaithful");

  els.auditBadge.className = faithful ? "badge badge-ok" : "badge badge-warn";
  els.auditBadge.textContent = faithful
    ? "Sadakat Denetimi: Kaynağa Sadık"
    : "Sadakat Denetimi: Kontrol Gerekiyor";

  if (item.was_revised) {
    els.auditRevisedTag.classList.remove("hidden");
  } else {
    els.auditRevisedTag.classList.add("hidden");
  }

  els.auditNotes.textContent = (item.audit && item.audit.notes) || "";

  if (item.warning) {
    els.auditWarning.textContent = item.warning;
    els.auditWarning.classList.remove("hidden");
  } else {
    els.auditWarning.classList.add("hidden");
    els.auditWarning.textContent = "";
  }

  clearChildren(els.auditClaimsList);
  if (claims.length > 0) {
    claims.forEach((claim) => {
      const li = document.createElement("li");
      li.textContent = claim;
      els.auditClaimsList.appendChild(li);
    });
    els.auditClaimsWrap.classList.remove("hidden");
  } else {
    els.auditClaimsWrap.classList.add("hidden");
  }

  els.regenStatus.classList.add("hidden");
  els.regenStatus.textContent = "";
  els.copyBtn.textContent = "Kopyala";
}

function renderResults(response) {
  state.lastResponse = response;
  const platformIds = Object.keys(response.outputs || {});
  state.activePlatform = platformIds[0] || null;

  els.runMeta.textContent = `Model: ${response.model} · Prompt: ${response.prompt_version}`;
  els.runMeta.classList.remove("hidden");

  if (response.persistent_warning) {
    els.persistentWarning.textContent = response.persistent_warning;
    els.persistentWarning.classList.remove("hidden");
  } else {
    els.persistentWarning.classList.add("hidden");
    els.persistentWarning.textContent = "";
  }

  renderAnalysis(response.analysis);
  renderTabs(response.outputs || {});
  renderActivePlatform();
  setOutputView("results");
}

async function handleTransform() {
  showFormError("");
  const sourceText = els.sourceText.value.trim();
  const { min_chars: minChars, max_chars: maxChars } = getLimits();
  const platforms = getSelectedPlatforms();

  if (sourceText.length < minChars) {
    showFormError(`Kaynak metin en az ${minChars} karakter olmalıdır (şu an: ${sourceText.length}).`);
    return;
  }
  if (sourceText.length > maxChars) {
    showFormError(`Kaynak metin en fazla ${maxChars.toLocaleString("tr-TR")} karakter olabilir.`);
    return;
  }
  if (platforms.length === 0) {
    showFormError("Lütfen en az bir hedef platform seçin.");
    return;
  }

  const tone = els.toneSelect.value;
  const targetAudience = els.audienceInput.value.trim() || null;

  state.lastSourceText = sourceText;
  state.lastTone = tone;
  state.lastAudience = targetAudience || "";

  els.transformBtn.disabled = true;
  setOutputView("loading");
  startLoadingTicker();

  try {
    const res = await fetch("/api/transform", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_text: sourceText,
        platforms,
        tone,
        target_audience: targetAudience,
      }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setOutputView("error", "İçerik üretilemedi", data.detail || "Sunucu hatası oluştu.");
      return;
    }

    if (data.status === "invalid_input") {
      setOutputView(
        "error",
        "Metin içerik üretimi için uygun bulunmadı",
        data.invalid_reason || "Girilen metin yetersiz veya anlamsız görünüyor. Lütfen anlamlı bir kaynak metin girin."
      );
      return;
    }

    renderResults(data);
  } catch (_err) {
    setOutputView(
      "error",
      "Bağlantı hatası",
      "Sunucuya ulaşılamadı. Uygulamanın çalıştığından emin olup tekrar deneyin."
    );
  } finally {
    stopLoadingTicker();
    els.transformBtn.disabled = false;
  }
}

async function handleRegenerate() {
  if (!state.lastResponse || !state.activePlatform) return;
  const instruction = els.regenInput.value.trim();
  if (instruction.length < 2) {
    els.regenStatus.textContent = "Lütfen kısa bir düzenleme talimatı yazın.";
    els.regenStatus.classList.remove("hidden");
    return;
  }

  const platform = state.activePlatform;
  const currentItem = state.lastResponse.outputs[platform];

  els.regenBtn.disabled = true;
  els.regenStatus.textContent = "Seçili platform yeniden üretiliyor ve denetleniyor...";
  els.regenStatus.classList.remove("hidden");

  try {
    const res = await fetch("/api/regenerate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_text: state.lastSourceText,
        platform,
        instruction,
        tone: state.lastTone,
        target_audience: state.lastAudience || null,
        current_content: currentItem ? currentItem.content : null,
        analysis: state.lastResponse.analysis,
        prompt_version: state.lastResponse.prompt_version,
      }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      els.regenStatus.textContent = data.detail || "Yeniden üretim sırasında bir hata oluştu.";
      return;
    }

    state.lastResponse.outputs[platform] = data.output;
    renderTabs(state.lastResponse.outputs);
    renderActivePlatform();
    els.regenInput.value = "";
    els.regenStatus.textContent = "İçerik güncellendi ve sadakat denetiminden geçirildi.";
    els.regenStatus.classList.remove("hidden");
  } catch (_err) {
    els.regenStatus.textContent = "Sunucuya bağlanılamadı. Lütfen tekrar deneyin.";
  } finally {
    els.regenBtn.disabled = false;
  }
}

async function handleCopy() {
  if (!state.lastResponse || !state.activePlatform) return;
  const item = state.lastResponse.outputs[state.activePlatform];
  if (!item) return;

  try {
    await navigator.clipboard.writeText(item.formatted_text || "");
    els.copyBtn.textContent = "Kopyalandı!";
    window.setTimeout(() => {
      els.copyBtn.textContent = "Kopyala";
    }, 1800);
  } catch (_err) {
    // Pano API erişilemezse yedek yöntem
    const temp = document.createElement("textarea");
    temp.value = item.formatted_text || "";
    document.body.appendChild(temp);
    temp.select();
    document.execCommand("copy");
    document.body.removeChild(temp);
    els.copyBtn.textContent = "Kopyalandı!";
    window.setTimeout(() => {
      els.copyBtn.textContent = "Kopyala";
    }, 1800);
  }
}

function initEvents() {
  els.sourceText.addEventListener("input", () => {
    updateCharCounter();
    showFormError("");
  });

  els.sampleBtn.addEventListener("click", () => {
    if (state.config && state.config.sample_text) {
      els.sourceText.value = state.config.sample_text;
      clearUploadedFile();
      updateCharCounter();
      showFormError("");
    }
  });

  els.fileInput.addEventListener("change", handleFileUpload);
  els.clearFileBtn.addEventListener("click", clearUploadedFile);
  els.transformBtn.addEventListener("click", handleTransform);
  els.copyBtn.addEventListener("click", handleCopy);
  els.regenBtn.addEventListener("click", handleRegenerate);

  els.regenInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      handleRegenerate();
    }
  });

  document.querySelectorAll(".preset-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      els.regenInput.value = chip.getAttribute("data-preset") || "";
      els.regenInput.focus();
    });
  });
}

initEvents();
loadConfig();

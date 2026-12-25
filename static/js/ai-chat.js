/* AI Assistant chat panel (safe DOM rendering, RAG sources, read-aloud) */
(function () {
  function appendMessage(role, text, meta = {}) {
    const box = document.getElementById("chatMessages");
    if (!box) return;

    const div = document.createElement("div");
    div.className = `msg ${role === "user" ? "msg-user" : "msg-bot"}`;

    const body = document.createElement("div");
    body.textContent = text;
    div.appendChild(body);

    if (role === "bot" && meta.notice) {
      const note = document.createElement("div");
      note.className = "muted small-note";
      note.textContent = meta.notice;
      div.appendChild(note);
    }

    if (role === "bot" && Array.isArray(meta.sources) && meta.sources.length) {
      const srcWrap = document.createElement("div");
      srcWrap.className = "msg-sources";
      const label = document.createElement("strong");
      label.textContent = "Sources: ";
      srcWrap.appendChild(label);
      meta.sources.forEach((s, i) => {
        if (i > 0) srcWrap.appendChild(document.createTextNode(" · "));
        if (s.url && s.url.startsWith("https://")) {
          const a = document.createElement("a");
          a.href = s.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.textContent = `${s.label} (${s.last_verified || "verify"})`;
          srcWrap.appendChild(a);
        } else {
          srcWrap.appendChild(document.createTextNode(s.label || ""));
        }
      });
      div.appendChild(srcWrap);
    }

    if (role === "bot") {
      const actions = document.createElement("div");
      actions.className = "msg-actions";
      const readBtn = document.createElement("button");
      readBtn.type = "button";
      readBtn.className = "btn btn-sm btn-outline";
      readBtn.textContent = "🔊 Read Aloud";
      readBtn.addEventListener("click", () => {
        VoiceHelper.speak(text, { priority: 1, force: true });
      });
      actions.appendChild(readBtn);
      div.appendChild(actions);
    }

    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  async function sendQuestion(question, getContext) {
    const trimmed = (question || "").trim();
    if (!trimmed) return;
    appendMessage("user", trimmed);

    if (!navigator.onLine) {
      appendMessage(
        "bot",
        "You are currently offline. Live AI answers require internet. Check your saved coverage records and walking guidance above.",
        { notice: "Offline mode" }
      );
      return;
    }

    const sendBtn = document.getElementById("sendChatBtn");
    if (sendBtn) sendBtn.disabled = true;

    try {
      const ctx = getContext();
      const resp = await fetch("/api/ai/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: trimmed,
          language: I18N.getLang(),
          operator: ctx.operator,
          circle: ctx.circle,
          coverage_context: ctx.coverage_context,
          nav_context: ctx.nav_context,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.message || "AI assistant request failed.");
      }
      appendMessage("bot", data.reply, {
        notice: data.notice,
        sources: data.sources,
      });
      if (VoiceHelper.isEnabled()) {
        VoiceHelper.speak(data.reply, { priority: 1, key: "ai_reply", cooldownMs: 1000 });
      }
    } catch (err) {
      appendMessage("bot", `Unable to reach the assistant: ${err.message}. Please retry.`);
    } finally {
      if (sendBtn) sendBtn.disabled = false;
    }
  }

  window.AIChat = {
    init(getContext) {
      const form = document.getElementById("chatForm");
      const input = document.getElementById("chatInput");
      const micBtn = document.getElementById("micBtn");
      const micStatus = document.getElementById("micStatus");

      appendMessage(
        "bot",
        "Ask about Jio, Airtel, Vi, or BSNL coverage, navigation directions, troubleshooting, or how to verify official recharge plans."
      );

      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const text = input.value;
        input.value = "";
        sendQuestion(text, getContext);
      });

      document.querySelectorAll(".quick-prompts .chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          sendQuestion(chip.getAttribute("data-prompt"), getContext);
        });
      });

      micBtn.addEventListener("click", () => {
        VoiceHelper.startListening(
          (transcript) => {
            input.value = transcript;
            sendQuestion(transcript, getContext);
          },
          (statusText) => {
            micStatus.textContent = statusText;
          }
        );
      });
    },
  };
})();

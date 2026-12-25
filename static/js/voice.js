/* Multilingual Web Speech API synthesis & optional voice input */
(function () {
  let voiceEnabled = false;
  let speechRate = 1.0;
  let selectedVoiceURI = null;
  let lastSpokenKey = "";
  let lastSpokenAt = 0;
  let currentPriority = 0; // 1 = AI, 2 = Navigation, 3 = Critical alert
  let recognition = null;

  const synth = "speechSynthesis" in window ? window.speechSynthesis : null;

  function getVoices() {
    return synth ? synth.getVoices() || [] : [];
  }

  function findBestVoiceForLocale(locale) {
    const voices = getVoices();
    if (selectedVoiceURI) {
      const explicit = voices.find((v) => v.voiceURI === selectedVoiceURI);
      if (explicit) return { voice: explicit, exactMatch: explicit.lang.toLowerCase().startsWith(locale.slice(0, 2).toLowerCase()) };
    }
    const exact = voices.find((v) => v.lang.toLowerCase() === locale.toLowerCase());
    if (exact) return { voice: exact, exactMatch: true };
    const langPrefix = locale.slice(0, 2).toLowerCase();
    const prefixMatch = voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
    if (prefixMatch) return { voice: prefixMatch, exactMatch: true };
    return { voice: null, exactMatch: false };
  }

  function populateVoiceDropdown() {
    const select = document.getElementById("voiceSelect");
    const warning = document.getElementById("voiceWarning");
    if (!select) return;

    const voices = getVoices();
    const targetLocale = I18N.getLocale();
    select.innerHTML = "";

    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = `Auto (${targetLocale})`;
    select.appendChild(autoOpt);

    voices.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v.voiceURI;
      opt.textContent = `${v.name} (${v.lang})`;
      if (selectedVoiceURI && v.voiceURI === selectedVoiceURI) opt.selected = true;
      select.appendChild(opt);
    });

    const match = findBestVoiceForLocale(targetLocale);
    if (!synth) {
      warning.textContent = "Speech synthesis is not supported by this browser. Text instructions remain active.";
      warning.classList.remove("hidden");
    } else if (voices.length > 0 && !match.exactMatch) {
      // Never silently switch languages without warning the user!
      warning.textContent = I18N.t("voice_missing", { locale: targetLocale });
      warning.classList.remove("hidden");
    } else {
      warning.classList.add("hidden");
    }
  }

  function speak(text, { priority = 1, key = null, cooldownMs = 6000, force = false } = {}) {
    if (!text) return false;
    if (!voiceEnabled && !force) return false;
    if (!synth) return false;

    const now = Date.now();
    if (key && key === lastSpokenKey && now - lastSpokenAt < cooldownMs && !force) {
      return false;
    }

    const locale = I18N.getLocale();
    const { voice, exactMatch } = findBestVoiceForLocale(locale);
    // Do NOT silently speak Telugu/Hindi using an English voice unless user explicitly selected it
    if (!voice && !selectedVoiceURI && !exactMatch) {
      const warning = document.getElementById("voiceWarning");
      if (warning) {
        warning.textContent = I18N.t("voice_missing", { locale });
        warning.classList.remove("hidden");
      }
      return false;
    }

    // Avoid overlapping AI speech with higher-priority navigation alerts
    if (synth.speaking && priority < currentPriority && !force) {
      return false;
    }
    if (force || priority >= currentPriority) {
      synth.cancel();
    }

    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = voice ? voice.lang : locale;
    if (voice) utter.voice = voice;
    utter.rate = speechRate;
    currentPriority = priority;
    utter.onend = () => {
      currentPriority = 0;
    };
    utter.onerror = () => {
      currentPriority = 0;
    };

    lastSpokenKey = key || text.slice(0, 40);
    lastSpokenAt = now;
    try {
      synth.speak(utter);
      return true;
    } catch (_) {
      currentPriority = 0;
      return false;
    }
  }

  function stopSpeech() {
    if (synth) synth.cancel();
    currentPriority = 0;
  }

  function startListening(onResult, onStatus) {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      onStatus && onStatus("Voice input is not supported in this browser. Please type your question.");
      return false;
    }
    if (!navigator.onLine) {
      onStatus && onStatus("Speech recognition usually requires an online service. Please type while offline.");
      return false;
    }
    if (recognition) {
      recognition.stop();
      recognition = null;
      return false;
    }
    recognition = new SpeechRecognition();
    recognition.lang = I18N.getLocale();
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    onStatus && onStatus(`Listening (${recognition.lang}) — browser speech recognition may use an online service...`);

    recognition.onresult = (e) => {
      const transcript = e.results?.[0]?.[0]?.transcript || "";
      onResult && onResult(transcript);
      onStatus && onStatus("Voice captured.");
      recognition = null;
    };
    recognition.onerror = (e) => {
      onStatus && onStatus(`Microphone error: ${e.error}. You can type your question instead.`);
      recognition = null;
    };
    recognition.onend = () => {
      recognition = null;
    };
    try {
      recognition.start();
      return true;
    } catch (_) {
      onStatus && onStatus("Could not access microphone. Check browser permissions.");
      recognition = null;
      return false;
    }
  }

  if (synth && typeof synth.onvoiceschanged !== "undefined") {
    synth.onvoiceschanged = populateVoiceDropdown;
  }

  window.VoiceHelper = {
    init() {
      populateVoiceDropdown();
      const select = document.getElementById("voiceSelect");
      const rate = document.getElementById("speechRateInput");
      const rateVal = document.getElementById("speechRateValue");
      if (select) {
        select.addEventListener("change", () => {
          selectedVoiceURI = select.value || null;
          populateVoiceDropdown();
        });
      }
      if (rate) {
        rate.addEventListener("input", () => {
          speechRate = parseFloat(rate.value) || 1.0;
          if (rateVal) rateVal.textContent = `${speechRate.toFixed(1)}x`;
        });
      }
    },
    refreshVoices: populateVoiceDropdown,
    setEnabled(val) {
      voiceEnabled = !!val;
      if (!voiceEnabled) stopSpeech();
    },
    isEnabled: () => voiceEnabled,
    speak,
    stop: stopSpeech,
    startListening,
  };
})();

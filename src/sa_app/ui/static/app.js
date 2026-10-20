/* Progressive enhancements only; workflow state remains server-owned. */
(() => {
  "use strict";

  const CDN = Object.freeze({
    wavesurfer: "https://cdn.jsdelivr.net/npm/wavesurfer.js@7.8.6/dist/wavesurfer.min.js",
    chart: "https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js",
  });
  const scriptPromises = new Map();

  const loadScript = (source) => {
    if (!scriptPromises.has(source)) {
      scriptPromises.set(
        source,
        new Promise((resolve, reject) => {
          const script = document.createElement("script");
          script.src = source;
          script.async = true;
          script.onload = () => resolve();
          script.onerror = () => reject(new Error(`CDN script failed: ${source}`));
          document.head.append(script);
        }),
      );
    }
    return scriptPromises.get(source);
  };

  // Localised strings for the progressive enhancements below. The server owns
  // the catalogue (see ui/i18n.py) and injects it as JSON; the Turkish literals
  // here are only a fallback for the rare page rendered without that blob, so a
  // missing entry degrades to readable text rather than a raw key.
  const FALLBACK_STRINGS = Object.freeze({
    "result.col.speaker": "Konuşmacı",
    "result.speaker_timeline": "Konuşmacı zaman çizelgesi",
    "result.scores": "Eşleşme skorları",
    "result.play_speaker": "Konuşmacıyı dinle",
    "result.play_candidate": "Adayı dinle",
    "result.play": "Dinle",
    "result.pause": "Duraklat",
    "shell.theme_to_light": "Açık temaya geç",
    "shell.theme_to_dark": "Koyu temaya geç",
    "src.form.path_taken": "Yol forma alındı; kaynağı eklemek için adı da doldurun.",
    "strip.idle": "Hazır",
    "strip.slot_hint":
      "Aynı anda bir uzun iş (benchmark / toplu kayıt) ve sınırlı sayıda kısa iş çalışabilir.",
    "strip.slot_note": "eşzamanlı iş",
    "strip.active_count": "{count} iş",
    "strip.job_details": "İş ayrıntıları",
    "strip.job": "İş",
    "strip.running": "Çalışıyor",
    "unit.second": "sn",
  });

  const readStrings = () => {
    const blob = document.getElementById("ui-strings");
    if (!blob) return FALLBACK_STRINGS;
    try {
      return Object.assign({}, FALLBACK_STRINGS, JSON.parse(blob.textContent || "{}"));
    } catch (error) {
      return FALLBACK_STRINGS;
    }
  };

  let STRINGS = readStrings();
  document.addEventListener("htmx:afterSwap", () => {
    STRINGS = readStrings();
  });
  const t = (key) => STRINGS[key] || FALLBACK_STRINGS[key] || key;

  // Ordered, de-duplicated colour per distinct speaker. Colours are chosen to
  // stay distinguishable in both themes and are never the only cue: every region
  // also carries a text label.
  const SPEAKER_COLOURS = Object.freeze([
    "#49bdff", "#50d39a", "#ffc963", "#c792ea", "#ff7585", "#7fd1c1",
  ]);
  const speakerColour = (() => {
    const assigned = new Map();
    return (label) => {
      if (!assigned.has(label)) {
        assigned.set(label, SPEAKER_COLOURS[assigned.size % SPEAKER_COLOURS.length]);
      }
      return assigned.get(label);
    };
  })();

  const numeric = (value) => (Number.isFinite(Number(value)) ? Number(value) : null);

  // Per-speaker identification rows, mirroring the `speaker_results` Jinja filter.
  // The UI analyze flow uses a different envelope per operation: identify returns
  // {results: []}, process returns {speakers: []}, a bare candidate result exposes
  // {candidates: []}, and the diarize operation returns {segments: []}.
  const speakerRows = (payload) => {
    if (Array.isArray(payload?.results)) return payload.results.filter((r) => r && typeof r === "object");
    if (Array.isArray(payload?.speakers)) return payload.speakers.filter((r) => r && typeof r === "object");
    if (Array.isArray(payload?.candidates)) return [{ candidates: payload.candidates }];
    return [];
  };

  // Flattens every speaker segment the payload carries, in time order.
  const collectSegments = (payload) => {
    const rows = [];
    const push = (segment, speaker, identity) => {
      const start = numeric(segment?.startSeconds ?? segment?.start_seconds);
      const end = numeric(segment?.endSeconds ?? segment?.end_seconds);
      if (start === null || end === null || !(end > start)) return;
      rows.push({
        start,
        end,
        label: String(segment?.speakerLabel ?? segment?.speaker_label ?? speaker ?? "—"),
        identity: identity ? String(identity) : "",
      });
    };
    speakerRows(payload).forEach((speaker) => {
      (speaker.segments || []).forEach((segment) =>
        push(segment, speaker.speakerLabel, speaker.identity),
      );
    });
    if (!rows.length && Array.isArray(payload?.segments)) {
      payload.segments.forEach((segment) => push(segment, segment?.speakerLabel));
    }
    // `identify` returns one row per matching metric, so the same segment can
    // arrive several times; keep one strip per distinct time range.
    const seen = new Set();
    return rows
      .filter((row) => {
        const key = `${row.label}|${row.start}|${row.end}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .sort((a, b) => a.start - b.start);
  };

  const readPayload = (element) => {
    const script = element.closest("[data-result]")?.querySelector(
      "script.analysis-result",
    );
    if (!script) return null;
    try {
      return JSON.parse(script.textContent || "null");
    } catch (_) {
      return null;
    }
  };

  const regionLabel = (segment) => {
    if (segment.identity) return String(segment.identity);
    const match = /^SPEAKER_?(\d+)$/i.exec(segment.label.trim());
    // "SPEAKER_00" is an internal handle; operators read it as Konuşmacı 1.
    return match ? `${t("result.col.speaker")} ${Number(match[1]) + 1}` : segment.label;
  };

  // Run `callback(duration)` as soon as the audio element has a usable duration.
  // A single early attempt is not enough: an element can report readyState >= 1
  // while `duration` is still NaN, and then nothing would ever repaint.
  const withDuration = (audio, callback) => {
    if (!audio) return;
    const attempt = () => {
      const duration = Number(audio.duration);
      if (!Number.isFinite(duration) || duration <= 0) return false;
      callback(duration);
      return true;
    };
    if (attempt()) return;
    audio.addEventListener("loadedmetadata", attempt, { once: true });
  };

  // The speaker timeline is drawn as plain positioned elements in its own strip.
  // It deliberately depends on nothing but the server-rendered payload and the
  // native audio element's duration, so it still renders when the optional
  // waveform is unavailable. Each segment carries a text label, so colour is
  // never the only cue.
  const paintSpeakerTimeline = (element, audio, segments) => {
    const timeline = element.parentElement?.querySelector("[data-speaker-timeline]");
    if (!timeline || !segments.length) return;
    withDuration(audio, (duration) => {
      const nodes = segments.map((segment) => {
        const node = document.createElement("span");
        node.className = "speaker-segment";
        const start = Math.max(0, Math.min(duration, segment.start));
        const end = Math.max(start, Math.min(duration, segment.end));
        node.style.left = `${(start / duration) * 100}%`;
        node.style.width = `${Math.max(0.4, ((end - start) / duration) * 100)}%`;
        node.style.background = speakerColour(segment.label);
        node.textContent = regionLabel(segment);
        const range = `${segment.start.toFixed(1)}–${segment.end.toFixed(1)} ${t("unit.second")}`;
        node.title = `${regionLabel(segment)} · ${range}`;
        return node;
      });
      timeline.replaceChildren(...nodes);
      timeline.hidden = false;
    });
  };

  const initSpeakerTimeline = (element) => {
    if (element.dataset.timeline === "true") return;
    const segments = collectSegments(readPayload(element));
    if (!segments.length) return;
    element.dataset.timeline = "true";
    const audio = element.closest("[data-result]")?.querySelector("audio");
    paintSpeakerTimeline(element, audio, segments);
  };

  const initWaveform = (element) => {
    if (element.dataset.enhanced === "true") return;
    element.dataset.enhanced = "true";
    const audio = element.closest("[data-result]")?.querySelector("audio");
    const source = element.dataset.audioSrc;
    if (!source) return;
    loadScript(CDN.wavesurfer)
      .then(() => {
        if (!window.WaveSurfer) return;
        const waveform = window.WaveSurfer.create({
          container: element,
          url: source,
          height: 80,
          waveColor: "#74a9c7",
          progressColor: "#1769aa",
          cursorColor: "#0d4f80",
          normalize: true,
        });
        if (audio) {
          waveform.on("interaction", (time) => {
            audio.currentTime = time;
          });
          // Mirror the audible element's position onto the waveform. `timeupdate`
          // hands us elapsed seconds, so use the absolute-time setter; `seekTo`
          // takes a 0–1 progress fraction and would blow the progress overlay up
          // to 100× the elapsed seconds (an overflowing width and clip-path).
          audio.addEventListener("timeupdate", () => waveform.setTime(audio.currentTime));
        }
      })
      .catch(() => {
        // The native audio element remains the accessible fallback.
        element.hidden = true;
      });
  };

  const chartScores = (payload) => {
    const rows = speakerRows(payload);
    if (rows.length) {
      return rows.flatMap((speaker) =>
        (speaker.candidates || []).map((candidate) => ({
          label: candidate.speakerId || "—",
          value: Number(candidate.similarity),
        })),
      );
    }
    if (Array.isArray(payload?.candidates)) {
      return payload.candidates.map((candidate) => ({
        label: candidate.speakerId || "—",
        value: Number(candidate.similarity),
      }));
    }
    return [];
  };

  const initChart = (element) => {
    if (element.dataset.enhanced === "true") return;
    // readPayload locates the same script tag and swallows a malformed body by
    // returning null; this used to repeat both, which meant the selector could
    // drift from the one every other reader uses.
    const payload = readPayload(element);
    if (!payload) return;
    const scores = chartScores(payload);
    if (!scores.length || scores.some((item) => !Number.isFinite(item.value))) return;
    element.dataset.enhanced = "true";
    loadScript(CDN.chart)
      .then(() => {
        if (!window.Chart) return;
        const canvas = document.createElement("canvas");
        canvas.height = 220;
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", t("result.scores"));
        element.replaceChildren(canvas);
        // The box is server-rendered hidden so an empty or failed chart does
        // not leave a bordered placeholder; only a painted chart reveals it.
        element.hidden = false;
        new window.Chart(canvas, {
          type: "bar",
          data: {
            labels: scores.map((item) => item.label),
            datasets: [
              {
                label: t("result.col.similarity"),
                data: scores.map((item) => item.value),
                backgroundColor: "#62a9d4",
                borderRadius: 4,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: { y: { min: -1, max: 1 } },
          },
        });
      })
      .catch(() => {
        // The table adjacent to the chart is the textual fallback.
      });
  };

  // Histogram on the source-analysis page. One chart box serves both metrics:
  // the payload carries a `series` array (duration, size) with localized labels,
  // so toggling swaps the data in place instead of loading a second chart. The
  // payload is baked server-side next to the chart box, so this enhancement
  // needs no catalogue keys of its own; the adjacent tables are the textual
  // fallback when the CDN is unreachable (both stay visible until this runs).
  const initHistogramChart = (element) => {
    if (element.dataset.enhanced === "true") return;
    const payloadElement = element.parentElement?.querySelector("script.histogram-data");
    if (!payloadElement) return;
    let payload;
    try {
      payload = JSON.parse(payloadElement.textContent || "null");
    } catch (_) {
      return;
    }
    const series = Array.isArray(payload?.series) ? payload.series : [];
    if (!series.length) return;
    element.dataset.enhanced = "true";
    loadScript(CDN.chart)
      .then(() => {
        if (!window.Chart) return;
        const canvas = document.createElement("canvas");
        canvas.height = 220;
        canvas.setAttribute("role", "img");
        const panel = element.closest("[data-histogram-panel]");
        const buttons = panel ? Array.from(panel.querySelectorAll("[data-histogram-select]")) : [];
        const initial =
          series.find((item) => item.key === payload?.default) || series[0];
        const chart = new window.Chart(canvas, {
          type: "bar",
          data: {
            labels: initial.labels,
            datasets: [
              {
                label: initial.countLabel || "",
                data: initial.counts,
                backgroundColor: "#62a9d4",
                borderRadius: 4,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
          },
        });
        const show = (key) => {
          const active = series.find((item) => item.key === key) || initial;
          canvas.setAttribute("aria-label", active.title || "");
          chart.data.labels = active.labels;
          chart.data.datasets[0].data = active.counts;
          chart.data.datasets[0].label = active.countLabel || "";
          chart.update();
          if (!panel) return;
          panel.querySelectorAll("[data-histogram-view]").forEach((view) => {
            view.hidden = view.dataset.histogramView !== active.key;
          });
          buttons.forEach((button) => {
            const on = button.dataset.histogramSelect === active.key;
            button.classList.toggle("is-active", on);
            button.setAttribute("aria-pressed", on ? "true" : "false");
          });
        };
        buttons.forEach((button) => {
          button.addEventListener("click", () => show(button.dataset.histogramSelect));
        });
        element.replaceChildren(canvas);
        element.hidden = false;
        show(initial.key);
      })
      .catch(() => {
        // The tables adjacent to the chart are the textual fallback.
      });
  };

  // Clicking a transcript utterance seeks the shared audio element. The optional
  // waveform follows automatically because it already mirrors `timeupdate`.
  const bindTranscriptJumps = () => {
    // Scoped to the transcript controls alone. Match and candidate play buttons
    // carry a `data-seek` too, and this binder used to claim them: every binder
    // shares the one `dataset.bound` marker, so whichever ran first owned the
    // element. initMedia() runs before bindMatchPlayers(), so the play buttons
    // ended up with this handler, which needs a `[data-result]` audio ancestor the
    // merge list does not have — the button did nothing at all, and on the pages
    // that do have one it lost the bounded stop and the playing state. `<option>`
    // elements carry a seek value as well, so the button type is part of the scope.
    document.querySelectorAll(
      "button[data-seek]:not([data-speaker-play]):not([data-candidate-play])"
    ).forEach((button) => {
      if (button.dataset.bound === "true") return;
      button.dataset.bound = "true";
      button.addEventListener("click", () => {
        const audio = button.closest("[data-result]")?.querySelector("audio");
        const target = Number(button.dataset.seek);
        if (!audio || !Number.isFinite(target) || target < 0) return;
        // Clamp: a transcript must never be able to move the player out of range.
        const limit = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : Infinity;
        audio.currentTime = Math.min(target, Math.max(0, limit - 0.05));
        if (typeof audio.play === "function") {
          audio.play().catch((err) => {
            console.warn("Audio seek playback was prevented or failed:", err);
          });
        }
      });
    });
  };

  // Sentiment strip: colour the recorded timeline by dominant sentiment. Like the
  // speaker timeline it needs only the payload and the native audio duration, so it
  // works without any optional library; the window list beside it is the fallback.
  const SENTIMENT_CLASS = Object.freeze({
    positive: "sentiment-window--positive",
    negative: "sentiment-window--negative",
    neutral: "sentiment-window--neutral",
  });
  const sentimentClass = (value) => {
    const key = String(value || "neutral").toLowerCase();
    return SENTIMENT_CLASS[key] || SENTIMENT_CLASS.neutral;
  };

  const initSentimentStrip = (element) => {
    // Its own flag: initWaveform already marks this element as "enhanced", so
    // sharing the key would make this enhancement a no-op.
    if (element.dataset.sentiment === "true") return;
    const strip = element.closest("[data-result]")?.querySelector("[data-sentiment-strip]");
    if (!strip) return;
    const payload = readPayload(element);
    // A standalone `emotion` result carries `tracks` at the top level; a `process`
    // result nests the same object under `emotion`.
    const emotion = payload?.emotion || (Array.isArray(payload?.tracks) ? payload : null);
    const windows = Array.isArray(emotion?.tracks)
      ? emotion.tracks.flatMap((track) =>
          (track?.windows || [])
            .filter((window) => window?.summary)
            .map((window) => ({
              start: numeric(window.startSeconds),
              end: numeric(window.endSeconds),
              sentiment: window.summary.dominantSentiment,
              emotion: window.summary.dominantEmotion,
              score: numeric(window.summary.dominantEmotionScore),
            })),
        )
      : [];
    if (!windows.length) return;
    element.dataset.sentiment = "true";
    const audio = element.closest("[data-result]")?.querySelector("audio");
    withDuration(audio, (duration) => {
      strip.replaceChildren(
        ...windows.map((window) => {
          if (window.start === null || window.end === null) return null;
          const node = document.createElement("span");
          node.className = `sentiment-window ${sentimentClass(window.sentiment)}`;
          const start = Math.max(0, Math.min(duration, window.start));
          const end = Math.max(start, Math.min(duration, window.end));
          node.style.left = `${(start / duration) * 100}%`;
          node.style.width = `${Math.max(0.4, ((end - start) / duration) * 100)}%`;
          const score =
            window.score === null ? "" : ` · %${(window.score * 100).toFixed(1)}`;
          node.title = `${window.emotion ?? "—"} · ${window.sentiment ?? "—"}${score}`;
          return node;
        }).filter(Boolean),
      );
      strip.hidden = false;
    });
  };

  // Live job progress. The SSE endpoint is used only as a *notification* channel:
  // when a job reaches a terminal state the card is re-rendered by the server
  // through the same HTMX partial endpoint as before, so the partial is never
  // re-implemented in JavaScript. If the stream cannot be opened or drops, the
  // previous 1s HTMX poll is restored so the operator still sees progress.
  const TERMINAL_STATES = new Set(["completed", "failed", "cancelled"]);
  const openStreams = new Set();

  // The poll must be an interval trigger, not `load delay:1s`: htmx fires the
  // `load` trigger only while a node is uninitialized, and every card swapped
  // in by a poll response has already been initialized by that swap. A `load`
  // trigger armed afterwards therefore fires at most once (the card that the
  // form swap inserted), and any later fallback freezes the card until the
  // operator reloads. `every 1s` re-arms on each swapped card, and it stops on
  // its own when the terminal card — which carries no stream hook — is swapped
  // in, or when a healthy stream keeps the new card error-free.
  const enablePollingFallback = (card) => {
    if (!card || card.dataset.jobPolling === "true") return;
    const jobId = card.dataset.jobStream;
    if (!jobId) return;
    card.dataset.jobPolling = "true";
    card.setAttribute("hx-get", `/ui/partials/jobs/${encodeURIComponent(jobId)}`);
    card.setAttribute("hx-trigger", "every 1s");
    card.setAttribute("hx-swap", "outerHTML");
    if (window.htmx) window.htmx.process(card);
  };

  const closeStreamsFor = (node) => {
    openStreams.forEach((source) => {
      const card = source.__card;
      if (card && (card === node || card.contains(node) || node.contains(card))) {
        source.close();
        openStreams.delete(source);
      }
    });
  };

  const streamJob = (card) => {
    const jobId = card.dataset.jobStream;
    if (!jobId || card.dataset.jobStreaming === "true") return;
    card.dataset.jobStreaming = "true";
    let source;
    try {
      source = new EventSource(`/ui/jobs/${encodeURIComponent(jobId)}/events`);
    } catch (_) {
      card.dataset.jobStreaming = "false";
      enablePollingFallback(card);
      return;
    }
    source.__card = card;
    openStreams.add(source);
    source.addEventListener("job", (event) => {
      let job = null;
      try {
        job = JSON.parse(event.data || "null");
      } catch (_) {
        return;
      }
      if (!job) return;
      if (TERMINAL_STATES.has(job.state)) {
        source.close();
        openStreams.delete(source);
        if (window.htmx) {
          window.htmx.ajax("GET", `/ui/partials/jobs/${encodeURIComponent(jobId)}`, {
            target: `#job-detail-${jobId}`,
            swap: "outerHTML",
          });
        }
        return;
      }
      const prog = card.querySelector("progress");
      if (prog && job.total) {
        prog.value = job.done || 0;
        prog.max = job.total;
        const muted = card.querySelector(".job-detail-body > p.muted");
        if (muted) {
          muted.textContent = `${job.done || 0} / ${job.total} · ${job.percent || 0}%`;
        }
      }
      if (job.currentFile) {
        const h2 = card.querySelector(".card-heading h2");
        if (h2) h2.textContent = job.currentFile;
      }
    });
    source.onerror = () => {
      source.close();
      openStreams.delete(source);
      card.dataset.jobStreaming = "false";
      enablePollingFallback(card);
    };
  };

  const initJobStreams = () => {
    document.querySelectorAll("[data-job-stream]").forEach(streamJob);
  };

  // Theme toggle. Without JavaScript the OS preference still applies, because the
  // dark palette is a CSS media query. This only adds an explicit choice, stored
  // separately, and follows later OS changes while no choice has been made.
  // The key is also read by an inline snippet in base.html so a stored choice is
  // applied before the first paint; change both together.
  const THEME_KEY = "sesatlas-theme";
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)");

  const readTheme = () => {
    try {
      return localStorage.getItem(THEME_KEY);
    } catch (_) {
      return null;
    }
  };

  const paintTheme = (button) => {
    const choice = readTheme();
    const dark = choice ? choice === "dark" : prefersDark.matches;
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    if (!button) return;
    button.setAttribute("aria-pressed", String(dark));
    const next = dark ? t("shell.theme_to_light") : t("shell.theme_to_dark");
    button.setAttribute("aria-label", next);
    button.title = next;
  };

  const initThemeToggle = () => {
    const button = document.getElementById("theme-toggle");
    // The stored choice is applied on every load, before paint, so a reload keeps it.
    paintTheme(button);
    if (!button || button.dataset.bound === "true") return;
    button.dataset.bound = "true";
    button.addEventListener("click", () => {
      const dark = document.documentElement.dataset.theme === "dark";
      try {
        localStorage.setItem(THEME_KEY, dark ? "light" : "dark");
      } catch (_) {
        // A locked-down browser still gets the toggle for this page view.
      }
      paintTheme(button);
    });
    const onSystemChange = () => {
      if (readTheme()) return;
      paintTheme(button);
    };
    if (prefersDark.addEventListener) prefersDark.addEventListener("change", onSystemChange);
    else if (prefersDark.addListener) prefersDark.addListener(onSystemChange);
  };

  const initMedia = () => {
    document.querySelectorAll(".waveform[data-audio-src]").forEach(initWaveform);
    // The speaker timeline needs no optional library, so it is bound first and
    // survives a CDN outage that would otherwise hide the waveform.
    document.querySelectorAll(".waveform[data-audio-src]").forEach(initSpeakerTimeline);
    document.querySelectorAll(".waveform[data-audio-src]").forEach(initSentimentStrip);
    bindTranscriptJumps();
    document.querySelectorAll("[data-analysis-chart]").forEach(initChart);
    document.querySelectorAll("[data-histogram-chart]").forEach(initHistogramChart);
    initJobStreams();
    initThemeToggle();
  };

  const bindAudioPicker = () => {
    document.querySelectorAll("select[data-audio-picker]").forEach((select) => {
      if (select.dataset.bound === "true") return;
      const card = select.closest(".source-context-card");
      const audio = card?.querySelector("audio[data-source-id]");
      if (!audio) return;
      select.dataset.bound = "true";
      select.addEventListener("change", () => {
        const relativePath = select.value;
        if (!relativePath) {
          audio.removeAttribute("src");
          audio.load();
          return;
        }
        const sourceId = audio.dataset.sourceId;
        audio.src = `/v1/data-sources/${encodeURIComponent(sourceId)}/audio?path=${encodeURIComponent(relativePath)}`;
        audio.load();
      });
    });
  };

  let activeMatchAudio = null;
  let activeMatchBtn = null;
  let matchTimeUpdateHandler = null;

  const stopMatchAudio = () => {
    if (activeMatchAudio) {
      if (!activeMatchAudio.paused) {
        activeMatchAudio.pause();
      }
      if (matchTimeUpdateHandler) {
        activeMatchAudio.removeEventListener("timeupdate", matchTimeUpdateHandler);
        matchTimeUpdateHandler = null;
      }
      activeMatchAudio = null;
    }
    if (activeMatchBtn) {
      setMatchBtnPlaying(activeMatchBtn, false);
      activeMatchBtn = null;
    }
  };

  const setMatchBtnPlaying = (btn, isPlaying) => {
    if (!btn) return;
    const icon = btn.querySelector(".play-icon");
    const label = btn.querySelector(".play-label");
    if (isPlaying) {
      btn.classList.add("is-playing");
      if (icon) icon.textContent = "⏸";
      if (label) label.textContent = t("result.pause");
      btn.setAttribute("aria-label", t("result.pause"));
      btn.title = t("result.pause");
    } else {
      btn.classList.remove("is-playing");
      if (icon) icon.textContent = "▶";
      if (label) label.textContent = t("result.play");
      const defaultLabel = btn.dataset.speakerPlay ? t("result.play_speaker") : t("result.play_candidate");
      btn.setAttribute("aria-label", defaultLabel);
      btn.title = defaultLabel;
    }
  };

  // Names the control that actually failed. The speaker and candidate players share
  // this message, so a hardcoded "Candidate audio" was wrong for half the buttons.
  const warnPlayback = (btn, err) => {
    const which = btn?.dataset?.speakerPlay ? t("result.play_speaker") : t("result.play_candidate");
    console.warn(`${which} playback was prevented or failed:`, err);
  };

  const bindMatchPlayers = () => {
    // 1. Candidate play buttons
    document.querySelectorAll("[data-candidate-play]").forEach((btn) => {
      if (btn.dataset.bound === "true") return;
      btn.dataset.bound = "true";
      btn.addEventListener("click", () => {
        const src = btn.dataset.audioSrc;
        if (!src) return;

        if (btn === activeMatchBtn) {
          stopMatchAudio();
          return;
        }

        stopMatchAudio();

        const audio = new Audio(src);
        activeMatchAudio = audio;
        activeMatchBtn = btn;
        setMatchBtnPlaying(btn, true);

        // A linked reference records the speech range it covers, so the button
        // seeks the original file to it instead of playing from zero.
        const start = Number(btn.dataset.seek) || 0;
        const end = btn.dataset.end ? Number(btn.dataset.end) : null;
        if (end !== null && Number.isFinite(end) && end > start) {
          matchTimeUpdateHandler = () => {
            if (audio.currentTime >= end) {
              stopMatchAudio();
            }
          };
          audio.addEventListener("timeupdate", matchTimeUpdateHandler);
        }
        audio.currentTime = Math.max(0, start);

        const resetThis = () => {
          if (activeMatchBtn === btn) {
            setMatchBtnPlaying(btn, false);
            activeMatchBtn = null;
            activeMatchAudio = null;
          }
        };

        audio.addEventListener("ended", resetThis, { once: true });
        audio.addEventListener("pause", () => {
          if (activeMatchBtn === btn && audio.paused) {
            resetThis();
          }
        });

        audio.play().catch((err) => {
          resetThis();
          warnPlayback(btn, err);
        });
      });
    });

    // 2. Candidate recording dropdown selects
    document.querySelectorAll("select[data-candidate-select]").forEach((select) => {
      if (select.dataset.bound === "true") return;
      select.dataset.bound = "true";
      select.addEventListener("change", () => {
        // Each option is one linked reference: it carries its own audio URL
        // and speech range, so switching recordings retargets the row's play
        // button instead of rewriting a URL template. Stopping any playback
        // of the previous recording keeps the range honest.
        const option = select.selectedOptions[0];
        const btn = select.parentElement?.querySelector(
          "[data-candidate-play], [data-speaker-play]"
        );
        if (!option || !btn || !option.dataset.url) return;
        btn.dataset.audioSrc = option.dataset.url;
        if (option.dataset.seek) {
          btn.dataset.seek = option.dataset.seek;
        } else {
          delete btn.dataset.seek;
        }
        if (option.dataset.end) {
          btn.dataset.end = option.dataset.end;
        } else {
          delete btn.dataset.end;
        }
        if (btn === activeMatchBtn) {
          stopMatchAudio();
        }
      });
    });

    // 3. Record Speaker play buttons
    document.querySelectorAll("[data-speaker-play]").forEach((btn) => {
      if (btn.dataset.bound === "true") return;
      btn.dataset.bound = "true";
      btn.addEventListener("click", () => {
        if (btn === activeMatchBtn) {
          stopMatchAudio();
          return;
        }

        stopMatchAudio();

        const resultContainer = btn.closest("[data-result]");
        const audio = resultContainer?.querySelector(".media-preview audio") || resultContainer?.querySelector("audio");
        const audioSrc = btn.dataset.audioSrc;

        if (!audio && !audioSrc) return;

        const player = audio || new Audio(audioSrc);
        const start = Number(btn.dataset.seek) || 0;
        const end = btn.dataset.end ? Number(btn.dataset.end) : null;

        if (audioSrc && (!player.src || (!player.src.endsWith(audioSrc) && player.src !== audioSrc))) {
          player.src = audioSrc;
        }

        player.currentTime = Math.max(0, start);
        activeMatchAudio = player;
        activeMatchBtn = btn;
        setMatchBtnPlaying(btn, true);

        if (end !== null && Number.isFinite(end) && end > start) {
          matchTimeUpdateHandler = () => {
            if (player.currentTime >= end) {
              stopMatchAudio();
            }
          };
          player.addEventListener("timeupdate", matchTimeUpdateHandler);
        }

        const onPauseOrEnd = () => {
          // stopMatchAudio already repaints the button, detaches the seek
          // handler and clears the active pair. This used to repeat that
          // bookkeeping inline, so the two players could drift apart.
          if (activeMatchBtn === btn) stopMatchAudio();
          player.removeEventListener("pause", onPauseOrEnd);
          player.removeEventListener("ended", onPauseOrEnd);
        };
        player.addEventListener("pause", onPauseOrEnd);
        player.addEventListener("ended", onPauseOrEnd);

        player.play().catch((err) => {
          if (activeMatchBtn === btn) stopMatchAudio();
          warnPlayback(btn, err);
        });
      });
    });
  };

  const bindDuplicateSelection = () => {
    // The score filter is a GET form, so it only decides which boxes start ticked.
    // These buttons work on whatever rows that filter left visible, which is the
    // whole point of narrowing first and then picking within that set.
    const boxes = () => Array.from(document.querySelectorAll('#duplicate-merge-form input[name="pair"]'));
    const counter = document.getElementById("duplicate-selection-count");
    const refreshCount = () => {
      if (!counter) return;
      const total = boxes().length;
      const selected = boxes().filter((box) => box.checked).length;
      // The template ships the pattern with {selected}/{total} already filled in,
      // so the count never hard-codes a language here.
      counter.textContent = (counter.dataset.pattern || "{selected}/{total}")
        .replace("{selected}", String(selected))
        .replace("{total}", String(total));
    };
    document.querySelectorAll("[data-duplicate-select]").forEach((button) => {
      if (!(button instanceof HTMLButtonElement) || button.dataset.bound === "true") return;
      button.dataset.bound = "true";
      button.addEventListener("click", () => {
        const on = button.dataset.duplicateSelect === "all";
        boxes().forEach((box) => {
          box.checked = on;
        });
        refreshCount();
      });
    });
    boxes().forEach((box) => box.addEventListener("change", refreshCount));
    refreshCount();
  };

  const bindSelectToggles = () => {
    // One mechanism for every bulk-selectable list: the button names its
    // checkbox set with a CSS selector, so the same control serves the
    // catalog's bulk table, the enroll picker and any future list. The scope
    // cannot default to the closest form — the catalog's boxes attach to
    // their form with the form= attribute instead of nesting inside it.
    document.querySelectorAll("[data-select-toggle]").forEach((button) => {
      if (!(button instanceof HTMLButtonElement) || button.dataset.bound === "true") return;
      const scope = button.dataset.selectScope;
      if (!scope) return;
      button.dataset.bound = "true";
      button.addEventListener("click", () => {
        const on = button.dataset.selectToggle === "all";
        document.querySelectorAll(scope).forEach((box) => {
          if (box instanceof HTMLInputElement && box.type === "checkbox") {
            box.checked = on;
          }
        });
      });
    });
  };

  const bindSourcePicker = () => {
    document.querySelectorAll("[data-source-select]").forEach((button) => {
      if (!(button instanceof HTMLButtonElement) || button.dataset.bound === "true") return;
      button.dataset.bound = "true";
      button.addEventListener("click", () => {
        const input = document.querySelector("#source-form input[name='path']");
        if (!(input instanceof HTMLInputElement)) return;
        input.value = button.dataset.sourceSelect || "";
        const typeSelect = document.querySelector("#source-type");
        const selectedType = button.dataset.sourceSelectType;
        if (typeSelect instanceof HTMLSelectElement && selectedType) {
          typeSelect.value = selectedType;
        }
        input.focus();
        const status = document.querySelector("#source-path-status");
        if (status) status.textContent = t("src.form.path_taken");
      });
    });
  };

  // A native <select> popup is a separate OS window on X11. A Chromium/X11
  // compositor defect can latch that popup in a repaint loop that pins the X
  // server at 100% CPU until the popup closes — and because the loop lives in
  // the browser process, not the page, killing the app server does not stop it.
  // The only lever we have is to never open the native popup on pointer devices:
  // we render the option list in the page instead. The native element stays in
  // the DOM — it still holds the value and label association and fires the same
  // input/change events, so form submission, HTMX triggers and data-audio-picker
  // behave exactly as before. Touch devices keep the native control.
  let openSelect = null;
  let openList = null;
  let openHighlight = -1;
  let selectGlobalsBound = false;
  let listboxSeq = 0;

  const closeSelectList = () => {
    if (openList) openList.remove();
    if (openSelect) {
      openSelect.removeAttribute("aria-expanded");
      openSelect.removeAttribute("aria-activedescendant");
    }
    openList = null;
    openSelect = null;
    openHighlight = -1;
  };

  const positionSelectList = (select, list) => {
    const rect = select.getBoundingClientRect();
    const gap = 4;
    list.style.minWidth = `${rect.width}px`;
    const spaceBelow = window.innerHeight - rect.bottom;
    const openUp = spaceBelow < list.offsetHeight + gap && rect.top > list.offsetHeight + gap;
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - list.offsetWidth - 8));
    list.style.left = `${left}px`;
    list.style.top = openUp
      ? `${Math.max(8, rect.top - list.offsetHeight - gap)}px`
      : `${rect.bottom + gap}px`;
  };

  const highlightOption = (index) => {
    if (!openList) return;
    const items = Array.from(openList.children);
    if (!items.length) return;
    openHighlight = (index + items.length) % items.length;
    items.forEach((item, i) => {
      const on = i === openHighlight;
      item.setAttribute("aria-selected", on ? "true" : "false");
      item.classList.toggle("is-active", on);
      if (on) {
        item.scrollIntoView({ block: "nearest" });
        if (openSelect && item.id) openSelect.setAttribute("aria-activedescendant", item.id);
      }
    });
  };

  const commitSelect = (select, index) => {
    const option = select.options[index];
    if (!option || option.disabled) return;
    if (select.selectedIndex !== index) {
      select.selectedIndex = index;
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
    closeSelectList();
    select.focus();
  };

  const openSelectList = (select) => {
    if (openSelect === select) {
      closeSelectList();
      return;
    }
    closeSelectList();
    const list = document.createElement("ul");
    list.className = "select-listbox";
    list.setAttribute("role", "listbox");
    const base = `sa-listbox-${++listboxSeq}`;
    Array.from(select.options).forEach((option, i) => {
      const item = document.createElement("li");
      item.setAttribute("role", "option");
      item.id = `${base}-${i}`;
      item.dataset.index = String(i);
      item.textContent = option.textContent || option.value;
      item.setAttribute("aria-selected", option.selected ? "true" : "false");
      item.setAttribute("aria-disabled", option.disabled ? "true" : "false");
      if (option.disabled) item.classList.add("is-disabled");
      list.appendChild(item);
    });
    // Keep focus on the <select> while the pointer is over the list so the
    // select's blur handler does not tear the list down before the click lands.
    list.addEventListener("pointerdown", (event) => event.preventDefault());
    list.addEventListener("pointermove", (event) => {
      const item = event.target.closest("li[data-index]");
      if (item && !item.classList.contains("is-disabled")) highlightOption(Number(item.dataset.index));
    });
    list.addEventListener("click", (event) => {
      const item = event.target.closest("li[data-index]");
      if (item) commitSelect(select, Number(item.dataset.index));
    });
    document.body.appendChild(list);
    positionSelectList(select, list);
    select.setAttribute("aria-expanded", "true");
    openSelect = select;
    openList = list;
    highlightOption(select.selectedIndex >= 0 ? select.selectedIndex : 0);
  };

  const bindCustomSelects = () => {
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (!selectGlobalsBound) {
      selectGlobalsBound = true;
      document.addEventListener("pointerdown", (event) => {
        if (!openList) return;
        if (event.target === openSelect || (openSelect && openSelect.contains(event.target))) return;
        if (openList.contains(event.target)) return;
        closeSelectList();
      }, true);
      const dismiss = (event) => {
        if (openList && event && openList.contains(event.target)) return; // scrolling the list itself
        closeSelectList();
      };
      window.addEventListener("resize", dismiss, true);
      window.addEventListener("scroll", dismiss, true);
    }
    document.querySelectorAll("select").forEach((select) => {
      if (select.dataset.customSelect === "true") return;
      if (select.multiple || select.size > 1 || select.disabled) return;
      select.dataset.customSelect = "true";

      select.addEventListener("pointerdown", (event) => {
        if (event.pointerType === "touch") return; // keep the native control on touch
        event.preventDefault();
        select.focus();
        openSelectList(select);
      });

      select.addEventListener("blur", () => {
        window.setTimeout(() => {
          if (openSelect === select && !select.contains(document.activeElement)) closeSelectList();
        }, 0);
      });

      select.addEventListener("keydown", (event) => {
        if (openSelect === select) {
          if (event.key === "ArrowDown") { event.preventDefault(); highlightOption(openHighlight + 1); }
          else if (event.key === "ArrowUp") { event.preventDefault(); highlightOption(openHighlight - 1); }
          else if (event.key === "Home") { event.preventDefault(); highlightOption(0); }
          else if (event.key === "End") { event.preventDefault(); highlightOption(openList.children.length - 1); }
          else if (event.key === "Enter" || event.key === " ") { event.preventDefault(); commitSelect(select, openHighlight); }
          else if (event.key === "Escape") { event.preventDefault(); closeSelectList(); select.focus(); }
          else if (event.key === "Tab") { closeSelectList(); }
          else if (event.key.length === 1) {
            const key = event.key.toLowerCase();
            const count = select.options.length;
            for (let step = 1; step <= count; step += 1) {
              const idx = (openHighlight + step) % count;
              const label = (select.options[idx].textContent || "").trim().toLowerCase();
              if (label.startsWith(key) && !select.options[idx].disabled) { highlightOption(idx); break; }
            }
            event.preventDefault();
          }
          return;
        }
        // Closed: intercept only the keys that would open the native popup.
        // Plain letters fall through to native type-ahead, which never opens a popup.
        if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          select.focus();
          openSelectList(select);
        }
      });
    });
  };

  document.addEventListener("htmx:beforeSwap", (event) => {
    const xhr = event.detail.xhr;
    if (!xhr || xhr.status < 400 || !xhr.responseText) return;
    const contentType = xhr.getResponseHeader("content-type") || "";
    if (!contentType.includes("text/html")) return;
    event.detail.shouldSwap = true;
    event.detail.isError = true;
  });

  // Never leak a stream when HTMX swaps the card away or the page navigates.
  // Drop a stale in-page option list for the same reason: if the <select> that
  // opened it is removed underneath, the overlay would outlive its owner and
  // linger on screen until an unrelated outside click.
  document.addEventListener("htmx:beforeCleanupElement", (event) => {
    const element = event.detail?.elt;
    if (openList && element && (element === openSelect || (openSelect && element.contains(openSelect)))) {
      closeSelectList();
    }
    closeStreamsFor(element);
  });
  window.addEventListener("pagehide", () => {
    openStreams.forEach((source) => source.close());
    openStreams.clear();
  });
  // One bind list, run on load and after every swap. These two listeners used to be
  // byte-identical copies, so a binder added to one and forgotten in the other bound
  // only on first load -- which is exactly the enhancement HTMX exists to apply to
  // swapped-in markup.
  const bindAll = () => {
    initMedia();
    bindAudioPicker();
    bindMatchPlayers();
    bindDuplicateSelection();
    bindSelectToggles();
    bindSourcePicker();
    bindCustomSelects();
  };
  document.addEventListener("DOMContentLoaded", bindAll);
  document.addEventListener("htmx:afterSwap", bindAll);

  // Keep the global strip useful when a job is already running. The full job
  // page remains the authoritative view; deployments may also consume the SSE
  // endpoint at /ui/jobs/{job_id}/events for push updates.
  const strip = document.getElementById("job-strip");
  if (strip) {
    const renderIdle = () => {
      strip.replaceChildren();
      const idle = document.createElement("span");
      idle.className = "job-idle";
      idle.textContent = t("strip.idle");
      strip.append(idle);
    };
    const renderActive = (job, total) => {
      let current = strip.querySelector("[data-job-current]");
      let kind = strip.querySelector("strong");
      if (!current || !kind) {
        strip.replaceChildren();
        const dot = document.createElement("span");
        dot.className = "job-dot";
        dot.setAttribute("aria-hidden", "true");
        kind = document.createElement("strong");
        current = document.createElement("span");
        current.dataset.jobCurrent = "true";
        const note = document.createElement("span");
        note.className = "job-slot-note";
        note.title = t("strip.slot_hint");
        note.textContent = t("strip.slot_note");
        const link = document.createElement("a");
        link.href = "/ui/jobs";
        link.textContent = t("strip.job_details");
        strip.append(dot, kind, current, note, link);
      }
      let count = strip.querySelector("[data-job-count]");
      if (total > 1 && !count) {
        count = document.createElement("span");
        count.className = "job-count";
        count.dataset.jobCount = "true";
        strip.insertBefore(count, strip.querySelector("a"));
      } else if (total <= 1 && count) {
        count.remove();
        count = null;
      }
      if (count) count.textContent = t("strip.active_count").replace("{count}", String(total));
      const progress = job.total ? ` ${job.done || 0} / ${job.total}` : "";
      kind.textContent = job.kind || t("strip.job");
      // The job snapshot names the file under `currentFile`; `current` is not a field.
      current.textContent = `${job.currentFile || job.phase || t("strip.running")}${progress}`;
    };
    const refresh = async () => {
      try {
        const response = await fetch("/v1/jobs/active/all", {
          headers: { Accept: "application/json" },
        });
        if (!response.ok) return;
        const payload = await response.json();
        const jobs = (payload && payload.jobs) || [];
        if (!jobs.length) {
          renderIdle();
          return;
        }
        renderActive(jobs[0], jobs.length);
      } catch (_) {
        // Offline/server-restart states are represented by the server-rendered strip.
      }
    };
    window.setInterval(refresh, 5000);
  }

  // Intercept form submissions that declare confirmation prompts when not managed by HTMX
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    const submitter = event.submitter;
    const message = (submitter && (submitter.getAttribute("hx-confirm") || submitter.dataset.confirm)) ||
      form.getAttribute("hx-confirm") ||
      form.dataset.confirm;
    if (!message) return;
    const isHtmxManaged = form.hasAttribute("hx-post") ||
      form.hasAttribute("hx-get") ||
      (submitter && (submitter.hasAttribute("hx-post") || submitter.hasAttribute("hx-get")));
    if (!isHtmxManaged) {
      if (!window.confirm(message)) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
  });
})();

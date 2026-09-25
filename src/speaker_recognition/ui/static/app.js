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

  const closeTransientDetails = () => {
    document.querySelectorAll("details[open].menu-dropdown").forEach((item) => {
      if (!item.contains(document.activeElement)) {
        item.removeAttribute("open");
      }
    });
  };

  const initWaveform = (element) => {
    if (element.dataset.enhanced === "true") return;
    element.dataset.enhanced = "true";
    const audio = element.parentElement?.querySelector("audio");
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
          audio.addEventListener("timeupdate", () => waveform.seekTo(audio.currentTime));
        }
      })
      .catch(() => {
        // The native audio element remains the accessible fallback.
        element.hidden = true;
      });
  };

  const chartScores = (payload) => {
    if (Array.isArray(payload?.speakers)) {
      return payload.speakers.flatMap((speaker) =>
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
    const payloadElement = element.parentElement?.querySelector("script.analysis-result");
    if (!payloadElement) return;
    let payload;
    try {
      payload = JSON.parse(payloadElement.textContent || "null");
    } catch (_) {
      return;
    }
    const scores = chartScores(payload);
    if (!scores.length || scores.some((item) => !Number.isFinite(item.value))) return;
    element.dataset.enhanced = "true";
    loadScript(CDN.chart)
      .then(() => {
        if (!window.Chart) return;
        const canvas = document.createElement("canvas");
        canvas.height = 220;
        canvas.setAttribute("aria-label", "Konuşmacı benzerlik skorları");
        element.replaceChildren(canvas);
        new window.Chart(canvas, {
          type: "bar",
          data: {
            labels: scores.map((item) => item.label),
            datasets: [
              {
                label: "Benzerlik",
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

  const initMedia = () => {
    document.querySelectorAll(".waveform[data-audio-src]").forEach(initWaveform);
    document.querySelectorAll("[data-analysis-chart]").forEach(initChart);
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
        if (status) status.textContent = "Yol forma alındı; kaynağı eklemek için adı da doldurun.";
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

  document.addEventListener("click", closeTransientDetails);
  document.addEventListener("focusout", (event) => {
    const details = event.target.closest("details.menu-dropdown");
    if (details && !details.contains(event.relatedTarget)) {
      details.removeAttribute("open");
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    initMedia();
    bindAudioPicker();
    bindSourcePicker();
  });
  document.addEventListener("htmx:afterSwap", () => {
    initMedia();
    bindAudioPicker();
    bindSourcePicker();
  });

  // Keep the global strip useful when a job is already running. The full job
  // page remains the authoritative view; deployments may also consume the SSE
  // endpoint at /ui/jobs/{job_id}/events for push updates.
  const strip = document.getElementById("job-strip");
  if (strip) {
    const renderIdle = () => {
      strip.replaceChildren();
      const idle = document.createElement("span");
      idle.className = "job-idle";
      idle.textContent = "Hazır";
      strip.append(idle);
    };
    const renderActive = (job) => {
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
        const link = document.createElement("a");
        link.href = "/ui/jobs";
        link.textContent = "İş ayrıntıları";
        strip.append(dot, kind, current, link);
      }
      const progress = job.total ? ` ${job.done || 0} / ${job.total}` : "";
      kind.textContent = job.kind || "İş";
      current.textContent = `${job.current || job.phase || "Çalışıyor"}${progress}`;
    };
    const refresh = async () => {
      try {
        const response = await fetch("/v1/jobs/active", { headers: { Accept: "application/json" } });
        if (!response.ok) return;
        const job = await response.json();
        if (!job || job.active === false) {
          renderIdle();
          return;
        }
        renderActive(job);
      } catch (_) {
        // Offline/server-restart states are represented by the server-rendered strip.
      }
    };
    window.setInterval(refresh, 5000);
  }
})();

export function mountLegacyLanding() {

  const prefersReducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;

  /* ---------------------------------------------------------
     1. INTRO CURTAIN & UTC CLOCKS
     --------------------------------------------------------- */
  const introCurtain = document.getElementById("intro-curtain");
  const wordmarkEl = document.getElementById("hero-wordmark");
  const heroUtc = document.getElementById("hero-utc");
  const footerUtc = document.getElementById("footer-utc");

  if (wordmarkEl) {
    const text = wordmarkEl.textContent.trim();
    wordmarkEl.innerHTML = text
      .split("")
      .map((ch, i) => {
        const delay = prefersReducedMotion ? 0 : 1.0 + i * 0.065;
        return `<span class="char" style="transition-delay:${delay.toFixed(3)}s">${ch}</span>`;
      })
      .join("");
  }

  let revealFrame = 0;
  const revealPage = () => {
    revealFrame = requestAnimationFrame(() => {
      if (introCurtain) introCurtain.classList.add("is-done");
      document.body.classList.add("is-loaded");
    });
  };

  if (document.readyState === "complete") {
    revealPage();
  } else {
    window.addEventListener("load", revealPage, { once: true });
  }

  function formatUtc(d) {
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    const ss = String(d.getUTCSeconds()).padStart(2, "0");
    return `${hh}:${mm}:${ss} UTC`;
  }

  function updateClocks() {
    const stamp = formatUtc(new Date());
    if (heroUtc) heroUtc.textContent = stamp;
    if (footerUtc) footerUtc.textContent = stamp;
  }

  updateClocks();
  const utcInterval = setInterval(updateClocks, 1000);

  /* ---------------------------------------------------------
     6. FOUR FULL-SCREEN FEATURE SCENES (Preload + Sticky Crossfade + Live GOES)
     --------------------------------------------------------- */
  // Sticky Stage Active Scene Driver + Progress Indicator + Reveal Lines
  const featureScenes = Array.from(document.querySelectorAll(".feature-scene"));
  const progressTicks = Array.from(document.querySelectorAll(".progress-tick"));
  const progressNameEl = document.getElementById("progress-name");
  const featuresWrap = document.getElementById("dashboard");
  const exitTimers = new WeakMap();
  let activeSceneIdx = 0;

  function setActiveScene(nextIdx) {
    if (nextIdx === activeSceneIdx || nextIdx < 0 || nextIdx >= featureScenes.length) return;
    const prevScene = featureScenes[activeSceneIdx];
    const nextScene = featureScenes[nextIdx];

    if (prevScene) {
      clearTimeout(exitTimers.get(prevScene));
      prevScene.inert = true;
      prevScene.classList.remove("is-active");
      prevScene.classList.add("is-exiting");
      const tid = setTimeout(() => {
        prevScene.classList.remove("is-exiting");
      }, 620);
      exitTimers.set(prevScene, tid);
    }

    if (nextScene) {
      clearTimeout(exitTimers.get(nextScene));
      nextScene.inert = false;
      nextScene.classList.remove("is-exiting");
      nextScene.classList.add("is-active");

      const activeId = nextScene.dataset.scene;
      progressTicks.forEach((t) => {
        t.classList.toggle("is-active", t.dataset.scene === activeId);
      });
      if (progressNameEl && nextScene.dataset.title) {
        progressNameEl.textContent = nextScene.dataset.title;
      }
    }

    activeSceneIdx = nextIdx;
  }

  let scrollFrame = 0;
  const listeners = new AbortController();
  if (featuresWrap) {
    let scrollTicking = false;
    const updateStageFromScroll = () => {
      scrollTicking = false;
      const vh = window.innerHeight || 1;
      const rect = featuresWrap.getBoundingClientRect();
      const inFeatures = rect.top < vh * 0.65 && rect.bottom > vh * 0.35;
      document.body.classList.toggle("in-features", inFeatures);

      const scrolledInto = Math.max(0, -rect.top);
      const sceneHeight = rect.height / (featureScenes.length || 1) || vh;
      const nextIdx = Math.min(featureScenes.length - 1, Math.floor((scrolledInto + sceneHeight * 0.35) / sceneHeight));
      setActiveScene(nextIdx);
    };

    window.addEventListener(
      "scroll",
      () => {
        if (!scrollTicking) {
          scrollTicking = true;
          scrollFrame = requestAnimationFrame(updateStageFromScroll);
        }
      },
      { passive: true, signal: listeners.signal }
    );
    updateStageFromScroll();
  }

  let lineIo;
  if ("IntersectionObserver" in window) {
    const revealLines = document.querySelectorAll(".reveal-line");
    lineIo = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            lineIo.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.14 }
    );
    revealLines.forEach((el) => lineIo.observe(el));
  } else {
    document.querySelectorAll(".reveal-line").forEach((el) => el.classList.add("is-visible"));
  }

  return () => {
    cancelAnimationFrame(revealFrame);
    clearInterval(utcInterval);
    cancelAnimationFrame(scrollFrame);
    listeners.abort();
    lineIo?.disconnect();
    for (const scene of featureScenes) clearTimeout(exitTimers.get(scene));
    window.removeEventListener("load", revealPage);
  };
}

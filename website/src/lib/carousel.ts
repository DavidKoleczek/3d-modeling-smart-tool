// The tabs' progress bars fill over the same time in CSS.
const INTERVAL_MS = 6000;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

/** Advances through a carousel's slides by itself, waiting while it is out of view, hovered, or focused. */
export function startCarousel(root: HTMLElement): void {
  const slides = Array.from(root.querySelectorAll<HTMLElement>("[data-carousel-slide]"));
  const tabs = Array.from(root.querySelectorAll<HTMLButtonElement>("[data-carousel-tab]"));
  const stage = root.querySelector<HTMLElement>("[data-carousel-stage]");
  if (slides.length === 0) return;

  let current = 0;
  let timerId: number | undefined;
  let startedAt = 0;
  let remaining = INTERVAL_MS;
  let isHovered = false;
  let isFocused = false;
  let isVisible = true;

  const shouldPause = () =>
    reducedMotion.matches || document.hidden || isHovered || isFocused || !isVisible;

  const clearTimer = () => {
    if (timerId !== undefined) {
      window.clearTimeout(timerId);
      timerId = undefined;
    }
  };

  const restartProgress = (tab: HTMLButtonElement) => {
    const bar = tab.querySelector<HTMLElement>("[data-carousel-progress]");
    if (!bar) return;
    bar.style.animation = "none";
    void bar.offsetWidth;
    bar.style.animation = "";
  };

  const schedule = () => {
    clearTimer();
    const paused = shouldPause();
    root.dataset.paused = paused ? "true" : "false";
    if (paused) return;
    startedAt = performance.now();
    timerId = window.setTimeout(() => {
      remaining = INTERVAL_MS;
      goTo(current + 1);
    }, remaining);
  };

  const pause = () => {
    if (timerId !== undefined) {
      remaining = Math.max(200, remaining - (performance.now() - startedAt));
      clearTimer();
    }
    root.dataset.paused = "true";
  };

  const goTo = (nextIndex: number) => {
    current = (nextIndex + slides.length) % slides.length;
    remaining = INTERVAL_MS;
    slides.forEach((slide, idx) => {
      const active = idx === current;
      slide.classList.toggle("is-active", active);
      slide.setAttribute("aria-hidden", active ? "false" : "true");
    });
    tabs.forEach((tab, idx) => {
      const active = idx === current;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
      if (active) restartProgress(tab);
    });
    schedule();
  };

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => goTo(idx));
  });

  root.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      goTo(current - 1);
      tabs[current]?.focus();
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      goTo(current + 1);
      tabs[current]?.focus();
    }
  });

  root.addEventListener("mouseenter", () => {
    isHovered = true;
    pause();
  });
  root.addEventListener("mouseleave", () => {
    isHovered = false;
    schedule();
  });
  root.addEventListener("focusin", () => {
    isFocused = true;
    pause();
  });
  root.addEventListener("focusout", (event) => {
    if (!root.contains(event.relatedTarget as Node | null)) {
      isFocused = false;
      schedule();
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      pause();
    } else {
      schedule();
    }
  });

  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (!entry) return;
        isVisible = entry.isIntersecting;
        if (isVisible) {
          schedule();
        } else {
          pause();
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(root);
  }

  if (stage) {
    let startX = 0;
    let startY = 0;
    stage.addEventListener(
      "touchstart",
      (event) => {
        const touch = event.touches[0];
        if (!touch) return;
        startX = touch.clientX;
        startY = touch.clientY;
      },
      { passive: true },
    );
    stage.addEventListener(
      "touchend",
      (event) => {
        const touch = event.changedTouches[0];
        if (!touch) return;
        const dx = touch.clientX - startX;
        const dy = touch.clientY - startY;
        if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
          goTo(dx < 0 ? current + 1 : current - 1);
        }
      },
      { passive: true },
    );
  }

  schedule();
}

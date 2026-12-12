import { useEffect, useRef } from "react";

export function useCustomCursor() {
  const dotRef = useRef<HTMLDivElement>(null);
  const ringRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const dot = dotRef.current;
    const ring = ringRef.current;
    if (!dot || !ring || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let pointerX = -100;
    let pointerY = -100;
    let ringX = -100;
    let ringY = -100;
    let cursorVisible = false;
    let animationFrame = 0;

    const stopRingAnimation = () => {
      if (animationFrame) window.cancelAnimationFrame(animationFrame);
      animationFrame = 0;
    };

    const updateRing = () => {
      animationFrame = 0;
      if (!cursorVisible || reducedMotion) return;
      ringX += (pointerX - ringX) * 0.35;
      ringY += (pointerY - ringY) * 0.35;
      ring.style.transform = `translate3d(${ringX.toFixed(2)}px, ${ringY.toFixed(2)}px, 0)`;
      animationFrame = window.requestAnimationFrame(updateRing);
    };

    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") {
        cursorVisible = false;
        stopRingAnimation();
        document.body.classList.remove("cursor-visible");
        return;
      }

      pointerX = event.clientX;
      pointerY = event.clientY;
      dot.style.transform = `translate3d(${pointerX}px, ${pointerY}px, 0)`;

      if (!cursorVisible) {
        ringX = pointerX;
        ringY = pointerY;
        cursorVisible = true;
        document.body.classList.add("cursor-visible");
      }

      const target = event.target instanceof Element ? event.target : null;
      const overPlanet = Boolean(
        target?.closest("#solar-canvas") && document.body.classList.contains("cursor-hover"),
      );
      const overInteractive = Boolean(target?.closest("a, button, .dash-card"));
      document.body.classList.toggle("cursor-hover", overPlanet || overInteractive);

      if (reducedMotion) {
        ring.style.transform = `translate3d(${pointerX}px, ${pointerY}px, 0)`;
      } else if (!animationFrame) {
        animationFrame = window.requestAnimationFrame(updateRing);
      }
    };

    const onPointerDown = (event: PointerEvent) => {
      if (event.pointerType !== "touch") document.body.classList.add("cursor-down");
    };

    const onPointerUp = () => document.body.classList.remove("cursor-down");

    const onMouseLeave = () => {
      cursorVisible = false;
      stopRingAnimation();
      document.body.classList.remove("cursor-visible", "cursor-hover", "cursor-down");
    };

    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerdown", onPointerDown, { passive: true });
    window.addEventListener("pointerup", onPointerUp, { passive: true });
    document.addEventListener("mouseleave", onMouseLeave);

    return () => {
      stopRingAnimation();
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("mouseleave", onMouseLeave);
      document.body.classList.remove("cursor-visible", "cursor-hover", "cursor-down");
    };
  }, []);

  return { dotRef, ringRef };
}

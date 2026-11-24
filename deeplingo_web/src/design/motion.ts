import { useEffect, type RefObject } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import Lenis from "lenis";

gsap.registerPlugin(useGSAP);

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Attaches Lenis smooth wheel scrolling only to genuine scrollable containers with a single inner wrapper; leaves window/native scroll untouched. */
export function useSmoothScroll(containerRef: RefObject<HTMLElement | null>, enabled = true) {
  useEffect(() => {
    const el = containerRef.current;
    if (!enabled || !el || prefersReducedMotion()) return;
    const style = getComputedStyle(el);
    const isScrollContainer = style.overflowY === "auto" || style.overflowY === "scroll";
    const content = el.children.length === 1 ? (el.firstElementChild as HTMLElement | null) : null;
    if (!isScrollContainer || !content || content === el) {
      el.style.scrollBehavior = "smooth";
      return;
    }
    let lenis: Lenis | null = null;
    let rafId = 0;
    try {
      lenis = new Lenis({ wrapper: el, content, duration: 0.9, smoothWheel: true, allowNestedScroll: true, autoResize: true });
      const raf = (time: number) => {
        lenis?.raf(time);
        rafId = requestAnimationFrame(raf);
      };
      rafId = requestAnimationFrame(raf);
    } catch {
      return;
    }
    return () => {
      cancelAnimationFrame(rafId);
      lenis?.destroy();
    };
  }, [containerRef, enabled]);
}

/** Animates a panel/tray smoothly into view with GSAP. */
export function useRevealAnimation(targetRef: RefObject<HTMLElement | null>, open: boolean) {
  useGSAP(() => {
    const el = targetRef.current;
    if (!open || !el || prefersReducedMotion()) return;
    gsap.fromTo(
      el,
      { y: 10, opacity: 0, scale: 0.98 },
      { y: 0, opacity: 1, scale: 1, duration: 0.22, ease: "power2.out", clearProps: "transform,opacity" },
    );
  }, { dependencies: [open], scope: targetRef });
}

/** Staggers card/section entrance animations across screens using GSAP. */
export function useStaggerEntrance(containerRef: RefObject<HTMLElement | null>, selector: string, deps: unknown[] = []) {
  useGSAP(() => {
    const root = containerRef.current;
    if (!root || prefersReducedMotion()) return;
    const targets = root.querySelectorAll<HTMLElement>(selector);
    if (targets.length === 0) return;
    gsap.fromTo(
      targets,
      { y: 10, opacity: 0 },
      { y: 0, opacity: 1, duration: 0.26, stagger: 0.035, ease: "power2.out", clearProps: "transform,opacity" },
    );
  }, { dependencies: deps, scope: containerRef });
}

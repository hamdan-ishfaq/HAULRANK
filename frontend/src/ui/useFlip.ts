import { useLayoutEffect, useRef } from "react";
import type { RefObject } from "react";

// Slides children marked data-key from their old place to their new one.
export function useFlip(parent: RefObject<HTMLElement | null>) {
  const tops = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const items = parent.current?.querySelectorAll<HTMLElement>(":scope > [data-key]") ?? [];
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    items.forEach((el) => {
      const before = tops.current.get(el.dataset.key!);
      const after = el.offsetTop;
      if (!still && before !== undefined && before !== after) {
        el.animate?.([{ transform: `translateY(${before - after}px)` }, { transform: "none" }], {
          duration: 300,
          easing: "cubic-bezier(0.23, 1, 0.32, 1)",
        });
      }
      tops.current.set(el.dataset.key!, after);
    });
  });
}

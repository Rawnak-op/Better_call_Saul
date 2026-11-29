import { useEffect, useState } from 'react';

/**
 * Returns true only on fine-pointer hover-capable devices when reduced motion is off.
 * Prevents cursor-tracking overhead and stuck hover transforms on mobile/touch devices.
 */
export function useInteractivePointerAllowed() {
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;

    const pointerQuery = window.matchMedia('(hover: hover) and (pointer: fine)');
    const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');

    const update = () => {
      setAllowed(pointerQuery.matches && !motionQuery.matches);
    };

    update();
    pointerQuery.addEventListener?.('change', update);
    motionQuery.addEventListener?.('change', update);

    return () => {
      pointerQuery.removeEventListener?.('change', update);
      motionQuery.removeEventListener?.('change', update);
    };
  }, []);

  return allowed;
}

/**
 * Updates --cursor-x, --cursor-y, and --cursor-active on a container element via rAF
 * for zero-rerender ambient gold cursor illumination.
 */
export function useAmbientCursorGlow(containerRef, enabled = true) {
  useEffect(() => {
    const el = containerRef.current;
    if (!el || !enabled) {
      if (el) el.style.setProperty('--cursor-active', '0');
      return;
    }

    let frameId = null;
    let lastX = 0;
    let lastY = 0;

    const flush = () => {
      frameId = null;
      const rect = el.getBoundingClientRect();
      el.style.setProperty('--cursor-x', `${lastX - rect.left}px`);
      el.style.setProperty('--cursor-y', `${lastY - rect.top}px`);
      el.style.setProperty('--cursor-active', '1');
    };

    const handleMove = (e) => {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      lastX = e.clientX;
      lastY = e.clientY;
      if (frameId === null) {
        frameId = window.requestAnimationFrame(flush);
      }
    };

    const handleLeave = () => {
      if (frameId !== null) {
        window.cancelAnimationFrame(frameId);
        frameId = null;
      }
      el.style.setProperty('--cursor-active', '0');
    };

    el.addEventListener('pointermove', handleMove, { passive: true });
    el.addEventListener('pointerleave', handleLeave, { passive: true });

    return () => {
      if (frameId !== null) window.cancelAnimationFrame(frameId);
      el.removeEventListener('pointermove', handleMove);
      el.removeEventListener('pointerleave', handleLeave);
    };
  }, [containerRef, enabled]);
}

/**
 * Tracks pointer position inside an interactive card for radial gold border/surface
 * spotlight and optional micro-3D tilt.
 */
export function useSpotlight(cardRef, { enabled = true, tilt = false, maxTilt = 3 } = {}) {
  useEffect(() => {
    const el = cardRef.current;
    if (!el) return;

    if (!enabled) {
      el.style.setProperty('--spot-opacity', '0');
      el.style.setProperty('--tilt-x', '0deg');
      el.style.setProperty('--tilt-y', '0deg');
      return;
    }

    let frameId = null;
    let clientX = 0;
    let clientY = 0;

    const update = () => {
      frameId = null;
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;

      const x = clientX - rect.left;
      const y = clientY - rect.top;

      el.style.setProperty('--spot-x', `${x}px`);
      el.style.setProperty('--spot-y', `${y}px`);
      el.style.setProperty('--spot-opacity', '1');

      if (tilt) {
        const nx = (x / rect.width) * 2 - 1;
        const ny = (y / rect.height) * 2 - 1;
        const rotateX = (-ny * maxTilt).toFixed(2);
        const rotateY = (nx * maxTilt).toFixed(2);
        el.style.setProperty('--tilt-x', `${rotateX}deg`);
        el.style.setProperty('--tilt-y', `${rotateY}deg`);
      }
    };

    const handleMove = (e) => {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      clientX = e.clientX;
      clientY = e.clientY;
      if (frameId === null) {
        frameId = window.requestAnimationFrame(update);
      }
    };

    const handleLeave = () => {
      if (frameId !== null) {
        window.cancelAnimationFrame(frameId);
        frameId = null;
      }
      el.style.setProperty('--spot-opacity', '0');
      el.style.setProperty('--tilt-x', '0deg');
      el.style.setProperty('--tilt-y', '0deg');
    };

    el.addEventListener('pointermove', handleMove, { passive: true });
    el.addEventListener('pointerleave', handleLeave, { passive: true });

    return () => {
      if (frameId !== null) window.cancelAnimationFrame(frameId);
      el.removeEventListener('pointermove', handleMove);
      el.removeEventListener('pointerleave', handleLeave);
    };
  }, [cardRef, enabled, tilt, maxTilt]);
}

/**
 * Applies subtle magnetic pull toward the cursor for primary CTA buttons.
 */
export function useMagnetic(buttonRef, { enabled = true, strength = 5 } = {}) {
  useEffect(() => {
    const el = buttonRef.current;
    if (!el) return;

    if (!enabled) {
      el.style.setProperty('--mag-x', '0px');
      el.style.setProperty('--mag-y', '0px');
      return;
    }

    let frameId = null;
    let clientX = 0;
    let clientY = 0;

    const update = () => {
      frameId = null;
      if (el.disabled) {
        el.style.setProperty('--mag-x', '0px');
        el.style.setProperty('--mag-y', '0px');
        return;
      }
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;

      const relX = (clientX - (rect.left + rect.width / 2)) / (rect.width / 2);
      const relY = (clientY - (rect.top + rect.height / 2)) / (rect.height / 2);
      const tx = Math.max(-1, Math.min(1, relX)) * strength;
      const ty = Math.max(-1, Math.min(1, relY)) * strength;

      el.style.setProperty('--mag-x', `${tx.toFixed(2)}px`);
      el.style.setProperty('--mag-y', `${ty.toFixed(2)}px`);
    };

    const handleMove = (e) => {
      if (e.pointerType && e.pointerType !== 'mouse') return;
      clientX = e.clientX;
      clientY = e.clientY;
      if (frameId === null) {
        frameId = window.requestAnimationFrame(update);
      }
    };

    const reset = () => {
      if (frameId !== null) {
        window.cancelAnimationFrame(frameId);
        frameId = null;
      }
      el.style.setProperty('--mag-x', '0px');
      el.style.setProperty('--mag-y', '0px');
    };

    el.addEventListener('pointermove', handleMove, { passive: true });
    el.addEventListener('pointerleave', reset, { passive: true });
    el.addEventListener('blur', reset);

    return () => {
      if (frameId !== null) window.cancelAnimationFrame(frameId);
      el.removeEventListener('pointermove', handleMove);
      el.removeEventListener('pointerleave', reset);
      el.removeEventListener('blur', reset);
    };
  }, [buttonRef, enabled, strength]);
}

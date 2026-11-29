import { useRef } from 'react';
import {
  useInteractivePointerAllowed,
  useMagnetic,
  useSpotlight,
} from '../../hooks/usePointerEffects';

/**
 * Interactive card surface with cursor-tracking gold radial spotlight and optional 3D micro-tilt.
 */
export function SpotlightCard({
  as: Component = 'div',
  tilt = false,
  maxTilt = 2.5,
  className = '',
  children,
  ...props
}) {
  const ref = useRef(null);
  const pointerAllowed = useInteractivePointerAllowed();

  useSpotlight(ref, {
    enabled: pointerAllowed,
    tilt,
    maxTilt,
  });

  return (
    <Component
      ref={ref}
      className={`saul-spotlight ${className}`}
      {...props}
    >
      {children}
    </Component>
  );
}

/**
 * Tactile CTA button with subtle magnetic cursor attraction on fine pointers
 * and optional metallic gold sheen sweep on hover.
 */
export function MagneticButton({
  strength = 4,
  sheen = false,
  className = '',
  disabled = false,
  children,
  ...props
}) {
  const ref = useRef(null);
  const pointerAllowed = useInteractivePointerAllowed();

  useMagnetic(ref, {
    enabled: pointerAllowed && !disabled,
    strength,
  });

  return (
    <button
      ref={ref}
      disabled={disabled}
      className={`saul-magnetic ${sheen ? 'saul-sheen-btn' : ''} active:scale-[0.97] ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

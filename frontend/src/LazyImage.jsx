import { useCallback, useState } from "react";

// An image downloaded only when it comes near the screen: it shimmers while it loads, fades in, and
// says so if it fails. Give it key={src} where the source can change.
export default function LazyImage({ className = "", alt, ...props }) {
  const [state, setState] = useState("loading"); // loading | loaded | failed
  // An image already in the browser's cache can be complete before onLoad is attached.
  const ref = useCallback((img) => {
    if (img?.complete && img.naturalWidth > 0) setState("loaded");
  }, []);

  if (state === "failed") return <span className={`img-failed ${className}`}>Image not available</span>;
  return (
    <img
      loading="lazy"
      decoding="async"
      {...props}
      ref={ref}
      alt={alt}
      className={`lazy-img ${className}`}
      data-state={state}
      onLoad={() => setState("loaded")}
      onError={() => setState("failed")}
    />
  );
}

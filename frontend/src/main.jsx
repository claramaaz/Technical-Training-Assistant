import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";   // self-hosted: no request to an outside font server (NFR-001)
import "./theme.js";                   // sets light or dark on <html>
import "./theme.css";                  // before the pages, so a page's own style wins
import "./cursor.css";
import "./motion.css";
import "./layout.css";
import AuthGate from "./AuthGate.jsx";
import CursorGlow from "./CursorGlow.jsx";
import LiveFeedback from "./LiveFeedback.jsx";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <CursorGlow />
    <AuthGate />
    <LiveFeedback />
  </StrictMode>
);

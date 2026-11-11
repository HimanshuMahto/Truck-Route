import "leaflet/dist/leaflet.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import StatsPage from "./components/StatsPage";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/^\/ai-stats\/?$/.test(window.location.pathname) ? <StatsPage /> : <App />}
  </StrictMode>,
);

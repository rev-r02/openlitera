import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { initAdminToken } from "./adminToken";
import { initTheme } from "./theme";
import "./styles.css";
import "./proto.css";

initTheme();
initAdminToken();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);

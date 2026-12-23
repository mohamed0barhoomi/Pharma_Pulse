import "@fontsource-variable/manrope";
import "@fontsource-variable/sora";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "./theme";
import "./pops";
import App from "./App";
import "./app.css";

createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);

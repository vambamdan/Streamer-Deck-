import { createRoot } from "react-dom/client";
import { App } from "./App.tsx";
import { Connection } from "./connection.ts";
import { ErrorScreen } from "./ErrorScreen.tsx";
import "./styles.css";

const connection = new Connection();
connection.start();

// Pinching would zoom the page mid-show.
document.addEventListener("gesturestart", (event) => event.preventDefault());
// iPadOS only shows the pressed style on pages that listen for touches.
document.addEventListener("touchstart", () => {}, { passive: true });

createRoot(document.getElementById("root")!).render(
  <ErrorScreen>
    <App connection={connection} />
  </ErrorScreen>,
);

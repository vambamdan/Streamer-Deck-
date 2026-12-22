import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { target: "safari15" }, // the iPhone 6s stops at iOS 15
});

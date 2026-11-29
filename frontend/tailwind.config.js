/** @type {import('tailwindcss').Config} */
// DARK MEDIA ENGINE — Design System v2 (tokens). Ver docs/DESIGN_SYSTEM.md
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        void: "#07090a",       // fundo do app
        panel: "#0c100e",      // superfície (cards)
        panel2: "#121815",     // superfície elevada / hover
        line: "#1d2622",       // borda padrão
        line2: "#2a362f",      // borda de controles
        ink: "#e6ede8",        // texto principal
        ink2: "#a9b6ae",       // texto secundário
        muted: "#76857b",      // texto terciário
        neon: { DEFAULT: "#39FF14", dim: "#1f8f0c", soft: "#b4f5a8" },
        cyan: { hud: "#2dd4ef" }, warn: "#f5b83d", danger: "#ff4d6a",
      },
      fontFamily: {
        sans: ["'Inter Variable'", "Inter", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "Consolas", "monospace"],
        hud: ["Orbitron", "sans-serif"],
      },
      boxShadow: { neon: "0 0 0 1px rgba(57,255,20,.55), 0 0 16px rgba(57,255,20,.12)" },
      borderRadius: { card: "10px", ctl: "7px" },
    },
  },
  plugins: [],
};

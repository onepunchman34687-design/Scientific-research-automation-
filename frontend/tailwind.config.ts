import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#070912",
          900: "#0b0e19",
          800: "#111524",
          700: "#171c2f",
          600: "#1f253c",
        },
        accent: {
          DEFAULT: "#6d8bff",
          soft: "#8fa5ff",
        },
        mint: "#39d9b8",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        panel: "0 1px 0 rgba(255,255,255,0.04) inset, 0 20px 50px -30px rgba(0,0,0,0.9)",
      },
    },
  },
  plugins: [],
};

export default config;

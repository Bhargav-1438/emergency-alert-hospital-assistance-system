import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        clinical: {
          navy: "#0F4C81",
          navyDark: "#0A355C",
          surface: "#F8FAFC",
          card: "#FFFFFF",
        },
        status: {
          normal: "#059669",
          normalBg: "#D1FAE5",
          warning: "#D97706",
          warningBg: "#FEF3C7",
          critical: "#DC2626",
          criticalBg: "#FEE2E2",
        },
      },
      fontFamily: {
        display: ['"Plus Jakarta Sans"', "system-ui", "sans-serif"],
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ['"IBM Plex Sans"', "ui-monospace", "monospace"],
      },
      borderRadius: {
        card: "8px",
      },
    },
  },
  plugins: [],
} satisfies Config;

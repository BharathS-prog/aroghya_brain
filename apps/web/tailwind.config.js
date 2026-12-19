/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        arogya: {
          50: "#f0fdf6",
          100: "#dcfceb",
          200: "#bbf7d6",
          300: "#86efb8",
          400: "#4ade93",
          500: "#22c574",
          600: "#16a35f",
          700: "#15804e",
          800: "#166541",
          900: "#145337",
        },
      },
    },
  },
  plugins: [],
};

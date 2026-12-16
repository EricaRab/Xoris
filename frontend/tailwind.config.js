/** Configuration Tailwind pour compiler tailwind.css localement (sans CDN).
 *  Build : tailwindcss.exe -c tailwind.config.js -i src/input.css -o tailwind.css --minify
 */
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.html", "./app.js"],
  safelist: [
    "bg-success/10", "text-success", "border-success/20",
    "bg-warning/10", "text-warning", "border-warning/20",
    "bg-error/10", "text-error", "border-error/20",
    "bg-brand-sky/10", "text-brand-sky", "border-brand-sky/20",
    "bg-brand-violet/10", "text-brand-violet", "border-brand-violet/20",
  ],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"] },
      colors: {
        "brand-sky": "#0EA5E9",
        "brand-violet": "#7C3AED",
        "gray-50": "#F8FAFC",
        "gray-100": "#F1F5F9",
        "gray-200": "#E5E7EB",
        "gray-500": "#6B7280",
        "gray-900": "#111827",
        "success": "#10B981",
        "warning": "#F59E0B",
        "error": "#EF4444",
      },
    },
  },
  plugins: [],
};

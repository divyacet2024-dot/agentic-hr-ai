module.exports = {
  content: [
    './app/**/*.{js,ts,jsx,tsx}',
    './components/**/*.{js,ts,jsx,tsx}',
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        surface: '#111827',
        panel: '#1f2937',
        glass: 'rgba(255,255,255,0.08)',
        accent: '#4f46e5',
        accentSoft: '#6366f1',
      },
      boxShadow: {
        glow: '0 20px 80px rgba(99, 102, 241, 0.16)',
      },
      backdropBlur: {
        xs: '2px',
      },
    },
  },
  plugins: [],
};

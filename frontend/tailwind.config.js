/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ops: {
          bg: '#090c10',
          surface: '#0f131a',
          raised: '#151b24',
          line: '#232b36',
          lineStrong: '#333e4f',
          muted: '#8b95a5',
          dim: '#586272',
          go: '#00e5a0',
          sky: '#38bdf8',
          cobalt: '#3b82f6',
          violet: '#818cf8',
          warn: '#ffb020',
          crit: '#ff4545',
        },
      },
      fontFamily: {
        display: ['"Space Grotesk"', 'system-ui', 'sans-serif'],
        sans: ['"IBM Plex Sans"', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
};

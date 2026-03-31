/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        // Background layers
        bg: {
          base:   '#0f1117',
          card:   '#13151f',
          raised: '#1a1d2e',
        },
        // Border palette
        border: {
          subtle: '#1e2130',
          strong: '#2d3048',
        },
        // Node type colors
        node: {
          company:    '#6366f1',
          subsidiary: '#f59e0b',
          domain:     '#10b981',
          ip:         '#3b82f6',
          cloud:      '#8b5cf6',
          vendor:     '#ec4899',
        },
        // Risk level colors
        risk: {
          critical: '#ef4444',
          high:     '#f97316',
          medium:   '#eab308',
          low:      '#22c55e',
        },
      },
    },
  },
  plugins: [
    require('@tailwindcss/forms'),
  ],
}

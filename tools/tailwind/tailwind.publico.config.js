// Tailwind de las páginas públicas de estilo sobrio (las que incluyen
// templates/public/_head.html). Mismo tema que tenía el tailwind.config del CDN.
// Regenerar: ver tools/tailwind/README.md (se corre desde la raíz del repo).
module.exports = {
  content: [
    './templates/public/{index,gallery,profesionales,rate,services,booking_detail,_nav,_pie,_credito_af,_head}.html',
    './static/js/{inicio,paginas,sitio,animations}.js',
  ],
  theme: {
    extend: {
      colors: {
        gold: { DEFAULT: '#C9A24A', dark: '#A8802F', light: '#ECD48E' },
        jet: { DEFAULT: '#0C0A07', card: '#14110C', lighter: '#1D1912' },
        smoke: '#EFE7D6'
      },
      fontFamily: {
        sans: ['Montserrat', 'sans-serif'],
        serif: ['Playfair Display', 'serif'],
      }
    }
  }
}

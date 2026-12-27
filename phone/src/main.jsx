import '@fontsource-variable/inter/opsz.css' // bundled, so the phone gets it from the Mac, not from Google
import { createRoot } from 'react-dom/client'
import App from './App'
import Preview from './Preview'
import Settings from './Settings'
import '@fontsource/shippori-mincho/latin-400.css' // the Ikigai theme's serif: just the Latin letters, about 30 KB each
import '@fontsource/shippori-mincho/latin-500.css'
import './style.css'
import './calm.css'
import './themes.css'

const pages = { '/settings': Settings, '/preview': Preview }
const Page = pages[location.pathname] ?? App
createRoot(document.getElementById('root')).render(<Page />)

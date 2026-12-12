import '@ant-design/v5-patch-for-react-19'
import 'antd/dist/reset.css'
import ReactDOM from 'react-dom/client'
import { App } from './App'
import './styles.css'

const rootElement = document.getElementById('root')
if (!rootElement) {
  throw new Error('Root element #root not found')
}

ReactDOM.createRoot(rootElement).render(<App />)

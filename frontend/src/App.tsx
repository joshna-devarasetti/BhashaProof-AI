import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { PreviewPage } from './pages/PreviewPage';
import { ReportsPage } from './pages/ReportsPage';
import { ReviewEditorPage } from './pages/ReviewEditorPage';
import { TranslationPage } from './pages/TranslationPage';
import { UploadPage } from './pages/UploadPage';

export function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<UploadPage />} />
          <Route path="/review" element={<ReviewEditorPage />} />
          <Route path="/review/:id" element={<ReviewEditorPage />} />
          <Route path="/translation" element={<TranslationPage />} />
          <Route path="/translation/:id" element={<TranslationPage />} />
          <Route path="/corrected" element={<PreviewPage />} />
          <Route path="/corrected/:id" element={<PreviewPage />} />
          <Route path="/report" element={<ReportsPage />} />
          <Route path="/report/:id" element={<ReportsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}

export default App;

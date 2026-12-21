import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AlertCircle, Download, Printer } from 'lucide-react';
import { api, withAuthTokenUrl } from '../api/client';
import { DocumentPicker } from '../components/DocumentPicker';

export const ReportsPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [docId, setDocId] = useState<number | null>(id ? Number(id) : null);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (id) setDocId(Number(id));
  }, [id]);

  const downloadPdf = async () => {
    if (!docId) return;
    setDownloading(true);
    setError('');
    try {
      await api.downloadFile(`/api/documents/${docId}/outputs/errors-report/download`, `document_${docId}_errors_report.pdf`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'PDF download failed');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[#17365D]">Proofreading Errors Report</h1>
          <p className="text-sm text-[#667085]">
            Independent report detailing document metadata, error counts, categories, original/suggested/approved text, and explanations.
          </p>
        </div>
        {docId && (
          <div className="flex gap-2">
            <Link to={`/corrected/${docId}`} className="btn-secondary text-xs">
              Corrected Document
            </Link>
            <button type="button" className="btn-primary text-xs" onClick={downloadPdf} disabled={downloading}>
              <Download className="w-4 h-4" />
              {downloading ? 'Generating PDF...' : 'Download Errors Report (PDF)'}
            </button>
          </div>
        )}
      </div>

      <DocumentPicker
        selectedId={docId}
        onSelect={(newId) => {
          setDocId(newId);
          navigate(`/report/${newId}`, { replace: true });
        }}
      />

      {error && (
        <div className="p-3 rounded border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-sm flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {docId && (
        <div className="gov-card overflow-hidden">
          <div className="px-4 py-2.5 bg-[#F5F6F8] border-b border-[#E1E5EA] flex items-center justify-between text-xs">
            <span className="font-semibold text-[#17365D]">Live Errors Report Preview</span>
            <button
              type="button"
              className="text-[#315B85] hover:underline flex items-center gap-1"
              onClick={() => window.open(withAuthTokenUrl(`/api/documents/${docId}/outputs/errors-report/preview`), '_blank')}
            >
              <Printer className="w-3.5 h-3.5" /> Open Printable View
            </button>
          </div>
          <iframe
            key={docId}
            title="Errors Report Preview"
            src={withAuthTokenUrl(`/api/documents/${docId}/outputs/errors-report/preview`)}
            className="w-full h-[680px] bg-white border-0"
          />
        </div>
      )}
    </div>
  );
};

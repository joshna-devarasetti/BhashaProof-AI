import React from 'react';
import { AlertTriangle, X } from 'lucide-react';

interface Props {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export const ConfirmModal: React.FC<Props> = ({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  danger = false,
  loading = false,
  onConfirm,
  onCancel,
}) => {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4">
      <div className="gov-card w-full max-w-md bg-white p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            {danger && <AlertTriangle className="w-5 h-5 text-[#D64545] shrink-0" />}
            <h3 className="text-[17px] font-semibold text-[#17365D]">{title}</h3>
          </div>
          <button onClick={onCancel} className="text-[#667085] hover:text-[#252B33]">
            <X className="w-4 h-4" />
          </button>
        </div>
        <p className="mt-3 text-sm text-[#475467] leading-relaxed">{message}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onCancel} disabled={loading}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={danger ? 'bg-[#D64545] text-white border border-[#D64545] rounded-[6px] px-4 py-2 text-sm font-medium hover:bg-[#b93232]' : 'btn-primary'}
            onClick={onConfirm}
            disabled={loading}
          >
            {loading ? 'Processing...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

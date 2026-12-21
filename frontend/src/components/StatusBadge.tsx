import React from 'react';

const STATUS_STYLES: Record<string, { bg: string; text: string; border: string; label?: string }> = {
  uploaded: { bg: '#F2F4F7', text: '#344054', border: '#D0D5DD', label: 'Uploaded' },
  processing: { bg: '#EFF8FF', text: '#175CD3', border: '#B2DDFF', label: 'Processing' },
  proofreading_completed: { bg: '#EFF4FF', text: '#315B85', border: '#C7D7FE', label: 'Proofreading Completed' },
  under_review: { bg: '#FFFAEB', text: '#B54708', border: '#FEDF89', label: 'Under Review' },
  changes_requested: { bg: '#FFF4ED', text: '#C4320A', border: '#F9DBAF', label: 'Changes Requested' },
  approved: { bg: '#ECFDF3', text: '#218653', border: '#ABEFC6', label: 'Approved' },
  published: { bg: '#ECFDF3', text: '#065F46', border: '#6CE9A6', label: 'Finalized / Published' },
  rejected: { bg: '#FEF3F2', text: '#D64545', border: '#FECDCA', label: 'Rejected' },
  // Error states
  pending: { bg: '#FFFAEB', text: '#B54708', border: '#FEDF89', label: 'Pending' },
  accepted: { bg: '#ECFDF3', text: '#218653', border: '#ABEFC6', label: 'Accepted' },
  edited: { bg: '#EFF8FF', text: '#17365D', border: '#B2DDFF', label: 'Edited' },
  // Severities
  critical: { bg: '#FEF3F2', text: '#B42318', border: '#FECDCA', label: 'Critical' },
  high: { bg: '#FFF4ED', text: '#C4320A', border: '#F9DBAF', label: 'High' },
  medium: { bg: '#FFFAEB', text: '#B54708', border: '#FEDF89', label: 'Medium' },
  low: { bg: '#F2F4F7', text: '#344054', border: '#D0D5DD', label: 'Low' },
  // Capabilities
  full: { bg: '#ECFDF3', text: '#218653', border: '#ABEFC6', label: 'Full' },
  standard: { bg: '#EFF8FF', text: '#17365D', border: '#B2DDFF', label: 'Standard' },
  partial: { bg: '#FFFAEB', text: '#B54708', border: '#FEDF89', label: 'Partial' },
  basic: { bg: '#F2F4F7', text: '#475467', border: '#D0D5DD', label: 'Basic' },
  available: { bg: '#ECFDF3', text: '#218653', border: '#ABEFC6', label: 'Available' },
  available_cloud: { bg: '#EFF8FF', text: '#17365D', border: '#B2DDFF', label: 'Cloud API' },
  requires_setup: { bg: '#F2F4F7', text: '#667085', border: '#D0D5DD', label: 'Setup Needed' },
  unavailable: { bg: '#FEF3F2', text: '#D64545', border: '#FECDCA', label: 'Unavailable' },
  manual: { bg: '#EFF4FF', text: '#315B85', border: '#C7D7FE', label: 'Manual' },
  completed: { bg: '#ECFDF3', text: '#218653', border: '#ABEFC6', label: 'Completed' },
  failed: { bg: '#FEF3F2', text: '#D64545', border: '#FECDCA', label: 'Failed' },
};

export const StatusBadge: React.FC<{ value: string; label?: string }> = ({ value, label }) => {
  const key = (value || '').toLowerCase();
  const st = STATUS_STYLES[key] || { bg: '#F2F4F7', text: '#344054', border: '#D0D5DD' };
  const display = label || st.label || key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 text-xs font-medium rounded border whitespace-nowrap"
      style={{ backgroundColor: st.bg, color: st.text, borderColor: st.border }}
    >
      {display}
    </span>
  );
};

export const CategoryBadge: React.FC<{ category: string }> = ({ category }) => {
  const cat = (category || '').toLowerCase();
  const styles: Record<string, { bg: string; text: string; border: string }> = {
    spelling: { bg: '#FEF2F2', text: '#B91C1C', border: '#FECACA' },
    grammar: { bg: '#FFF7ED', text: '#C2410C', border: '#FED7AA' },
    sentence: { bg: '#FFF7ED', text: '#C2410C', border: '#FED7AA' },
    punctuation: { bg: '#FEFCE8', text: '#A16207', border: '#FEF08A' },
    capitalization: { bg: '#FEFCE8', text: '#A16207', border: '#FEF08A' },
    usage: { bg: '#EFF6FF', text: '#1D4ED8', border: '#BFDBFE' },
    repetition: { bg: '#EFF6FF', text: '#1D4ED8', border: '#BFDBFE' },
    script: { bg: '#EFF6FF', text: '#17365D', border: '#BFDBFE' },
  };
  const st = styles[cat] || styles.usage;
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 text-xs font-medium rounded border capitalize whitespace-nowrap"
      style={{ backgroundColor: st.bg, color: st.text, borderColor: st.border }}
    >
      {cat}
    </span>
  );
};

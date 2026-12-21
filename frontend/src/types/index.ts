export type UserRole = 'admin' | 'editor' | 'reviewer' | 'approver';

export interface User {
  id: number;
  email: string;
  full_name: string;
  department: string;
  designation: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface LanguageCapability {
  status: string;
  engine: string | null;
  notes: string;
}

export interface LanguageInfo {
  code: string;
  name: string;
  native_name: string;
  script: string;
  region: string;
  font_family: string;
  direction: 'ltr' | 'rtl';
  tesseract_code?: string | null;
  proofreading: LanguageCapability;
  ocr: LanguageCapability;
  translation: LanguageCapability;
}

export interface EngineStatus {
  tesseract_available: boolean;
  libreoffice_available: boolean;
  gemini_configured: boolean;
  openai_configured: boolean;
  google_translate_configured: boolean;
  libretranslate_configured: boolean;
  languagetool_configured: boolean;
  ocr_space_configured: boolean;
  external_ai_enabled: boolean;
  local_proofreading_available: boolean;
  local_meaning_check_available: boolean;
  local_consistency_check_available: boolean;
  supported_language_count: number;
  database_dialect: string;
  max_upload_size_mb?: number;
  allowed_extensions?: string[];
}

export interface DetectedLanguage {
  code: string;
  name: string;
  script: string;
  share: number;
}

export interface DocumentItem {
  id: number;
  title: string;
  original_filename: string;
  file_extension: string;
  mime_type: string;
  file_size: number;
  sha256_hash: string;
  reference_number?: string | null;
  department: string;
  document_type: string;
  source_language?: string | null;
  detected_languages: DetectedLanguage[];
  is_mixed_language: boolean;
  is_scanned: boolean;
  page_count: number;
  status: string;
  extraction_status: string;
  ocr_status: string;
  ocr_engine?: string | null;
  extraction_notes: string[];
  extracted_summary: Record<string, number>;
  last_proofread_engine?: string | null;
  last_proofread_at?: string | null;
  proofread_notes: string[];
  corrected_format?: string | null;
  reconstruction_notes: string[];
  latest_version_number: number;
  owner_id?: number | null;
  owner_name?: string | null;
  error_count: number;
  resolved_error_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentAsset {
  id: number;
  asset_type: string;
  filename: string;
  mime_type: string;
  page_number: number;
  width?: number | null;
  height?: number | null;
  bbox?: number[] | null;
  label?: string | null;
}

export interface StructuredBlock {
  id: string;
  type: string;
  level?: number | null;
  page_number: number;
  index: number;
  text: string;
  original_text?: string;
  style?: string;
  formatting?: Record<string, unknown>;
  detected_language?: string;
  detected_script?: string;
  is_mixed_language?: boolean;
  hyperlinks?: { text: string; url: string }[];
}

export interface ExtractedTable {
  id: string;
  page_number: number;
  sheet_name?: string;
  row_count: number;
  col_count: number;
  rows: string[][];
}

export interface ProofreadingError {
  id: number;
  document_id: number;
  block_id: string;
  page_number: number;
  paragraph_index: number;
  start_offset: number;
  end_offset: number;
  language: string;
  category: string;
  original_text: string;
  suggested_text: string;
  final_text?: string | null;
  context_snippet?: string | null;
  explanation: string;
  confidence?: number | null;
  engine: string;
  is_protected_entity: boolean;
  protected_entity_reason?: string | null;
  status: 'pending' | 'accepted' | 'rejected' | 'edited';
  reviewed_at?: string | null;
}

export interface TranslationRecord {
  id: number;
  document_id: number;
  source_language: string;
  source_language_name: string;
  target_language: string;
  target_language_name: string;
  target_direction: 'ltr' | 'rtl';
  target_font_family: string;
  engine: string;
  status: string;
  segments: {
    block_id: string;
    page_number: number;
    type: string;
    source_text: string;
    translated_text: string;
  }[];
  notes: string[];
  created_at: string;
  updated_at: string;
}

export interface MeaningFinding {
  block_id: string;
  page_number: number;
  category: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  original_sentence: string;
  modified_sentence: string;
  difference: string;
  explanation: string;
  recommendation: string;
}

export interface MeaningCheckResult {
  id: number;
  comparison_mode: string;
  target_language?: string | null;
  engine: string;
  overall_similarity?: number | null;
  risk_level: string;
  findings: MeaningFinding[];
  summary: string;
  created_at: string;
}

export interface ConsistencyFinding {
  doc_a_id: number;
  doc_a_title: string;
  doc_b_id: number;
  doc_b_title: string;
  category: string;
  content_a: string;
  content_b: string;
  location: string;
  explanation: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  note?: string;
}

export interface VersionRecord {
  id: number;
  version_number: number;
  version_type: string;
  description: string;
  status: string;
  modified_by_name: string;
  has_file: boolean;
  created_at: string;
}

export interface ApprovalRecord {
  id: number;
  action: string;
  from_status: string;
  to_status: string;
  actor_name: string;
  actor_role: string;
  approved_changes_count: number;
  rejected_changes_count: number;
  comments?: string | null;
  created_at: string;
}

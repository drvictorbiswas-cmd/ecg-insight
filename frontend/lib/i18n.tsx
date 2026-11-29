"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Lang = "en" | "hi";

type Dict = Record<string, string>;

const en: Dict = {
  brand: "ECG Insight",
  tagline: "Read any ECG. In 24 seconds.",
  heroLead:
    "Photo, scan, PDF or raw signal — with the evidence, the measurements and the beats behind every finding.",
  start: "Analyse an ECG",
  trust: "Nothing is stored · Decision support, not a diagnosis",
  dropTitle: "Drop an ECG here",
  dropSub: "or paste with ⌘V — JPG, PNG, PDF, WFDB, EDF, CSV, XML",
  chooseFile: "Choose file",
  useCamera: "Use camera",
  analysing: "Analysing",
  stagedFile: "Ready to analyse",
  change: "Change",
  analyse: "Analyse",
  addContext: "Add context (optional)",
  contextHint: "Age, sex, symptoms — sharpens the differential, never blocks analysis.",
  age: "Age",
  sex: "Sex",
  male: "Male",
  female: "Female",
  symptom: "Symptom",
  symptomNone: "Not specified",
  chestPain: "Chest pain now",
  dyspnea: "Breathlessness",
  palpitations: "Palpitations",
  syncope: "Fainted",
  qtDrugs: "On QT-prolonging drugs",
  processing: "Analysing",
  stepLeads: "Detecting leads",
  stepDigitise: "Digitising",
  stepAnalyse: "Analysing",
  stepReport: "Building report",
  stepFailed: "Step failed",
  retry: "Retry",
  useDifferent: "Use a different file",
  redFlag: "Red flag",
  acknowledge: "Acknowledge",
  acknowledged: "Acknowledged",
  measurements: "Measurements",
  findings: "Findings",
  differential: "Differential",
  nextSteps: "Suggested next steps",
  evidence: "Evidence & limits",
  downloadPdf: "Download PDF",
  share: "Share link",
  shareTitle: "Create a secure share link",
  shareBody:
    "Shares the report and digitised waveform only — no original image, no identifiers. The link expires and can be revoked.",
  shareCreate: "Create link",
  copy: "Copy",
  copied: "Copied",
  expires: "Expires",
  newAnalysis: "New ECG",
  original: "Original",
  digitised: "Digitised",
  overlay: "Overlay",
  lead: "Lead",
  caliper: "Caliper",
  caliperHint: "Drag the handles to measure. Arrow keys nudge by 1 px.",
  interval: "Interval",
  amplitude: "Amplitude",
  instantHr: "Rate",
  resetZoom: "Reset",
  zoomIn: "Zoom in",
  zoomOut: "Zoom out",
  hr: "Heart rate",
  pr: "PR",
  qrs: "QRS",
  qt: "QT",
  qtc: "QTc",
  axis: "Axis",
  rhythm: "Rhythm",
  beats: "beats",
  why: "Why",
  quality: "Recording quality",
  qualityBlocked: "This recording cannot be read reliably",
  qualityAdvice: "How to re-shoot",
  calibration: "Calibration",
  retake: "Re-shoot guidelines",
  confidenceHigh: "High confidence",
  confidenceModerate: "Moderate confidence",
  confidenceLow: "Low confidence",
  confidenceAbstain: "Abstains",
  critical: "Critical",
  warning: "Needs review",
  info: "Note",
  normal: "Normal",
  language: "हिंदी",
  theme: "Toggle theme",
  modelSignal: "Model signal",
  loading: "Loading",
  errorTitle: "That did not work",
  errorBody: "The analysis could not be completed. Your file was not stored.",
  tryAgain: "Try again",
  sample: "Try a sample ECG",
  sampleHint: "PTB-XL record 00001 (normal, 100 Hz)",
  safetyTitle: "Built to be checked, not trusted blindly",
  safetyBody:
    "Decision support only. Every finding names its leads and beats, abstains when the recording is poor, and keeps the clinician in the loop.",
  shareLinkReady: "Share link ready",
  openShare: "Open",
  reportFor: "Report",
  created: "Created",
  source: "Source",
  fidelity: "Digitisation fidelity",
  disclaimer: "Safety",
  ambiguousLead: "Lead labels could not be read — verify the lead order.",
  noFindings: "No findings",
  severityLegend: "Critical · Needs review · Note · Normal",
  langSwitch: "Switch language",
  skipToReport: "Skip to report",
};

const hi: Dict = {
  brand: "ECG Insight",
  tagline: "कोई भी ईसीजी पढ़ें। 24 सेकंड में।",
  heroLead:
    "फोटो, स्कैन, PDF या कच्चा सिग्नल — हर निष्कर्ष के साथ माप, लीड और बीट का प्रमाण।",
  start: "ईसीजी जाँचें",
  trust: "कुछ भी संग्रहीत नहीं होता · यह निर्णय सहायता है, निदान नहीं",
  dropTitle: "ईसीजी यहाँ छोड़ें",
  dropSub: "या ⌘V से पेस्ट करें — JPG, PNG, PDF, WFDB, EDF, CSV, XML",
  chooseFile: "फ़ाइल चुनें",
  useCamera: "कैमरा खोलें",
  analysing: "जाँच हो रही है",
  stagedFile: "जाँच के लिए तैयार",
  change: "बदलें",
  analyse: "जाँचें",
  addContext: "अतिरिक्त जानकारी (वैकल्पिक)",
  contextHint: "आयु, लिंग, लक्षण — संभावनाएँ बेहतर होती हैं, जाँच कभी नहीं रुकती।",
  age: "आयु",
  sex: "लिंग",
  male: "पुरुष",
  female: "महिला",
  symptom: "लक्षण",
  symptomNone: "नहीं बताया",
  chestPain: "अभी सीने में दर्द",
  dyspnea: "साँस फूलना",
  palpitations: "धड़कन तेज़",
  syncope: "बेहोशी",
  qtDrugs: "QT बढ़ाने वाली दवाएँ",
  processing: "जाँच जारी",
  stepLeads: "लीड पहचान",
  stepDigitise: "डिजिटाइज़",
  stepAnalyse: "विश्लेषण",
  stepReport: "रिपोर्ट बन रही है",
  stepFailed: "चरण विफल",
  retry: "पुनः प्रयास",
  useDifferent: "दूसरी फ़ाइल",
  redFlag: "रेड फ्लैग",
  acknowledge: "स्वीकार करें",
  acknowledged: "स्वीकृत",
  measurements: "माप",
  findings: "निष्कर्ष",
  differential: "संभावित निदान",
  nextSteps: "सुझाए गए अगले कदम",
  evidence: "प्रमाण और सीमाएँ",
  downloadPdf: "PDF डाउनलोड",
  share: "शेयर लिंक",
  shareTitle: "सुरक्षित शेयर लिंक बनाएँ",
  shareBody:
    "केवल रिपोर्ट और डिजिटाइज़ तरंग साझा होती है — मूल चित्र या पहचान नहीं। लिंक की समय-सीमा है और रद्द किया जा सकता है।",
  shareCreate: "लिंक बनाएँ",
  copy: "कॉपी",
  copied: "कॉपी हो गया",
  expires: "समाप्ति",
  newAnalysis: "नई ईसीजी",
  original: "मूल",
  digitised: "डिजिटाइज़",
  overlay: "ओवरले",
  lead: "लीड",
  caliper: "कैलिपर",
  caliperHint: "मापने के लिए हैंडल खींचें। तीर कुंजियाँ 1 px आगे बढ़ाती हैं।",
  interval: "अंतराल",
  amplitude: "आयाम",
  instantHr: "दर",
  resetZoom: "रीसेट",
  zoomIn: "ज़ूम इन",
  zoomOut: "ज़ूम आउट",
  hr: "हृदय गति",
  pr: "PR",
  qrs: "QRS",
  qt: "QT",
  qtc: "QTc",
  axis: "अक्ष",
  rhythm: "लय",
  beats: "बीट",
  why: "क्यों",
  quality: "रिकॉर्डिंग गुणवत्ता",
  qualityBlocked: "यह रिकॉर्डिंग भरोसे से नहीं पढ़ी जा सकती",
  qualityAdvice: "दोबारा कैसे लें",
  calibration: "कैलिब्रेशन",
  retake: "दोबारा लेने के निर्देश",
  confidenceHigh: "उच्च विश्वास",
  confidenceModerate: "मध्यम विश्वास",
  confidenceLow: "कम विश्वास",
  confidenceAbstain: "अनिर्णीत",
  critical: "गंभीर",
  warning: "समीक्षा आवश्यक",
  info: "टिप्पणी",
  normal: "सामान्य",
  language: "English",
  theme: "थीम बदलें",
  modelSignal: "मॉडल संकेत",
  loading: "लोड हो रहा है",
  errorTitle: "यह काम नहीं कर सका",
  errorBody: "विश्लेषण पूरा नहीं हो सका। आपकी फ़ाइल संग्रहीत नहीं की गई।",
  tryAgain: "पुनः प्रयास करें",
  sample: "नमूना ईसीजी देखें",
  sampleHint: "PTB-XL रिकॉर्ड 00001 (सामान्य, 100 Hz)",
  safetyTitle: "जाँच के लिए बना, अंध विश्वास के लिए नहीं",
  safetyBody:
    "केवल निर्णय सहायता। हर निष्कर्ष अपनी लीड और बीट बताता है, खराब रिकॉर्डिंग पर अनिर्णीत रहता है, और चिकित्सक को निर्णय में रखता है।",
  shareLinkReady: "शेयर लिंक तैयार",
  openShare: "खोलें",
  reportFor: "रिपोर्ट",
  created: "बनाई गई",
  source: "स्रोत",
  fidelity: "डिजिटाइज़ विश्वसनीयता",
  disclaimer: "सुरक्षा",
  ambiguousLead: "लीड लेबल नहीं पढ़े जा सके — क्रम जाँचें।",
  noFindings: "कोई निष्कर्ष नहीं",
  severityLegend: "गंभीर · समीक्षा · टिप्पणी · सामान्य",
  langSwitch: "भाषा बदलें",
  skipToReport: "रिपोर्ट पर जाएँ",
};

const dictionaries: Record<Lang, Dict> = { en, hi };

interface I18nValue {
  lang: Lang;
  setLang: (l: Lang) => void;
  toggle: () => void;
  t: (key: keyof typeof en) => string;
  pick: (enText?: string, hiText?: string) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");

  useEffect(() => {
    const stored = typeof window !== "undefined" ? window.localStorage.getItem("ecg.lang") : null;
    if (stored === "en" || stored === "hi") setLangState(stored);
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try {
      window.localStorage.setItem("ecg.lang", l);
    } catch {
      /* private mode */
    }
  }, []);

  const value = useMemo<I18nValue>(
    () => ({
      lang,
      setLang,
      toggle: () => setLang(lang === "en" ? "hi" : "en"),
      t: (key) => dictionaries[lang][key] ?? dictionaries.en[key] ?? String(key),
      pick: (enText, hiText) => (lang === "hi" ? hiText || enText || "" : enText || hiText || ""),
    }),
    [lang, setLang],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}

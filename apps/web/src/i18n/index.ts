import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./en";
import ta from "./ta";

export type AppLanguage = "en" | "ta";

const STORAGE_KEY = "arogya.lang";

function readSavedLanguage(): AppLanguage {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "ta" || saved === "en") {
      return saved;
    }
  } catch {
    // localStorage can be unavailable in private mode; fall back to English.
  }
  return "en";
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    ta: { translation: ta },
  },
  lng: readSavedLanguage(),
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export function currentLanguage(): AppLanguage {
  return i18n.language === "ta" ? "ta" : "en";
}

export function applyLanguage(language: AppLanguage): void {
  void i18n.changeLanguage(language);
  document.documentElement.lang = language;
  try {
    window.localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // Ignore storage errors; the language still changes for this session.
  }
}

document.documentElement.lang = currentLanguage();

export default i18n;

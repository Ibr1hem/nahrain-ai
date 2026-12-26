import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import { View } from 'react-native';

const LangCtx = createContext({
  lang: 'ar',
  isAr: true,
  t: (ar, en) => ar,
  toggleLang: () => {},
});

export function LangProvider({ children }) {
  const [lang, setLang] = useState('ar');
  const isAr = lang === 'ar';

  global.__NAHRAIN_LANG__ = lang;

  const t = useCallback((ar, en) => (isAr ? ar : en), [isAr]);

  const toggleLang = useCallback(() => {
    setLang((prev) => (prev === 'ar' ? 'en' : 'ar'));
  }, []);

  const value = useMemo(() => ({ lang, isAr, t, toggleLang }), [lang, isAr, t, toggleLang]);

  return (
    <LangCtx.Provider value={value}>
      <View key={lang} style={{ flex: 1, direction: isAr ? 'rtl' : 'ltr' }}>
        {children}
      </View>
    </LangCtx.Provider>
  );
}
export function useLang() {
  return useContext(LangCtx);
}

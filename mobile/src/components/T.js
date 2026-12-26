import React from 'react';
import { Text as RNText } from 'react-native';
import { useLang } from '../contexts/LangCtx';
import { translateText } from '../i18n/translate';
import { fonts } from '../theme';

function translateChildren(children, lang) {
  if (children == null || typeof children === 'boolean') return children;
  if (typeof children === 'string') return translateText(children, lang);
  if (typeof children === 'number') return children;
  if (Array.isArray(children)) {
    return children.map((child, i) =>
      React.isValidElement(child) ? child : translateChildren(child, lang)
    );
  }
  return children;
}

export default function T({ children, style, ...props }) {
  const { lang, isAr } = useLang();
  return (
    <RNText
      style={[
        {
          fontFamily: isAr ? fonts.ar : fonts.num,
          writingDirection: isAr ? 'rtl' : 'ltr',
          textAlign: isAr ? 'right' : 'left',
        },
        style,
      ]}
      {...props}
    >
      {translateChildren(children, lang)}
    </RNText>
  );
}

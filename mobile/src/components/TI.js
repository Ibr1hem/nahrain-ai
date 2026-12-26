import React from 'react';
import { TextInput as RNTextInput } from 'react-native';
import { useLang } from '../contexts/LangCtx';
import { translateText } from '../i18n/translate';
import { colors, fonts } from '../theme';

export default function TI({ style, placeholder, ...props }) {
  const { lang, isAr } = useLang();
  return (
    <RNTextInput
      style={[
        {
          fontFamily: isAr ? fonts.ar : fonts.num,
          color: colors.slate900,
          writingDirection: isAr ? 'rtl' : 'ltr',
          textAlign: isAr ? 'right' : 'left',
        },
        style,
      ]}
      placeholder={translateText(placeholder, lang)}
      {...props}
    />
  );
}

// Theme tokens — mirrors styles.css :root variables
export const colors = {
  blue: '#2563EB',
  blue50: '#EFF6FF',
  blue100: '#DBEAFE',
  cyan: '#06B6D4',
  cyan50: '#ECFEFF',
  navy: '#0F172A',
  slate900: '#0F172A',
  slate800: '#1E293B',
  slate700: '#334155',
  slate600: '#475569',
  slate500: '#64748B',
  slate400: '#94A3B8',
  slate300: '#CBD5E1',
  slate200: '#E2E8F0',
  slate100: '#F1F5F9',
  slate50: '#F8FAFC',
  green: '#10B981',
  green50: '#ECFDF5',
  amber: '#F59E0B',
  amber50: '#FFFBEB',
  red: '#EF4444',
  red50: '#FEF2F2',
  purple: '#7C3AED',
  purple50: '#F5F3FF',
  bg: '#F8FAFC',
  card: '#FFFFFF',
  border: 'rgba(15, 23, 42, 0.06)',
  borderStrong: 'rgba(15, 23, 42, 0.10)',
};

export const fonts = {
  ar: 'IBMPlexSansArabic_400Regular',
  arMedium: 'IBMPlexSansArabic_500Medium',
  arSemi: 'IBMPlexSansArabic_600SemiBold',
  arBold: 'IBMPlexSansArabic_700Bold',
  num: 'Inter_500Medium',
  numSemi: 'Inter_600SemiBold',
  numBold: 'Inter_700Bold',
  mono: 'JetBrainsMono_500Medium',
};

export const shadows = {
  sm: {
    shadowColor: '#0F172A',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.06,
    shadowRadius: 3,
    elevation: 1,
  },
  md: {
    shadowColor: '#0F172A',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.08,
    shadowRadius: 12,
    elevation: 3,
  },
  lg: {
    shadowColor: '#0F172A',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.1,
    shadowRadius: 24,
    elevation: 6,
  },
};

// Card base style used everywhere
export const card = {
  backgroundColor: colors.card,
  borderRadius: 18,
  borderWidth: 1,
  borderColor: colors.border,
  padding: 16,
  ...shadows.sm,
};

export const cardFlat = {
  ...card,
  shadowOpacity: 0,
  elevation: 0,
};

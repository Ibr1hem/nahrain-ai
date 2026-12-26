import React from 'react';
import { View, StyleSheet } from 'react-native';
import T from './T';
import { useNav } from '../contexts/NavCtx';
import { colors, fonts } from '../theme';
import NavIcon from './NavIcon';
import { IconButton } from './Button';

// RTL Arabic header — title centered, leading back, trailing slot, optional chips row
export default function ScreenHeader({
  title,
  subtitle,
  leading = 'back',
  trailing = null,
  chips = null,
  onBack,
  topInset = 56,
}) {
  const { back } = useNav();
  return (
    <View style={[styles.header, { paddingTop: topInset }]}>
      <View style={styles.row}>
        {leading === 'back' ? (
          <IconButton onPress={() => (onBack || back)()}>
            <NavIcon name="back" color={colors.slate700} />
          </IconButton>
        ) : leading ? (
          <IconButton>{leading}</IconButton>
        ) : (
          <View style={{ width: 38 }} />
        )}
        <View style={{ flex: 1, alignItems: 'center' }}>
          {subtitle ? (
            typeof subtitle === 'string' ? (
              <T style={styles.sub}>{subtitle}</T>
            ) : (
              <View style={{ flexDirection: 'row', alignItems: 'center' }}>{subtitle}</View>
            )
          ) : null}
          <T style={styles.title}>{title}</T>
        </View>
        {trailing || <View style={{ width: 38 }} />}
      </View>
      {chips && <View style={styles.chips}>{chips}</View>}
    </View>
  );
}

const styles = StyleSheet.create({
  header: {
    paddingHorizontal: 20,
    paddingBottom: 14,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    zIndex: 2,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  title: {
    fontSize: 19,
    fontFamily: fonts.arBold,
    color: colors.slate900,
    textAlign: 'center',
  },
  sub: {
    fontSize: 12,
    color: colors.slate500,
    fontFamily: fonts.ar,
    marginBottom: 2,
    textAlign: 'center',
  },
  chips: {
    flexDirection: 'row',
    gap: 6,
    marginTop: 10,
    flexWrap: 'wrap',
  },
});

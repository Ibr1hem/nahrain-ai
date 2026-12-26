// Header button for the Expert screen: shows expert login state and hosts the
// login / logout modal. When an expert is logged in, their chat messages are
// attributed on the backend (captured insights carry their expert_id).
import React from 'react';
import { View, Pressable, Modal, ActivityIndicator, StyleSheet } from 'react-native';
import TI from './TI';
import T from './T';
import { colors, fonts, shadows } from '../theme';
import NavIcon from './NavIcon';
import { useAuth } from '../contexts/AuthCtx';

function initialOf(name) {
  const s = (name || '').trim();
  return s ? s[0] : '؟';
}

export default function ExpertAuthButton() {
  const { expert, isLoggedIn, busy, error, login, logout } = useAuth();
  const [open, setOpen] = React.useState(false);
  const [username, setUsername] = React.useState('');
  const [password, setPassword] = React.useState('');

  const close = () => {
    setOpen(false);
    setUsername('');
    setPassword('');
  };

  const onSubmit = async () => {
    const res = await login(username.trim(), password);
    if (res.ok) close();
  };

  return (
    <>
      <Pressable
        onPress={() => setOpen(true)}
        hitSlop={8}
        style={[styles.trigger, isLoggedIn && styles.triggerActive]}
      >
        {isLoggedIn ? (
          <T style={styles.avatarInitial}>{initialOf(expert?.name)}</T>
        ) : (
          <NavIcon name="shield" color={colors.slate600} size={18} />
        )}
      </Pressable>

      <Modal visible={open} transparent animationType="fade" onRequestClose={close}>
        <Pressable style={styles.backdrop} onPress={close}>
          <Pressable style={styles.card} onPress={(e) => e.stopPropagation?.()}>
            {isLoggedIn ? (
              <View>
                <View style={styles.profileRow}>
                  <View style={styles.avatarLg}>
                    <T style={styles.avatarLgText}>{initialOf(expert?.name)}</T>
                  </View>
                  <View style={{ flex: 1 }}>
                    <T style={styles.name}>{expert?.name}</T>
                    {!!expert?.role && <T style={styles.role}>{expert.role}</T>}
                  </View>
                </View>
                <T style={styles.note}>
                  أنت مسجّل كخبير. ستُنسب أي معلومة تشاركها إلى حسابك وتُرسَل
                  للمراجعة قبل اعتمادها.
                </T>
                <Pressable
                  style={[styles.btn, styles.btnGhost]}
                  onPress={() => {
                    logout();
                    close();
                  }}
                >
                  <T style={styles.btnGhostText}>تسجيل الخروج</T>
                </Pressable>
              </View>
            ) : (
              <View>
                <T style={styles.title}>تسجيل دخول الخبير</T>
                <T style={styles.subtitle}>
                  سجّل الدخول لتُنسب ملاحظاتك الميدانية إليك وتُراجَع قبل اعتمادها.
                </T>

                <TI
                  style={styles.input}
                  placeholder="اسم المستخدم"
                  placeholderTextColor={colors.slate400}
                  autoCapitalize="none"
                  autoCorrect={false}
                  value={username}
                  onChangeText={setUsername}
                />
                <TI
                  style={styles.input}
                  placeholder="كلمة المرور"
                  placeholderTextColor={colors.slate400}
                  secureTextEntry
                  value={password}
                  onChangeText={setPassword}
                  onSubmitEditing={onSubmit}
                />

                {!!error && <T style={styles.error}>{error}</T>}

                <Pressable
                  style={[styles.btn, styles.btnPrimary, (busy || !username || !password) && styles.btnDisabled]}
                  onPress={onSubmit}
                  disabled={busy || !username || !password}
                >
                  {busy ? (
                    <ActivityIndicator color="#fff" />
                  ) : (
                    <T style={styles.btnPrimaryText}>دخول</T>
                  )}
                </Pressable>

              </View>
            )}
          </Pressable>
        </Pressable>
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  trigger: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.slate100,
    borderWidth: 1,
    borderColor: colors.border,
  },
  triggerActive: { backgroundColor: colors.purple, borderColor: colors.purple },
  avatarInitial: { color: '#fff', fontFamily: fonts.arBold, fontSize: 16 },

  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(15,23,42,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  card: {
    width: '100%',
    maxWidth: 360,
    backgroundColor: colors.card,
    borderRadius: 20,
    padding: 20,
    ...shadows.lg,
  },
  title: { fontSize: 18, fontFamily: fonts.arBold, color: colors.slate900, textAlign: 'right' },
  subtitle: {
    fontSize: 12,
    color: colors.slate500,
    fontFamily: fonts.ar,
    textAlign: 'right',
    marginTop: 6,
    marginBottom: 14,
    lineHeight: 18,
  },
  input: {
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 11,
    fontSize: 14,
    color: colors.slate900,
    fontFamily: fonts.ar,
    textAlign: 'right',
    marginBottom: 10,
    backgroundColor: colors.slate50,
  },
  error: { color: colors.red, fontSize: 12, fontFamily: fonts.arMedium, textAlign: 'right', marginBottom: 8 },
  btn: { borderRadius: 12, paddingVertical: 13, alignItems: 'center', justifyContent: 'center', marginTop: 4 },
  btnPrimary: { backgroundColor: colors.purple },
  btnPrimaryText: { color: '#fff', fontFamily: fonts.arBold, fontSize: 15 },
  btnDisabled: { opacity: 0.5 },
  btnGhost: { backgroundColor: colors.red50, marginTop: 12 },
  btnGhostText: { color: colors.red, fontFamily: fonts.arBold, fontSize: 15 },
  hint: { fontSize: 11, color: colors.slate400, fontFamily: fonts.mono, textAlign: 'center', marginTop: 12 },

  profileRow: { flexDirection: 'row', alignItems: 'center', gap: 12, marginBottom: 12 },
  avatarLg: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: colors.purple,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarLgText: { color: '#fff', fontFamily: fonts.arBold, fontSize: 20 },
  name: { fontSize: 16, fontFamily: fonts.arBold, color: colors.slate900, textAlign: 'right' },
  role: { fontSize: 12, color: colors.slate500, fontFamily: fonts.arMedium, textAlign: 'right', marginTop: 2 },
  note: { fontSize: 12, color: colors.slate500, fontFamily: fonts.ar, textAlign: 'right', lineHeight: 18 },
});

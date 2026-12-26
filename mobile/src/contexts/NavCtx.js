import { useNavigation } from '@react-navigation/native';
import { useCallback, useMemo } from 'react';

// Map original screen ids (used everywhere in the web app) to RN route names
const SCREEN_ROUTES = {
  home: 'Home',
  map: 'Map',
  gov: 'Governorate',
  sim: 'Simulation',
  results: 'Results',
  fcast: 'Forecast',
  expert: 'Expert',
  history: 'ChatHistory',
  dams: 'Dams',
  sources: 'Sources',
  cred: 'Credibility',
  search: 'Home',
};

// Same API as the web app's NavCtx: { go, back }
export function useNav() {
  const navigation = useNavigation();

  const go = useCallback(
    (id, params) => {
      const route = SCREEN_ROUTES[id];
      if (!route) return;
      navigation.navigate(route, params);
    },
    [navigation]
  );

  const back = useCallback(() => {
    if (navigation.canGoBack()) navigation.goBack();
    else navigation.navigate('Home');
  }, [navigation]);

  return useMemo(() => ({ go, back }), [go, back]);
}

export { SCREEN_ROUTES };

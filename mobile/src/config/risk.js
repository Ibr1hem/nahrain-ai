// Cut-offs for the backend's criticality score (0 to 1). WARNING and DANGER
// must match RISK_BIN_* in nahrain-backend/services/water_balance.py.
export const RISK_WARNING = 0.04;
export const RISK_DANGER = 0.25;
// Display only: the top colour on the map's forecast tab.
export const RISK_CRITICAL = 0.6;

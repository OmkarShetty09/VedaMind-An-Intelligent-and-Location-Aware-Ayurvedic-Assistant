import { useCallback, useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";

import { clearError, fetchMe, login, logout, register, syncTimezone, updateConsent } from "../store/authSlice.js";
import { getAccessToken } from "../api/client.js";
import { abortStream } from "./useSSE.js";

export function useAuth() {
  const dispatch = useDispatch();
  const { user, status, consentStatus, error } = useSelector((s) => s.auth);

  useEffect(() => {
    if (status === "idle") {
      if (getAccessToken()) {
        dispatch(fetchMe());
      } else {
        dispatch({ type: "auth/noSession" });
      }
    }
  }, [dispatch, status]);

  const userId = user?.id;
  useEffect(() => {
    if (status === "authenticated" && userId) dispatch(syncTimezone());
  }, [dispatch, status, userId]);

  const signIn = useCallback((payload) => dispatch(login(payload)), [dispatch]);
  const signUp = useCallback((payload) => dispatch(register(payload)), [dispatch]);
  const signOut = useCallback(() => {
    abortStream();
    return dispatch(logout());
  }, [dispatch]);
  const acceptConsent = useCallback(() => dispatch(updateConsent(true)), [dispatch]);
  const dismissError = useCallback(() => dispatch(clearError()), [dispatch]);

  return {
    user,
    isAuthenticated: status === "authenticated",
    // "idle" = session not resolved yet (e.g. right after a page refresh, before /users/me answers).
    loading: status === "loading" || status === "idle",
    consentAccepted: Boolean(user?.consent_accepted),
    consentStatus,
    error,
    signIn,
    signUp,
    signOut,
    acceptConsent,
    dismissError,
  };
}

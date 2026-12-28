import { useCallback, useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";

import { setCoords, setPermission } from "../store/locationSlice.js";

/** Reads the device position into the store. LocationProvider persists it for the signed-in user. */
export function useGeolocation({ autoRequest = true } = {}) {
  const dispatch = useDispatch();
  const { coords, permission } = useSelector((s) => s.location);

  const request = useCallback(() => {
    if (!("geolocation" in navigator)) {
      dispatch(setPermission("unsupported"));
      return;
    }
    dispatch(setPermission("prompt"));
    navigator.geolocation.getCurrentPosition(
      // Two decimals are about 1 km: enough for sunrise and weather, too coarse to find a home.
      (pos) => dispatch(setCoords({ lat: +pos.coords.latitude.toFixed(2), lon: +pos.coords.longitude.toFixed(2) })),
      () => dispatch(setPermission("denied")),
      { enableHighAccuracy: false, timeout: 10_000, maximumAge: 600_000 }
    );
  }, [dispatch]);

  useEffect(() => {
    if (!autoRequest || permission !== "unknown") return;
    // Only when it was allowed before. Otherwise the user decides, with the button on the Dinacharya page.
    navigator.permissions
      ?.query({ name: "geolocation" })
      .then((status) => status.state === "granted" && request())
      .catch(() => {});
  }, [autoRequest, permission, request]);

  return { coords, permission, request };
}

// Saved missions, shared by the sidebar and the Missions view. Call `missionsChanged()`
// after saving so every list refreshes.

import {useEffect, useState} from 'react';

import {useMissions} from '../api';

const EVENT = 'anthill:missions-changed';

export function missionsChanged() {
  window.dispatchEvent(new Event(EVENT));
}

export function useMissionList() {
  const [key, setKey] = useState(0);
  useEffect(() => {
    const bump = () => setKey(k => k + 1);
    window.addEventListener(EVENT, bump);
    return () => window.removeEventListener(EVENT, bump);
  }, []);
  return useMissions(key);
}

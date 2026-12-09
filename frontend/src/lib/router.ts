// Mini-Hash-Router: die Seiten laufen unter #/<name>, z. B. #/ueberblick.
// Reicht völlig für ein Dashboard mit 6 Seiten – ohne Extra-Abhängigkeit.

import { useSyncExternalStore } from 'react';

export function getRouteFromHash(hash: string): string {
  const route = hash.replace(/^#\/?/, '').split(/[/?#]/)[0];
  return route;
}

function subscribe(callback: () => void): () => void {
  window.addEventListener('hashchange', callback);
  return () => window.removeEventListener('hashchange', callback);
}

export function useHashRoute(): string {
  return useSyncExternalStore(
    subscribe,
    () => getRouteFromHash(window.location.hash),
    () => '',
  );
}

export function navigate(route: string): void {
  window.location.hash = `#/${route}`;
}

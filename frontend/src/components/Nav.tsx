// Seitennavigation 01–06 wie im Mockup.

import { navigate } from '../lib/router';

export interface NavItem {
  id: string;
  label: string;
}

export function Nav({ items, current }: { items: NavItem[]; current: string }) {
  return (
    <nav className="nav" aria-label="Seiten">
      <div className="nav-title">Daten-Cockpit</div>
      <div className="nav-subtitle">E-Commerce-Controlling für Amazon, Otto und bol.com</div>
      {items.map((item, index) => {
        const active = item.id === current;
        return (
          <a
            key={item.id}
            className={active ? 'nav-link nav-link-active' : 'nav-link'}
            href={`#/${item.id}`}
            aria-current={active ? 'page' : undefined}
            onClick={() => navigate(item.id)}
          >
            <span className="nav-number">{String(index + 1).padStart(2, '0')}</span>
            {item.label}
          </a>
        );
      })}
    </nav>
  );
}

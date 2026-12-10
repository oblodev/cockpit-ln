// App-Shell: Banner, Navigation, Seitenkopf und Seiteninhalt per Hash-Routing.

import { Banner } from './components/Banner';
import { Nav, type NavItem } from './components/Nav';
import { PageHeader } from './components/PageHeader';
import { useDashboardData } from './data/DashboardDataProvider';
import { useHashRoute } from './lib/router';
import { AdsPage } from './pages/AdsPage';
import { ContributionMarginPage } from './pages/ContributionMarginPage';
import { OverviewPage } from './pages/OverviewPage';
import { QualityPage } from './pages/QualityPage';
import { ReturnsPage } from './pages/ReturnsPage';
import { StockPage } from './pages/StockPage';

interface PageDef extends NavItem {
  question: string;
  /** Wie der Kopf rechts den Zeitraum anzeigt (Auswahl, Monatsauswahl ohne Gesamtzeitraum, Stichtag, Gesamtzeitraum). */
  monthMode?: 'select' | 'select-month' | 'stichtag' | 'total';
  content: () => React.ReactNode;
}

const PAGES: PageDef[] = [
  {
    id: 'ueberblick',
    label: 'Überblick',
    question: 'Wie läuft es diesen Monat?',
    monthMode: 'select-month',
    content: () => <OverviewPage />,
  },
  {
    id: 'deckungsbeitrag',
    label: 'Deckungsbeitrag',
    question: 'Womit verdienen wir wirklich Geld?',
    content: () => <ContributionMarginPage />,
  },
  {
    id: 'lager',
    label: 'Lager',
    question: 'Was geht bald aus, was liegt zu lange?',
    monthMode: 'stichtag',
    content: () => <StockPage />,
  },
  {
    id: 'werbung',
    label: 'Werbung',
    question: 'Lohnt sich die Werbung?',
    content: () => <AdsPage />,
  },
  {
    id: 'retouren',
    label: 'Retouren',
    question: 'Wo kommen Retouren her?',
    monthMode: 'total',
    content: () => <ReturnsPage />,
  },
  {
    id: 'datenqualitaet',
    label: 'Datenqualität',
    question: 'Können wir den Zahlen trauen?',
    monthMode: 'stichtag',
    content: () => <QualityPage />,
  },
];

const DEFAULT_PAGE = PAGES[0];

export function App() {
  const route = useHashRoute();
  const page = PAGES.find((candidate) => candidate.id === route) ?? DEFAULT_PAGE;

  return (
    <>
      <Banner />
      <div className="layout">
        <Nav items={PAGES} current={page.id} />
        <main className="main">
          <PageHeader title={page.label} question={page.question} monthMode={page.monthMode} />
          <LiveLoadingBox />
          <LiveErrorBox />
          <div className="page-content">{page.content()}</div>
        </main>
      </div>
    </>
  );
}

/**
 * Hinweis, während "Live laden" länger dauert (Azure SQL wacht aus der
 * Pause auf) – erscheint erst nach ~2 s und verschwindet mit dem Ende.
 * Der aria-live-Bereich bleibt immer im DOM (barrierefrei), nur der Text
 * ändert sich; ohne Text ist er visuell versteckt (sr-only), damit er in
 * .main (Flex-Spalte mit gap) keinen zusätzlichen Abstand erzeugt.
 */
function LiveLoadingBox() {
  const { livePendingText } = useDashboardData();
  return (
    <div className={livePendingText ? 'hint-box' : 'sr-only'} role="status" aria-live="polite">
      {livePendingText ?? ''}
    </div>
  );
}

/** Meldung, wenn "Live laden" ganz oder teilweise fehlgeschlagen ist – der Snapshot bleibt sichtbar. */
function LiveErrorBox() {
  const { liveError, liveNotice } = useDashboardData();
  if (liveError) {
    return (
      <div className="hint-box hint-box-error" role="alert">
        {liveError}
      </div>
    );
  }
  if (liveNotice) {
    return (
      <div className="hint-box" role="status">
        {liveNotice}
      </div>
    );
  }
  return null;
}

import { useSearchParams } from 'react-router-dom';
import { useSettings } from '../../api/hooks/admin';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { Spinner } from '../../components/Spinner';
import { Tabs } from '../../components/Tabs';
import { BusinessTab } from './BusinessTab';
import { RatesTab } from './RatesTab';
import { ReferenceTab } from './ReferenceTab';
import { UsersTab } from './UsersTab';

const TAB_IDS = ['business', 'rates', 'reference', 'users'] as const;
type TabId = (typeof TAB_IDS)[number];

export default function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const asked = searchParams.get('tab');
  const tab: TabId = TAB_IDS.find((t) => t === asked) ?? 'business';
  const settings = useSettings();
  const data = settings.data;

  return (
    <>
      <PageHeader title="Settings" />
      {settings.isError && !data ? (
        <ErrorState
          error={settings.error}
          title="Could not load the settings"
          onRetry={() => void settings.refetch()}
        />
      ) : !data ? (
        <Spinner />
      ) : (
        <Tabs
          label="Settings"
          value={tab}
          onChange={(id) => setSearchParams(id === 'business' ? {} : { tab: id }, { replace: true })}
          tabs={[
            { id: 'business', label: 'Business', content: <BusinessTab settings={data} /> },
            { id: 'rates', label: 'Rates & density', content: <RatesTab settings={data} /> },
            { id: 'reference', label: 'Reference data', content: <ReferenceTab settings={data} /> },
            { id: 'users', label: 'Users', content: <UsersTab /> },
          ]}
        />
      )}
    </>
  );
}

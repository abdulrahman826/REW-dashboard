import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, RouterProvider, createMemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { UnsavedGuard, useLeaveNavigation } from './UnsavedGuard';

function Form({ dirty }: { dirty: boolean }) {
  const { bypass, leaveTo } = useLeaveNavigation();
  return (
    <div>
      <UnsavedGuard dirty={dirty} bypass={bypass} />
      <p>the form</p>
      <Link to="/other">other page</Link>
      <button type="button" onClick={() => leaveTo('/other')}>
        save
      </button>
    </div>
  );
}
function setup(dirty: boolean) {
  const router = createMemoryRouter(
    [
      { path: '/form', element: <Form dirty={dirty} /> },
      { path: '/other', element: <p>the other page</p> },
    ],
    { initialEntries: ['/form'] },
  );
  render(<RouterProvider router={router} />);
}

// outside a data router (the plain MemoryRouter of older tests) only the beforeunload part is active
function GuardOnly({ dirty }: { dirty: boolean }) {
  return <UnsavedGuard dirty={dirty} bypass={{ current: false }} />;
}

describe('UnsavedGuard', () => {
  it('asks before leaving with unsaved changes; staying keeps the form', async () => {
    setup(true);
    await userEvent.click(screen.getByRole('link', { name: 'other page' }));
    expect(await screen.findByRole('dialog', { name: 'Leave without saving?' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByText('the form')).toBeInTheDocument();
  });

  it('leaving anyway discards and navigates', async () => {
    setup(true);
    await userEvent.click(screen.getByRole('link', { name: 'other page' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Leave and discard' }));
    expect(await screen.findByText('the other page')).toBeInTheDocument();
  });

  it('does not ask when nothing changed', async () => {
    setup(false);
    await userEvent.click(screen.getByRole('link', { name: 'other page' }));
    expect(await screen.findByText('the other page')).toBeInTheDocument();
  });

  it('a deliberate leave (after saving) skips the prompt even while dirty', async () => {
    setup(true);
    await userEvent.click(screen.getByRole('button', { name: 'save' }));
    expect(await screen.findByText('the other page')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('asks the browser to confirm a reload or tab close only while dirty', () => {
    const { rerender } = render(<GuardOnly dirty />);
    const dirtyEvent = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(dirtyEvent);
    expect(dirtyEvent.defaultPrevented).toBe(true);
    rerender(<GuardOnly dirty={false} />);
    const cleanEvent = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(cleanEvent);
    expect(cleanEvent.defaultPrevented).toBe(false);
  });
});

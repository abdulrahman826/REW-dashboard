import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { useShortcuts } from './shortcuts';

function Harness({ handlers, dialog }: { handlers: Parameters<typeof useShortcuts>[0]; dialog?: boolean }) {
  useShortcuts(handlers);
  return (
    <div>
      <input aria-label="field" />
      <textarea aria-label="notes" />
      {dialog ? <div role="dialog" aria-label="open dialog" /> : null}
    </div>
  );
}
const make = () => ({ help: vi.fn(), newOrder: vi.fn(), focusSearch: vi.fn() });

describe('keyboard shortcuts', () => {
  it('? opens help, n starts a new order, / goes to search', async () => {
    const h = make();
    render(<Harness handlers={h} />);
    await userEvent.keyboard('?n/');
    expect(h.help).toHaveBeenCalledTimes(1);
    expect(h.newOrder).toHaveBeenCalledTimes(1);
    expect(h.focusSearch).toHaveBeenCalledTimes(1);
  });

  it('does nothing while typing in an input or textarea', async () => {
    const h = make();
    render(<Harness handlers={h} />);
    await userEvent.type(screen.getByLabelText('field'), 'n/?');
    await userEvent.type(screen.getByLabelText('notes'), 'n/?');
    expect(screen.getByLabelText('field')).toHaveValue('n/?');
    expect(h.help).not.toHaveBeenCalled();
    expect(h.newOrder).not.toHaveBeenCalled();
    expect(h.focusSearch).not.toHaveBeenCalled();
  });

  it('does nothing with Ctrl/Meta held or while a dialog is open', async () => {
    const h = make();
    const { rerender } = render(<Harness handlers={h} />);
    await userEvent.keyboard('{Control>}n{/Control}{Meta>}n{/Meta}');
    expect(h.newOrder).not.toHaveBeenCalled();
    rerender(<Harness handlers={h} dialog />);
    await userEvent.keyboard('?n/');
    expect(h.help).not.toHaveBeenCalled();
    expect(h.newOrder).not.toHaveBeenCalled();
  });
});

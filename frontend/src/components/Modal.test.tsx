import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { Modal } from './Modal';

function Harness({ onClose = () => undefined }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>Open it</button>
      <button>Outside</button>
      <Modal
        open={open}
        title="Edit thing"
        onClose={() => {
          onClose();
          setOpen(false);
        }}
      >
        <input aria-label="First" />
        <button>Second</button>
      </Modal>
    </>
  );
}

describe('Modal', () => {
  it('renders an accessible dialog and focuses its first control', async () => {
    render(<Harness />);
    await userEvent.click(screen.getByText('Open it'));
    expect(screen.getByRole('dialog', { name: 'Edit thing' })).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByLabelText('First')).toHaveFocus();
  });

  it('keeps Tab and Shift+Tab inside the dialog', async () => {
    render(<Harness />);
    await userEvent.click(screen.getByText('Open it'));
    const dialog = screen.getByRole('dialog');
    const user = userEvent.setup();
    for (let i = 0; i < 7; i++) {
      await user.tab();
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
    for (let i = 0; i < 7; i++) {
      await user.tab({ shift: true });
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
  });

  it('closes on Escape and restores focus to the opener', async () => {
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    const opener = screen.getByText('Open it');
    await userEvent.click(opener);
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it('does not close on Escape when it is not dismissible', async () => {
    const onClose = vi.fn();
    render(
      <Modal open title="Locked" onClose={onClose} dismissible={false}>
        <button>Ok</button>
      </Modal>,
    );
    await userEvent.keyboard('{Escape}');
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});

describe('Modal after a failed save', () => {
  /** Browsers drop the focus to the page when the focused Save button is disabled while saving. */
  function Saving() {
    const [error, setError] = useState('');
    const [open, setOpen] = useState(true);
    return (
      <Modal
        open={open}
        title="Edit thing"
        onClose={() => setOpen(false)}
        footer={
          <button
            onClick={(e) => {
              e.currentTarget.blur();
              setError('It failed');
            }}
          >
            Save
          </button>
        }
      >
        <input aria-label="First" />
        {error}
      </Modal>
    );
  }
  it('takes the focus back, so Escape still closes it', async () => {
    render(<Saving />);
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByText(/It failed/)).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

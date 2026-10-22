import { renderHook } from '@testing-library/react';
import { NetworkError } from '../api/client';
import { LOST_REPLY_MESSAGE, submitErrorMessage, useIdempotencyKey } from './idempotency';

describe('useIdempotencyKey', () => {
  it('reuses the key for the same body, changes it after an edit, and after reset', () => {
    const { result } = renderHook(() => useIdempotencyKey());
    const first = result.current.keyFor({ amount: 5 });
    expect(result.current.keyFor({ amount: 5 })).toBe(first);
    const edited = result.current.keyFor({ amount: 6 });
    expect(edited).not.toBe(first);
    result.current.reset();
    expect(result.current.keyFor({ amount: 6 })).not.toBe(edited);
  });
});

describe('submitErrorMessage', () => {
  it('gives the lost-reply advice for network failures and the plain text otherwise', () => {
    expect(submitErrorMessage(new NetworkError())).toBe(LOST_REPLY_MESSAGE);
    expect(submitErrorMessage(new NetworkError(true))).toBe(LOST_REPLY_MESSAGE);
    expect(submitErrorMessage(new Error('Amount too big'))).toBe('Amount too big');
    expect(LOST_REPLY_MESSAGE).toMatch(/safe and will not create a duplicate/);
  });
});

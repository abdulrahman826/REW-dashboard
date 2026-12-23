import { onlineManager } from '@tanstack/react-query';
import { createQueryClient } from './queryClient';

afterEach(() => onlineManager.setOnline(true));

// the server is on this PC or the shop network: losing the internet must not stop the app
it('reads and saves while the browser reports that it is offline', async () => {
  onlineManager.setOnline(false);
  const client = createQueryClient();
  await expect(client.fetchQuery({ queryKey: ['x'], queryFn: async () => 'read' })).resolves.toBe('read');
  const save = client.getMutationCache().build(client, { mutationFn: async () => 'saved' });
  await expect(save.execute(undefined)).resolves.toBe('saved');
});

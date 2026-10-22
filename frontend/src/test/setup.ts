import '@testing-library/jest-dom/vitest';
import { configure } from '@testing-library/react';

// Lazy-loaded pages in jsdom can take over 1 s when the machine is busy (full parallel run).
configure({ asyncUtilTimeout: 5000 });

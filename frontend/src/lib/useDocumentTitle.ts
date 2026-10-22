import { useEffect } from 'react';

export const APP_NAME = 'RINAAZ Workshop';

/** Browser tab / history title for the current screen: "Orders - RINAAZ Workshop". */
export function useDocumentTitle(title: string): void {
  useEffect(() => {
    document.title = title ? `${title} - ${APP_NAME}` : APP_NAME;
  }, [title]);
}

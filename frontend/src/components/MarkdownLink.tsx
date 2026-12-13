/**
 * MarkdownLink — anchor renderer for markdown content (chat bubbles, the
 * WalmAI browser reading view). External http(s) links open inside
 * WalmAI's own Browser page: the product rule is that WalmAI never
 * launches an external browser, on desktop or mobile.
 */

import type { MouseEvent } from 'react';
import { openInAppBrowser } from '../lib/in-app-browser';

export function MarkdownLink({ node: _node, href, children, ...rest }: any) {
  const target = typeof href === 'string' ? href : '';
  const isExternal = /^https?:\/\//i.test(target);
  return (
    <a
      href={target || undefined}
      {...rest}
      onClick={(e: MouseEvent<HTMLAnchorElement>) => {
        if (isExternal) {
          e.preventDefault();
          openInAppBrowser(target);
        }
      }}
    >
      {children}
    </a>
  );
}
